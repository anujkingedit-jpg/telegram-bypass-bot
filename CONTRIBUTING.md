# Contributing

Thanks for considering a contribution! 🎉

## Ways to help

- 🐛 **Bugs** — open an issue with logs (redact your token!) and steps to reproduce
- 🌍 **Translations** — the easiest high-value contribution: copy an existing
  catalog in `i18n.py` and translate the values (see below)
- 🔗 **Bypass support** — PyBypass (upstream) handles new sites; report
  broken sites there, general robustness here
- 🧪 **Tests** — more offline coverage is always welcome
- 📖 **Docs** — typos and clarifications in README / DEPLOYMENT.md

## Development setup

```bash
git clone https://github.com/Exon101/telegram-bypass-bot.git
cd telegram-bypass-bot
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then set BOT_TOKEN (a @BotFather test bot) + ADMIN_IDS
```

## Running the tests

Offline tests (no network, no bot token) — what CI runs:

```bash
python tests/smoke_test.py
```

Live tests (hits is.gd/tinyurl/PyBypass/PyPI — needs internet):

```bash
LIVE=1 python tests/smoke_test.py
```

Or use the shortcuts:

```bash
make test      # offline suite
make test-live # offline + live
make run       # runs the bot
```

## Adding a language

1. Open `i18n.py`, copy the full `en` catalog (≈ 60 keys).
2. Translate the values — **not** the keys — and register it in `LANGS`.
3. Run `python tests/smoke_test.py` — it verifies catalog completeness
   (every language must define every key).

## Adding a Telegram command

1. Add the string(s) to every catalog in `i18n.py`.
2. Implement the handler in `handlers/` (use `tr(lang, "key")`, never
   hard-coded text) and register it in `bot.py`.
3. Add an entry to the command table in `README.md` **and** to
   `set_my_commands` in `bot.py` so users discover it.
4. Add an offline test if feasible.

## Style & rules

- Python 3.11+; async-first (never block the event loop — offload blocking
  calls like `PyBypass.bypass` to a thread pool, see `bypass_engine.py`).
- 4-space indent, ~100-col lines, docstrings on public functions.
- Keep secrets out of code and out of git: read everything from `.env` via
  `config.py`. **Never commit a real bot token.**
- SQLite migrations must be idempotent (`ALTER TABLE` guarded by a column
  check) so old DBs upgrade in place.

## Pull requests

1. Fork & create a branch: `git checkout -b feat/my-feature`
2. Make your change; keep commits focused (`feat:`, `fix:`, `docs:`, …)
3. `python tests/smoke_test.py` must pass
4. Open a PR against `main` using the template — CI must be green
