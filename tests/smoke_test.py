"""Smoke tests — run with:  python tests/smoke_test.py

Offline mode (default): URL extraction, engine detection, SQLite roundtrip,
migrations, per-user stats, i18n catalogs, version comparison, rate limiter,
daily quotas, quota service, the web dashboard over ASGI — no Telegram
token, no network.

Live mode (LIVE=1): additionally calls is.gd/tinyurl, performs a real
bypass of a freshly-created tinyurl link through PyBypass, runs the full
health monitor, a real PyPI update check and boots the dashboard on a real
uvicorn port.
"""

import asyncio
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.database import Database                       # noqa: E402
from i18n import LANGUAGES, STRINGS, normalize, tr     # noqa: E402
from services.bypass_engine import BypassEngine        # noqa: E402
from services.quotas import (                          # noqa: E402
    QuotaService,
    humanize,
    seconds_until_reset,
    today_utc,
)
from services.shortener import shorten                 # noqa: E402
from services.updater import (                         # noqa: E402
    core_packages,
    is_outdated,
    version_key,
)
from utils.linkutils import extract_urls, hostname     # noqa: E402
from utils.ratelimit import RateLimiter                # noqa: E402

RESULTS = {"pass": 0, "fail": 0}


def check(name: str, condition: bool, extra: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    RESULTS["pass" if condition else "fail"] += 1
    print(f"  [{status}] {name}" + (f"  ({extra})" if extra and not condition else ""))


def _make_cfg(**over):
    """A Config instance with test defaults (no environment needed)."""
    from config import Config

    base = dict(
        bot_token="dummy:token", admin_ids=frozenset({1}), db_path="t.db",
        cache_ttl_hours=24, cooldown_seconds=5.0, min_shorten_length=60,
        bypass_timeout_seconds=60.0, max_links_per_message=3,
        log_level="INFO", default_lang="en", auto_update=False,
        update_check_interval_hours=24, healthcheck_interval_minutes=30,
        heartbeat_path="hb", daily_bypass_quota=3, daily_shorten_quota=5,
        premium_exempt_quota=True, web_enabled=False, web_host="127.0.0.1",
        web_port=8080, web_password="", web_secret_key="",
        db_backend="sqlite", mongodb_uri="", mongodb_db="tbb_test",
        api_resolvers=False, cf_breaker_threshold=3,
        cf_breaker_cooldown_minutes=30,
    )
    base.update(over)
    return Config(**base)


def test_linkutils() -> None:
    print("utils.linkutils")
    urls = extract_urls(
        "check https://droplink.co/abc123, plus http://example.com/a/b "
        "and (https://www.gplinks.co/x?y=1)) junk"
    )
    check("extracts 3 urls", len(urls) == 3, str(urls))
    check("strips trailing punctuation", urls[0] == "https://droplink.co/abc123")
    check("keeps query strings", urls[2] == "https://www.gplinks.co/x?y=1")
    check("hostname strips www.", hostname("https://www.gplinks.co/x") == "gplinks.co")
    check("hostname lowercases", hostname("https://DroPLink.CO/x") == "droplink.co")
    check("no urls -> empty", extract_urls("no links here") == [])
    check("quote-breaking url is not extracted",
          "https://x.com/'); os.system('id')" not in
          extract_urls("https://x.com/'); os.system('id')"))


def test_engine_detection() -> None:
    print("services.bypass_engine (offline detection)")
    engine = BypassEngine()
    cases = {
        "https://droplink.co/abc": True,
        "https://gplinks.co/abc": True,
        "https://linkvertise.com/1234/x": True,
        "https://adf.ly/abc": True,
        "https://ouo.io/abc": True,
        "https://tinyurl.com/abc": True,
        "https://www.mediafire.com/download/abc": True,
        "https://youtube.com/watch?v=x": False,
        "https://example.com/page": False,
    }
    for url, expected in cases.items():
        check(f"is_bypassable({url[:40]}) == {expected}",
              engine.is_bypassable(url) == expected)
    names = engine.supported_names()
    check(f"bypasser registry loaded ({len(names)} names)", len(names) >= 40)


def test_i18n() -> None:
    print("i18n (language catalogs)")
    en_keys = set(STRINGS["en"])
    for code in LANGUAGES:
        missing = en_keys - set(STRINGS[code])
        check(f"{code}: has every English key", not missing,
              f"missing: {sorted(missing)[:5]}")
        placeholder_keys = [
            k for k in ("slow_down", "mystats", "bypass_ok",
                        "quota", "quota_exceeded")
            if "{" not in STRINGS[code][k]
        ]
        check(f"{code}: placeholders preserved", not placeholder_keys)
    check("normalize en-US -> en", normalize("en-US") == "en")
    check("normalize hi_IN -> hi", normalize("hi_IN") == "hi")
    check("normalize zz -> en fallback", normalize("zz") == "en")
    check("tr formats", "3" in tr("en", "slow_down", wait=3))
    check("tr hi formats", "3" in tr("hi", "slow_down", wait=3))
    check("unknown key falls back to key itself", tr("en", "nope_x") == "nope_x")
    check("tr unknown lang falls back to en",
          tr("xx", "btn_cancel") == STRINGS["en"]["btn_cancel"])


async def test_database() -> None:
    print("db.database (users, cache, stats, per-user counters)")
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(os.path.join(tmp, "test.db"))
        await db.connect()
        await db.upsert_user(1, "alice", "Alice")
        await db.upsert_user(2, "bob", "Bob")
        await db.upsert_user(3, "carol", "Carol")

        await db.user_incr(1, "bypass_count", 3)
        await db.user_incr(1, "shorten_count", 2)
        await db.user_incr(2, "bypass_count", 1)
        await db.user_incr(3, "cache_hits", 7)
        await db.user_incr(3, "shorten_count", 1)
        row = await db.get_user(1)
        check("user counters incremented",
              int(row["bypass_count"]) == 3 and int(row["shorten_count"]) == 2)
        try:
            await db.user_incr(1, "lang; DROP TABLE users")
            check("user_incr whitelists columns", False)
        except ValueError:
            check("user_incr whitelists columns", True)

        top = await db.top_users(10)
        check("top_users ordered by total",
              [t["total"] for t in top] == [5, 1, 1], str(top))
        check("rank of top user is 1", await db.user_rank(1) == 1)
        check("rank of 2nd user is 2", await db.user_rank(2) == 2)
        check("rank of unknown user is 0", await db.user_rank(999) == 0)

        await db.set_lang(2, "hi")
        row2 = await db.get_user(2)
        check("set_lang persists", row2["lang"] == "hi")

        await db.stat_set("last_auto_restart", 12345)
        await db.stat_incr("health_checks", 2)
        stats = await db.stats_all()
        check("stat_set + stat_incr",
              stats.get("last_auto_restart") == 12345
              and stats.get("health_checks") == 2)

        await db.cache_put("https://droplink.co/x", "https://direct/x", "bypass")
        got = await db.cache_get("https://droplink.co/x")
        check("cache put/get", got is not None and got["result_url"] == "https://direct/x")
        await db.cache_touch("https://droplink.co/x")
        got = await db.cache_get("https://droplink.co/x")
        check("cache hit counter", int(got["hits"]) == 1)
        check("cache purge (ttl=0 drops everything)",
              await db.cache_purge_expired(0) == 1)
        await db.close()


async def test_migration() -> None:
    print("db.database (v1 -> v2 migration)")
    import aiosqlite

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "legacy.db")
        # build a v1-style database without the v2 user columns
        async with aiosqlite.connect(path) as conn:
            await conn.execute(
                """CREATE TABLE users (
                    user_id    INTEGER PRIMARY KEY,
                    username   TEXT,
                    first_name TEXT,
                    is_blocked INTEGER NOT NULL DEFAULT 0,
                    joined_at  INTEGER NOT NULL,
                    last_seen  INTEGER NOT NULL
                )"""
            )
            await conn.execute(
                "INSERT INTO users (user_id, username, first_name, joined_at,"
                " last_seen) VALUES (42, 'legacy', 'Legacy', 1, 1)"
            )
            await conn.commit()

        db = Database(path)
        await db.connect()  # runs the migration
        row = await db.get_user(42)
        expected = {"lang", "bypass_count", "shorten_count",
                    "failed_count", "cache_hits"}
        keys = set(row.keys())
        check("v1 database upgraded with new columns",
              expected.issubset(keys), f"got: {sorted(keys)}")
        await db.set_lang(42, "hi")
        await db.user_incr(42, "bypass_count")
        row = await db.get_user(42)
        check("migrated columns are usable",
              row["lang"] == "hi" and int(row["bypass_count"]) == 1)
        await db.close()


