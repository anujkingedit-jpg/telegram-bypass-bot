"""Embedded web admin dashboard (FastAPI + uvicorn, same process as the bot).

Runs inside the bot's asyncio event loop so it can safely share the SQLite
connection, the link cache, the health monitor and the Telegram bot instance
(broadcasts are sent through the *bot's* httpx client — that only works from
the loop it was created on, so the dashboard is never a separate process).

Security model:
* login with the WEB_ADMIN_PASSWORD (constant-time compare, per-IP rate
  limit), HMAC-signed session cookie (24h, HttpOnly, SameSite=Lax);
* every POST form carries a per-session CSRF token;
* binds 127.0.0.1 by default — expose remotely via SSH tunnel or a reverse
  proxy (see DEPLOYMENT.md), or set WEB_HOST=0.0.0.0 with a strong password;
* FastAPI's docs/openapi endpoints are disabled.
"""

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

SESSION_TTL = 24 * 3600
LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW = 15 * 60
PER_PAGE = 25


# --------------------------------------------------------------- helpers --

def _fmt_ts(ts) -> str:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime(
            "%Y-%m-%d %H:%M"
        ) + " UTC"
    except Exception:  # noqa: BLE001
        return "-"


def _fmt_uptime(seconds: float) -> str:
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _fmt_quota(limit) -> str:
    return "∞" if limit is None else str(int(limit))


def _load_or_create_secret(cfg) -> bytes:
    """WEB_SECRET_KEY, or a generated key persisted next to the database."""
    if cfg.web_secret_key:
        return cfg.web_secret_key.encode()
    path = os.path.join(
        os.path.dirname(os.path.abspath(cfg.db_path)) or "data", "web_secret_key"
    )
    try:
        if os.path.exists(path):
            with open(path, "rb") as fh:
                return fh.read().strip()
        key = secrets.token_hex(32).encode()
        with open(path, "wb") as fh:  # 0600 by default on POSIX
            fh.write(key)
        with contextlib.suppress(Exception):
            os.chmod(path, 0o600)
        return key
    except OSError as exc:
        log.warning("could not persist web secret key: %s — using ephemeral", exc)
        return secrets.token_hex(32).encode()


def _disable_uvicorn_signals(server) -> None:
    """Stop uvicorn from installing its own signal handlers.

    PTB owns SIGINT/SIGTERM; uvicorn is stopped from ``post_shutdown`` via
    ``server.should_exit = True``. Works across uvicorn versions (0.44 uses
    ``serve() -> with self.capture_signals()``; older ones call
    ``install_signal_handlers()``).
    """
    @contextlib.contextmanager
    def _no_signals():
        yield

    server.capture_signals = _no_signals
    server.install_signal_handlers = lambda: None


# ------------------------------------------------------ auth primitives --

def _sign(secret: bytes, message: str) -> str:
    return hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()


def _make_session(secret: bytes) -> str:
    payload = f"{int(time.time()) + SESSION_TTL}.{secrets.token_hex(8)}"
    return f"{payload}.{_sign(secret, payload)}"


def _valid_session(secret: bytes, token: str) -> bool:
    parts = (token or "").split(".")
    if len(parts) != 3:
        return False
    payload = f"{parts[0]}.{parts[1]}"
    if not hmac.compare_digest(parts[2], _sign(secret, payload)):
        return False
    try:
        return int(parts[0]) > time.time()
    except ValueError:
        return False


def _csrf_for(secret: bytes, token: str) -> str:
    return _sign(secret, f"csrf:{token}")


# ------------------------------------------------------- broadcast state --

class _BroadcastState(dict):
    def __init__(self):
        super().__init__(
            running=False, done=False, cancel=False, total=0, sent=0,
            failed=0, blocked=0, error=None, started_at=0.0, finished_at=0.0,
        )


# ------------------------------------------------------------ app builder --

