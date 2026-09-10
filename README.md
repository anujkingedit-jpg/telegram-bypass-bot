# Telegram Link Bypass & Shortener Bot

[![CI](https://github.com/Exon101/telegram-bypass-bot/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Exon101/telegram-bypass-bot/actions/workflows/ci.yml)
[![Deploy Pages](https://github.com/Exon101/telegram-bypass-bot/actions/workflows/pages.yml/badge.svg)](https://github.com/Exon101/telegram-bypass-bot/actions/workflows/pages.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](requirements.txt)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-4.0.0-green.svg)](CHANGELOG.md)

🌐 **Project page (GitHub Pages):** https://exon101.github.io/telegram-bypass-bot/

A Telegram bot that **bypasses ad-shortened links** (droplink, gplinks,
linkvertise, adfly, ouo, rocklinks, mediafire, gofile, pixeldrain and 40+
more via [PyBypass](https://pypi.org/project/pybypass/)) and **shortens long
URLs** (is.gd with custom aliases, tinyurl fallback).

Built with **python-telegram-bot v22** (async), **SQLite or MongoDB**
storage, per-user anti-spam, a TTL'd link cache, per-user stats &
leaderboard, daily quotas with premium exemptions, a cancel button for
long bypasses, a bilingual UI, periodic self-diagnostics, dependency
auto-updates, an **embedded web admin dashboard** and a **Cloudflare
verification-loop shield** — deployable on **systemd, Docker, Railway or
Render** (see [DEPLOYMENT.md](DEPLOYMENT.md)).

---

## Features

| Feature | Detail |
|---|---|
| 🪄 Auto-detect (private chat) | Paste a link — bypassable shorteners get bypassed, long plain URLs get shortened |
| ✅ Bypass | 47 PyBypass bypassers / 83 URL patterns + a **558-rule extended domain database** (from the bypass-shortlinks userscript ecosystem): droplink, gplinks, linkvertise, adfly, ouo, rocklinks, tinyurl, mediafire, gofile, pixeldrain, streamtape, shrinkme, softurl, mega4upload, upfiles … |
| 🚀 Extra resolvers | Linkvertise `?r=` links decode **offline via base64** (no request at all); Linkvertise-hard / AdMaven / Lootlink fall back to the adbypass.org API (optional, `API_RESOLVERS`) |
| 🛡️ Cloudflare shield | Challenge pages detected process-wide, failures classified as *cloudflare* (not vague network errors), per-domain circuit breaker fails fast while a site cools down — no more verification loops (see below) |
| ✂️ Shorten | is.gd (supports `custom alias`) with tinyurl fallback — no API keys needed |
| ❌ Cancel button | Long bypasses show a live status message with Cancel; only the requester (or an admin) can press it |
| 📋 Copy button | Every result ships with a one-tap copy button |
| ⚡ Link cache | SQLite/MongoDB-backed; repeat links resolve instantly; TTL-purged every 30 min |
| 👥 Group support | `/bypass` and `/shorten` work in groups (auto-mode stays off to avoid spam) |
| 🛡 Anti-spam | Per-user cooldown (configurable), admins exempt |
| 👤 Per-user stats | `/mystats` (bypasses, shortens, cache hits, rank, member since) + `/top` leaderboard |
| 🌐 Multi-language | `/lang` switches UI per user — English & Hindi built in, add languages in `i18n.py` |
| 🎫 Daily quotas | Per-user daily limits for bypasses & shortens; admins & premium users are exempt; custom per-user limits; cache hits are free |
| 🖥 Web admin dashboard | Optional embedded FastAPI dashboard: KPIs, 14-day activity chart, user management (premium / custom quotas), cache browser, health, broadcast, masked settings — CSRF-protected & rate-limited |
| 📊 Admin tools | `/stats`, `/broadcast` (text or forward, flood-safe), `/purgecache`, `/setquota`, `/setpremium` |
| 🩺 Self-diagnostics | Every 30 min: database, internet, is.gd, tinyurl + real end-to-end bypass; admins get DMs on status change; `/health` on demand |
| ⬆️ Dependency auto-update | Daily PyPI check, `/update` report, `/update apply` or `AUTO_UPDATE=true` with safe self-restart (loop-guarded) |
| ❤️ Docker liveness | Heartbeat file + built-in `HEALTHCHECK` |
| 🔒 Hardened engine | Bypasses run in a bounded thread pool with timeouts, browser UA, and URL sanitisation (PyBypass's bare `requests` calls are patched process-wide) |

## Commands

| Command | Who | What |
|---|---|---|
| `/start`, `/help` | everyone | Usage guide + supported sites list |
| `/bypass <link>` | everyone | Force a bypass (DM or group; or reply to a link with `/bypass`) |
| `/shorten <url> [alias]` | everyone | Force a shorten; alias = 5–30 chars `[A-Za-z0-9_-]` |
| `/mystats` | everyone | Your own usage stats and rank |
| `/top` | everyone | Leaderboard of the most active users |
| `/lang` | everyone | Switch UI language (English / हिन्दी) |
| `/quota` | everyone | Your daily quota & usage, resets in Xh Ym |
| `/stats` | admin | Global statistics incl. health state |
| `/health` | admin | Run full self-diagnostics now |
| `/update [apply]` | admin | Check (or install) dependency updates |
| `/broadcast <text>` | admin | DM all users (or reply to any message) |
| `/purgecache` | admin | Clear the link cache |
| `/setquota <id> <b> <s>` | admin | Per-user daily limits (`0` = unlimited, `/setquota <id> reset`) |
| `/setpremium <id> [on\|off]` | admin | Toggle a user's quota exemption |

## How the Cloudflare verification loop is prevented

Shorteners fronted by Cloudflare answer with a challenge (HTTP 403 +
`cf-mitigated: challenge`, or a soft 200 “Just a moment…” page). Naive
retry-based bypassers bounce between the challenge and the target forever —
the *verification loop*. This bot treats Cloudflare as a first-class failure
mode:

1. **Detect** — the hardened `requests` patch inspects every response
   (headers first, then body markers only for Cloudflare-edge replies) and
   records challenged hosts in a global registry (`services/cfshield.py`).
2. **Classify** — when a bypass fails on a host that served challenges,
   the user gets a precise *“Cloudflare verification can’t be solved from a
   server”* message instead of a generic network error.
3. **Circuit-break** — after `CF_BREAKER_THRESHOLD` consecutive
   Cloudflare-blocked resolutions (default 3) the domain cools down for
   `CF_BREAKER_COOLDOWN_MIN` minutes (default 30); further bypasses fail
   fast with a *“temporarily blocked, retry later”* reason instead of
   hammering the challenge in a loop. A single success resets the streak.

Bonus: any Cloudflare-loop retry the engine performs uses exponential
backoff (never a tight loop), and Linkvertise links carrying `?r=` never
hit the network at all.

## Storage: SQLite (default) or MongoDB

Set `MONGODB_URI` and the bot switches to MongoDB automatically
(`DB_BACKEND` then defaults to `mongodb`; explicit `DB_BACKEND=sqlite`
forces SQLite). The Mongo backend (`db/mongo.py`, motor driver) implements
the exact same async interface — quotas, cache, dashboard and stats work
unchanged, health log is capped, and a failed connection aborts the boot
with a clean error. Install the driver with `pip install motor`.

## Web admin dashboard

Set `WEB_ENABLED=true` **and** `WEB_PASSWORD=...` in `.env`, restart the bot,
and open `http://your-host:8080/` — log in with your numeric Telegram ID
(from `ADMIN_IDS`) and the password. It runs on the bot's own event loop
(uvicorn), so no second process is needed.

- **Overview** — KPIs + 14-day activity chart
- **Users** — search, premium toggle, custom quotas
- **Link cache** — browse & purge
- **Health** — run diagnostics on demand
- **Broadcast** — send or forward a message to every user
- **Settings** — configuration view (secrets masked)

Sessions are cookie-based (`HttpOnly`, `SameSite=Lax`), every POST form is
CSRF-token-protected and login is rate-limited.

## Project layout

```
telegram-bypass-bot/
├── bot.py                 # entry point: handlers, jobs, quotas, dashboard, restart-on-update
├── config.py              # .env-driven configuration
├── i18n.py                # UI string catalogs (en / hi) + helpers
├── db/database.py         # aiosqlite: users / link_cache / stats / user_usage (+ v1→v3 migrations)
├── db/mongo.py            # MongoDB backend (motor) — same interface
├── db/factory.py          # storage backend selection (sqlite | mongodb)
├── services/
│   ├── bypass_engine.py   # PyBypass wrapper: thread pool, timeout, UA patch,
│   │                      #   CF classification + circuit breaker
│   ├── cfshield.py        # Cloudflare detection / loop guard / breaker
│   ├── resolvers.py       # Linkvertise ?r= fast path + adbypass.org fallback
│   ├── shortener.py       # is.gd + tinyurl fallback
│   ├── cache.py           # TTL'd link cache
│   ├── users.py           # user store for stats / broadcast
│   ├── health.py          # periodic self-diagnostics + admin alerts
│   ├── updater.py         # PyPI version check / apply / graceful restart
│   └── quotas.py          # daily quotas: check / consume / midnight reset
├── handlers/
│   ├── commands.py        # /start /help /mystats /top /quota /lang
│   ├── links.py           # auto-detect, /bypass, /shorten, quota gate, cancel tasks
│   ├── callbacks.py       # cancel + language inline buttons
│   └── admin.py           # /stats /health /update /broadcast /purgecache /setquota /setpremium
├── web/                   # embedded FastAPI admin dashboard (v3)
│   ├── dashboard.py       # routes, sessions, CSRF, login rate-limit
│   ├── templates/         # Jinja2 pages (overview/users/cache/health/broadcast/settings)
│   └── static/style.css   # dashboard stylesheet
├── utils/                 # URL extraction + rate limiter
│   └── extended_sites.py  # 558-rule shortener domain database (generated)
├── docs/index.html        # GitHub Pages project page (3D animated)
├── tests/smoke_test.py    # 162 offline checks (+ LIVE=1 adds 5 network checks)
├── install.sh             # venv + pinned deps setup
├── update.sh              # upgrade deps to latest (rollback = install.sh)
├── bypass-bot.service     # systemd unit (Restart=always)
├── Dockerfile, docker-compose.yml, .dockerignore
├── railway.json, Procfile, render.yaml
├── .github/               # CI workflow, Pages deploy, issue/PR templates, dependabot
├── .env.example           # configuration template
├── DEPLOYMENT.md          # full deployment guide for every target
└── CHANGELOG.md, SECURITY.md, CONTRIBUTING.md, LICENSE, Makefile
```

## Quick start (local)

```bash
git clone https://github.com/Exon101/telegram-bypass-bot.git
cd telegram-bypass-bot
./install.sh                     # creates venv/, installs deps, creates .env
$EDITOR .env                     # set BOT_TOKEN + ADMIN_IDS
./venv/bin/python tests/smoke_test.py      # offline sanity check
LIVE=1 ./venv/bin/python tests/smoke_test.py  # with real network calls
./venv/bin/python bot.py         # run the bot
```

Get a token from [@BotFather](https://t.me/BotFather) and your numeric user
ID from [@userinfobot](https://t.me/userinfobot).

## Deploying everywhere

The [DEPLOYMENT.md](DEPLOYMENT.md) guide walks through — with exact
commands — local runs (Linux/macOS/Windows), **systemd** on a VPS,
**Docker** & **docker compose**, **Railway** and **Render**, plus generic
Kubernetes-style instructions, the full environment-variable reference,
the health-monitoring design, the auto-update safety model and a
troubleshooting matrix.

## How the bypass engine stays safe

PyBypass internally builds a Python `eval()` string containing the URL, and
issues `requests` calls without timeouts or a User-Agent. This bot wraps it
with:

1. **URL sanitisation** — quotes/backslashes/semicolons are rejected before
   reaching `eval()` (the URL extractor already refuses them).
2. **A process-wide `requests.Session.request` patch** injecting a 30 s
   timeout and a browser User-Agent wherever the library forgot them.
3. **A bounded thread pool (4 workers) + outer `asyncio.wait_for`** so no
   bypass can hang the event loop, and traffic backs up instead of
   spiralling.

## Development

```bash
make test        # offline smoke tests (what CI runs)
make test-live   # + real network checks
make lint        # byte-compile syntax check
make run         # run the bot
```

Contributions welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) (translations
in `i18n.py` are the easiest way to help). Security issues follow
[SECURITY.md](SECURITY.md); version history lives in
[CHANGELOG.md](CHANGELOG.md). Licensed under the [MIT License](LICENSE).