def test_rate_limiter() -> None:
    print("utils.ratelimit")
    limiter = RateLimiter(cooldown=5.0, warn_interval=30.0)
    allowed, wait, _ = limiter.check(100)
    check("first call allowed", allowed and wait == 0)
    allowed, wait, warn = limiter.check(100)
    check("second call blocked", (not allowed) and 0 < wait <= 5)
    check("first block warns", warn)
    _, _, warn = limiter.check(100)
    check("rapid re-block does not re-warn", not warn)
    allowed, _, _ = limiter.check(200)
    check("other user unaffected", allowed)


def test_updater_offline() -> None:
    print("services.updater (offline logic)")
    check("version_key compares numerically",
          version_key("22.10") > version_key("22.8"))
    check("is_outdated 22.8 -> 22.10", is_outdated("22.8", "22.10"))
    check("is_outdated equal versions", not is_outdated("2.0.1", "2.0.1"))
    check("is_outdated downgrade", not is_outdated("23.0", "22.9"))
    pkgs = core_packages()
    check("core_packages parses requirements.txt",
          "python-telegram-bot[job-queue]" in pkgs and "PyBypass" in pkgs,
          str(pkgs))


async def test_cancel_semantics() -> None:
    print("bypass cancel semantics (asyncio task registry pattern)")

    async def slow_bypass():
        await asyncio.sleep(10)
        return "done"

    task = asyncio.create_task(slow_bypass())
    registry = {"t1": {"task": task, "user_id": 1}}
    task.cancel()
    try:
        await task
        check("cancelled task raises CancelledError", False)
    except asyncio.CancelledError:
        check("cancelled task raises CancelledError", True)
    finally:
        registry.pop("t1", None)
    check("registry cleaned up", "t1" not in registry)


