"""Link shortening via is.gd (primary, supports custom aliases) with a
tinyurl.com fallback. Both services work without any API key."""

import asyncio
import logging
import re

import requests

log = logging.getLogger(__name__)

ISGD_ENDPOINT = "https://is.gd/create.php"
TINYURL_ENDPOINT = "https://tinyurl.com/api-create.php"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}

# is.gd rules for custom shortcodes
_ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{5,30}$")


class ShortenError(Exception):
    pass


def validate_alias(alias: str) -> None:
    if not _ALIAS_RE.match(alias):
        raise ShortenError(
            "Custom alias must be 5-30 characters: letters, digits, '-' or '_'."
        )


async def shorten(url: str, custom_alias: str | None = None) -> str:
    """Shorten ``url``; returns the short link. Raises ShortenError."""
    try:
        return await asyncio.to_thread(_shorten_sync, url, custom_alias)
    except ShortenError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ShortenError(f"{type(exc).__name__}: {exc}") from exc


def _shorten_sync(url: str, custom_alias: str | None) -> str:
    if custom_alias:
        return _shorten_with_alias(url, custom_alias)

    # -- no alias: try is.gd, fall back to tinyurl -----------------------
    try:
        resp = requests.get(
            ISGD_ENDPOINT,
            params={"format": "json", "url": url},
            headers=_HEADERS,
            timeout=15,
        )
        data = resp.json() if resp.status_code == 200 else {}
        if "shorturl" in data:
            return data["shorturl"]
        log.debug("is.gd declined: HTTP %s %s", resp.status_code, data)
    except requests.RequestException as exc:
        log.debug("is.gd failed: %s", exc)

    try:
        resp = requests.get(
            TINYURL_ENDPOINT, params={"url": url}, headers=_HEADERS, timeout=15
        )
        text = resp.text.strip()
        if resp.status_code == 200 and text.startswith("http"):
            return text
        log.debug("tinyurl declined: HTTP %s %s", resp.status_code, text[:80])
    except requests.RequestException as exc:
        log.debug("tinyurl failed: %s", exc)

    raise ShortenError("All shortening providers failed. Try again later.")


def _shorten_with_alias(url: str, alias: str) -> str:
    validate_alias(alias)
    resp = requests.get(
        ISGD_ENDPOINT,
        params={"format": "json", "url": url, "shorturl": alias},
        headers=_HEADERS,
        timeout=15,
    )
    data = resp.json() if resp.status_code == 200 else {}
    if "shorturl" in data:
        return data["shorturl"]

    err = data.get("errormessage") or f"HTTP {resp.status_code}"
    # Alias was explicitly requested, so falling back to a random shorturl
    # would silently ignore the user's wish -> surface the error instead.
    raise ShortenError(f"is.gd rejected the custom alias: {err}")
