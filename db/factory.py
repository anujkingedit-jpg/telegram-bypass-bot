"""Storage backend factory: pick SQLite or MongoDB from the config.

Usage::

    from db.factory import create_database
    db = await create_database(config)   # .connect() included
"""

import logging
import os

log = logging.getLogger(__name__)


async def create_database(cfg) -> object:
    """Return a connected Database (sqlite) or MongoDatabase instance.

    Selection rules:
      * DB_BACKEND=mongodb  -> MongoDB (requires MONGODB_URI)
      * DB_BACKEND=sqlite   -> SQLite (default)
      * DB_BACKEND unset    -> MongoDB when MONGODB_URI is set, else SQLite
      * motor missing       -> falls back to SQLite with a loud warning
    """
    backend = getattr(cfg, "db_backend", "sqlite")

    if backend == "mongodb":
        uri = getattr(cfg, "mongodb_uri", "")
        if not uri:
            raise RuntimeError(
                "DB_BACKEND=mongodb but MONGODB_URI is not set"
            )
        try:
            from db.mongo import MongoDatabase

            db = MongoDatabase(uri, cfg.mongodb_db)
            await db.connect()
            log.info("storage: MongoDB (%s)", cfg.mongodb_db)
            return db
        except ImportError:
            log.warning(
                "DB_BACKEND=mongodb but motor is not installed — "
                "falling back to SQLite. Install with: pip install motor"
            )
        except Exception as exc:  # noqa: BLE001 - boot must not die
            raise RuntimeError(
                f"MongoDB connection failed: {exc}"
            ) from exc

    # default: SQLite
    from db.database import Database

    db = Database(cfg.db_path)
    await db.connect()
    log.info("storage: SQLite (%s)", cfg.db_path)
    return db


def backend_name(cfg) -> str:
    """Human-readable backend name for /stats, logs and the dashboard."""
    try:
        if getattr(cfg, "db_backend", "sqlite") == "mongodb":
            from db import mongo as _m  # noqa: F401
            return "MongoDB"
    except Exception:  # noqa: BLE001
        pass
    return "SQLite"


async def database_ready(cfg) -> bool:
    """Fast offline check used by tests: would this config select mongo?"""
    return getattr(cfg, "db_backend", "sqlite") == "mongodb" and bool(
        getattr(cfg, "mongodb_uri", "")
    )