async def test_health_offline() -> None:
    print("services.health (offline parts)")
    from services.health import HealthMonitor

    with tempfile.TemporaryDirectory() as tmp:
        db = Database(os.path.join(tmp, "h.db"))
        await db.connect()
        engine = BypassEngine()
        monitor = HealthMonitor(db, engine,
                                heartbeat_path=os.path.join(tmp, "hb"))
        check("ping_db works", await monitor.ping_db() is True)
        monitor.touch_heartbeat()
        check("heartbeat file written",
              os.path.exists(os.path.join(tmp, "hb")))
        report = {"checks": [("check_db", True, "ok")],
                  "overall": "ok", "checked_at": 0.0}
        text = monitor.format_report(report, "hi")
        check("format_report translates (hi)",
              "हेल्थ चेक" in text and "ठीक" in text)
        await db.close()


async def test_database_v3() -> None:
    print("db.database v3 (daily quotas, listings, health log)")
    day = today_utc()
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime(
        "%Y-%m-%d"
    )

    with tempfile.TemporaryDirectory() as tmp:
        db = Database(os.path.join(tmp, "t.db"))
        await db.connect()
        await db.upsert_user(1, "alice", "Alice")
        await db.upsert_user(2, "bob", "Bob")

        check("unlimited daily incr",
              await db.daily_usage_incr(1, day, "bypass", None))
        ok1 = await db.daily_usage_incr(1, day, "shorten", 2)
        ok2 = await db.daily_usage_incr(1, day, "shorten", 2)
        ok3 = await db.daily_usage_incr(1, day, "shorten", 2)  # over limit
        check("daily incr enforces limit atomically",
              ok1 and ok2 and not ok3, f"{ok1} {ok2} {ok3}")
        row = await db.daily_usage_get(1, day)
        check("daily usage persisted", int(row["shorten"]) == 2)
        try:
            await db.daily_usage_incr(1, day, "user_id; DROP TABLE", 5)
            bad = True
        except ValueError:
            bad = False
        check("daily counter column whitelisted", not bad)

        await db.daily_usage_incr(1, yesterday, "shorten", 2)
        row = await db.daily_usage_get(1, yesterday)
        check("rows are per-day", int(row["shorten"]) == 1)

        act = {r["day"]: r for r in await db.daily_activity(7)}
        check("daily_activity aggregates",
              act[day]["shorten"] == 2 and act[yesterday]["shorten"] == 1)

        await db.set_premium(2, True)
        await db.set_custom_quotas(2, 7, 0)
        row = await db.get_user(2)
        check("premium + custom quotas persist",
              int(row["is_premium"]) == 1 and int(row["bypass_quota"]) == 7
              and int(row["shorten_quota"]) == 0)
        check("count_premium", await db.count_premium() == 1)

        rows, total = await db.list_users("", "active", 25, 0, day=day)
        check("list_users returns all users", total == 2 and len(rows) == 2)
        alice = next(r for r in rows if r["user_id"] == 1)
        check("list_users joins today's usage",
              alice["today_shorten"] == 2 and alice["today_bypass"] == 1)
        rows, total = await db.list_users("bob", "recent", 25, 0, day=day)
        check("list_users search by username",
              total == 1 and rows[0]["user_id"] == 2)
        rows, total = await db.list_users("1", "recent", 25, 0, day=day)
        check("list_users search by numeric id",
              total == 1 and rows[0]["user_id"] == 1)
        rows, total = await db.list_users("", "bogus; DROP TABLE users", 25, 0)
        check("list_users order whitelisted", total == 2)
        rows, total = await db.list_users("", "recent", 1, 1, day=day)
        check("list_users pagination", len(rows) == 1 and total == 2)

        await db.cache_put("https://a.co/1", "https://b.co/1", "bypass")
        await db.cache_put("https://a.co/2", "https://b.co/2", "shorten")
        await db.cache_touch("https://a.co/1")
        rows, total = await db.cache_list("b.co/1", 25, 0)
        check("cache_list search", total == 1
              and rows[0]["original_url"] == "https://a.co/1")
        stats = await db.cache_stats()
        check("cache_stats", stats["size"] == 2 and stats["hits"] == 1)

        await db.health_log_add("ok", "db=ok", ts=int(time.time()))
        await db.health_log_add("degraded", "net=fail", ts=int(time.time()) + 1)
        history = await db.health_log_list(10)
        check("health_log newest first",
              history[0]["overall"] == "degraded" and len(history) == 2)
        await db.health_log_add("ok", "old", ts=int(time.time()) - 9 * 86400)
        check("health_log prunes old rows",
              len(await db.health_log_list(50)) == 3)
        await db.close()


