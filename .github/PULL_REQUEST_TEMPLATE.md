## What does this PR do?

<!-- One or two sentences. Reference the issue: "Closes #123". -->

## Type of change

- [ ] Bug fix (non-breaking)
- [ ] New feature (non-breaking)
- [ ] Breaking change (migration / config needed)
- [ ] Docs only
- [ ] New language catalog (i18n)

## Checklist

- [ ] `python tests/smoke_test.py` passes offline (CI requirement)
- [ ] New user-facing strings added to **every** catalog in `i18n.py` (en + hi)
- [ ] New commands added to `README.md` **and** `set_my_commands` in `bot.py`
- [ ] SQLite migrations are idempotent (old DBs must upgrade in place)
- [ ] No secrets, tokens or personal data in the diff
- [ ] Blocking calls are offloaded (nothing blocks the event loop)
- [ ] `CHANGELOG.md` updated (if user-facing)

## How to test

<!-- Exact commands / messages to send the bot, and the expected replies. -->

## Screenshots / logs (if applicable)

<!-- For UI or dashboard changes. -->
