"""Async SQLite storage: users, link cache, stat counters.

v2: per-user language + usage counters, leaderboard / rank queries, stat_set
for the auto-updater's restart-loop guard, idempotent migration from v1 DBs.

v3: per-user daily quotas (premium flag, custom bypass/shorten limits + a
daily_usage table keyed by UTC day), health_log history for the web
dashboard, user/cache listing queries with search, sort and pagination.
"""

import os
import time
from datetime import datetime, timedelta, timezone

import aiosqlite

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT,
    lang          TEXT,
    is_blocked    INTEGER NOT NULL DEFAULT 0,
    bypass_count  INTEGER NOT NULL DEFAULT 0,
    shorten_count INTEGER NOT NULL DEFAULT 0,
    failed_count  INTEGER NOT NULL DEFAULT 0,
    cache_hits    INTEGER NOT NULL DEFAULT 0,
    joined_at     INTEGER NOT NULL,
    last_seen     INTEGER NOT NULL,
    is_premium    INTEGER NOT NULL DEFAULT 0,
    bypass_quota  INTEGER,
    shorten_quota INTEGER
);

CREATE TABLE IF NOT EXISTS link_cache (
    original_url TEXT PRIMARY KEY,
    result_url   TEXT NOT NULL,
    kind         TEXT NOT NULL DEFAULT 'bypass',
    created_at   INTEGER NOT NULL,
    hits         INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_link_cache_created ON link_cache(created_at);

CREATE TABLE IF NOT EXISTS stats (
    key   TEXT PRIMARY KEY,
    value INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS daily_usage (
    user_id INTEGER NOT NULL,
    day     TEXT    NOT NULL,
    bypass  INTEGER NOT NULL DEFAULT 0,
    shorten INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

CREATE INDEX IF NOT EXISTS idx_daily_usage_day ON daily_usage(day);

CREATE TABLE IF NOT EXISTS health_log (
    ts      INTEGER NOT NULL,
    overall TEXT    NOT NULL,
    details TEXT    NOT NULL DEFAULT ''
);
"""

# (column, DDL suffix) pairs added by the v1 -> v2 and v2 -> v3 migrations.
_USER_MIGRATION_COLUMNS = (
    ("lang", "TEXT"),
    ("bypass_count", "INTEGER NOT NULL DEFAULT 0"),
    ("shorten_count", "INTEGER NOT NULL DEFAULT 0"),
    ("failed_count", "INTEGER NOT NULL DEFAULT 0"),
    ("cache_hits", "INTEGER NOT NULL DEFAULT 0"),
    ("is_premium", "INTEGER NOT NULL DEFAULT 0"),
    ("bypass_quota", "INTEGER"),
    ("shorten_quota", "INTEGER"),
)

# Whitelist for user_incr() — never interpolate user input into SQL.
_USER_COUNTERS = {"bypass_count", "shorten_count", "failed_count", "cache_hits"}

# Whitelist for daily_usage_incr() column names.
_DAILY_COUNTERS = {"bypass", "shorten"}

# Whitelist for list_users() ORDER BY clauses.
_USER_ORDERS = {
    "recent": "u.last_seen DESC",
    "active": "(u.bypass_count + u.shorten_count) DESC, u.user_id",
    "new": "u.joined_at DESC",
}


class Database:
    """Thin wrapper around a single shared aiosqlite connection."""

    def __init__(self, path: str):
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        directory = os.path.dirname(os.path.abspath(self.path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(_SCHEMA)
        await self._migrate_users()
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.commit()

    async def _migrate_users(self) -> None:
        """Add columns that older (v1) databases may be missing."""
        async with self._conn.execute("PRAGMA table_info(users)") as cur:
            columns = {row["name"] for row in await cur.fetchall()}
        for name, ddl in _USER_MIGRATION_COLUMNS:
            if name not in columns:
                await self._conn.execute(
                    f"ALTER TABLE users ADD COLUMN {name} {ddl}"
                )

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database.connect() must be awaited first")
        return self._conn

    # ---------------------------------------------------------- users ----

    async def upsert_user(self, user_id: int, username: str | None,
                          first_name: str | None) -> None:
        now = int(time.time())
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, joined_at, last_seen)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username   = excluded.username,
                first_name = excluded.first_name,
                last_seen  = excluded.last_seen
            """,
            (user_id, username, first_name, now, now),
        )
        await self.conn.commit()

    async def get_user(self, user_id: int) -> aiosqlite.Row | None:
        async with self.conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        ) as cur:
            return await cur.fetchone()

    async def set_lang(self, user_id: int, lang: str) -> None:
        await self.conn.execute(
            "UPDATE users SET lang = ? WHERE user_id = ?", (lang, user_id)
        )
        await self.conn.commit()

    async def user_incr(self, user_id: int, counter: str, by: int = 1) -> None:
        if counter not in _USER_COUNTERS:
            raise ValueError(f"unknown user counter: {counter}")
        await self.conn.execute(
            f"UPDATE users SET {counter} = {counter} + ? WHERE user_id = ?",
            (by, user_id),
        )
        await self.conn.commit()

    async def count_users(self, blocked: bool = False) -> int:
        sql = "SELECT COUNT(*) AS c FROM users WHERE is_blocked {} 0".format(
            "!=" if blocked else "="
        )
        async with self.conn.execute(sql) as cur:
            row = await cur.fetchone()
        return int(row["c"])

    async def all_user_ids(self, active_only: bool = True) -> list:
        sql = "SELECT user_id FROM users"
        if active_only:
            sql += " WHERE is_blocked = 0"
        async with self.conn.execute(sql) as cur:
            rows = await cur.fetchall()
        return [int(r["user_id"]) for r in rows]

    async def set_blocked(self, user_id: int, blocked: bool = True) -> None:
        await self.conn.execute(
            "UPDATE users SET is_blocked = ? WHERE user_id = ?",
            (1 if blocked else 0, user_id),
        )
        await self.conn.commit()

    # ------------------------------------------------- v3: quotas ----

    async def set_premium(self, user_id: int, premium: bool = True) -> None:
        await self.conn.execute(
            "UPDATE users SET is_premium = ? WHERE user_id = ?",
            (1 if premium else 0, user_id),
        )
        await self.conn.commit()

    async def set_custom_quotas(self, user_id: int, bypass_quota: int | None,
                                shorten_quota: int | None) -> None:
        """Per-user daily limits. ``None`` resets to the global default."""
        await self.conn.execute(
            "UPDATE users SET bypass_quota = ?, shorten_quota = ? "
            "WHERE user_id = ?",
            (bypass_quota, shorten_quota, user_id),
        )
        await self.conn.commit()

    async def count_premium(self) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS c FROM users WHERE is_premium = 1"
        ) as cur:
            row = await cur.fetchone()
        return int(row["c"])

    async def daily_usage_get(self, user_id: int, day: str) -> aiosqlite.Row | None:
        async with self.conn.execute(
            "SELECT * FROM daily_usage WHERE user_id = ? AND day = ?",
            (user_id, day),
        ) as cur:
            return await cur.fetchone()

    async def daily_usage_incr(self, user_id: int, day: str, counter: str,
                               limit: int | None = None) -> bool:
        """Atomically add 1 to ``counter`` for (user_id, day).

        When ``limit`` is given (an int >= 1) the increment is skipped — and
        ``False`` is returned — once the counter would exceed the limit.
        ``limit=None`` means unlimited (always increments).
        """
        if counter not in _DAILY_COUNTERS:
            raise ValueError(f"unknown daily counter: {counter}")
        if limit is None:
            await self.conn.execute(
                f"""INSERT INTO daily_usage (user_id, day, {counter})
                    VALUES (?, ?, 1)
                    ON CONFLICT(user_id, day) DO UPDATE
                    SET {counter} = {counter} + 1""",
                (user_id, day),
            )
            await self.conn.commit()
            return True
        async with self.conn.execute(
            f"""INSERT INTO daily_usage (user_id, day, {counter})
                VALUES (?, ?, 1)
                ON CONFLICT(user_id, day) DO UPDATE
                SET {counter} = {counter} + 1
                WHERE {counter} < ?""",
            (user_id, day, limit),
        ) as cur:
            incremented = cur.rowcount == 1
        await self.conn.commit()
        return incremented

    async def daily_activity(self, days: int = 14) -> list:
        """Aggregated bypass/shorten counts per UTC day (newest last)."""
        days = max(1, min(int(days), 90))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days - 1))
        async with self.conn.execute(
            """SELECT day, SUM(bypass) AS bypass, SUM(shorten) AS shorten
               FROM daily_usage WHERE day >= ?
               GROUP BY day ORDER BY day""",
            (cutoff.strftime("%Y-%m-%d"),),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def list_users(self, search: str = "", order: str = "recent",
                         limit: int = 25, offset: int = 0,
                         day: str | None = None) -> tuple:
        """Users joined with today's usage. Returns (rows, total_count)."""
        order_sql = _USER_ORDERS.get(order, _USER_ORDERS["recent"])
        where, params = "", []
        search = (search or "").strip()
        if search:
            if search.isdigit():
                where = "WHERE u.user_id = ?"
                params = [int(search)]
            else:
                like = f"%{search}%"
                where = "WHERE (u.username LIKE ? OR u.first_name LIKE ?)"
                params = [like, like]

        day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        async with self.conn.execute(
            f"""SELECT u.*, COALESCE(du.bypass, 0)  AS today_bypass,
                       COALESCE(du.shorten, 0) AS today_shorten
                FROM users u
                LEFT JOIN daily_usage du
                    ON du.user_id = u.user_id AND du.day = ?
                {where}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?""",
            [day] + params + [int(limit), int(offset)],
        ) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
        async with self.conn.execute(
            f"SELECT COUNT(*) AS c FROM users u {where}", params
        ) as cur:
            total = int((await cur.fetchone())["c"])
        return rows, total

    async def top_users(self, limit: int = 10) -> list:
        async with self.conn.execute(
            """
            SELECT username, first_name,
                   (bypass_count + shorten_count) AS total
            FROM users
            WHERE is_blocked = 0 AND (bypass_count + shorten_count) > 0
            ORDER BY total DESC, user_id
            LIMIT ?
            """,
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def user_rank(self, user_id: int) -> int:
        """1-based rank by total links handled; 0 when the user is unknown."""
        row = await self.get_user(user_id)
        if row is None:
            return 0
        mine = int(row["bypass_count"]) + int(row["shorten_count"])
        async with self.conn.execute(
            """
            SELECT COUNT(*) + 1 AS rank FROM users
            WHERE is_blocked = 0
              AND (bypass_count + shorten_count) > ?
            """,
            (mine,),
        ) as cur:
            result = await cur.fetchone()
        return int(result["rank"])

    # ---------------------------------------------------------- cache ----

    async def cache_get(self, url: str) -> aiosqlite.Row | None:
        async with self.conn.execute(
            "SELECT * FROM link_cache WHERE original_url = ?", (url,)
        ) as cur:
            return await cur.fetchone()

    async def cache_put(self, url: str, result: str, kind: str = "bypass") -> None:
        await self.conn.execute(
            """
            INSERT INTO link_cache (original_url, result_url, kind, created_at, hits)
            VALUES (?, ?, ?, ?, 0)
            ON CONFLICT(original_url) DO UPDATE SET
                result_url = excluded.result_url,
                kind       = excluded.kind,
                created_at = excluded.created_at
            """,
            (url, result, kind, int(time.time())),
        )
        await self.conn.commit()

    async def cache_touch(self, url: str) -> None:
        await self.conn.execute(
            "UPDATE link_cache SET hits = hits + 1 WHERE original_url = ?", (url,)
        )
        await self.conn.commit()

    async def cache_size(self) -> int:
        async with self.conn.execute("SELECT COUNT(*) AS c FROM link_cache") as cur:
            row = await cur.fetchone()
        return int(row["c"])

    async def cache_purge_expired(self, ttl_seconds: int) -> int:
        """Delete entries older than ttl_seconds. Returns number removed."""
        async with self.conn.execute(
            "DELETE FROM link_cache WHERE created_at + ? <= ?",
            (ttl_seconds, int(time.time())),
        ) as cur:
            removed = cur.rowcount
        await self.conn.commit()
        return max(removed, 0)

    async def cache_clear(self) -> int:
        async with self.conn.execute("DELETE FROM link_cache") as cur:
            removed = cur.rowcount
        await self.conn.commit()
        return max(removed, 0)

    async def cache_list(self, search: str = "", limit: int = 25,
                         offset: int = 0) -> tuple:
        """Newest cache entries first. Returns (rows, total_count)."""
        where, params = "", []
        search = (search or "").strip()
        if search:
            like = f"%{search}%"
            where = "WHERE (original_url LIKE ? OR result_url LIKE ?)"
            params = [like, like]
        async with self.conn.execute(
            f"""SELECT * FROM link_cache {where}
                ORDER BY created_at DESC LIMIT ? OFFSET ?""",
            params + [int(limit), int(offset)],
        ) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
        async with self.conn.execute(
            f"SELECT COUNT(*) AS c FROM link_cache {where}", params
        ) as cur:
            total = int((await cur.fetchone())["c"])
        return rows, total

    async def cache_stats(self) -> dict:
        async with self.conn.execute(
            "SELECT COUNT(*) AS size, COALESCE(SUM(hits), 0) AS hits "
            "FROM link_cache"
        ) as cur:
            row = await cur.fetchone()
        return {"size": int(row["size"]), "hits": int(row["hits"])}

    # ----------------------------------------------- v3: health log ----

    async def health_log_add(self, overall: str, details: str,
                             ts: int | None = None, keep_days: int = 7) -> None:
        now = int(ts or time.time())
        await self.conn.execute(
            "INSERT INTO health_log (ts, overall, details) VALUES (?, ?, ?)",
            (now, overall, details[:500]),
        )
        await self.conn.execute(
            "DELETE FROM health_log WHERE ts < ?",
            (now - keep_days * 86400,),
        )
        await self.conn.commit()

    async def health_log_list(self, limit: int = 20) -> list:
        async with self.conn.execute(
            "SELECT ts, overall, details FROM health_log "
            "ORDER BY ts DESC LIMIT ?",
            (int(limit),),
        ) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------- stats ----

    async def stat_incr(self, key: str, by: int = 1) -> None:
        await self.conn.execute(
            """
            INSERT INTO stats (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = value + excluded.value
            """,
            (key, by),
        )
        await self.conn.commit()

    async def stat_set(self, key: str, value: int) -> None:
        await self.conn.execute(
            """
            INSERT INTO stats (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )
        await self.conn.commit()

    async def stats_all(self) -> dict:
        async with self.conn.execute("SELECT key, value FROM stats") as cur:
            rows = await cur.fetchall()
        return {r["key"]: int(r["value"]) for r in rows}
