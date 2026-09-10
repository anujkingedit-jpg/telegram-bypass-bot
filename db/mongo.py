"""MongoDB storage backend — drop-in alternative to the SQLite store.

Implements the exact same async interface as ``db.database.Database`` so
every service (cache, quotas, users, dashboard, health, stats) works
unchanged. Rows are plain dicts (sqlite uses ``aiosqlite.Row`` — both
support ``row["key"]`` access, which is all the services ever do).

Collections (field names mirror the sqlite columns):

  users       {_id: user_id, username, first_name, lang, is_blocked,
                bypass_count, shorten_count, failed_count, cache_hits,
                joined_at, last_seen, is_premium,
                bypass_quota, shorten_quota}
  link_cache  {_id: original_url, result_url, kind, created_at, hits}
  stats       {_id: key, value}
  daily_usage {_id: "user_id|day", user_id, day, bypass, shorten}
  health_log  {ts, overall, details}

Select with DB_BACKEND=mongodb + MONGODB_URI=mongodb+srv://... (or
mongodb://...). When MONGODB_URI is set, DB_BACKEND defaults to mongodb.
"""

import logging
import time
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

try:  # pragma: no cover - import guard
    from motor.motor_asyncio import AsyncIOMotorClient

    MOTOR_AVAILABLE = True
except Exception as _exc:  # pragma: no cover
    MOTOR_AVAILABLE = False
    _exc_repr = repr(_exc)
    log.error("motor could not be imported: %s", _exc_repr)

_USER_COUNTERS = {"bypass_count", "shorten_count", "failed_count", "cache_hits"}
_DAILY_COUNTERS = {"bypass", "shorten"}
_MAX_LOG_KEEP = 500  # hard cap on health_log documents


