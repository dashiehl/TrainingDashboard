"""Hevy REST API client (optional secondary source, lift days only).

Hevy's API is a Pro-only feature, authenticated via a per-account API key sent
as the `api-key` header (see https://api.hevyapp.com/docs/). If no key is
configured this client is simply inert -- callers should check
is_configured() and treat lift days as "planned only" rather than erroring.

Async methods spawn a daemon thread and report results via Qt signals -- Qt
automatically queues signal delivery to the receiver's (GUI) thread even when
emitted from a background thread, so callers can connect directly without any
manual thread marshaling.
"""
import logging
import threading
import time
from datetime import datetime
from typing import Optional

import requests
from PySide6.QtCore import QObject, Signal

from app import activity_store, credentials

logger = logging.getLogger(__name__)

BASE_URL = "https://api.hevyapp.com/v1"
PAGE_SIZE = 10
MAX_RETRIES_PER_PAGE = 5
INITIAL_BACKOFF_SEC = 2
MAX_BACKOFF_SEC = 120


class HevyClient(QObject):
    auth_succeeded = Signal()
    auth_failed = Signal(str)
    sync_progress = Signal(int)
    sync_completed = Signal(int)
    sync_failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)

    def is_configured(self) -> bool:
        return credentials.load_hevy_api_key() is not None

    def _headers(self) -> dict:
        key = credentials.load_hevy_api_key()
        return {"api-key": key} if key else {}

    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        backoff = INITIAL_BACKOFF_SEC
        for _attempt in range(MAX_RETRIES_PER_PAGE):
            resp = requests.get(f"{BASE_URL}{path}", headers=self._headers(), params=params, timeout=15)
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                wait_sec = float(retry_after) if retry_after else backoff
                time.sleep(min(wait_sec, MAX_BACKOFF_SEC))
                backoff = min(backoff * 2, MAX_BACKOFF_SEC)
                continue
            resp.raise_for_status()
            return resp.json()
        raise requests.RequestException(f"Rate limited after {MAX_RETRIES_PER_PAGE} retries")

    def validate_key_async(self) -> None:
        def worker():
            try:
                self._get("/workouts/count")
            except requests.RequestException as exc:
                logger.exception("Hevy key validation failed")
                self.auth_failed.emit(str(exc))
            else:
                self.auth_succeeded.emit()

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _parse_workout(raw: dict) -> tuple[dict, list[dict]]:
        workout = {
            "id": raw["id"],
            "title": raw.get("title"),
            "start_time": raw.get("start_time", ""),
            "end_time": raw.get("end_time"),
        }
        sets = []
        for exercise in raw.get("exercises", []):
            exercise_name = exercise.get("title") or exercise.get("exercise_template_id") or "Unknown"
            for i, s in enumerate(exercise.get("sets", [])):
                sets.append(
                    {
                        "set_index": i,
                        "exercise_name": exercise_name,
                        "weight_kg": s.get("weight_kg"),
                        "reps": s.get("reps"),
                        "rpe": s.get("rpe"),
                    }
                )
        return workout, sets

    def _sync_full(self, progress_cb) -> int:
        page = 1
        total = 0
        while True:
            data = self._get("/workouts", params={"page": page, "pageSize": PAGE_SIZE})
            batch = data.get("workouts", data if isinstance(data, list) else [])
            if not batch:
                break
            for raw in batch:
                workout, sets = self._parse_workout(raw)
                activity_store.upsert_hevy_workout(workout, sets)
            total += len(batch)
            progress_cb(total)
            page += 1
        return total

    def _sync_incremental(self, since: Optional[datetime], progress_cb) -> int:
        page = 1
        total = 0
        params_base = {"pageSize": PAGE_SIZE}
        if since is not None:
            params_base["since"] = since.isoformat()
        while True:
            data = self._get("/workouts/events", params={**params_base, "page": page})
            events = data.get("events", data if isinstance(data, list) else [])
            if not events:
                break
            for event in events:
                event_type = event.get("type")
                payload = event.get("workout", event)
                if event_type == "deleted":
                    workout_id = payload.get("id") or event.get("id")
                    if workout_id:
                        activity_store.delete_hevy_workout(workout_id)
                else:
                    workout, sets = self._parse_workout(payload)
                    activity_store.upsert_hevy_workout(workout, sets)
            total += len(events)
            progress_cb(total)
            page += 1
        return total

    def _sync_async(self, full: bool) -> None:
        def worker():
            try:
                if full:
                    self._sync_full(self.sync_progress.emit)
                else:
                    since = activity_store.get_hevy_last_sync_at()
                    self._sync_incremental(since, self.sync_progress.emit)
            except requests.RequestException as exc:
                logger.exception("Hevy sync failed")
                self.sync_failed.emit(str(exc))
            else:
                activity_store.set_hevy_last_sync_at(datetime.utcnow())
                self.sync_completed.emit(activity_store.count_hevy_workouts())

        threading.Thread(target=worker, daemon=True).start()

    def sync_full_history_async(self) -> None:
        self._sync_async(full=True)

    def sync_incremental_async(self) -> None:
        self._sync_async(full=False)
