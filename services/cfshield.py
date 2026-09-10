"""Cloudflare detection, loop guards and a per-domain circuit breaker.

Motivation (verified live): shorteners fronted by Cloudflare either answer
with the classic interstitial (HTTP 403 + ``cf-mitigated: challenge`` +
"Just a moment..." / ``challenge-platform`` / ``challenges.cloudflare.com``
body markers — e.g. ouo.io) or a soft 200 challenge page (e.g. gplinks.co).
Retry-based bypassers then bounce between the challenge and the target
endlessly: the *verification loop*.

This module gives the engine three tools:

1. ``is_cf_challenge`` / ``is_cf_response``  — detect challenge responses
   (headers first, then body markers only when the response came from a
   Cloudflare edge or has a challenge-ish status).
2. ``LoopGuard``   — per-resolution visit counter; the resolver aborts the
   moment the same URL / challenge page is seen ``max_visits`` times.
3. ``DomainBreaker`` — circuit breaker: after ``threshold`` consecutive
   CF-blocked resolutions a domain cools down for ``cooldown`` seconds and
   further bypasses fail fast with a clear reason instead of hammering the
   site (and the user's patience).

Plus ``CFWatch`` — a process-wide registry that the hardened
``requests.Session.request`` patch feeds whenever a response looks like a
CF challenge. After a failed bypass the engine consults it to classify the
failure as "cloudflare" instead of a generic network error.
"""

import logging
import re
import threading
import time
from collections import OrderedDict
from urllib.parse import urlparse

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

# Strong markers only ever present on real challenge pages.
CF_BODY_MARKERS = (
    "just a moment...",                      # classic interstitial title
    "challenge-platform",                    # /cdn-cgi/challenge-platform/...
    "challenges.cloudflare.com",             # turnstile iframe src
    "cf-chl",                                # cf-chl-* params / cookies
    "_cf_chl_opt",                           # challenge boot JSON
    "enable javascript and cookies to continue",
    "verify you are human",
    "attention required! | cloudflare",
)

CF_STATUSES = {403, 429, 503}

_CF_SERVER_RE = re.compile(r"cloudflare", re.IGNORECASE)


def is_cf_challenge(status: int | None, headers, body: str | None) -> bool:
    """True when (status, headers, body) describe a CF challenge page.

    ``headers`` may be a dict-like or None; matching is case-insensitive.
    """
    if headers:
        try:
            mitigated = (headers.get("cf-mitigated") or "").strip().lower()
        except AttributeError:
            mitigated = ""
        if mitigated == "challenge":
            return True

    if status is not None and status in CF_STATUSES and body:
        low = body.lower()
        return any(marker in low for marker in CF_BODY_MARKERS)

    # Soft challenges (HTTP 200, e.g. gplinks): trust the strong markers.
    if body:
        low = body.lower()
        for marker in ("just a moment...", "challenge-platform",
                       "challenges.cloudflare.com", "_cf_chl_opt",
                       "enable javascript and cookies to continue"):
            if marker in low:
                return True
    return False


def is_cf_response(resp) -> bool:
    """Best-effort check of a ``requests.Response`` (never raises)."""
    try:
        headers = resp.headers
        server = (headers.get("server") or "").lower()
        status = resp.status_code
        mitigated = (headers.get("cf-mitigated") or "").strip().lower()
        if mitigated == "challenge":
            return True
        # Only scan the body when the response plausibly came from CF —
        # avoids reading big non-CF pages for no reason.
        if not (_CF_SERVER_RE.search(server) or status in CF_STATUSES):
            return False
        ctype = (headers.get("content-type") or "").lower()
        if ctype and "html" not in ctype and "text" not in ctype:
            return False
        body = resp.text or ""
        if len(body) > 512_000:               # challenge pages are tiny
            return False
        return is_cf_challenge(status, headers, body)
    except Exception:  # noqa: BLE001 - detection must never break a request
        return False


def host_of(url: str) -> str:
    """Lower-cased hostname of ``url`` (empty string on junk input)."""
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


# ---------------------------------------------------------------------------
# CFWatch — process-wide registry fed by the session patch
# ---------------------------------------------------------------------------