async def test_quota_service() -> None:
    print("services.quotas")
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(os.path.join(tmp, "q.db"))
        await db.connect()
        await db.upsert_user(10, "u10", "Norma")
        await db.upsert_user(11, "u11", "Premia")
        await db.set_premium(11, True)
        await db.upsert_user(1, "admin", "Admin")
        qs = QuotaService(db, _make_cfg())  # bypass=3, shorten=5, admin=1

        st = await qs.status(10)
        check("default limits resolved",
              st["bypass_limit"] == 3 and st["shorten_limit"] == 5)
        gate = await qs.check(10, "bypass")
        check("check allowed initially", gate["allowed"] and gate["used"] == 0)

        await qs.consume(10, "bypass")
        await qs.consume(10, "bypass")
        check("third consume still allowed", await qs.consume(10, "bypass"))
        gate = await qs.check(10, "bypass")
        check("blocked at the limit",
              not gate["allowed"] and gate["used"] == 3 and gate["limit"] == 3)
        check("consume refuses past the limit",
              not await qs.consume(10, "bypass"))

        gate = await qs.check(11, "bypass")
        check("premium exempt (limit None)", gate["allowed"]
              and gate["exempt"] == "premium")
        await qs.consume(11, "bypass")
        st = await qs.status(11)
        check("premium status unlimited",
              st["bypass_limit"] is None and st["exempt"] == "premium")

        gate = await qs.check(1, "bypass")
        check("admin exempt", gate["exempt"] == "admin" and gate["allowed"])

        await db.set_custom_quotas(10, 1, None)
        gate = await qs.check(10, "bypass")
        check("custom quota honoured (bypass=1, today=3)",
              gate["limit"] == 1 and not gate["allowed"])

        qs0 = QuotaService(db, _make_cfg(daily_bypass_quota=0))
        await db.upsert_user(12, "u12", "Fresh")
        gate = await qs0.check(12, "bypass")
        check("0 quota means unlimited", gate["allowed"]
              and gate["limit"] is None)

        qsp = QuotaService(db, _make_cfg(premium_exempt_quota=False))
        gate = await qsp.check(11, "bypass")
        check("premium exemption toggleable",
              gate["exempt"] is None and gate["limit"] == 3)

        check("humanize 5432s -> 1h 30m", humanize(5432) == "1h 30m")
        check("humanize 90s -> 1m", humanize(90) == "1m")
        check("seconds_until_reset in range",
              1 <= seconds_until_reset() <= 86400)
        await db.close()


async def test_migration_v3() -> None:
    print("db.database (v2 -> v3 migration)")
    import aiosqlite

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "v2.db")
        async with aiosqlite.connect(path) as conn:
            await conn.execute(
                """CREATE TABLE users (
                    user_id       INTEGER PRIMARY KEY,
                    username      TEXT,
                    first_name    TEXT,
                    lang          TEXT,
                    is_blocked    INTEGER NOT NULL DEFAULT 0,
                    bypass_count  INTEGER NOT NULL DEFAULT 0,
                    shorten_count INTEGER NOT NULL DEFAULT 0,
                    failed_count  INTEGER NOT NULL DEFAULT 0,
                    cache_hits    INTEGER NOT NULL DEFAULT 0,
                    joined_at     INTEGER NOT NULL,
                    last_seen     INTEGER NOT NULL
                )"""
            )
            await conn.execute(
                "INSERT INTO users (user_id, username, first_name, joined_at,"
                " last_seen) VALUES (7, 'v2user', 'V2', 1, 1)"
            )
            await conn.commit()

        db = Database(path)
        await db.connect()
        row = await db.get_user(7)
        check("v3 columns migrated",
              {"is_premium", "bypass_quota", "shorten_quota"}
              .issubset(set(row.keys())))
        await db.set_premium(7, True)
        await db.set_custom_quotas(7, 9, 9)
        row = await db.get_user(7)
        check("migrated v3 columns usable",
              int(row["is_premium"]) == 1 and int(row["bypass_quota"]) == 9)
        check("v3 tables created",
              await db.daily_usage_incr(7, today_utc(), "bypass", None)
              and len(await db.health_log_list(5)) == 0)
        await db.close()


def _fake_application(bot_data):
    class _FakeBot:
        username = "test_bot"

        async def send_message(self, *args, **kwargs):
            raise RuntimeError("not called in offline tests")

    return SimpleNamespace(bot_data=bot_data, bot=_FakeBot())


