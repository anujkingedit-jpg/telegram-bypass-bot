#!/usr/bin/env bash
# One-shot setup for the Telegram bypass & shortener bot (local or VPS).
set -euo pipefail
cd "$(dirname "$0")"

PYTHON=${PYTHON:-python3}
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "ERROR: python3 not found." >&2
    exit 1
fi

if [ ! -d venv ]; then
    echo "→ creating virtualenv…"
    "$PYTHON" -m venv venv
fi

echo "→ installing dependencies…"
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install -r requirements.txt

if [ ! -f .env ]; then
    cp .env.example .env
    echo "→ created .env from .env.example"
    echo "  !! Open .env and set BOT_TOKEN (and ADMIN_IDS) before running."
fi

mkdir -p data

echo
echo "✅ Setup complete."
echo "   Smoke test : ./venv/bin/python tests/smoke_test.py"
echo "   Run the bot: ./venv/bin/python bot.py"
echo "   Update deps: ./update.sh  (or /update apply inside Telegram)"
