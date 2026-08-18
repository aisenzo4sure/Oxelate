# ╔══════════════════════════════════════════════════════════════╗
# ║                    OXELATE DISCORD BOT                       ║
# ║          Original Developer & Sole Owner: Aisenzo4sure       ║
# ║                                                              ║
# ║  Copyright (c) 2025 Aisenzo4sure — All Rights Reserved       ║
# ║  Unauthorized copying, redistribution, or reuse of this      ║
# ║  source code, in whole or in part, is strictly prohibited.   ║
# ║                                                              ║
# ║  GitHub: https://github.com/Aisenzo4sure                     ║
# ╚══════════════════════════════════════════════════════════════╝

"""Persistent storage for Oxelate's unified AntiNuke system.

The old bot stored owners and a single global whitelist inside ``guild_config``.
This module keeps those records compatible while adding normalized settings,
category-scoped whitelist entries, and incident history. Every write is a
short SQLite transaction so a process restart cannot leave AntiNuke half-on.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


DB_PATH = Path(__file__).resolve().parent.parent / "database" / "antinuke.db"

ALL_MODULE_COLUMNS = (
    "antiban",
    "antibot",
    "antichannel",
    "antiemoji",
    "antiguild",
    "antikick",
    "antiping",
    "antiprune",
    "antirole",
    "antiweb",
    "antimember",
)

WHITELIST_CATEGORIES = (
    "moderation",
    "bots",
    "channels",
    "roles",
    "member_roles",
    "webhooks",
    "assets",
    "server",
    "automod",
    "events",
    "integrations",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=10000")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def init_antinuke_store() -> None:
    """Create the v3 schema and migrate legacy whitelist data safely."""
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS antinuke_settings (
                guild_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                punishment TEXT NOT NULL DEFAULT 'Ban',
                auto_recovery INTEGER NOT NULL DEFAULT 1,
                log_channel_id INTEGER,
                setup_complete INTEGER NOT NULL DEFAULT 0,
                enabled_by INTEGER,
                enabled_at TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS antinuke_whitelist (
                guild_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                added_by INTEGER,
                created_at TEXT NOT NULL,
                PRIMARY KEY (guild_id, target_id, category)
            );

            CREATE INDEX IF NOT EXISTS idx_antinuke_whitelist_target
            ON antinuke_whitelist (guild_id, target_id);

            CREATE TABLE IF NOT EXISTS antinuke_incidents (
                incident_id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                event_name TEXT NOT NULL,
                executor_id INTEGER,
                target_id INTEGER,
                trusted INTEGER NOT NULL DEFAULT 0,
                mass_action INTEGER NOT NULL DEFAULT 0,
                punishment TEXT,
                punishment_result TEXT,
                recovery_result TEXT,
                details TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_antinuke_incidents_guild_time
            ON antinuke_incidents (guild_id, created_at);

            CREATE TABLE IF NOT EXISTS antinuke_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        settings_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(antinuke_settings)")
        }
        if "setup_complete" not in settings_columns:
            connection.execute(
                "ALTER TABLE antinuke_settings ADD COLUMN setup_complete INTEGER NOT NULL DEFAULT 0"
            )

        # Mirror existing status/punishment without deleting the legacy rows.
        if _table_exists(connection, "antinuke_status"):
            rows = connection.execute(
                "SELECT guild_id, status FROM antinuke_status"
            ).fetchall()
            for row in rows:
                punishment = _legacy_punishment(connection, row["guild_id"])
                connection.execute(
                    """
                    INSERT OR IGNORE INTO antinuke_settings
                    (guild_id, enabled, punishment, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        int(row["guild_id"]),
                        1 if str(row["status"]).lower() == "on" else 0,
                        punishment,
                        _now(),
                    ),
                )

        # A legacy whitelist meant trust for every AntiNuke event.
        if _table_exists(connection, "guild_config"):
            for row in connection.execute(
                "SELECT guild_id, whitelisted FROM guild_config"
            ).fetchall():
                try:
                    targets = json.loads(row["whitelisted"] or "[]")
                except (TypeError, json.JSONDecodeError):
                    targets = []
                for target_id in targets:
                    try:
                        target = int(target_id)
                    except (TypeError, ValueError):
                        continue
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO antinuke_whitelist
                        (guild_id, target_id, category, added_by, created_at)
                        VALUES (?, ?, 'all', NULL, ?)
                        """,
                        (int(row["guild_id"]), target, _now()),
                    )

        connection.execute(
            "INSERT OR REPLACE INTO antinuke_meta (key, value) VALUES ('schema', '3')"
        )


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def _legacy_punishment(connection: sqlite3.Connection, guild_id: object) -> str:
    if not _table_exists(connection, "guild_config"):
        return "Ban"
    row = connection.execute(
        "SELECT punishment FROM guild_config WHERE guild_id=?", (str(guild_id),)
    ).fetchone()
    value = str(row[0]).title() if row and row[0] else "Ban"
    return value if value in {"Ban", "Kick", "Strip"} else "Ban"


def ensure_guild(guild_id: int) -> None:
    now = _now()
    with _connect() as connection:
        punishment = _legacy_punishment(connection, str(guild_id))
        connection.execute(
            """
            INSERT OR IGNORE INTO antinuke_settings
            (guild_id, enabled, punishment, updated_at)
            VALUES (?, 0, ?, ?)
            """,
            (guild_id, punishment, now),
        )
        connection.execute(
            "INSERT OR IGNORE INTO antinuke_status (guild_id, status) VALUES (?, 'off')",
            (str(guild_id),),
        )
        connection.execute(
            "INSERT OR IGNORE INTO guild_config (guild_id) VALUES (?)",
            (str(guild_id),),
        )
        connection.execute(
            "INSERT OR IGNORE INTO antinuke_modules (guild_id) VALUES (?)",
            (str(guild_id),),
        )


def get_settings(guild_id: int) -> dict:
    ensure_guild(guild_id)
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM antinuke_settings WHERE guild_id=?", (guild_id,)
        ).fetchone()
        return dict(row) if row else {}


def set_enabled(guild_id: int, enabled: bool, actor_id: int | None = None) -> None:
    """Atomically toggle the master switch and all legacy module flags."""
    ensure_guild(guild_id)
    now = _now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            UPDATE antinuke_settings
            SET enabled=?, enabled_by=COALESCE(?, enabled_by),
                setup_complete=CASE WHEN ?=1 THEN 1 ELSE setup_complete END,
                enabled_at=CASE WHEN ?=1 THEN ? ELSE enabled_at END,
                updated_at=?
            WHERE guild_id=?
            """,
            (
                1 if enabled else 0,
                actor_id,
                1 if enabled else 0,
                1 if enabled else 0,
                now,
                now,
                guild_id,
            ),
        )
        connection.execute(
            "INSERT OR REPLACE INTO antinuke_status (guild_id, status) VALUES (?, ?)",
            (str(guild_id), "on" if enabled else "off"),
        )
        if enabled:
            assignments = ", ".join(f"{column}='on'" for column in ALL_MODULE_COLUMNS)
            connection.execute(
                f"UPDATE antinuke_modules SET {assignments} WHERE guild_id=?",
                (str(guild_id),),
            )


