"""Periodic self-diagnostics.

Every run checks: database, raw internet access, is.gd, tinyurl and (deep
mode) a real end-to-end bypass. Results are also used for:

* a heartbeat file (mtime) that the Docker HEALTHCHECK watches;
* admin notifications whenever the overall status *changes* (with a
  30-minute cooldown so a flapping service can't spam anyone);
* global stat counters (health_checks / health_failures) shown in /stats.
"""

import asyncio
import contextlib
import logging
import os
import time
from datetime import datetime

import requests

from i18n import tr

log = logging.getLogger(__name__)

HEALTH_TARGET = "https://example.com/"
TINYURL_CREATE = "https://tinyurl.com/api-create.php"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}

_OVERALL_KEY = {
    "ok": "health_ok",
    "degraded": "health_degraded",
    "down": "health_down",
}


class HealthMonitor:
    def __init__(self, db, engine, heartbeat_path: str = "data/heartbeat",
                 notify_cooldown: float = 1800.0):
        self.db = db
        self.engine = engine
        self.heartbeat_path = heartbeat_path
        self.notify_cooldown = notify_cooldown
        self.last_status = "unknown"
        self.last_notify = 0.0
        self.last_report: dict | None = None

    # ------------------------------------------------------------ pieces --

    async def ping_db(self) -> bool:
        try:
            await self.db.stats_all()
            return True
        except Exception:  # noqa: BLE001
            return False

    def touch_heartbeat(self) -> None:
        try:
            directory = os.path.dirname(os.path.abspath(self.heartbeat_path))
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(self.heartbeat_path, "w", encoding="utf-8") as fh:
                fh.write(str(time.time()))
        except OSError as exc:
            log.debug("heartbeat write failed: %s", exc)

    async def _http_check(self, url: str) -> tuple:
        def _get():
            try:
                return requests.get(url, headers=_HEADERS, timeout=10).status_code
            except Exception:  # noqa: BLE001
                return None
        code = await asyncio.to_thread(_get)
        return (code == 200, f"HTTP {code}" if code else "no response")

    async def _isgd_check(self) -> tuple:
        from services.shortener import shorten

        try:
            short = await shorten(HEALTH_TARGET)
            return True, short
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)[:60] or "failed"

    async def _tinyurl_check(self) -> tuple:
        def _create():
            try:
                resp = requests.get(
                    TINYURL_CREATE, params={"url": HEALTH_TARGET},
                    headers=_HEADERS, timeout=15,
                )
                text = resp.text.strip()
                return text if resp.status_code == 200 and text.startswith("http") else None
            except Exception:  # noqa: BLE001
                return None
        url = await asyncio.to_thread(_create)
        return (url is not None, url or "unavailable")

    async def _engine_check(self, tinyurl: str | None) -> tuple:
        if not tinyurl:
            return False, "skipped (tinyurl unavailable)"
        try:
            direct = await self.engine.bypass(tinyurl)
            ok = direct == HEALTH_TARGET
            return ok, (f"resolved → {direct[:50]}" if ok else f"wrong result: {direct[:50]}")
        except Exception as exc:  # noqa: BLE001
            return False, f"{getattr(exc, 'reason', type(exc).__name__)}"

    # ------------------------------------------------------------- main --

    async def run_checks(self, deep: bool = True) -> dict:
        """Run all checks and return a report dict. Never raises."""
        checks: list = []

        db_ok = await self.ping_db()
        checks.append(("check_db", db_ok, "ok" if db_ok else "error"))

        net_ok, net_detail = await self._http_check(HEALTH_TARGET)
        checks.append(("check_net", net_ok, net_detail))

        isgd_ok, isgd_detail = await self._isgd_check()
        checks.append(("check_isgd", isgd_ok, str(isgd_detail)))

        tiny_ok, tiny_url = await self._tinyurl_check()
        checks.append(("check_tiny", tiny_ok, tiny_url or "unavailable"))

        engine_ok = True
        if deep:
            engine_ok, engine_detail = await self._engine_check(
                tiny_url if tiny_ok else None
            )
            checks.append(("check_engine", engine_ok, engine_detail))

        overall = "ok"
        if any(not ok for _, ok, _ in checks):
            overall = "degraded"
        if (not db_ok) or (deep and not engine_ok):
            overall = "down"

        try:
            await self.db.stat_incr("health_checks")
            if overall != "ok":
                await self.db.stat_incr("health_failures")
        except Exception:  # noqa: BLE001
            pass

        self.touch_heartbeat()
        self.last_report = {
            "checks": checks, "overall": overall, "checked_at": time.time()
        }
        # v3: keep a 7-day history for the web dashboard.
        with contextlib.suppress(Exception):
            details = "; ".join(
                f"{name}={'ok' if ok else detail}"
                for name, ok, detail in checks
            )
            await self.db.health_log_add(overall, details)
        log.info("health check: %s (%s)", overall,
                 ", ".join(f"{n}={'ok' if ok else 'FAIL'}" for n, ok, _ in checks))
        return self.last_report

    # --------------------------------------------------------- reporting --

    def format_report(self, report: dict, lang: str) -> str:
        rows = "".join(
            tr(lang, "health_row",
               icon="✅" if ok else "❌",
               name=tr(lang, name),
               detail=str(detail))
            for name, ok, detail in report["checks"]
        )
        when = datetime.fromtimestamp(report["checked_at"]).strftime("%Y-%m-%d %H:%M")
        return tr(lang, "health_header",
                  when=when, rows=rows, overall=tr(lang, _OVERALL_KEY[report["overall"]]))

    async def notify_if_changed(self, bot, cfg, lang_cache: dict) -> None:
        """DM admins when the health status changes (rate-limited)."""
        if not self.last_report or not cfg.admin_ids:
            return
        status = self.last_report["overall"]
        if status == self.last_status:
            return
        if time.time() - self.last_notify < self.notify_cooldown:
            return
        self.last_status = status
        self.last_notify = time.time()

        for admin_id in cfg.admin_ids:
            lang = lang_cache.get(admin_id, cfg.default_lang)
            try:
                await bot.send_message(
                    admin_id,
                    tr(lang, "notify_health", status=status,
                       detail=self.format_report(self.last_report, lang)),
                )
            except Exception:  # noqa: BLE001 - admins may never have /started
                pass
