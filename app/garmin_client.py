"""Garmin Connect client, via the unofficial python-garminconnect library.

Defensive by design since this wraps an unofficial API that can change
without notice: every real call is wrapped so nothing propagates as an
uncaught exception into the UI.

This client is synchronous and framework-agnostic on purpose -- the Flet UI
layer is responsible for calling connect()/sync_*() via page.run_thread() (the
documented thread-safe way to run background work and update the UI
afterward in Flet), rather than this module spawning its own threads.

MFA handoff: when the account requires a one-time code, garminconnect calls
our prompt_mfa callback synchronously, mid-login. That callback emits
mfa_requested and blocks on a threading.Event; the UI shows a dialog and
calls provide_mfa_code(code) once the user submits it, which unblocks the
callback and lets login() continue -- this works regardless of which thread
connect() itself is running on.
"""
import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from app import activity_store, credentials
from app import config as config_module
from app.events import Signal

logger = logging.getLogger(__name__)

TOKENSTORE_DIR = config_module.CONFIG_DIR / "garmin_tokens"
SYNC_PAGE_SIZE = 200  # Garmin's own MAX_ACTIVITY_LIMIT per call is 1000
MAX_RETRIES_PER_PAGE = 5
INITIAL_BACKOFF_SEC = 2
MAX_BACKOFF_SEC = 120


def _to_store_activity(raw: dict) -> dict:
    activity_type = raw.get("activityType") or {}
    return {
        "id": raw["activityId"],
        "name": raw.get("activityName"),
        "type_key": activity_type.get("typeKey", ""),
        "distance": raw.get("distance", 0) or 0,
        "duration": raw.get("duration", 0) or 0,
        "elevation_gain": raw.get("elevationGain", 0) or 0,
        "avg_hr": raw.get("averageHR"),
        "max_hr": raw.get("maxHR"),
        "calories": raw.get("calories"),
        "start_time_local": raw.get("startTimeLocal", ""),
        "raw": raw,
    }


class GarminClient:
    def __init__(self):
        self.auth_succeeded = Signal()
        self.auth_failed = Signal()
        self.mfa_requested = Signal()
        self.sync_progress = Signal()
        self.sync_completed = Signal()
        self.sync_failed = Signal()

        self._client: Optional[Garmin] = None
        self._mfa_event = threading.Event()
        self._mfa_code: Optional[str] = None

    def is_connected(self) -> bool:
        return self._client is not None

    def _handle_mfa(self) -> str:
        self._mfa_code = None
        self._mfa_event.clear()
        self.mfa_requested.emit()
        self._mfa_event.wait()
        return self._mfa_code or ""

    def provide_mfa_code(self, code: str) -> None:
        self._mfa_code = code
        self._mfa_event.set()

    def connect(self, email: Optional[str] = None, password: Optional[str] = None) -> None:
        """Blocking login -- call via page.run_thread() from the UI. If
        email/password are omitted, uses whatever is already stored in the
        keyring (e.g. auto-reconnect at startup). If a saved session in
        TOKENSTORE_DIR is still valid, the library resumes it silently without
        needing credentials or MFA."""
        if email and password:
            credentials.save_garmin_credentials(email, password)
        stored = credentials.load_garmin_credentials()
        if not stored:
            self.auth_failed.emit("No Garmin credentials configured.")
            return
        stored_email, stored_password = stored

        try:
            client = Garmin(stored_email, stored_password, prompt_mfa=self._handle_mfa)
            client.login(str(TOKENSTORE_DIR))
        except GarminConnectAuthenticationError as exc:
            logger.exception("Garmin authentication failed")
            self.auth_failed.emit(f"Authentication failed: {exc}")
        except GarminConnectConnectionError as exc:
            logger.exception("Garmin connection error")
            self.auth_failed.emit(f"Connection error: {exc}")
        except Exception as exc:  # unofficial API: anything can go wrong
            logger.exception("Unexpected Garmin login failure")
            self.auth_failed.emit(f"Login failed: {exc}")
        else:
            self._client = client
            self.auth_succeeded.emit()

    def disconnect(self) -> None:
        self._client = None
        credentials.clear_garmin_credentials()

    def _fetch_page(self, start: int, limit: int) -> list:
        backoff = INITIAL_BACKOFF_SEC
        for _attempt in range(MAX_RETRIES_PER_PAGE):
            try:
                return self._client.get_activities(start=start, limit=limit) or []
            except GarminConnectTooManyRequestsError:
                time.sleep(min(backoff, MAX_BACKOFF_SEC))
                backoff = min(backoff * 2, MAX_BACKOFF_SEC)
        raise GarminConnectTooManyRequestsError(f"Rate limited after {MAX_RETRIES_PER_PAGE} retries")

    def _fetch_all_pages(self, progress_cb) -> None:
        start = 0
        total = 0
        while True:
            batch = self._fetch_page(start, SYNC_PAGE_SIZE)
            if not batch:
                break
            activity_store.upsert_garmin_activities([_to_store_activity(a) for a in batch])
            total += len(batch)
            progress_cb(total)
            start += SYNC_PAGE_SIZE

    def _fetch_since(self, since: datetime, progress_cb) -> None:
        startdate = since.strftime("%Y-%m-%d")
        backoff = INITIAL_BACKOFF_SEC
        batch = []
        for _attempt in range(MAX_RETRIES_PER_PAGE):
            try:
                batch = self._client.get_activities_by_date(startdate) or []
                break
            except GarminConnectTooManyRequestsError:
                time.sleep(min(backoff, MAX_BACKOFF_SEC))
                backoff = min(backoff * 2, MAX_BACKOFF_SEC)
        if batch:
            activity_store.upsert_garmin_activities([_to_store_activity(a) for a in batch])
        progress_cb(len(batch))

    def _sync(self, full: bool) -> None:
        if not self.is_connected():
            self.sync_failed.emit("Not connected to Garmin.")
            return
        try:
            if full:
                self._fetch_all_pages(self.sync_progress.emit)
            else:
                last_sync = activity_store.get_garmin_last_sync_at()
                since = (last_sync - timedelta(hours=1)) if last_sync else datetime.utcnow() - timedelta(days=30)
                self._fetch_since(since, self.sync_progress.emit)
        except GarminConnectAuthenticationError as exc:
            logger.exception("Garmin sync failed: authorization expired")
            self.sync_failed.emit(f"Garmin authorization expired: {exc}")
        except Exception as exc:  # unofficial API: defensive catch-all
            logger.exception("Garmin sync failed")
            self.sync_failed.emit(str(exc))
        else:
            activity_store.set_garmin_last_sync_at(datetime.utcnow())
            self.sync_completed.emit(activity_store.count_garmin_activities())

    def sync_full_history(self) -> None:
        self._sync(full=True)

    def sync_incremental(self) -> None:
        self._sync(full=False)
