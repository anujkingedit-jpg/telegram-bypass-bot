# Deployment Guide — Telegram Bypass & Shortener Bot

This guide covers every supported way to run the bot, from a laptop to a
production VPS. All targets use the same code and the same `.env`
configuration.

---

## 1. Compatibility matrix

| Target | Status | Notes |
|---|---|---|
| Python 3.10 – 3.13 | ✅ | code uses `X \| Y` unions (3.10+) |
| Linux (systemd / Docker / bare) | ✅ | primary target, best support |
| macOS (local venv) | ✅ | great for development |
| Windows (local venv) | ✅ | use `python -m venv venv` + `venv\Scripts\` |
| Docker / docker compose | ✅ | multi-arch `python:3.12-slim` |
| Railway | ✅ | Nixpacks + `railway.json`, worker process |
| Render | ✅ | `render.yaml` blueprint, background worker |
| Kubernetes / others | ✅ | run the Docker image with the env vars below |

Core library versions are pinned in `requirements.txt`
(python-telegram-bot 22.x, PyBypass 2.0.1). Auto-update installs *latest*
releases — the pins remain your rollback baseline (re-run `install.sh`).

## 2. Configuration (all targets)

Copy `.env.example` to `.env` and set:

| Variable | Default | Meaning |
|---|---|---|
| `BOT_TOKEN` | — **required** | token from [@BotFather](https://t.me/BotFather) |
| `ADMIN_IDS` | — | comma-separated admin user IDs ([@userinfobot](https://t.me/userinfobot)) |
| `DB_PATH` | `data/bot.db` | SQLite file (use a persistent volume path in PaaS) |
| `DB_BACKEND` | auto | `sqlite` / `mongodb` — defaults to `mongodb` when `MONGODB_URI` is set |
| `MONGODB_URI` | — | e.g. `mongodb+srv://user:pass@cluster/?retryWrites=true` (Atlas) |
| `MONGODB_DB` | `telegram_bypass_bot` | database name for the MongoDB backend |
| `API_RESOLVERS` | `true` | adbypass.org fallback for Linkvertise-hard / AdMaven / Lootlink |
| `CF_BREAKER_THRESHOLD` | `3` | consecutive Cloudflare blocks before a domain cools down |
| `CF_BREAKER_COOLDOWN_MIN` | `30` | cooldown minutes for Cloudflare-blocked domains |
| `CACHE_TTL_HOURS` | `24` | cache lifetime for bypass/shorten results |
| `COOLDOWN_SECONDS` | `5` | anti-spam cooldown per user |
| `MIN_SHORTEN_LENGTH` | `60` | auto-shorten threshold |
| `BYPASS_TIMEOUT_SECONDS` | `60` | hard limit per bypass attempt |
| `MAX_LINKS_PER_MESSAGE` | `3` | links handled per message |
| `DEFAULT_LANG` | `en` | fallback UI language (`en` / `hi`) |
| `AUTO_UPDATE` | `false` | auto-apply dependency upgrades + restart |
| `UPDATE_CHECK_INTERVAL_HOURS` | `24` | PyPI check frequency |
| `HEALTHCHECK_INTERVAL_MINUTES` | `30` | full self-diagnostics frequency |
| `HEARTBEAT_PATH` | `data/heartbeat` | liveness file (Docker healthcheck) |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

> **Admin notifications:** health-change and update alerts are DMs, so
> every admin must press **/start** on the bot once, otherwise Telegram
> refuses the bot's messages.

## 3. Local run (dev / home server)

**Linux / macOS**

```bash
cd telegram-bypass-bot
./install.sh                       # venv + pinned deps + .env scaffold
$EDITOR .env                       # set BOT_TOKEN + ADMIN_IDS
./venv/bin/python tests/smoke_test.py          # offline sanity check
LIVE=1 ./venv/bin/python tests/smoke_test.py   # with real network calls
./venv/bin/python bot.py
```

**Windows (PowerShell)**

```powershell
python -m venv venv
venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env        # then edit BOT_TOKEN
venv\Scripts\python tests\smoke_test.py
venv\Scripts\python bot.py
```

## 4. VPS with systemd (recommended)

