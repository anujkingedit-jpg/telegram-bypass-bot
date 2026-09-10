"""Extra link resolvers ported from nOneCode4u/bypass-shortlinks.

Two server-side techniques taken from the userscript ecosystem:

1. ``linkvertise_fast_path(url)`` — ZERO-network resolution: many Linkvertise
   URLs carry the destination base64-encoded in the ``r`` query parameter
   (``linkvertise.com/<uid>/<slug>?r=<base64>``). Decoding it is instant,
   needs no requests and works even when the site is down or Cloudflared.

2. ``adbypass_resolve(url)`` — best-effort fallback through the public
   adbypass.org / bypass.city resolver (used by the userscript for the
   Linkvertise "hard" cases, AdMaven and Lootlink). The endpoint renders
   "The resolved url is: X" once finished; we poll a few times and give
   up quietly. Config-gated (API_RESOLVERS=true, default on).

Both are called from the engine's worker thread (they block), behind the
outer asyncio timeout — they can never hang the event loop.
"""

import base64
import binascii
import logging
import re
import time
from urllib.parse import parse_qs, urlparse

import requests

log = logging.getLogger(__name__)

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# Resolver families from the reference repo's extra_bypasses/apis.user.js
LINKVERTISE_RE = re.compile(
    r"^(?:https?://)?(?:[\w-]+\.)*linkvertise\.com/", re.IGNORECASE
)
LOOTLINK_RE = re.compile(
    r"^(?:https?://)?(?:[\w-]+\.)*(?:loot-links?|lootlink|lootlinks"
    r"|lootdest|links-loot|linksloot)\.(?:com|org|co|info|net)/",
    re.IGNORECASE
)
ADMAVEN_RE = re.compile(
    r"^(?:https?://)?(?:[\w-]+\.)*(?:bleleadersto|tonordersitye"
    r"|daughablelea|mdlinkshub)\.com/", re.IGNORECASE
)

RESOLVED_TEXT_RE = re.compile(r"The resolved url is:?\s*([^\s<\"']+)")

_adbypass_cookie_jar = None  # keep cookies (cf_clearance etc.) between calls


def resolver_family(url: str) -> str | None:
    """Which resolver family owns this URL ('linkvertise'|'loot'|'admaven')."""
    if LINKVERTISE_RE.search(url):
        return "linkvertise"
    if LOOTLINK_RE.search(url):
        return "loot"
    if ADMAVEN_RE.search(url):
        return "admaven"
    return None


# ---------------------------------------------------------------------------
# 1) Linkvertise base64 fast path (offline)
# ---------------------------------------------------------------------------

def _looks_like_url(value: str) -> bool:
    return value.startswith(("http://", "https://")) and "." in value


def linkvertise_fast_path(url: str) -> str | None:
    """Decode the ``r`` param of a Linkvertise URL -> destination URL.

    Returns None when the URL has no usable ``r`` parameter (the common
    "hard" case — those go to the adbypass fallback). Never raises.
    """
    try:
        if not LINKVERTISE_RE.search(url):
            return None
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        raw = params.get("r", [None])[0]
        if not raw:
            return None
        # base64 is URL-safe in the wild; try both alphabets, pad properly
        for decoder in (
            lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)),
            lambda s: base64.b64decode(s + "=" * (-len(s) % 4)),
        ):
            try:
                decoded = decoder(raw).decode("utf-8", errors="strict")
            except (binascii.Error, UnicodeDecodeError, ValueError):
                continue
            if _looks_like_url(decoded):
                return decoded
        return None
    except Exception:  # noqa: BLE001 — fast path must never raise
        return None


# ---------------------------------------------------------------------------
# 2) adbypass.org / bypass.city fallback (best effort, blocking)
# ---------------------------------------------------------------------------

def adbypass_resolve(url: str, attempts: int = 3, delay: float = 5.0,
                     timeout: float = 30.0) -> str | None:
    """Resolve through https://adbypass.org/bypass?bypass=<url>.

    Blocking (call from a worker thread). Polls ``attempts`` times because
    the service resolves asynchronously server-side. Returns the resolved
    URL or None on any failure — callers treat None as "fallback didn't
    help" and continue with the normal error path.
    """
    global _adbypass_cookie_jar
    if _adbypass_cookie_jar is None:
        _adbypass_cookie_jar = requests.Session()

    try:
        for attempt in range(max(1, attempts)):
            resp = _adbypass_cookie_jar.get(
                "https://adbypass.org/bypass",
                params={"bypass": url},
                timeout=timeout,
                headers={"User-Agent": BROWSER_UA},
            )
            match = RESOLVED_TEXT_RE.search(resp.text or "")
            if match:
                resolved = match.group(1).strip()
                if _looks_like_url(resolved):
                    log.info("adbypass.org resolved %s -> %s", url, resolved)
                    return resolved
            if attempt < attempts - 1:
                time.sleep(delay)
        return None
    except Exception as exc:  # noqa: BLE001 — best effort only
        log.debug("adbypass.org fallback failed: %s", exc)
        return None
