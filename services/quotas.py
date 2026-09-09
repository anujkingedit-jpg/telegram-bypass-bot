"""Per-user daily quotas (UTC day), with premium / admin exemption.

Design decisions:
* ``limit is None`` (or 0, the "unlimited" convention) never blocks anyone.
* Quotas are only consumed by *successful* operations — failed bypasses and
  shortens are free (they're already rate-limited by the per-minute cooldown).
* Cache hits never touch the quota: a cached answer costs the bot nothing.
* Counters reset at UTC midnight — no cron needed, rows are keyed by day so
  history accumulates for the admin dashboard's activity chart.
"""

import logging
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

KINDS = ("bypass", "shorten")


def today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def seconds_until_reset() -> int:
    """Seconds until the next UTC midnight (quota day boundary)."""
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return max(1, int((tomorrow - now).total_seconds()))


def humanize(seconds: int) -> str:
    """5432 -> '1h 30m' (used in user-facing messages)."""
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return f"{seconds}s"


class QuotaService:
    """Resolves effective limits and checks / consumes daily usage."""

    def __init__(self, db, cfg):
        self.db = db
        self.cfg = cfg

    # ------------------------------------------------------------ pure --

    def exempt_reason(self, user_row, user_id: int) -> str | None:
        """'admin' / 'premium' when the user is exempt, else None."""
        if user_id and user_id in self.cfg.admin_ids:
            return "admin"
        if (user_row is not None and int(user_row["is_premium"])
                and self.cfg.premium_exempt_quota):
            return "premium"
        return None

    def limit_for(self, user_row, kind: str) -> int | None:
        """Effective daily limit for ``kind``; None means unlimited."""
        if kind not in KINDS:
            raise ValueError(f"unknown quota kind: {kind}")
        if user_row is not None and user_row[f"{kind}_quota"] is not None:
            limit = int(user_row[f"{kind}_quota"])
        else:
            limit = (self.cfg.daily_bypass_quota if kind == "bypass"
                     else self.cfg.daily_shorten_quota)
        return None if limit <= 0 else limit

    def limits_for(self, user_row) -> tuple:
        return self.limit_for(user_row, "bypass"), self.limit_for(
            user_row, "shorten"
        )

    # ------------------------------------------------------------ async --

    async def _usage(self, user_id: int, day: str) -> dict:
        row = await self.db.daily_usage_get(user_id, day)
        if row is None:
            return {"bypass": 0, "shorten": 0}
        return {"bypass": int(row["bypass"]), "shorten": int(row["shorten"])}

    async def check(self, user_id: int, kind: str) -> dict:
        """Peek without consuming. Returns a dict for the gate decision."""
        row = await self.db.get_user(user_id)
        exempt = self.exempt_reason(row, user_id)
        if exempt is not None:
            return {
                "allowed": True, "exempt": exempt, "limit": None,
                "used": 0, "reset_seconds": seconds_until_reset(),
                "reset_text": humanize(seconds_until_reset()),
            }

        limit = self.limit_for(row, kind)
        usage = await self._usage(user_id, today_utc())
        reset = seconds_until_reset()
        used = usage[kind]
        return {
            "allowed": limit is None or used < limit,
            "exempt": None, "limit": limit, "used": used,
            "reset_seconds": reset, "reset_text": humanize(reset),
        }

    async def consume(self, user_id: int, kind: str) -> bool:
        """Record one successful operation. False = limit hit (race)."""
        row = await self.db.get_user(user_id)
        if self.exempt_reason(row, user_id) is not None:
            return True  # exempt users aren't tracked against a limit
        limit = self.limit_for(row, kind)
        ok = await self.db.daily_usage_incr(
            user_id, today_utc(), kind, limit
        )
        if not ok:
            log.info("quota race: user %s hit the %s limit mid-flight",
                     user_id, kind)
        return ok

    async def status(self, user_id: int) -> dict:
        """Everything the /quota command (and the dashboard) needs."""
        row = await self.db.get_user(user_id)
        usage = await self._usage(user_id, today_utc())
        reset = seconds_until_reset()
        exempt = self.exempt_reason(row, user_id)
        return {
            "bypass_used": usage["bypass"],
            "shorten_used": usage["shorten"],
            # exempt users have no effective limit -> show ∞, not the default
            "bypass_limit": None if exempt else self.limit_for(row, "bypass"),
            "shorten_limit": None if exempt else self.limit_for(row, "shorten"),
            "exempt": exempt,
            "premium": bool(row is not None and int(row["is_premium"])),
            "reset_seconds": reset,
            "reset_text": humanize(reset),
        }