```bash
# 1. put the project in /opt and set it up
sudo mkdir -p /opt && sudo cp -r telegram-bypass-bot /opt/
cd /opt/telegram-bypass-bot
sudo ./install.sh
sudo $EDITOR /opt/telegram-bypass-bot/.env       # BOT_TOKEN, ADMIN_IDS

# 2. dedicated service user + ownership
sudo useradd -r -s /usr/sbin/nologin botuser || true
sudo chown -R botuser:botuser /opt/telegram-bypass-bot

# 3. install + enable + start the unit
sudo cp bypass-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now bypass-bot
```

Daily driving:

```bash
sudo journalctl -u bypass-bot -f          # follow logs (SyslogIdentifier=bypass-bot)
sudo systemctl restart bypass-bot          # restart
sudo systemctl status bypass-bot          # status
```

The unit has `Restart=always` (`RestartSec=5`) so crashes *and* the
auto-updater's intentional restart both bring the bot back automatically.

## 5. Docker

```bash
cd telegram-bypass-bot
cp .env.example .env && $EDITOR .env       # BOT_TOKEN, ADMIN_IDS

docker build -t telegram-bypass-bot .
docker run -d --name bypass-bot \
  --env-file .env \
  -v bypass-data:/app/data \
  --restart unless-stopped \
  telegram-bypass-bot

docker logs -f bypass-bot                  # logs
docker inspect --format='{{.State.Health}}' bypass-bot   # health status
```

## 6. docker compose

```bash
cp .env.example .env && $EDITOR .env
docker compose up -d --build
docker compose logs -f
docker compose restart                     # e.g. after AUTO_UPDATE applied an upgrade
```

The compose file mounts a named volume `bot-data` at `/app/data` (SQLite +
heartbeat), so the database survives container replacement.

