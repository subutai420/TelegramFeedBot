"""SQLite connection and migrations."""

import aiosqlite
import structlog

import config

log = structlog.get_logger()

MIGRATIONS = [
    """
    CREATE TABLE IF NOT EXISTS config (
        key   TEXT PRIMARY KEY,
        value TEXT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS rules (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        type        TEXT    NOT NULL,
        params      TEXT    NOT NULL DEFAULT '{}',
        position    INTEGER NOT NULL DEFAULT 0,
        enabled     INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        description TEXT    NOT NULL DEFAULT ''
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS feed_log (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp          TEXT    NOT NULL DEFAULT (datetime('now')),
        product_count_in   INTEGER NOT NULL DEFAULT 0,
        product_count_out  INTEGER NOT NULL DEFAULT 0,
        rules_applied      INTEGER NOT NULL DEFAULT 0,
        errors             TEXT    NOT NULL DEFAULT '[]',
        duration_ms        INTEGER NOT NULL DEFAULT 0
    );
    """,
]


async def init_db() -> None:
    """Initialize the database and run all migrations."""
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(config.DB_PATH) as db:
        for sql in MIGRATIONS:
            await db.execute(sql)
        await db.commit()
    log.info("db_initialized", path=str(config.DB_PATH))


def get_db() -> aiosqlite.Connection:
    """Return a new database connection (use as async context manager)."""
    return aiosqlite.connect(config.DB_PATH)
