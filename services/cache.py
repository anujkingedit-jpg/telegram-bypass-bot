"""TTL'd link cache on top of the SQLite store."""

import logging

log = logging.getLogger(__name__)


class LinkCache:
    def __init__(self, db):
        self.db = db

    async def get(self, original_url: str) -> str | None:
        """Return the cached result (bumping its hit counter), or None."""
        row = await self.db.cache_get(original_url)
        if row is None:
            return None
        await self.db.cache_touch(original_url)
        return row["result_url"]

    async def put(self, original_url: str, result_url: str,
                  kind: str = "bypass") -> None:
        await self.db.cache_put(original_url, result_url, kind)

    async def size(self) -> int:
        return await self.db.cache_size()

    async def purge_expired(self, ttl_hours: int) -> int:
        """Remove entries older than ttl_hours. Returns number removed."""
        removed = await self.db.cache_purge_expired(int(ttl_hours) * 3600)
        if removed:
            log.info("purged %d expired cache entries", removed)
        return removed

    async def clear(self) -> int:
        return await self.db.cache_clear()