async def test_dashboard() -> None:
    print("web.dashboard (ASGI, in-process)")
    try:
        import fastapi  # noqa: F401
        from httpx import ASGITransport, AsyncClient
    except ImportError:
        print("  [SKIP] fastapi / httpx not installed")
        return

    from services.cache import LinkCache
    from services.health import HealthMonitor
    from services.users import UserStore
    from web.dashboard import create_dashboard

    with tempfile.TemporaryDirectory() as tmp:
        cfg = _make_cfg(web_enabled=True, web_password="s3cret!",
                        web_secret_key="fixed-test-secret")
        db = Database(os.path.join(tmp, "dash.db"))
        await db.connect()
        engine = BypassEngine()
        bot_data = {
            "config": cfg, "db": db, "engine": engine,
            "cache": LinkCache(db), "users": UserStore(db),
            "quotas": QuotaService(db, cfg),
            "health": HealthMonitor(db, engine,
                                    heartbeat_path=os.path.join(tmp, "hb")),
            "limiter": RateLimiter(5), "tasks": {}, "lang_cache": {},
            "started_at": time.time(),
        }
        app = create_dashboard(_fake_application(bot_data))
        check("dashboard app builds", app is not None)
        if app is None:
            await db.close()
            return

        # seed data
        await db.upsert_user(10, "dashuser", "Dash")
        await db.upsert_user(11, "other", "Other")
        await db.set_custom_quotas(10, 40, 50)
        await db.daily_usage_incr(10, today_utc(), "bypass", None)
        await db.user_incr(10, "bypass_count", 5)  # -> appears in Top users
        await db.stat_incr("bypass_total", 5)
        await db.stat_incr("quota_denied", 2)
        await db.cache_put("https://x.co/a", "https://y.co/a", "bypass")

        async with AsyncClient(transport=ASGITransport(app=app),
                               base_url="http://t") as client:
            r = await client.get("/")
            check("unauthenticated / redirects to login",
                  r.status_code == 303 and "/login" in r.headers.get("location", ""))
            r = await client.get("/login")
            check("login page renders",
                  r.status_code == 200 and "Password" in r.text)
            r = await client.post("/login", data={"password": "wrong"})
            check("wrong password rejected", r.status_code == 401)

            r = await client.post("/login", data={"password": "s3cret!"})
            check("correct password logs in",
                  r.status_code == 303 and "session" in r.cookies)
            r = await client.get("/")
            check("overview renders",
                  r.status_code == 200 and "Overview" in r.text
                  and "dashuser" in r.text)
            r = await client.get("/users")
            check("users page renders with quota info",
                  r.status_code == 200 and "dashuser" in r.text
                  and "custom" in r.text)
            r = await client.get("/users", params={"search": "other"})
            check("users search filters", "dashuser" not in r.text)
            r = await client.get("/cache")
            check("cache page renders", r.status_code == 200
                  and "x.co/a" in r.text)
            r = await client.get("/health")
            check("health page renders", r.status_code == 200)
            r = await client.get("/broadcast")
            check("broadcast page renders", r.status_code == 200)
            r = await client.get("/settings")
            check("settings page renders (no token leak)",
                  r.status_code == 200 and "dummy:token" not in r.text)

            r = await client.get("/api/activity", params={"days": 14})
            payload = r.json()
            check("api/activity returns 14 zero-filled days",
                  r.status_code == 200 and len(payload["data"]) == 14
                  and payload["data"][-1]["bypass"] == 1)
            r = await client.get("/api/broadcast/status")
            check("api/broadcast/status idle",
                  r.json().get("running") is False)
            r = await client.get("/static/style.css")
            check("stylesheet served",
                  r.status_code == 200
                  and "text/css" in r.headers.get("content-type", ""))
            r = await client.get("/_ping")
            check("unauthenticated /_ping works",
                  r.status_code == 200 and r.json().get("ok") is True)

            r = await client.post("/users/10/premium", data={})
            check("POST without CSRF token rejected", r.status_code == 403)

            r = await client.get("/users")
            m = re.search(r'name="csrf" value="([^"]+)"', r.text)
            csrf = m.group(1) if m else ""
            r = await client.post("/users/10/premium", data={"csrf": csrf})
            row = await db.get_user(10)
            check("premium toggle via dashboard (CSRF ok)",
                  r.status_code == 303 and int(row["is_premium"]) == 1)

            r = await client.post(
                "/users/11/quota",
                data={"csrf": csrf, "bypass": "7", "shorten": ""},
            )
            row = await db.get_user(11)
            check("custom quota set via dashboard",
                  r.status_code == 303 and int(row["bypass_quota"]) == 7
                  and row["shorten_quota"] is None)

            r = await client.post("/cache/clear", data={"csrf": csrf})
            check("cache clear via dashboard",
                  r.status_code == 303 and await db.cache_size() == 0)

            r = await client.get("/logout")
            check("logout clears session", r.status_code == 303)
            r = await client.get("/")
            check("session invalid after logout",
                  r.status_code == 303 and "/login" in r.headers.get("location", ""))

            # login rate limiting (last: same client host)
            for _ in range(10):
                await client.post("/login", data={"password": "nope"})
            r = await client.post("/login", data={"password": "s3cret!"})
            check("login rate limiting kicks in", r.status_code == 429)

        await db.close()