**How the Docker healthcheck works:** the bot touches `data/heartbeat`
every 5 minutes. The built-in `HEALTHCHECK` fails if the file gets older
than 15 minutes (bot hung or dead). Pair it with `--restart unless-stopped`
(or compose's default restart policy) for self-healing.

## 7. Storage: MongoDB instead of SQLite

SQLite is the default and needs nothing. To use MongoDB (e.g. when you
run multiple replicas, or your PaaS has no persistent disk):

1. Install the driver: `pip install motor` (or `pip install -r requirements.txt`
   — it's included).
2. Set the connection string in `.env`:

   ```env
   MONGODB_URI=mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/?retryWrites=true
   MONGODB_DB=telegram_bypass_bot        # optional
   ```

   That's it — the backend switches automatically (you can force it with
   `DB_BACKEND=sqlite` / `DB_BACKEND=mongodb`).

**How it works:** `db/mongo.py` implements the exact same async interface
as the SQLite store (users, link cache, stats, daily usage, health log),
so quotas, the web dashboard and broadcasts behave identically. The
connection is `ping`-verified at boot; a bad URI aborts startup with a
clear error instead of crashing later. The health log is capped (500
documents) so it can't grow forever.

**Docker compose users:** add `MONGODB_URI` to the `environment:` block
(or keep it in `.env`, which compose reads automatically) — the `bot-data`
volume then only holds the heartbeat file.

**Railway / Render:** create a MongoDB provider in the same project
(Railway: *Database → MongoDB*; Render: a Render/Atlas MongoDB), copy the
connection string into `MONGODB_URI`, and deploy — no persistent disk
needed on the bot service anymore.

**Docker (single container, local mongo):**

```bash
docker network create botnet
docker run -d --name mongo --network botnet mongo:7
docker run -d --network botnet -e BOT_TOKEN=... -e ADMIN_IDS=... \
  -e MONGODB_URI=mongodb://mongo:27017/ <image>
```

## 8. Railway

1. Push this folder to a Git repository.
2. In Railway: **New Project → Deploy from GitHub repo** — `railway.json`
   and `Procfile` configure a Python **worker** (`python bot.py`).
3. Add variables in the Railway dashboard: `BOT_TOKEN`, `ADMIN_IDS`
   (optionally `AUTO_UPDATE`, `DEFAULT_LANG`, ...).
4. **Persistence (important):** Railway containers are ephemeral. Attach a
   **Volume** and point it at `/app/data` (or any mount path, then set
   `DB_PATH` and `HEARTBEAT_PATH` to files inside it). Without a volume
   the user list and cache reset on every deploy.
5. Logs are in the Railway dashboard; restarts are handled by the
   platform's restart policy (`ON_FAILURE`, up to 10 retries).

CLI alternative:

```bash
npm i -g @railway/cli && railway login
railway init
railway variables set BOT_TOKEN=... ADMIN_IDS=...
railway up
railway volume add   # then set the mount path to /app/data
```

## 9. Render

1. Push the repo to GitHub/GitLab.
2. Render dashboard: **New → Blueprint**, point at the repo — `render.yaml`
   provisions a Python **background worker** with a 1 GB disk at `/data`
   (`DB_PATH=/data/bot.db`).
3. Set the secret env vars (`BOT_TOKEN`, `ADMIN_IDS`) in the dashboard
   (they are `sync: false` in the blueprint).
4. Every push to the default branch auto-deploys (`autoDeploy: true`).

Notes: worker + disk requires a paid plan; on the free tier drop the
`disk:` block and accept an ephemeral SQLite file. Health-change alerts
still reach you via DM because they come from inside the bot.

## 10. Any other platform (Kubernetes, Nomad, …)

Run the Docker image (or `python bot.py` with the env vars) with:

* env vars from the table above,
* a persistent volume for the `DB_PATH` directory,
* a restart policy (health-based if possible; see the heartbeat trick),
* no inbound ports needed — the bot uses long polling only.

## 11. Health monitoring & maintenance

**What is checked, how often:** every `HEALTHCHECK_INTERVAL_MINUTES`
(default 30) the bot verifies: database responds, internet reachable,
is.gd works, tinyurl works, and a real end-to-end bypass resolves. Every
5 minutes it also touches the heartbeat file (Docker liveness). On any
*status change* (ok → degraded/down, or recovery) admins get one DM
(rate-limited to 1 per 30 minutes).

On-demand: `/health` re-runs everything immediately and shows a report.
`/stats` always includes the last known health state.

**Dependency updates:**

* `/update` — show what's outdated (checked against PyPI live)
* `/update apply` — upgrade now and self-restart
* `AUTO_UPDATE=true` — the daily job applies upgrades automatically
  (restart-loop guard: max one auto-restart per 4 hours)
* `./update.sh` — shell equivalent for manual maintenance
* If an upgrade ever breaks the bot: re-run `./install.sh` (or rebuild the
  Docker image) to return to the pinned versions in `requirements.txt`,
  and check `journalctl -u bypass-bot` / `docker logs`.

**Admins must /start the bot once** so it can DM them alerts.

## 12. Troubleshooting

| Symptom | Fix |
|---|---|
| Bot doesn't reply in groups | use `/bypass` `/shorten`; disable *Privacy Mode* via BotFather `/setprivacy` if you want message auto-detection in groups (still command-only by design) |
| `Bypass failed — unreachable / Cloudflare` | the shortener blocks your server's IP or is down; try later |
| `No bypasser exists` | unsupported domain — `/help` lists the registry |
| Health says `is.gd ❌` | is.gd outage; shortening falls back to tinyurl automatically |
| Docker container `unhealthy` | `docker logs bypass-bot` — usually a hung process or DB volume permission |
| No admin DMs received | admin never pressed /start on the bot |
| Bypass fails with "Cloudflare … verification" | the site uses an interactive challenge no server can solve; open the link in a browser, pass the check, then re-send it |
| Bypass fails with "temporarily blocked … verification loop" | the domain hit the circuit breaker (`CF_BREAKER_THRESHOLD` CF blocks in a row) — retry after the cooldown (`CF_BREAKER_COOLDOWN_MIN`) or raise the settings in `.env` |
| Railway/Render lose users on deploy | no volume attached, or `DB_PATH` not inside the volume |
| After auto-update the bot loops | loop guard already caps restarts to 1 per 4 h; roll back with `./install.sh` and set `AUTO_UPDATE=false` |
| `BOT_TOKEN is not set` on start | `.env` missing or not readable by the service user |

## 13. Security notes

* `.env` holds the bot token — keep file permissions tight
  (`chmod 600 .env`, owned by the service user).
* systemd unit ships with `NoNewPrivileges`, `PrivateTmp`,
  `ProtectSystem=full`, `ProtectHome`.
* The bot never stores gdtot/appdrive credentials; those hosts answer with
  a clear "needs credentials" error instead.
* The bypass engine rejects URLs containing quotes/backslashes before they
  can reach PyBypass's internal `eval()` (belt and braces on top of the
  URL extractor's own filtering).