def is_enabled(guild_id: int) -> bool:
    return bool(get_settings(guild_id).get("enabled"))


def set_log_channel(guild_id: int, channel_id: int | None) -> None:
    ensure_guild(guild_id)
    with _connect() as connection:
        connection.execute(
            "UPDATE antinuke_settings SET log_channel_id=?, updated_at=? WHERE guild_id=?",
            (channel_id, _now(), guild_id),
        )


def set_punishment(guild_id: int, punishment: str) -> str:
    value = punishment.title()
    if value not in {"Ban", "Kick", "Strip"}:
        raise ValueError("punishment must be Ban, Kick, or Strip")
    ensure_guild(guild_id)
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE antinuke_settings SET punishment=?, updated_at=? WHERE guild_id=?",
            (value, _now(), guild_id),
        )
        connection.execute(
            "UPDATE guild_config SET punishment=? WHERE guild_id=?",
            (value, str(guild_id)),
        )
    return value


def add_whitelist(
    guild_id: int,
    target_id: int,
    categories: Iterable[str],
    added_by: int | None,
) -> list[str]:
    requested = {str(category).lower() for category in categories}
    if "all" in requested:
        requested = {"all"}
    invalid = requested.difference(WHITELIST_CATEGORIES).difference({"all"})
    if invalid:
        raise ValueError(f"unknown whitelist categories: {', '.join(sorted(invalid))}")
    if not requested:
        raise ValueError("at least one whitelist category is required")

    ensure_guild(guild_id)
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if "all" in requested:
            connection.execute(
                "DELETE FROM antinuke_whitelist WHERE guild_id=? AND target_id=?",
                (guild_id, target_id),
            )
        elif connection.execute(
            """
            SELECT 1 FROM antinuke_whitelist
            WHERE guild_id=? AND target_id=? AND category='all'
            """,
            (guild_id, target_id),
        ).fetchone():
            return ["all"]

        for category in requested:
            connection.execute(
                """
                INSERT OR REPLACE INTO antinuke_whitelist
                (guild_id, target_id, category, added_by, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (guild_id, target_id, category, added_by, _now()),
            )
        _sync_legacy_global_whitelist(connection, guild_id)
    return get_whitelist_categories(guild_id, target_id)


def remove_whitelist(guild_id: int, target_id: int) -> bool:
    ensure_guild(guild_id)
    with _connect() as connection:
        cursor = connection.execute(
            "DELETE FROM antinuke_whitelist WHERE guild_id=? AND target_id=?",
            (guild_id, target_id),
        )
        removed = cursor.rowcount > 0
        _sync_legacy_global_whitelist(connection, guild_id)
        return removed


def clear_whitelist(guild_id: int) -> int:
    ensure_guild(guild_id)
    with _connect() as connection:
        cursor = connection.execute(
            "DELETE FROM antinuke_whitelist WHERE guild_id=?", (guild_id,)
        )
        _sync_legacy_global_whitelist(connection, guild_id)
        return max(cursor.rowcount, 0)


def get_whitelist_categories(guild_id: int, target_id: int) -> list[str]:
    ensure_guild(guild_id)
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT category FROM antinuke_whitelist
            WHERE guild_id=? AND target_id=? ORDER BY category
            """,
            (guild_id, target_id),
        ).fetchall()
        return [str(row["category"]) for row in rows]