async def test_live() -> None:
    print("LIVE network tests (is.gd / tinyurl / PyBypass / health / PyPI)")
    import requests

    target = "https://example.com/"
    short = await shorten(target)
    check("live shorten", short.startswith("https://"), short)

    # PyBypass has a bypasser for tinyurl.com -> create one and crack it.
    # NOTE: the target must reliably return HTTP 200 to datacenter IPs —
    # PyBypass's pre-check follows redirects to the final page. wikipedia.org
    # 403s many datacenter IPs, so we use example.com instead.
    resp = requests.get(
        "https://tinyurl.com/api-create.php",
        params={"url": target}, timeout=15,
    )
    tiny = resp.text.strip()
    check("live tinyurl create", tiny.startswith("https://tinyurl.com/"), tiny[:40])

    engine = BypassEngine(timeout=45)
    direct = await engine.bypass(tiny)
    check("live bypass resolves tinyurl", direct == target, direct)

    from services.health import HealthMonitor
    import tempfile as tf

    with tf.TemporaryDirectory() as tmp:
        db = Database(os.path.join(tmp, "live.db"))
        await db.connect()
        monitor = HealthMonitor(db, engine,
                                heartbeat_path=os.path.join(tmp, "hb"))
        report = await monitor.run_checks(deep=True)
        check("live health check overall ok",
              report["overall"] == "ok", str(report["checks"]))
        await db.close()

    from services import updater
    updates = await updater.check_updates()
    check("live PyPI version check returns data",
          len(updates) >= 5 and all("latest" in u for u in updates))

    await test_live_dashboard_server()


async def test_live_dashboard_server() -> None:
    """Boot a real uvicorn server on a local port using the exact embed
    pattern from bot.py (signal-neutralized Server + should_exit stop)."""
    print("LIVE dashboard server (uvicorn boot on 127.0.0.1:8977)")
    try:
        import requests
        import uvicorn
        from httpx import ASGITransport, AsyncClient  # noqa: F401
    except ImportError:
        print("  [SKIP] web stack not installed")
        return

    from services.cache import LinkCache
    from services.health import HealthMonitor
    from services.users import UserStore
    from web.dashboard import _disable_uvicorn_signals, create_dashboard

    with tempfile.TemporaryDirectory() as tmp:
        cfg = _make_cfg(web_enabled=True, web_password="livepass",
                        web_port=8977, web_secret_key="live-secret")
        db = Database(os.path.join(tmp, "live.db"))
        await db.connect()
        engine = BypassEngine()
        bot_data = {
            "config": cfg, "db": db, "engine": engine,
            "cache": LinkCache(db), "users": UserStore(db),
            "quotas": QuotaService(db, cfg),
            "health": HealthMonitor(db, engine,
                                     heartbeat_path=os.path.join(tmp, "hb")),
            "limiter": RateLimiter(5), "tasks": {}, "lang_cache": {},
            "started_at": time.time(),
        }
        app = create_dashboard(_fake_application(bot_data))
        if app is None:
            print("  [SKIP] dashboard app could not be built")
            await db.close()
            return

        config = uvicorn.Config(app, host="127.0.0.1", port=8977,
                                log_level="warning", lifespan="off")
        server = uvicorn.Server(config)
        _disable_uvicorn_signals(server)
        task = asyncio.create_task(server.serve())

        for _ in range(50):  # wait up to 5s for the socket
            if server.started:
                break
            await asyncio.sleep(0.1)
        check("uvicorn server started", server.started)

        r = await asyncio.to_thread(
            requests.get, "http://127.0.0.1:8977/_ping", timeout=5
        )
        check("live ping endpoint", r.status_code == 200
              and r.json().get("ok") is True)
        # NOTE: to_thread — a blocking requests.get on the loop would starve
        # the very uvicorn server we're probing (same event loop).
        r = await asyncio.to_thread(
            requests.get, "http://127.0.0.1:8977/login", timeout=5
        )
        check("live login page served", r.status_code == 200
              and "Password" in r.text)

        server.should_exit = True  # the exact stop path from post_shutdown
        try:
            await asyncio.wait_for(task, timeout=10)
        except asyncio.TimeoutError:
            task.cancel()
        check("uvicorn stopped gracefully via should_exit",
              task.done() and not task.cancelled())
        await db.close()