def create_dashboard(application):
    """Build the FastAPI app around a running PTB Application.

    Returns the app, or ``None`` when fastapi/uvicorn/jinja2 aren't installed.
    """
    try:
        import jinja2
        import uvicorn  # noqa: F401 - required to actually serve the app
        from fastapi import FastAPI, Form, Request
        from fastapi.responses import (
            FileResponse,
            HTMLResponse,
            JSONResponse,
            RedirectResponse,
            Response,
        )
    except ImportError as exc:
        log.warning("dashboard disabled — web stack not installed: %s", exc)
        return None

    bot_data = application.bot_data
    cfg = bot_data["config"]
    db = bot_data["db"]
    cache = bot_data["cache"]
    health = bot_data["health"]
    quotas = bot_data["quotas"]
    secret = _load_or_create_secret(cfg)
    broadcast = _BroadcastState()
    login_failures: dict = {}
    health_running = False

    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["timestamp"] = _fmt_ts

    from config import APP_VERSION

    app = FastAPI(title="Bypass Bot Admin", docs_url=None, redoc_url=None,
                  openapi_url=None)

    # ------------------------------------------------------------ utils --

    def _render(template: str, request=None, status_code: int = 200,
                **context) -> HTMLResponse:
        session = (request.cookies.get("session", "") if request else "")
        base = {
            "csrf": _csrf_for(secret, session),
            "version": APP_VERSION,
            "bot_name": _bot_name(),
            "now": _fmt_ts(time.time()),
        }
        base.update(context)
        return HTMLResponse(
            env.get_template(template).render(**base), status_code=status_code
        )

    def _bot_name() -> str:
        try:
            return f"@{application.bot.username}"
        except Exception:  # noqa: BLE001 - not initialized yet
            return "bot"

    def _authed(request) -> bool:
        return _valid_session(secret, request.cookies.get("session", ""))

    def _redirect_login() -> RedirectResponse:
        return RedirectResponse("/login", status_code=303)

    def _client_ip(request) -> str:
        return (request.client.host if request.client else "?")

    def _login_blocked(ip: str) -> bool:
        entry = login_failures.get(ip)
        if not entry:
            return False
        fails, first = entry
        if time.time() - first > LOGIN_WINDOW:
            login_failures.pop(ip, None)
            return False
        return fails >= LOGIN_MAX_FAILURES

    def _record_failure(ip: str) -> None:
        fails, first = login_failures.get(ip, (0, time.time()))
        if time.time() - first > LOGIN_WINDOW:
            fails, first = 0, time.time()
        login_failures[ip] = (fails + 1, first)

    async def _fill_activity(days: int) -> list:
        days = max(1, min(int(days), 90))
        rows = await db.daily_activity(days)
        by_day = {r["day"]: r for r in rows}
        out = []
        today = datetime.now(timezone.utc)
        for offset in range(days - 1, -1, -1):
            day = (today - timedelta(days=offset)).strftime("%Y-%m-%d")
            row = by_day.get(day)
            out.append({
                "day": day,
                "bypass": int(row["bypass"]) if row else 0,
                "shorten": int(row["shorten"]) if row else 0,
            })
        return out

    # ------------------------------------------------------------ auth --

    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request):
        if _authed(request):
            return RedirectResponse("/", status_code=303)
        return _render("login.html", request, nav="login", error="")

    @app.post("/login")
    async def login_submit(request: Request, password: str = Form("")):
        ip = _client_ip(request)
        if _login_blocked(ip):
            return _render(
                "login.html", request, nav="login",
                error="Too many attempts — try again in ~15 minutes.",
                status_code=429,
            )
        if not hmac.compare_digest((password or "").encode(), cfg.web_password.encode()):
            _record_failure(ip)
            return _render("login.html", request, nav="login",
                           error="Wrong password.", status_code=401)
        login_failures.pop(ip, None)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            "session", _make_session(secret), max_age=SESSION_TTL,
            httponly=True, samesite="lax", path="/",
        )
        log.info("dashboard login from %s", ip)
        return response

    @app.get("/logout")
    async def logout():
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie("session", path="/")
        return response

    # ------------------------------------------------------------ pages --

    @app.get("/", response_class=HTMLResponse)
    async def overview(request: Request):
        if not _authed(request):
            return _redirect_login()

        stats = await db.stats_all()
        today = (await _fill_activity(1))[-1]
        activity = await _fill_activity(14)
        cache_stats = await db.cache_stats()
        top = await db.top_users(5)
        report = health.last_report or {}

        return _render(
            "overview.html", request, nav="overview",
            users_total=await db.count_users(blocked=False),
            users_blocked=await db.count_users(blocked=True),
            premium=await db.count_premium(),
            today_bypass=today["bypass"], today_shorten=today["shorten"],
            bypass_total=stats.get("bypass_total", 0),
            shorten_total=stats.get("shorten_total", 0),
            cache_hits=stats.get("cache_hit", 0),
            cache_misses=stats.get("cache_miss", 0),
            cancelled=stats.get("cancelled_total", 0),
            denied=stats.get("quota_denied", 0),
            cache_size=cache_stats["size"], cache_hit_total=cache_stats["hits"],
            health_overall=report.get("overall", "unknown"),
            health_when=_fmt_ts(report.get("checked_at", 0)),
            uptime=_fmt_uptime(time.time() - bot_data.get("started_at", time.time())),
            top_users=top,
            activity_json=json.dumps(activity),
        )

    @app.get("/users", response_class=HTMLResponse)
    async def users_page(request: Request, search: str = "",
                         order: str = "recent", page: int = 1):
        if not _authed(request):
            return _redirect_login()

        search = (search or "").strip()[:64]
        order = order if order in ("recent", "active", "new") else "recent"
        page = max(1, int(page))
        rows, total = await db.list_users(
            search, order, PER_PAGE, (page - 1) * PER_PAGE
        )
        pages = max(1, -(-total // PER_PAGE))
        rows = [dict(r) for r in rows]

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for row in rows:
            bq, sq = quotas.limits_for(row)
            row["limit_bypass"] = _fmt_quota(bq)
            row["limit_shorten"] = _fmt_quota(sq)
            row["custom_quota"] = row["bypass_quota"] is not None \
                or row["shorten_quota"] is not None

        return _render(
            "users.html", request, nav="users",
            rows=rows, total=total, search=search, order=order,
            page=page, pages=pages, today=today,
            default_bypass=_fmt_quota(quotas.limit_for(None, "bypass")),
            default_shorten=_fmt_quota(quotas.limit_for(None, "shorten")),
            premium_exempt=cfg.premium_exempt_quota,
        )

    @app.get("/cache", response_class=HTMLResponse)
    async def cache_page(request: Request, search: str = "", page: int = 1):
        if not _authed(request):
            return _redirect_login()

        search = (search or "").strip()[:64]
        page = max(1, int(page))
        rows, total = await db.cache_list(
            search, PER_PAGE, (page - 1) * PER_PAGE
        )
        pages = max(1, -(-total // PER_PAGE))
        for row in rows:
            row["age"] = _fmt_uptime(max(0, time.time() - int(row["created_at"])))
        stats = await db.cache_stats()

        return _render(
            "cache.html", request, nav="cache", rows=rows, total=total,
            search=search, page=page, pages=pages,
            size=stats["size"], hits=stats["hits"],
            ttl_hours=cfg.cache_ttl_hours,
        )

    @app.get("/health", response_class=HTMLResponse)
    async def health_page(request: Request):
        if not _authed(request):
            return _redirect_login()

        report = health.last_report
        history = await db.health_log_list(20)
        for row in history:
            row["when"] = _fmt_ts(row["ts"])
        return _render(
            "health.html", request, nav="health",
            report=report, history=history,
            check_names={
                "check_db": "Database", "check_net": "Internet",
                "check_isgd": "is.gd", "check_tiny": "tinyurl",
                "check_engine": "Bypass engine",
            },
        )

    @app.get("/broadcast", response_class=HTMLResponse)
    async def broadcast_page(request: Request):
        if not _authed(request):
            return _redirect_login()
        return _render("broadcast.html", request, nav="broadcast", state=broadcast)

    @app.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request):
        if not _authed(request):
            return _redirect_login()

        import importlib.metadata as im
        import sys as _sys

        def _ver(pkg: str) -> str:
            try:
                return im.version(pkg)
            except Exception:  # noqa: BLE001
                return "?"

        db_size = "?"
        try:
            db_size = f"{os.path.getsize(cfg.db_path) / 1024:.1f} KB"
        except OSError:
            pass

        return _render(
            "settings.html", request, nav="settings",
            cfg=cfg, admins=len(cfg.admin_ids),
            ptb=_ver("python-telegram-bot"), pybypass=_ver("PyBypass"),
            fastapi=_ver("fastapi"), uvicorn=_ver("uvicorn"),
            python=_sys.version.split()[0],
            db_size=db_size,
            stats=await db.stats_all(),
        )

    # ---------------------------------------------------------- actions --

    def _csrf_guard(request, form_token) -> bool:
        token = request.cookies.get("session", "")
        return bool(token) and hmac.compare_digest(
            str(form_token or ""), _csrf_for(secret, token)
        )

    async def _form(request) -> dict:
        try:
            form = await request.form()
            return {k: str(v) for k, v in form.items()}
        except Exception:  # noqa: BLE001
            return {}

    @app.post("/users/{user_id}/premium")
    async def user_premium(request: Request, user_id: int):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)
        row = await db.get_user(user_id)
        if row is not None:
            await db.set_premium(user_id, not int(row["is_premium"]))
        return RedirectResponse(_back_to_users(form), status_code=303)

    @app.post("/users/{user_id}/block")
    async def user_block(request: Request, user_id: int):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)
        row = await db.get_user(user_id)
        if row is not None:
            await db.set_blocked(user_id, not int(row["is_blocked"]))
        return RedirectResponse(_back_to_users(form), status_code=303)

    @app.post("/users/{user_id}/quota")
    async def user_quota(request: Request, user_id: int):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)

        def _parse(name: str):
            raw = (form.get(name) or "").strip()
            if not raw:
                return None  # reset to default
            return max(0, int(raw)) if raw.isdigit() else None

        await db.set_custom_quotas(
            user_id, _parse("bypass"), _parse("shorten")
        )
        return RedirectResponse(_back_to_users(form), status_code=303)

    def _back_to_users(form: dict) -> str:
        from urllib.parse import urlencode
        params = {
            k: form.get(k, "")
            for k in ("search", "order", "page") if form.get(k)
        }
        return "/users?" + urlencode(params) if params else "/users"

    @app.post("/cache/purge-expired")
    async def cache_purge_expired(request: Request):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)
        removed = await cache.purge_expired(cfg.cache_ttl_hours)
        return RedirectResponse(f"/cache?purged={removed}", status_code=303)

    @app.post("/cache/clear")
    async def cache_clear(request: Request):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)
        await cache.clear()
        return RedirectResponse("/cache", status_code=303)

    # --------------------------------------------------- health runner --

    @app.post("/health/run")
    async def health_run(request: Request):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)

        nonlocal health_running

        async def _job():
            nonlocal health_running
            try:
                await health.run_checks(deep=True)
            finally:
                health_running = False

        if not health_running:
            health_running = True
            asyncio.create_task(_job())
        return RedirectResponse("/health", status_code=303)

    # ------------------------------------------------ broadcast runner --

    @app.post("/broadcast/send")
    async def broadcast_send(request: Request, text: str = Form("")):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)
        text = (text or "").strip()
        if not text or broadcast["running"]:
            return RedirectResponse("/broadcast", status_code=303)

        from telegram.error import Forbidden, RetryAfter

        async def _job() -> None:
            broadcast.update(
                running=True, done=False, cancel=False, error=None,
                total=0, sent=0, failed=0, blocked=0,
                started_at=time.time(), finished_at=0.0,
            )
            try:
                user_ids = await db.all_user_ids(active_only=True)
                broadcast["total"] = len(user_ids)
                for uid in user_ids:
                    if broadcast["cancel"]:
                        break
                    try:
                        await application.bot.send_message(uid, text)
                        broadcast["sent"] += 1
                    except Forbidden:
                        broadcast["blocked"] += 1
                        with contextlib.suppress(Exception):
                            await db.set_blocked(uid, True)
                    except RetryAfter as exc:
                        await asyncio.sleep(exc.retry_after + 0.5)
                        try:
                            await application.bot.send_message(uid, text)
                            broadcast["sent"] += 1
                        except Exception:  # noqa: BLE001
                            broadcast["failed"] += 1
                    except Exception as exc:  # noqa: BLE001
                        broadcast["failed"] += 1
                        log.debug("web broadcast to %s failed: %s", uid, exc)
                    await asyncio.sleep(0.05)  # ~20 msg/s
            except Exception as exc:  # noqa: BLE001
                broadcast["error"] = str(exc)[:200]
            finally:
                broadcast.update(
                    running=False, done=True, finished_at=time.time()
                )

        asyncio.create_task(_job())
        log.info("web dashboard started a broadcast")
        return RedirectResponse("/broadcast", status_code=303)

    @app.post("/broadcast/cancel")
    async def broadcast_cancel(request: Request):
        if not _authed(request):
            return _redirect_login()
        form = await _form(request)
        if not _csrf_guard(request, form.get("csrf")):
            return Response("bad CSRF token", status_code=403)
        broadcast["cancel"] = True
        return RedirectResponse("/broadcast", status_code=303)

    # --------------------------------------------------------------- api --

    @app.get("/api/activity")
    async def api_activity(request: Request, days: int = 14):
        if not _authed(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return {"days": days, "data": await _fill_activity(days)}

    @app.get("/api/broadcast/status")
    async def api_broadcast_status(request: Request):
        if not _authed(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return dict(broadcast)

    @app.get("/api/health/status")
    async def api_health_status(request: Request):
        if not _authed(request):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        report = health.last_report or {}
        return {
            "running": health_running,
            "overall": report.get("overall", "unknown"),
            "checked_at": report.get("checked_at", 0),
        }

    # ------------------------------------------------------------ static --

    @app.get("/static/style.css")
    async def style_css():
        return FileResponse(
            os.path.join(STATIC_DIR, "style.css"),
            media_type="text/css",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/favicon.ico")
    async def favicon():
        return Response(status_code=204)

    @app.get("/_ping")
    async def ping():
        """Unauthenticated liveness probe for reverse proxies / uptime checks."""
        return {"ok": True}

    app.state.ctx = {
        "application": application, "db": db, "broadcast": broadcast,
    }
    return app


def start_dashboard(application):
    """Create the app and launch uvicorn as a task on the bot's loop.

    Returns ``(uvicorn.Server, asyncio.Task)`` or ``None`` (disabled /
    dependencies missing). ``bot.py`` stops the server in post_shutdown.
    """
    cfg = application.bot_data["config"]
    if not cfg.web_enabled:
        return None
    if not cfg.web_password:
        log.warning(
            "web dashboard requested but WEB_ADMIN_PASSWORD is empty — "
            "set it in .env to enable the dashboard"
        )
        return None

    app = create_dashboard(application)
    if app is None:
        log.warning(
            "web dashboard disabled — install the stack: "
            "pip install fastapi uvicorn jinja2 python-multipart"
        )
        return None

    import uvicorn

    config = uvicorn.Config(
        app, host=cfg.web_host, port=cfg.web_port,
        log_level="info", access_log=False, lifespan="off",
    )
    server = uvicorn.Server(config)
    _disable_uvicorn_signals(server)
    task = asyncio.create_task(server.serve())
    log.info(
        "admin dashboard listening on http://%s:%s/ (login: WEB_ADMIN_PASSWORD)",
        cfg.web_host, cfg.web_port,
    )
    return server, task
