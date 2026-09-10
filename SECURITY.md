# Security Policy

## Supported versions

| Version | Supported |
|---------|-----------|
| 3.x     | ✅ |
| 2.x     | ❌ (upgrade — migrations are automatic) |
| 1.x     | ❌ (upgrade — migrations are automatic) |

## Reporting a vulnerability

**Please do not open public issues for security problems.**

Contact the maintainer privately via the email listed in the commit history
or open a [GitHub Security Advisory](https://github.com/Exon101/telegram-bypass-bot/security/advisories/new).
You should receive a response within 72 hours. Please include:

1. A description of the issue and its impact
2. Steps to reproduce (proof-of-concept if possible)
3. Affected versions / configuration

## Hardening already in place

This project deals with untrusted URLs and third-party shortener sites, so
defence-in-depth is built in:

- **`eval()` injection** — upstream PyBypass interpolates the URL into an
  `eval()` call. The engine sanitises every URL (quotes, backslashes and
  control characters are rejected) *before* it reaches PyBypass.
- **Blocking/hanging requests** — PyBypass's bare `requests` calls are
  patched process-wide with a 30 s timeout and browser UA; every bypass also
  runs in a bounded thread pool behind a 60 s `asyncio` timeout.
- **Secrets** — the bot token, admin IDs and dashboard password live only in
  `.env` (git-ignored). The web dashboard masks them in its Settings page and
  never returns them over HTTP.
- **Web dashboard** — session cookie is `HttpOnly` + `SameSite=Lax`, POST
  forms are CSRF-token-protected, login is rate-limited, and the server only
  binds when `WEB_PASSWORD` is set.
- **Telegram-facing** — per-user cooldowns, daily quotas and flood-controlled
  broadcasts.

## Disclosure timeline

We ask for 90 days before public disclosure, and will credit reporters who
wish to be credited.