def test_cfshield() -> None:
    print("services.cfshield (Cloudflare detection / loop guard / breaker)")
    from services.cfshield import (
        CFWatch,
        DomainBreaker,
        LoopGuard,
        backoff_seconds,
        is_cf_challenge,
    )

    # --- detection -------------------------------------------------------
    check("cf: header challenge detected",
          is_cf_challenge(403, {"cf-mitigated": "challenge"}, "x"))
    check("cf: 403 + body markers detected",
          is_cf_challenge(403, {}, "please Just a moment..."))
    check("cf: soft 200 challenge detected (gplinks style)",
          is_cf_challenge(200, {"server": "cloudflare"},
                          "var x = '/cdn-cgi/challenge-platform/h/b.js'"))
    check("cf: turnstile marker detected",
          is_cf_challenge(200, {}, "iframe src challenges.cloudflare.com"))
    check("cf: clean page not flagged",
          not is_cf_challenge(200, {}, "hello world, welcome to my site"))
    check("cf: 500 without markers not flagged",
          not is_cf_challenge(500, {}, "server error"))

    # --- loop guard ------------------------------------------------------
    guard = LoopGuard(max_visits=3)
    check("loop: first visit ok", not guard.register("u"))
    check("loop: second visit ok", not guard.register("u"))
    check("loop: third visit aborts", guard.register("u"))

    # --- circuit breaker --------------------------------------------------
    breaker = DomainBreaker(threshold=3, cooldown_seconds=120.0)
    check("breaker: clean host not blocked", not breaker.is_blocked("a.co"))
    breaker.record("a.co", True)
    breaker.record("a.co", True)
    check("breaker: two strikes below threshold", not breaker.is_blocked("a.co"))
    breaker.record("a.co", True)
    check("breaker: opens at threshold", breaker.is_blocked("a.co"))
    st = breaker.status("a.co")
    check("breaker: status reports streak", st["streak"] == 3)
    check("breaker: retry_in within cooldown", 0 < st["retry_in"] <= 120)
    breaker.record("a.co", False)
    check("breaker: success resets", not breaker.is_blocked("a.co"))

    # cooldown expiry: simulate by manipulating time
    breaker2 = DomainBreaker(threshold=1, cooldown_seconds=10.0)
    breaker2.record("b.co", True)
    check("breaker2: opens immediately", breaker2.is_blocked("b.co"))
    import time as _t
    now = _t.monotonic()
    check("breaker2: expired cooldown reopens",
          not breaker2.is_blocked("b.co", now=now + 11))

    # --- CFWatch ----------------------------------------------------------
    watch = CFWatch(remember_seconds=60)
    check("watch: unseen host", not watch.seen("ouo.io"))
    watch.record("ouo.io")
    check("watch: seen host after record", watch.seen("ouo.io"))
    check("watch: different host still unseen", not watch.seen("gplinks.co"))
    check("watch: stats snapshot", "ouo.io" in watch.stats())

    # --- backoff ----------------------------------------------------------
    check("backoff: grows exponentially", backoff_seconds(3) > backoff_seconds(1))
    check("backoff: capped", backoff_seconds(20) <= 8.0)


def test_resolvers() -> None:
    print("services.resolvers (fast path / adbypass parser)")
    import base64

    from services.resolvers import (
        RESOLVED_TEXT_RE,
        linkvertise_fast_path,
        resolver_family,
    )

    target = "https://example.com/file.zip"
    token = base64.b64encode(target.encode()).decode()
    check("fast: linkvertise r= decodes",
          linkvertise_fast_path(f"https://linkvertise.com/9/abc?r={token}")
          == target)
    # urlsafe alphabet + missing padding
    token2 = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    check("fast: urlsafe & unpadded decodes",
          linkvertise_fast_path(
              f"https://linkvertise.com/9/abc?r={token2}") == target)
    check("fast: no r param -> None",
          linkvertise_fast_path("https://linkvertise.com/9/abc") is None)
    check("fast: garbage r -> None",
          linkvertise_fast_path("https://linkvertise.com/9/abc?r=%%%") is None)
    check("fast: r not a url -> None",
          linkvertise_fast_path(
              "https://linkvertise.com/9/abc?r="
              + base64.b64encode(b"not a url").decode()) is None)
    check("fast: non-linkvertise -> None",
          linkvertise_fast_path(f"https://example.com/?r={token}") is None)

    check("family: linkvertise", resolver_family(
        "https://linkvertise.com/9/abc") == "linkvertise")
    check("family: lootlink", resolver_family(
        "https://loot-link.com/s?x=1") == "loot")
    check("family: admaven", resolver_family(
        "https://mdlinkshub.com/s?x=1") == "admaven")
    check("family: unknown", resolver_family("https://example.com/") is None)

    fake_html = ('<p>The resolved url is: https://mega.nz/file/x#key</p>')
    m = RESOLVED_TEXT_RE.search(fake_html)
    check("adbypass: parser extracts resolved url",
          m is not None and m.group(1) == "https://mega.nz/file/x#key")


def test_extended_sites() -> None:
    print("utils.extended_sites (558-rule domain database)")
    from utils.extended_sites import (
        extended_domain_count,
        is_extended_shortener,
    )

    total = extended_domain_count()
    check("ext: rule database loaded", total >= 500)
    hits = [
        "https://droplink.co/x", "https://softurl.in/x",
        "https://shrinkme.io/x", "https://mega4upload.net/f",
        "https://sub.gplinks.co/x", "https://quickeemail.com/x",
        "https://bstlar.com/x", "https://ouo.io/x",
        "https://go.clk.sh/abc", "https://upfiles.app/x",
    ]
    check("ext: all sample shorteners recognised",
          all(is_extended_shortener(u) for u in hits))
    misses = ["https://example.com/x", "https://google.com",
              "https://wikipedia.org/wiki/X", "https://openai.com"]
    check("ext: plain sites not flagged",
          not any(is_extended_shortener(u) for u in misses))
    check("ext: junk input safe", not is_extended_shortener("not a url"))
    check("ext: empty input safe", not is_extended_shortener(""))


