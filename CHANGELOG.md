# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.0] — 2026-09-09

### Added
- **Per-user daily quotas**: default limits for bypasses and shortens per user
  per day (configurable via `DAILY_BYPASS_QUOTA` / `DAILY_SHORTEN_QUOTA` or
  disabled entirely); usage auto-resets at local midnight (JobQueue job).
- Quota exemptions: admins and `premium` users bypass all quotas; per-user
  custom limits via `/setquota <id> <bypass> <shorten>` (`0` = unlimited).
- `/quota` command — shows remaining daily usage, resets in Xh Ym.
- `/setpremium <id> on|off` — toggle a user's premium exemption.
- Cache hits are **free** — only uncached work counts against the quota.
- **Web admin dashboard** (`WEB_ENABLED=true`, requires `WEB_PASSWORD`):
  - Embedded FastAPI/uvicorn server running on the bot's own event loop.
  - Session login with `ADMIN_IDS` Telegram IDs + password, CSRF-protected
    POST forms, login rate limiting.
  - Pages: Overview (KPIs + 14-day activity chart), Users (search, premium
    toggle, custom quotas), Link Cache (browse, purge), Health (live checks),
    Broadcast (send/forward text to all users, progress), Settings (safe
    config view — secrets masked).
  - JSON API endpoints under `/api/` for external monitoring.
- Dashboard deep-links: bot `/stats` message links to the dashboard.
- `/premium` is now a shorthand for `/setpremium` status.

### Changed
- `db/database.py`: v2 → v3 idempotent migration (quota + premium columns,
  `user_usage` tracking table). Old databases upgrade in place on first boot.
- `/stats` output includes quota-denied counter.
- `.env.example` extended with all v3 settings.

## [2.0.0] — 2026-09-09

### Added
- Per-user statistics: `/mystats` (counters, rank, member since) and `/top`
  leaderboard.
- Cancel button on long bypasses — only the requester or an admin may cancel.
- Multi-language UI (`/lang`): English and Hindi built in, per-user language
  preference with automatic fallback; add languages in `i18n.py`.
- Periodic self-diagnostics (`/health`): database, internet, is.gd, tinyurl
  and a real end-to-end bypass check every 30 min; admins are DM'd on status
  **change** (30-min cooldown); heartbeat file for Docker `HEALTHCHECK`.
- Dependency auto-updater: daily PyPI version check, `/update` report,
  `/update apply` or `AUTO_UPDATE=true` with a loop-guarded self-restart.
- Deployment targets: `Dockerfile` + `docker-compose.yml`, `railway.json` +
  `Procfile`, `render.yaml`, systemd unit v2, `update.sh`, and a full
  `DEPLOYMENT.md` guide.

### Changed
- `db/database.py`: v1 → v2 idempotent migration (language + per-user
  counters).
- README rewritten; `.env.example` expanded.

## [1.0.0] — 2026-09-09

### Added
- Hybrid bot: pasted ad-shortened links are **bypassed** to direct URLs
  (47 PyBypass bypassers / 83 patterns: droplink, gplinks, linkvertise,
  adfly, ouo, rocklinks, mediafire, gofile, pixeldrain, streamtape, …);
  long plain URLs are **shortened** via is.gd (custom aliases) with tinyurl
  fallback.
- Private-chat auto-detect; `/bypass` and `/shorten` in groups.
- SQLite storage (aiosqlite): users, TTL'd link cache (24 h), global stats.
- Admin tools: `/stats`, `/broadcast` (flood-safe), `/purgecache`.
- Anti-spam per-user cooldown; one-tap copy buttons; status message editing.
- Hardened bypass engine: bounded thread pool, 60 s outer timeout,
  process-wide `requests` hardening (timeout + browser UA) and URL
  sanitisation (mitigates PyBypass's internal `eval`).
- `install.sh`, systemd unit, `.env.example`, README, smoke tests
  (offline + live).