class MongoDatabase:
    """Motor-backed storage with SQLite-identical semantics."""

    def __init__(self, uri: str, db_name: str):
        if not MOTOR_AVAILABLE:
            raise RuntimeError(
                "motor is not installed — pip install motor (or switch "
                "DB_BACKEND back to sqlite)"
            )
        self._client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=8000)
        self._db = self._client[db_name or "telegram_bypass_bot"]
        self._users = self._db.users
        self._cache = self._db.link_cache
        self._stats = self._db.stats
        self._usage = self._db.daily_usage
        self._health = self._db.health_log

    async def connect(self) -> None:
        # verify connectivity eagerly so misconfiguration fails at boot
        await self._client.admin.command("ping")
        await self._ensure_indexes()

    async def _ensure_indexes(self) -> None:
        await self._users.create_index("last_seen")
        await self._users.create_index("joined_at")
        await self._cache.create_index("created_at")
        await self._usage.create_index("day")

    async def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------- users ----

    async def upsert_user(self, user_id: int, username: str | None,
                          first_name: str | None) -> None:
        now = int(time.time())
        await self._users.update_one(
            {"_id": user_id},
            {
                "$set": {
                    "username": username, "first_name": first_name,
                    "last_seen": now,
                },
                "$setOnInsert": {
                    "joined_at": now, "lang": None, "is_blocked": 0,
                    "bypass_count": 0, "shorten_count": 0,
                    "failed_count": 0, "cache_hits": 0, "is_premium": 0,
                    "bypass_quota": None, "shorten_quota": None,
                },
            },
            upsert=True,
        )

    async def get_user(self, user_id: int) -> dict | None:
        doc = await self._users.find_one({"_id": user_id})
        return self._user_doc(doc)

    @staticmethod
    def _user_doc(doc: dict | None) -> dict | None:
        """Normalise a Mongo user doc to the sqlite row shape."""
        if doc is None:
            return None
        return {
            "user_id": doc["_id"],
            "username": doc.get("username"),
            "first_name": doc.get("first_name"),
            "lang": doc.get("lang"),
            "is_blocked": int(doc.get("is_blocked") or 0),
            "bypass_count": int(doc.get("bypass_count") or 0),
            "shorten_count": int(doc.get("shorten_count") or 0),
            "failed_count": int(doc.get("failed_count") or 0),
            "cache_hits": int(doc.get("cache_hits") or 0),
            "joined_at": int(doc.get("joined_at") or 0),
            "last_seen": int(doc.get("last_seen") or 0),
            "is_premium": int(doc.get("is_premium") or 0),
            "bypass_quota": doc.get("bypass_quota"),
            "shorten_quota": doc.get("shorten_quota"),
        }

    async def set_lang(self, user_id: int, lang: str) -> None:
        await self._users.update_one(
            {"_id": user_id}, {"$set": {"lang": lang}}
        )

    async def user_incr(self, user_id: int, counter: str, by: int = 1) -> None:
        if counter not in _USER_COUNTERS:
            raise ValueError(f"unknown user counter: {counter}")
        await self._users.update_one(
            {"_id": user_id}, {"$inc": {counter: by}}
        )

    async def count_users(self, blocked: bool = False) -> int:
        return await self._users.count_documents(
            {"is_blocked": 1 if blocked else 0}
        )

    async def all_user_ids(self, active_only: bool = True) -> list:
        query = {"is_blocked": 0} if active_only else {}
        cursor = self._users.find(query, {"_id": 1})
        return [int(d["_id"]) async for d in cursor]

    async def set_blocked(self, user_id: int, blocked: bool = True) -> None:
        await self._users.update_one(
            {"_id": user_id}, {"$set": {"is_blocked": 1 if blocked else 0}}
        )

    # ------------------------------------------------- v3: quotas ----

    async def set_premium(self, user_id: int, premium: bool = True) -> None:
        await self._users.update_one(
            {"_id": user_id}, {"$set": {"is_premium": 1 if premium else 0}}
        )

    async def set_custom_quotas(self, user_id: int, bypass_quota: int | None,
                                shorten_quota: int | None) -> None:
        await self._users.update_one(
            {"_id": user_id},
            {"$set": {"bypass_quota": bypass_quota,
                      "shorten_quota": shorten_quota}},
        )

    async def count_premium(self) -> int:
        return await self._users.count_documents({"is_premium": 1})

    async def daily_usage_get(self, user_id: int, day: str) -> dict | None:
        doc = await self._usage.find_one(
            {"user_id": user_id, "day": day}
        )
        if doc is None:
            return None
        return {"user_id": user_id, "day": day,
                "bypass": int(doc.get("bypass") or 0),
                "shorten": int(doc.get("shorten") or 0)}

    async def daily_usage_incr(self, user_id: int, day: str, counter: str,
                               limit: int | None = None) -> bool:
        """Atomically add 1, respecting ``limit`` when given."""
        if counter not in _DAILY_COUNTERS:
            raise ValueError(f"unknown daily counter: {counter}")
        _id = f"{user_id}|{day}"
        if limit is None:
            await self._usage.update_one(
                {"_id": _id},
                {"$inc": {counter: 1},
                 "$setOnInsert": {"user_id": user_id, "day": day,
                                  "bypass": 0, "shorten": 0}},
                upsert=True,
            )
            return True
        # find_and_modify is the only atomic read-modify-write we need
        doc = await self._usage.find_one_and_update(
            {"_id": _id, counter: {"$lt": limit}},
            {"$inc": {counter: 1}},
            upsert=False,  # only update existing; insert handled below
        )
        if doc is not None:
            return True
        existing = await self._usage.find_one({"_id": _id})
        if existing is not None:
            return False  # exists but at/over limit
        try:
            await self._usage.insert_one(
                {"_id": _id, "user_id": user_id, "day": day,
                 "bypass": 1 if counter == "bypass" else 0,
                 "shorten": 1 if counter == "shorten" else 0}
            )
            return True
        except Exception:  # noqa: BLE001 - raced with a concurrent insert
            return False

    async def daily_activity(self, days: int = 14) -> list:
        days = max(1, min(int(days), 90))
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        pipeline = [
            {"$match": {"day": {"$gte": cutoff}}},
            {"$group": {"_id": "$day",
                        "bypass": {"$sum": "$bypass"},
                        "shorten": {"$sum": "$shorten"}}},
            {"$sort": {"_id": 1}},
        ]
        rows = []
        async for doc in self._usage.aggregate(pipeline):
            rows.append({"day": doc["_id"],
                         "bypass": int(doc["bypass"] or 0),
                         "shorten": int(doc["shorten"] or 0)})
        return rows

    async def list_users(self, search: str = "", order: str = "recent",
                         limit: int = 25, offset: int = 0,
                         day: str | None = None) -> tuple:
        query: dict = {}
        search = (search or "").strip()
        if search:
            if search.isdigit():
                query = {"_id": int(search)}
            else:
                rx = {"$regex": re_escape(search), "$options": "i"}
                query = {"$or": [{"username": rx}, {"first_name": rx}]}

        sort_spec = {
            "recent": [("last_seen", -1)],
            "new": [("joined_at", -1)],
            "active": None,  # computed below (aggregate)
        }[order if order in ("recent", "new", "active") else "recent"]

        day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")

        if sort_spec is None:  # "active": order by total counters
            pipeline = [
                {"$match": query} if query else {"$match": {}},
                {"$addFields": {"_total": {"$add": [
                    {"$ifNull": ["$bypass_count", 0]},
                    {"$ifNull": ["$shorten_count", 0]}]}}},
                {"$sort": {"_total": -1, "_id": 1}},
                {"$facet": {
                    "rows": [{"$skip": int(offset)}, {"$limit": int(limit)}],
                    "total": [{"$count": "n"}],
                }},
            ]
            facet = {}
            async for doc in self._users.aggregate(pipeline):
                facet = doc
                break
            docs = facet.get("rows", [])
            total = (facet.get("total") or [{}])[0].get("n", 0)
        else:
            cursor = (self._users.find(query)
                      .sort(sort_spec)
                      .skip(int(offset)).limit(int(limit)))
            docs = [d async for d in cursor]
            total = await self._users.count_documents(query)

        rows = []
        for doc in docs:
            row = self._user_doc(doc)
            usage = await self.daily_usage_get(row["user_id"], day)
            row["today_bypass"] = usage["bypass"] if usage else 0
            row["today_shorten"] = usage["shorten"] if usage else 0
            rows.append(row)
        return rows, int(total)

    async def top_users(self, limit: int = 10) -> list:
        pipeline = [
            {"$match": {"is_blocked": 0}},
            {"$addFields": {"_total": {"$add": [
                {"$ifNull": ["$bypass_count", 0]},
                {"$ifNull": ["$shorten_count", 0]}]}}},
            {"$match": {"_total": {"$gt": 0}}},
            {"$sort": {"_total": -1, "_id": 1}},
            {"$limit": int(limit)},
        ]
        rows = []
        async for doc in self._users.aggregate(pipeline):
            rows.append({
                "username": doc.get("username"),
                "first_name": doc.get("first_name"),
                "total": int(doc["_total"]),
            })
        return rows

    async def user_rank(self, user_id: int) -> int:
        row = await self.get_user(user_id)
        if row is None:
            return 0
        mine = row["bypass_count"] + row["shorten_count"]
        pipeline = [
            {"$match": {"is_blocked": 0}},
            {"$addFields": {"_total": {"$add": [
                {"$ifNull": ["$bypass_count", 0]},
                {"$ifNull": ["$shorten_count", 0]}]}}},
            {"$match": {"_total": {"$gt": mine}}},
            {"$count": "n"},
        ]
        count = 0
        async for doc in self._users.aggregate(pipeline):
            count = int(doc.get("n") or 0)
            break
        return count + 1

    # ---------------------------------------------------------- cache ----

    async def cache_get(self, url: str) -> dict | None:
        doc = await self._cache.find_one({"_id": url})
        if doc is None:
            return None
        return {"original_url": doc["_id"],
                "result_url": doc.get("result_url"),
                "kind": doc.get("kind") or "bypass",
                "created_at": int(doc.get("created_at") or 0),
                "hits": int(doc.get("hits") or 0)}

    async def cache_put(self, url: str, result: str,
                        kind: str = "bypass") -> None:
        await self._cache.update_one(
            {"_id": url},
            {"$set": {"result_url": result, "kind": kind,
                      "created_at": int(time.time())},
             "$setOnInsert": {"hits": 0}},
            upsert=True,
        )

    async def cache_touch(self, url: str) -> None:
        await self._cache.update_one({"_id": url}, {"$inc": {"hits": 1}})

    async def cache_size(self) -> int:
        return await self._cache.count_documents({})

    async def cache_purge_expired(self, ttl_seconds: int) -> int:
        cutoff = int(time.time()) - int(ttl_seconds)
        result = await self._cache.delete_many(
            {"created_at": {"$lte": cutoff}}
        )
        return int(result.deleted_count)

    async def cache_clear(self) -> int:
        result = await self._cache.delete_many({})
        return int(result.deleted_count)

    async def cache_list(self, search: str = "", limit: int = 25,
                         offset: int = 0) -> tuple:
        query: dict = {}
        search = (search or "").strip()
        if search:
            rx = {"$regex": re_escape(search), "$options": "i"}
            query = {"$or": [{"_id": rx}, {"result_url": rx}]}
        cursor = (self._cache.find(query)
                  .sort("created_at", -1)
                  .skip(int(offset)).limit(int(limit)))
        rows = [{
            "original_url": doc["_id"],
            "result_url": doc.get("result_url"),
            "kind": doc.get("kind") or "bypass",
            "created_at": int(doc.get("created_at") or 0),
            "hits": int(doc.get("hits") or 0),
        } async for doc in cursor]
        total = await self._cache.count_documents(query)
        return rows, int(total)

    async def cache_stats(self) -> dict:
        pipeline = [{"$group": {"_id": None,
                                "size": {"$sum": 1},
                                "hits": {"$sum": {"$ifNull": ["$hits", 0]}}}}]
        async for doc in self._cache.aggregate(pipeline):
            return {"size": int(doc["size"]), "hits": int(doc["hits"])}
        return {"size": 0, "hits": 0}

    # ----------------------------------------------- v3: health log ----

    async def health_log_add(self, overall: str, details: str,
                             ts: int | None = None, keep_days: int = 7) -> None:
        now = int(ts or time.time())
        await self._health.insert_one(
            {"ts": now, "overall": overall, "details": (details or "")[:500]}
        )
        # prune both by age and by document count (capped-ish)
        await self._health.delete_many({"ts": {"$lt": now - keep_days * 86400}})
        excess = await self._health.count_documents({})
        if excess > _MAX_LOG_KEEP:
            cutoff_doc = await self._health.find_one(
                {}, sort=[("ts", -1)], skip=_MAX_LOG_KEEP - 1
            )
            if cutoff_doc:
                await self._health.delete_many(
                    {"ts": {"$lt": cutoff_doc["ts"]}}
                )

    async def health_log_list(self, limit: int = 20) -> list:
        cursor = (self._health.find({}, {"_id": 0})
                  .sort("ts", -1).limit(int(limit)))
        return [{"ts": int(d.get("ts") or 0),
                 "overall": d.get("overall") or "unknown",
                 "details": d.get("details") or ""} async for d in cursor]

    # ---------------------------------------------------------- stats ----

    async def stat_incr(self, key: str, by: int = 1) -> None:
        await self._stats.update_one(
            {"_id": key}, {"$inc": {"value": by}}, upsert=True
        )

    async def stat_set(self, key: str, value: int) -> None:
        await self._stats.update_one(
            {"_id": key}, {"$set": {"value": int(value)}}, upsert=True
        )

    async def stats_all(self) -> dict:
        return {d["_id"]: int(d.get("value") or 0)
                async for d in self._stats.find({})}


def re_escape(text: str) -> str:
    """$regex needs a regex; escape the search term to stay literal."""
    import re as _re
    return _re.escape(text)