def is_whitelisted(guild_id: int, target_id: int, category: str) -> bool:
    ensure_guild(guild_id)
    with _connect() as connection:
        return connection.execute(
            """
            SELECT 1 FROM antinuke_whitelist
            WHERE guild_id=? AND target_id=? AND category IN ('all', ?)
            LIMIT 1
            """,
            (guild_id, target_id, category),
        ).fetchone() is not None


def list_whitelist(guild_id: int) -> list[dict]:
    ensure_guild(guild_id)
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT target_id, GROUP_CONCAT(category, ',') AS categories,
                   MIN(created_at) AS created_at
            FROM antinuke_whitelist
            WHERE guild_id=?
            GROUP BY target_id
            ORDER BY created_at
            """,
            (guild_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def _sync_legacy_global_whitelist(
    connection: sqlite3.Connection, guild_id: int
) -> None:
    rows = connection.execute(
        """
        SELECT target_id FROM antinuke_whitelist
        WHERE guild_id=? AND category='all' ORDER BY target_id
        """,
        (guild_id,),
    ).fetchall()
    values = [str(row["target_id"]) for row in rows]
    connection.execute(
        "UPDATE guild_config SET whitelisted=? WHERE guild_id=?",
        (json.dumps(values), str(guild_id)),
    )


def record_incident(
    *,
    guild_id: int,
    event_name: str,
    executor_id: int | None,
    target_id: int | None,
    authorized: bool,
    punishment: str | None,
    punishment_result: str,
    recovery_result: str,
    details: str = "",
) -> int:
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO antinuke_incidents
            (guild_id, event_name, executor_id, target_id, trusted, mass_action,
             punishment, punishment_result, recovery_result, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                event_name,
                executor_id,
                target_id,
                1 if authorized else 0,
                0,
                punishment,
                punishment_result,
                recovery_result,
                details[:1000],
                _now(),
            ),
        )
        return int(cursor.lastrowid)
