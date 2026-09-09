"""Bypass engine: hardened async wrapper around the PyBypass library.

PyBypass facts this wrapper relies on (verified against PyBypass 2.0.1):

  * ``from PyBypass import bypass; bypass(url)`` -> direct URL (``str``)
  * auto-detection happens against ``PyBypass.Constants.regex.MAIN_REGEX``,
    a dict of {pattern: [name, function_name]} -- we reuse those patterns
    for *offline* link classification (no network round-trip).
  * typed exceptions: BypasserNotFoundError / UrlConnectionError /
    UnableToBypassError / RequiredValueNotFoundError.
  * all network calls are plain blocking ``requests`` without timeout and
    without a User-Agent -> fixed by the global session patch below, and by
    running every bypass in a bounded thread pool with an outer timeout.

Security note: PyBypass internally interpolates the URL into an ``eval()``
string. A URL containing a single quote could break out of that string, so
we hard-reject any URL containing quote-like characters before calling it.
(Our URL extractor already excludes them; this is belt and braces.)
"""

import asyncio
import concurrent.futures
import logging
import re

import requests

log = logging.getLogger(__name__)

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# Global requests hardening (applies to every request in this process,
# including the ones PyBypass makes with bare `requests.get(...)`).
# ---------------------------------------------------------------------------
_original_session_request = requests.sessions.Session.request


def _hardened_session_request(self, method, url, **kwargs):
    kwargs.setdefault("timeout", 30)
    headers = kwargs.get("headers")
    if headers is None:
        headers = {}
        kwargs["headers"] = headers
    if isinstance(headers, dict) and not headers.get("User-Agent"):
        headers.setdefault("User-Agent", BROWSER_UA)
    return _original_session_request(self, method, url, **kwargs)


requests.sessions.Session.request = _hardened_session_request

# ---------------------------------------------------------------------------
# PyBypass import (after the patch, though order is irrelevant: the patch
# hooks the session *method*, which is looked up at call time).
# ---------------------------------------------------------------------------
try:  # pragma: no cover - import guard
    from PyBypass import bypass as _pybypass_call
    from PyBypass.Constants.regex import MAIN_REGEX
    from PyBypass.main import (
        BypasserNotFoundError,
        RequiredValueNotFoundError,
        UnableToBypassError,
        UrlConnectionError,
    )

    PYBYPASS_AVAILABLE = True
except Exception as _exc:  # pragma: no cover
    PYBYPASS_AVAILABLE = False
    MAIN_REGEX = {}
    _exc_repr = repr(_exc)

    class _Missing(Exception):
        pass

    BypasserNotFoundError = UrlConnectionError = (
        UnableToBypassError
    ) = RequiredValueNotFoundError = _Missing
    log.error("PyBypass could not be imported: %s", _exc_repr)

# URLs containing these characters can break PyBypass's internal eval();
# they are rejected before we ever hand the URL to the library.
_UNSAFE_URL_CHARS = ("'", '"', "\\", ";")


class BypassError(Exception):
    """Bypass failure with a machine-readable reason.

    reason is one of: unsupported, unreachable, failed, timeout,
    needs_credentials, unavailable, unsafe_url.
    """

    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason
        self.detail = detail
        super().__init__(detail or reason)


class BypassEngine:
    def __init__(self, timeout: float = 60.0, max_workers: int = 4):
        self.timeout = timeout
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="bypass"
        )
        self._patterns: list = []
        if PYBYPASS_AVAILABLE:
            for pattern, value in MAIN_REGEX.items():
                try:
                    self._patterns.append((re.compile(pattern), value[0]))
                except re.error:
                    log.debug("skipping malformed PyBypass pattern: %r", pattern)

    # -------------------------- offline detection --------------------------

    def bypasser_name(self, url: str) -> str | None:
        """Name of the bypasser that would handle this URL, or None."""
        for pattern, name in self._patterns:
            if pattern.search(url):
                return name
        return None

    def is_bypassable(self, url: str) -> bool:
        return self.bypasser_name(url) is not None

    def supported_names(self) -> list:
        return sorted({name for _, name in self._patterns})

    # ---------------------------- actual bypass ----------------------------

    async def bypass(self, url: str) -> str:
        if not PYBYPASS_AVAILABLE:
            raise BypassError("unavailable", "PyBypass is not installed")
        if any(ch in url for ch in _UNSAFE_URL_CHARS):
            raise BypassError("unsafe_url", "URL contains forbidden characters")
        loop = asyncio.get_running_loop()
        try:
            return await asyncio.wait_for(
                loop.run_in_executor(self._executor, self._bypass_sync, url),
                timeout=self.timeout,
            )
        except asyncio.TimeoutError:
            raise BypassError(
                "timeout", f"bypass took longer than {self.timeout:.0f}s"
            ) from None

    @staticmethod
    def _bypass_sync(url: str) -> str:
        """Blocking call into PyBypass. Runs inside a worker thread."""
        try:
            return _pybypass_call(url)
        except BypasserNotFoundError:
            raise BypassError(
                "unsupported", "no bypasser script for this shortener"
            ) from None
        except UrlConnectionError:
            raise BypassError(
                "unreachable", "shortener unreachable / Cloudflare / non-200"
            ) from None
        except RequiredValueNotFoundError as exc:
            raise BypassError("needs_credentials", str(exc)) from None
        except UnableToBypassError:
            raise BypassError(
                "failed", "bypasser could not crack this link"
            ) from None
        except Exception as exc:  # noqa: BLE001 - PyBypass raises bare Exceptions
            raise BypassError("failed", f"{type(exc).__name__}: {exc}") from exc
