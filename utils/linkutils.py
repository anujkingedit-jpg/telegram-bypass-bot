"""URL extraction and hostname helpers."""

import re
from urllib.parse import urlparse

# Anything that looks like an http(s) URL. Deliberately excludes quotes,
# angle brackets, brackets and braces so pasted links in prose are cleanly
# cut out of the surrounding text.
_URL_RE = re.compile(r"https?://[^\s<>\"'\[\]{}|\\^`]+", re.IGNORECASE)

# Punctuation that commonly trails a pasted link in a sentence.
_TRAILING_PUNCT = ".,;:!?…)'\"»"

SHORTENER_HOSTS = {"is.gd", "v.gd", "tinyurl.com", "bit.ly", "t.co", "cutt.ly"}


def extract_urls(text: str | None) -> list:
    """Extract de-duplicated, cleaned http(s) URLs from free text."""
    if not text:
        return []
    seen: set = set()
    urls: list = []
    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(_TRAILING_PUNCT)
        if len(url) > 8 and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def hostname(url: str) -> str:
    """Lower-cased hostname without the leading 'www.'."""
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def is_shortener_link(url: str) -> bool:
    """True if the URL is itself already a plain short link (is.gd, bit.ly...)."""
    return hostname(url) in SHORTENER_HOSTS