class CFWatch:
    """Thread-safe "who served us a Cloudflare challenge recently" registry.

    Bounded (LRU eviction) so a long-running bot can't leak memory.
    """

    def __init__(self, max_hosts: int = 512, remember_seconds: float = 180.0):
        self._max = max_hosts
        self._ttl = remember_seconds
        self._hits: OrderedDict[str, tuple[int, float]] = OrderedDict()
        self._lock = threading.Lock()

    def record(self, host: str) -> None:
        if not host:
            return
        now = time.monotonic()
        with self._lock:
            count, _ = self._hits.get(host, (0, 0.0))
            self._hits[host] = (count + 1, now)
            self._hits.move_to_end(host)
            while len(self._hits) > self._max:
                self._hits.popitem(last=False)

    def seen(self, host: str, within_seconds: float | None = None) -> bool:
        if not host:
            return False
        ttl = self._ttl if within_seconds is None else within_seconds
        now = time.monotonic()
        with self._lock:
            entry = self._hits.get(host)
            if not entry:
                return False
            count, ts = entry
            if now - ts > ttl:
                return False
            return count > 0

    def stats(self) -> dict:
        """Snapshot {host: (count, age_seconds)} — for the dashboard/tests."""
        now = time.monotonic()
        with self._lock:
            return {
                host: (count, round(now - ts, 1))
                for host, (count, ts) in self._hits.items()
            }


CF_WATCH = CFWatch()


# ---------------------------------------------------------------------------
# LoopGuard — per-resolution repetition guard
# ---------------------------------------------------------------------------

class LoopGuard:
    """Counts URL visits inside one resolution; detects verification loops.

    Usage::

        guard = LoopGuard(max_visits=3)
        for url in redirect_chain:
            if guard.register(url):      # True => loop: abort now
                raise BypassError("cloudflare", "verification loop")
    """

    def __init__(self, max_visits: int = 3):
        self.max_visits = max(2, int(max_visits))
        self._visits: dict[str, int] = {}

    def register(self, url: str) -> bool:
        """Record one visit. Returns True when a loop is detected."""
        self._visits[url] = self._visits.get(url, 0) + 1
        return self._visits[url] >= self.max_visits

    @property
    def visits(self) -> dict[str, int]:
        return dict(self._visits)


# ---------------------------------------------------------------------------
# DomainBreaker — circuit breaker with cooldown
# ---------------------------------------------------------------------------

class DomainBreaker:
    """Per-domain circuit breaker against Cloudflare verification loops.

    ``record(host, cf_hit)`` semantics:
      * cf_hit=True   -> failure streak += 1; when the streak reaches
        ``threshold`` the breaker OPENS for ``cooldown`` seconds
        (bypasses fail fast with reason ``cloudflare_cooldown``).
      * cf_hit=False  -> success or non-CF outcome: streak reset to 0
        (a later breaker half-open attempt naturally succeeds).

    Thread-safe; state is tiny (host -> [streak, open_until]).
    """

    def __init__(self, threshold: int = 3, cooldown_seconds: float = 1800.0):
        self.threshold = max(1, int(threshold))
        self.cooldown = max(1.0, float(cooldown_seconds))
        self._state: dict[str, list] = {}
        self._lock = threading.Lock()

    def is_blocked(self, host: str, now: float | None = None) -> bool:
        if not host:
            return False
        now = time.monotonic() if now is None else now
        with self._lock:
            state = self._state.get(host)
            if not state:
                return False
            streak, open_until = state
            if open_until and now < open_until:
                return True
            if open_until and now >= open_until:
                # cooldown elapsed: half-open — allow one probe attempt
                state[1] = 0.0
            return False

    def record(self, host: str, cf_hit: bool, now: float | None = None) -> None:
        if not host:
            return
        now = time.monotonic() if now is None else now
        with self._lock:
            streak, open_until = self._state.get(host, [0, 0.0])
            if cf_hit:
                streak += 1
                if streak >= self.threshold:
                    open_until = now + self.cooldown
            else:
                streak = 0
                open_until = 0.0
            self._state[host] = [streak, open_until]

    def status(self, host: str) -> dict:
        """{blocked, retry_in_seconds, streak} — dashboard/tests."""
        now = time.monotonic()
        with self._lock:
            streak, open_until = self._state.get(host, [0, 0.0])
        blocked = bool(open_until and now < open_until)
        return {
            "blocked": blocked,
            "retry_in": max(0.0, round(open_until - now, 1)) if blocked else 0.0,
            "streak": streak,
        }


# ---------------------------------------------------------------------------
# Retry helper with exponential backoff (used by our own fetches)
# ---------------------------------------------------------------------------

def backoff_seconds(attempt: int, base: float = 1.5, cap: float = 8.0) -> float:
    """min(cap, base * 2^attempt) — attempt is 0-based."""
    return min(cap, base * (2 ** max(0, attempt)))