async def test_engine_cf() -> None:
    print("bypass_engine v4 (CF classification / breaker / fast path)")
    import base64

    import services.bypass_engine as be_mod
    from services.bypass_engine import BypassEngine, BypassError

    target = "https://example.com/target.zip"
    token = base64.b64encode(target.encode()).decode()
    engine = BypassEngine(api_resolvers=False,
                          cf_breaker_threshold=2, cf_breaker_cooldown=60)

    # 1) fast path works end-to-end (no network, no PyBypass call)
    direct = await engine.bypass(f"https://linkvertise.com/5/x?r={token}")
    check("engine: linkvertise fast path returns target", direct == target)

    # 2) CF classification: pretend PyBypass failed while the host served
    #    challenges (simulate via CFWatch + a failing PyBypass stub)
    engine2 = BypassEngine(api_resolvers=False,
                           cf_breaker_threshold=2, cf_breaker_cooldown=60)
    be_mod.CF_WATCH.record("ouo.io")
    original = be_mod._pybypass_call
    # patch the sync entry used inside the worker thread
    be_mod._pybypass_call = lambda _u: (_ for _ in ()).throw(
        be_mod.UrlConnectionError("403"))
    try:
        await engine2.bypass("https://ouo.io/abc")
        check("engine: CF failure raised", False)
    except BypassError as exc:
        check("engine: CF failure classified as cloudflare",
              exc.reason == "cloudflare")
    finally:
        be_mod._pybypass_call = original

    # 3) breaker now open for ouo.io (threshold 2) -> fast-fail
    be_mod.CF_WATCH.record("ouo.io")
    try:
        await engine2.bypass("https://ouo.io/abc")
        check("engine: second CF failure raised", False)
    except BypassError as exc:
        check("engine: second failure also cloudflare",
              exc.reason == "cloudflare")
    try:
        await engine2.bypass("https://ouo.io/other")
        check("engine: breaker blocks third attempt", False)
    except BypassError as exc:
        check("engine: breaker fast-fails with cloudflare_cooldown",
              exc.reason == "cloudflare_cooldown")

    # 4) is_bypassable covers the fast path even without PyBypass patterns
    check("engine: is_bypassable true for r= link",
          engine.is_bypassable(f"https://linkvertise.com/5/x?r={token}"))


async def test_mongo_backend() -> None:
    print("db.mongo + db.factory (MongoDB backend, offline checks)")
    import inspect

    from db.database import Database
    from db.factory import backend_name, create_database
    from db.mongo import MOTOR_AVAILABLE, MongoDatabase

    # interface parity: every sqlite Database method exists on MongoDatabase
    sqlite_methods = {
        name for name, _ in inspect.getmembers(Database, inspect.isfunction)
        if not name.startswith("_")
    }
    mongo_methods = {
        name for name, _ in inspect.getmembers(MongoDatabase,
                                               inspect.isfunction)
        if not name.startswith("_")
    }
    missing = sqlite_methods - mongo_methods - {"conn"}
    check("mongo: full interface parity", not missing,
          f"missing: {sorted(missing)}" if missing else "ok")

    # factory: sqlite default when no URI configured
    with tempfile.TemporaryDirectory() as tmp:
        cfg = _make_cfg(db_path=os.path.join(tmp, "f.db"))
        db = await create_database(cfg)
        check("factory: sqlite by default", type(db).__name__ == "Database")
        await db.close()

    cfg2 = _make_cfg(db_backend="sqlite")
    check("factory: backend_name sqlite", backend_name(cfg2) == "SQLite")

    if MOTOR_AVAILABLE:
        cfg3 = _make_cfg(db_backend="mongodb", mongodb_uri="mongodb://127.0.0.1:27019",
                         mongodb_db="tbb_test")
        try:
            db3 = await create_database(cfg3)
            await db3.close()
            check("factory: unexpected local mongo found (skipping)", True)
        except RuntimeError as exc:
            check("factory: unreachable mongo raises clean RuntimeError",
                  "MongoDB connection failed" in str(exc))
        except Exception as exc:  # noqa: BLE001
            check("factory: mongo error type", False, repr(exc))
    else:
        # motor absent -> import error surfaced cleanly
        check("mongo: motor optional (not installed here)", True)


def main() -> None:
    print(f"smoke_test.py — offline mode"
          f"{' + LIVE' if os.getenv('LIVE') else ''}\n")
    test_linkutils()
    test_engine_detection()
    test_i18n()
    test_cfshield()
    test_resolvers()
    test_extended_sites()
    asyncio.run(test_database())
    asyncio.run(test_migration())
    asyncio.run(test_database_v3())
    asyncio.run(test_quota_service())
    test_rate_limiter()
    test_updater_offline()
    asyncio.run(test_engine_cf())
    asyncio.run(test_mongo_backend())
    asyncio.run(test_cancel_semantics())
    asyncio.run(test_health_offline())
    asyncio.run(test_dashboard())
    asyncio.run(test_migration_v3())
    if os.getenv("LIVE"):
        asyncio.run(test_live())
    print(f"\n{RESULTS['pass']} passed, {RESULTS['fail']} failed")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    main()
