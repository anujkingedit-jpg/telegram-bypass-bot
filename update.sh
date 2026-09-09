#!/usr/bin/env bash
# Upgrade all dependencies to their latest releases (same as /update apply).
# requirements.txt pins stay the rollback baseline: re-run ./install.sh to
# get back onto the pinned versions.
set -euo pipefail
cd "$(dirname "$0")"

if [ -x venv/bin/pip ]; then
    PIP=(venv/bin/pip)
else
    PIP=(python3 -m pip)
fi

"${PIP[@]}" install --upgrade pip
"${PIP[@]}" install --upgrade $(grep -vE '^\s*(#|$)' requirements.txt | sed -E 's/[~>=<!].*$//')

echo "✅ dependencies upgraded to latest"
echo "restart the bot:"
echo "   systemd : sudo systemctl restart bypass-bot"
echo "   docker  : docker compose restart bypass-bot"
echo "   local   : ./venv/bin/python bot.py"
