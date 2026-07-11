"""Local SQLite store for full Strava activity history.

Connections are short-lived (opened and closed per call) since sync runs on a
background thread while the UI reads on the main thread, and sqlite3
connections aren't safe to share across threads.
"""
import json
import sqlite3
from datetime import date as Date, datetime
from typing import Optional

from app import config as config_module

DB_FILE = config_module.CONFIG_DIR / "activities.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS activities (
    id INTEGER PRIMARY KEY,
    name TEXT,
    type TEXT NOT NULL,
    sport_type TEXT,
    distance REAL NOT NULL DEFAULT 0,
    moving_time INTEGER NOT NULL DEFAULT 0,
    elapsed_time INTEGER NOT NULL DEFAULT 0,
    total_elevation_gain REAL NOT NULL DEFAULT 0,
    average_heartrate REAL,
    max_heartrate REAL,
    average_speed REAL,
    start_date TEXT NOT NULL,
    start_date_local TEXT NOT NULL,
    timezone TEXT,
    achievement_count INTEGER,
    kudos_count INTEGER,
    trainer INTEGER,
    manual INTEGER,
    raw_json TEXT,
    synced_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activities_start_date_local ON activities(start_date_local);
CREATE INDEX IF NOT EXISTS idx_activities_type ON activities(type);

CREATE TABLE IF NOT EXISTS sync_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

_COLUMNS = [
    "id", "name", "type", "sport_type", "distance", "moving_time", "elapsed_time",
    "total_elevation_gain", "average_heartrate", "max_heartrate", "average_speed",
    "start_date", "start_date_local", "timezone", "achievement_count", "kudos_count",
    "trainer", "manual", "raw_json", "synced_at",
]


def _connect() -> sqlite3.Connection:
    config_module.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def _row_from_activity(activity: dict, synced_at: str) -> tuple:
    return (
        activity["id"],
        activity.get("name"),
        activity.get("type", ""),
        activity.get("sport_type"),
        activity.get("distance", 0) or 0,
        activity.get("moving_time", 0) or 0,
        activity.get("elapsed_time", 0) or 0,
        activity.get("total_elevation_gain", 0) or 0,
        activity.get("average_heartrate"),
        activity.get("max_heartrate"),
        activity.get("average_speed"),
        activity.get("start_date", ""),
        activity.get("start_date_local", ""),
        activity.get("timezone"),
        activity.get("achievement_count"),
        activity.get("kudos_count"),
        1 if activity.get("trainer") else 0,
        1 if activity.get("manual") else 0,
        json.dumps(activity),
        synced_at,
    )


def upsert_activities(activities: list[dict]) -> int:
    if not activities:
        return 0
    synced_at = datetime.utcnow().isoformat()
    rows = [_row_from_activity(a, synced_at) for a in activities]
    placeholders = ", ".join("?" for _ in _COLUMNS)
    update_clause = ", ".join(f"{c}=excluded.{c}" for c in _COLUMNS if c != "id")
    sql = (
        f"INSERT INTO activities ({', '.join(_COLUMNS)}) VALUES ({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {update_clause}"
    )
    with _connect() as conn:
        conn.executemany(sql, rows)
    return len(rows)


def get_last_sync_at() -> Optional[datetime]:
    with _connect() as conn:
        row = conn.execute("SELECT value FROM sync_meta WHERE key='last_sync_at'").fetchone()
    return datetime.fromisoformat(row["value"]) if row else None


def set_last_sync_at(ts: datetime) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO sync_meta (key, value) VALUES ('last_sync_at', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (ts.isoformat(),),
        )


def get_all_activities(start: Optional[Date] = None, end: Optional[Date] = None) -> list[dict]:
    query = "SELECT * FROM activities"
    clauses = []
    params: list = []
    if start is not None:
        clauses.append("start_date_local >= ?")
        params.append(start.isoformat())
    if end is not None:
        clauses.append("start_date_local <= ?")
        params.append(end.isoformat() + "T23:59:59")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY start_date_local ASC"
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def count_activities() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM activities").fetchone()
    return row["c"]


def clear_all() -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM activities")
        conn.execute("DELETE FROM sync_meta")
