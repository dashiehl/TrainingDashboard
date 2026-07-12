"""Local SQLite store for Garmin activity history and Hevy workout history.

Connections are short-lived (opened and closed per call) since sync runs on a
background thread while the UI reads on the main thread, and sqlite3
connections aren't safe to share across threads.

Garmin and Hevy data live in separate tables since their schemas differ
(cardio metrics vs. sets/reps/weight) -- see app.garmin_client / app.hevy_client.
"""
import json
import sqlite3
from datetime import date as Date, datetime
from typing import Optional

from app import config as config_module

DB_FILE = config_module.CONFIG_DIR / "activities.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS garmin_activities (
    id INTEGER PRIMARY KEY,
    name TEXT,
    type_key TEXT NOT NULL,
    distance REAL NOT NULL DEFAULT 0,
    duration INTEGER NOT NULL DEFAULT 0,
    elevation_gain REAL NOT NULL DEFAULT 0,
    avg_hr REAL,
    max_hr REAL,
    calories REAL,
    start_time_local TEXT NOT NULL,
    raw_json TEXT,
    synced_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_garmin_start_time ON garmin_activities(start_time_local);
CREATE INDEX IF NOT EXISTS idx_garmin_type_key ON garmin_activities(type_key);

CREATE TABLE IF NOT EXISTS hevy_workouts (
    id TEXT PRIMARY KEY,
    title TEXT,
    start_time TEXT NOT NULL,
    end_time TEXT,
    raw_json TEXT,
    synced_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hevy_start_time ON hevy_workouts(start_time);

CREATE TABLE IF NOT EXISTS hevy_sets (
    workout_id TEXT NOT NULL,
    set_index INTEGER NOT NULL,
    exercise_name TEXT NOT NULL,
    weight_kg REAL,
    reps INTEGER,
    rpe REAL,
    PRIMARY KEY (workout_id, set_index, exercise_name)
);
CREATE INDEX IF NOT EXISTS idx_hevy_sets_exercise ON hevy_sets(exercise_name);

CREATE TABLE IF NOT EXISTS sync_meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

_GARMIN_COLUMNS = [
    "id", "name", "type_key", "distance", "duration", "elevation_gain",
    "avg_hr", "max_hr", "calories", "start_time_local", "raw_json", "synced_at",
]


def _connect() -> sqlite3.Connection:
    config_module.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def _meta_get(key: str) -> Optional[str]:
    with _connect() as conn:
        row = conn.execute("SELECT value FROM sync_meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def _meta_set(key: str, value: str) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO sync_meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


# ---- Garmin ----

def _garmin_row(activity: dict, synced_at: str) -> tuple:
    return (
        activity["id"],
        activity.get("name"),
        activity.get("type_key", ""),
        activity.get("distance", 0) or 0,
        activity.get("duration", 0) or 0,
        activity.get("elevation_gain", 0) or 0,
        activity.get("avg_hr"),
        activity.get("max_hr"),
        activity.get("calories"),
        activity.get("start_time_local", ""),
        json.dumps(activity.get("raw", activity)),
        synced_at,
    )


def upsert_garmin_activities(activities: list[dict]) -> int:
    if not activities:
        return 0
    synced_at = datetime.utcnow().isoformat()
    rows = [_garmin_row(a, synced_at) for a in activities]
    placeholders = ", ".join("?" for _ in _GARMIN_COLUMNS)
    update_clause = ", ".join(f"{c}=excluded.{c}" for c in _GARMIN_COLUMNS if c != "id")
    sql = (
        f"INSERT INTO garmin_activities ({', '.join(_GARMIN_COLUMNS)}) VALUES ({placeholders}) "
        f"ON CONFLICT(id) DO UPDATE SET {update_clause}"
    )
    with _connect() as conn:
        conn.executemany(sql, rows)
    return len(rows)


def get_all_garmin_activities(start: Optional[Date] = None, end: Optional[Date] = None) -> list[dict]:
    query = "SELECT * FROM garmin_activities"
    clauses, params = [], []
    if start is not None:
        clauses.append("start_time_local >= ?")
        params.append(start.isoformat())
    if end is not None:
        clauses.append("start_time_local <= ?")
        params.append(end.isoformat() + "T23:59:59")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY start_time_local ASC"
    with _connect() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def count_garmin_activities() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM garmin_activities").fetchone()
    return row["c"]


def get_garmin_last_sync_at() -> Optional[datetime]:
    value = _meta_get("garmin_last_sync_at")
    return datetime.fromisoformat(value) if value else None


def set_garmin_last_sync_at(ts: datetime) -> None:
    _meta_set("garmin_last_sync_at", ts.isoformat())


def clear_garmin_activities() -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM garmin_activities")
        conn.execute("DELETE FROM sync_meta WHERE key='garmin_last_sync_at'")


# ---- Hevy ----

def upsert_hevy_workout(workout: dict, sets: list[dict]) -> None:
    synced_at = datetime.utcnow().isoformat()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO hevy_workouts (id, title, start_time, end_time, raw_json, synced_at) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET title=excluded.title, start_time=excluded.start_time, "
            "end_time=excluded.end_time, raw_json=excluded.raw_json, synced_at=excluded.synced_at",
            (
                workout["id"],
                workout.get("title"),
                workout.get("start_time", ""),
                workout.get("end_time"),
                json.dumps(workout),
                synced_at,
            ),
        )
        conn.execute("DELETE FROM hevy_sets WHERE workout_id=?", (workout["id"],))
        conn.executemany(
            "INSERT INTO hevy_sets (workout_id, set_index, exercise_name, weight_kg, reps, rpe) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    workout["id"],
                    s["set_index"],
                    s["exercise_name"],
                    s.get("weight_kg"),
                    s.get("reps"),
                    s.get("rpe"),
                )
                for s in sets
            ],
        )


def delete_hevy_workout(workout_id: str) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM hevy_workouts WHERE id=?", (workout_id,))
        conn.execute("DELETE FROM hevy_sets WHERE workout_id=?", (workout_id,))


def get_all_hevy_workouts(start: Optional[Date] = None, end: Optional[Date] = None) -> list[dict]:
    query = "SELECT * FROM hevy_workouts"
    clauses, params = [], []
    if start is not None:
        clauses.append("start_time >= ?")
        params.append(start.isoformat())
    if end is not None:
        clauses.append("start_time <= ?")
        params.append(end.isoformat() + "T23:59:59")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY start_time ASC"
    with _connect() as conn:
        workouts = [dict(r) for r in conn.execute(query, params).fetchall()]
        for w in workouts:
            set_rows = conn.execute(
                "SELECT * FROM hevy_sets WHERE workout_id=? ORDER BY set_index ASC", (w["id"],)
            ).fetchall()
            w["sets"] = [dict(s) for s in set_rows]
    return workouts


def count_hevy_workouts() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM hevy_workouts").fetchone()
    return row["c"]


def get_hevy_last_sync_at() -> Optional[datetime]:
    value = _meta_get("hevy_last_sync_at")
    return datetime.fromisoformat(value) if value else None


def set_hevy_last_sync_at(ts: datetime) -> None:
    _meta_set("hevy_last_sync_at", ts.isoformat())


def clear_hevy_workouts() -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM hevy_workouts")
        conn.execute("DELETE FROM hevy_sets")
        conn.execute("DELETE FROM sync_meta WHERE key IN ('hevy_last_sync_at', 'hevy_events_cursor')")
