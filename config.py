"""Environment-driven configuration for the Telegram bypass & shortener bot."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _parse_admin_ids(raw: str) -> frozenset:
    """Parse '123, 456' (or '123;456') into a frozenset of ints."""
    ids = set()
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return frozenset(ids)


def _get_int(name: str, default: int, minimum: int | None = None) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    if minimum is not None:
        value = max(minimum, value)
    return value


def _get_float(name: str, default: float, minimum: float | None = None) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    if minimum is not None:
        value = max(minimum, value)
    return value


def _get_bool(name: str, default: bool = False) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: frozenset
    db_path: str
    cache_ttl_hours: int
    cooldown_seconds: float
    min_shorten_length: int
    bypass_timeout_seconds: float
    max_links_per_message: int
    log_level: str
    # v2 -------------------------------------------------------------
    default_lang: str
    auto_update: bool
    update_check_interval_hours: int
    healthcheck_interval_minutes: int
    heartbeat_path: str
    # v3 -------------------------------------------------------------
    daily_bypass_quota: int
    daily_shorten_quota: int
    premium_exempt_quota: bool
    web_enabled: bool
    web_host: str
    web_port: int
    web_password: str
    web_secret_key: str
    # v4 -------------------------------------------------------------
    db_backend: str
    mongodb_uri: str
    mongodb_db: str
    api_resolvers: bool
    cf_breaker_threshold: int
    cf_breaker_cooldown_minutes: int


APP_VERSION = "4.0.0"


def _get_web_port(default: int = 8080) -> int:
    """WEB_PORT wins; PaaS-injected PORT (Railway/Render/Koyeb) is next."""
    raw = (os.getenv("WEB_PORT") or "8080").strip()
    if raw.isdigit():
        return int(raw)
    raw = (os.getenv("PORT") or "8080").strip()
    if raw.isdigit():
        return int(raw)
    return default


def load_config() -> Config:
    """Load and validate configuration from environment / .env file."""
    token = (os.getenv("BOT_TOKEN") or "8890250304:AAErnxJIkQlg7Cal9gvdzfRrsWeMnR1herk").strip()
    if not token:
        raise RuntimeError(
            "BOT_TOKEN is not set. Copy .env.example to .env and paste the "
            "token you got from @BotFather (or export BOT_TOKEN)."
        )
    default_lang = (os.getenv("DEFAULT_LANG") or "en").strip().lower()
    return Config(
        bot_token=token,
        admin_ids=_parse_admin_ids(os.getenv("ADMIN_IDS", "8980576385")),
        db_path=os.getenv("DB_PATH", "data/bot.db"),
        cache_ttl_hours=_get_int("CACHE_TTL_HOURS", 24),
        cooldown_seconds=_get_float("COOLDOWN_SECONDS", 5.0),
        min_shorten_length=_get_int("MIN_SHORTEN_LENGTH", 60),
        bypass_timeout_seconds=_get_float("BYPASS_TIMEOUT_SECONDS", 60.0),
        max_links_per_message=_get_int("MAX_LINKS_PER_MESSAGE", 3),
        log_level=(os.getenv("LOG_LEVEL", "INFO") or "INFO").upper(),
        default_lang=default_lang,
        auto_update=_get_bool("AUTO_UPDATE", False),
        update_check_interval_hours=_get_int(
            "UPDATE_CHECK_INTERVAL_HOURS", 24, minimum=1
        ),
        healthcheck_interval_minutes=_get_int(
            "HEALTHCHECK_INTERVAL_MINUTES", 30, minimum=5
        ),
        heartbeat_path=os.getenv("HEARTBEAT_PATH", "data/heartbeat"),
        # v3: per-user daily quotas
        daily_bypass_quota=_get_int("DAILY_BYPASS_QUOTA", 100, minimum=0),
        daily_shorten_quota=_get_int("DAILY_SHORTEN_QUOTA", 200, minimum=0),
        premium_exempt_quota=_get_bool("PREMIUM_EXEMPT_QUOTA", True),
        # v3: web admin dashboard
        web_password=(os.getenv("WEB_ADMIN_PASSWORD") or "akbyanuj").strip(),
        web_enabled=_get_bool("WEB_DASHBOARD_ENABLED",
                              default=bool((os.getenv("WEB_ADMIN_PASSWORD")
                                            or "akbyanuj").strip())),
        web_host=(os.getenv("WEB_HOST") or "127.0.0.1").strip(),
        web_port=_get_web_port(),
        web_secret_key=(os.getenv("WEB_SECRET_KEY") or "").strip(),
        # v4: pluggable storage backend (sqlite | mongodb)
        db_backend=(os.getenv("DB_BACKEND") or
                    ("mongodb" if (os.getenv("MONGODB_URI") or "mongodb+srv://Anujedit:Anujedit@cluster0.7cs2nhd.mongodb.net/?appName=Cluster0").strip()
                     else "sqlite")).strip().lower(),
        mongodb_uri=(os.getenv("MONGODB_URI") or "mongodb+srv://Anujedit:Anujedit@cluster0.7cs2nhd.mongodb.net/?appName=Cluster0").strip(),
        mongodb_db=(os.getenv("MONGODB_DB") or "telegram_bypass_bot").strip(),
        # v4: extra resolvers + Cloudflare shield
        api_resolvers=_get_bool("API_RESOLVERS", True),
        cf_breaker_threshold=_get_int("CF_BREAKER_THRESHOLD", 3, minimum=1),
        cf_breaker_cooldown_minutes=_get_int(
            "CF_BREAKER_COOLDOWN_MIN", 30, minimum=1
        ),
    )
