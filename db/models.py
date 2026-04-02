"""Data access layer — all DB reads and writes go through here."""

import json
from dataclasses import dataclass
from typing import Any

import structlog

from db.database import get_db

log = structlog.get_logger()


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


async def get_config(key: str, default: str = "") -> str:
    """Get a config value by key."""
    async with get_db() as db:
        async with db.execute("SELECT value FROM config WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else default


async def set_config(key: str, value: str) -> None:
    """Set a config value."""
    async with get_db() as db:
        await db.execute(
            "INSERT INTO config (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------


@dataclass
class Rule:
    """Represents a single transformation rule."""

    id: int
    type: str
    params: dict[str, Any]
    position: int
    enabled: bool
    created_at: str
    description: str


def _row_to_rule(row: tuple) -> Rule:
    return Rule(
        id=row[0],
        type=row[1],
        params=json.loads(row[2]),
        position=row[3],
        enabled=bool(row[4]),
        created_at=row[5],
        description=row[6],
    )


async def get_rules(enabled_only: bool = False) -> list[Rule]:
    """Return all rules ordered by position."""
    sql = "SELECT id, type, params, position, enabled, created_at, description FROM rules"
    if enabled_only:
        sql += " WHERE enabled = 1"
    sql += " ORDER BY position ASC"
    async with get_db() as db:
        async with db.execute(sql) as cur:
            rows = await cur.fetchall()
            return [_row_to_rule(r) for r in rows]


async def add_rule(rule_type: str, params: dict, description: str) -> int:
    """Add a new rule and return its ID."""
    async with get_db() as db:
        async with db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM rules") as cur:
            row = await cur.fetchone()
            next_pos = row[0]
        async with db.execute(
            "INSERT INTO rules (type, params, position, description) VALUES (?, ?, ?, ?)",
            (rule_type, json.dumps(params), next_pos, description),
        ) as cur:
            rule_id = cur.lastrowid
        await db.commit()
    log.info("rule_added", rule_id=rule_id, type=rule_type)
    return rule_id


async def delete_rule(rule_id: int) -> bool:
    """Delete a rule by ID. Returns True if deleted."""
    async with get_db() as db:
        async with db.execute("DELETE FROM rules WHERE id = ?", (rule_id,)) as cur:
            deleted = cur.rowcount > 0
        await db.commit()
    return deleted


async def set_rule_enabled(rule_id: int, enabled: bool) -> bool:
    """Enable or disable a rule. Returns True if found."""
    async with get_db() as db:
        async with db.execute(
            "UPDATE rules SET enabled = ? WHERE id = ?", (int(enabled), rule_id)
        ) as cur:
            found = cur.rowcount > 0
        await db.commit()
    return found


async def reorder_rule(rule_id: int, new_position: int) -> bool:
    """Move a rule to a new position. Returns True if found."""
    async with get_db() as db:
        async with db.execute(
            "UPDATE rules SET position = ? WHERE id = ?", (new_position, rule_id)
        ) as cur:
            found = cur.rowcount > 0
        await db.commit()
    return found


# ---------------------------------------------------------------------------
# Feed log
# ---------------------------------------------------------------------------


@dataclass
class FeedLogEntry:
    """Represents one feed processing run."""

    id: int
    timestamp: str
    product_count_in: int
    product_count_out: int
    rules_applied: int
    errors: list[str]
    duration_ms: int


async def add_feed_log(
    product_count_in: int,
    product_count_out: int,
    rules_applied: int,
    errors: list[str],
    duration_ms: int,
) -> None:
    """Write a feed processing log entry."""
    async with get_db() as db:
        await db.execute(
            "INSERT INTO feed_log "
            "(product_count_in, product_count_out, rules_applied, errors, duration_ms) "
            "VALUES (?, ?, ?, ?, ?)",
            (product_count_in, product_count_out, rules_applied, json.dumps(errors), duration_ms),
        )
        await db.commit()


async def get_feed_log(limit: int = 10) -> list[FeedLogEntry]:
    """Return the most recent feed log entries."""
    async with get_db() as db:
        async with db.execute(
            "SELECT id, timestamp, product_count_in, product_count_out, "
            "rules_applied, errors, duration_ms FROM feed_log "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
            return [
                FeedLogEntry(
                    id=r[0],
                    timestamp=r[1],
                    product_count_in=r[2],
                    product_count_out=r[3],
                    rules_applied=r[4],
                    errors=json.loads(r[5]),
                    duration_ms=r[6],
                )
                for r in rows
            ]
