"""Strava OAuth2 login + activity fetching.

Flow: open the system browser to Strava's authorize page, run a short-lived
local HTTP server to catch the redirect (which carries the auth `code`),
exchange that code for tokens, then store tokens via app.storage (OS keychain).
"""
import logging
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

import requests
from PyQt6.QtCore import QObject, pyqtSignal

from app import activity_store, storage

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
API_BASE = "https://www.strava.com/api/v3"

# Plan-relevant activity types we care about matching against.
SCOPE = "read,activity:read_all"

SYNC_PAGE_SIZE = 200
MAX_RETRIES_PER_PAGE = 5
INITIAL_BACKOFF_SEC = 2
MAX_BACKOFF_SEC = 120


class TokenExpiredError(Exception):
    """Raised when Strava rejects the refresh token itself (reauthorization required)."""


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (http.server API)
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        self.server.auth_code = params.get("code", [None])[0]
        self.server.auth_error = params.get("error", [None])[0]

        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        message = "Strava connected. You can close this tab." if self.server.auth_code else "Strava authorization failed."
        self.wfile.write(f"<html><body><h2>{message}</h2></body></html>".encode())

    def log_message(self, format, *args):  # noqa: A002 - silence default logging
        pass


class StravaClient(QObject):
    auth_succeeded = pyqtSignal()
    auth_failed = pyqtSignal(str)
    activities_fetched = pyqtSignal(list)
    fetch_failed = pyqtSignal(str)
    token_expired = pyqtSignal()
    sync_progress = pyqtSignal(int)
    sync_completed = pyqtSignal(int)
    sync_failed = pyqtSignal(str)

    def __init__(self, client_id: str, client_secret: str, redirect_uri: str, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri

    def is_connected(self) -> bool:
        return storage.load_tokens() is not None

    def start_oauth_flow(self, timeout_sec: int = 120) -> None:
        if not self.client_id or not self.client_secret:
            self.auth_failed.emit("Strava client ID/secret not configured in Settings.")
            return

        port = urlparse(self.redirect_uri).port or 8765
        server = HTTPServer(("localhost", port), _CallbackHandler)
        server.auth_code = None
        server.auth_error = None
        server.timeout = timeout_sec

        def worker():
            server.handle_request()  # blocks for a single request or until timeout
            server.server_close()
            if server.auth_code:
                try:
                    self._exchange_code(server.auth_code)
                    self.auth_succeeded.emit()
                except requests.RequestException as exc:
                    self.auth_failed.emit(f"Token exchange failed: {exc}")
            else:
                self.auth_failed.emit(server.auth_error or "No authorization code received (timed out).")

        threading.Thread(target=worker, daemon=True).start()

        auth_url = (
            f"{AUTHORIZE_URL}?client_id={self.client_id}"
            f"&redirect_uri={self.redirect_uri}"
            "&response_type=code"
            f"&scope={SCOPE}"
            "&approval_prompt=auto"
        )
        webbrowser.open(auth_url)

    def _exchange_code(self, code: str) -> None:
        resp = requests.post(
            TOKEN_URL,
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        storage.save_tokens(data["access_token"], data["refresh_token"], data["expires_at"])

    def disconnect(self) -> None:
        storage.clear_tokens()

    def _get_valid_access_token(self) -> Optional[str]:
        tokens = storage.load_tokens()
        if not tokens:
            return None
        if tokens["expires_at"] > time.time() + 60:
            return tokens["access_token"]
        return self._refresh(tokens["refresh_token"])

    def _refresh(self, refresh_token: str) -> str:
        try:
            resp = requests.post(
                TOKEN_URL,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
                timeout=15,
            )
            resp.raise_for_status()
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code in (400, 401):
                raise TokenExpiredError("Strava refresh token was rejected") from exc
            raise
        data = resp.json()
        storage.save_tokens(data["access_token"], data["refresh_token"], data["expires_at"])
        return data["access_token"]

    def get_recent_activities(self, days_back: int = 14) -> list[dict]:
        """Returns raw Strava activity dicts from the last `days_back` days.

        Raises TokenExpiredError or requests.RequestException on failure; callers
        that need a non-raising fetch should use fetch_activities_async instead.
        """
        access_token = self._get_valid_access_token()
        if not access_token:
            return []
        after_ts = int(time.time()) - days_back * 86400
        resp = requests.get(
            f"{API_BASE}/athlete/activities",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"after": after_ts, "per_page": 100},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    def fetch_activities_async(self, days_back: int = 14) -> None:
        """Fetches recent activities on a background thread, reporting the result
        via activities_fetched/fetch_failed/token_expired signals so the UI thread
        never blocks on network I/O."""

        def worker():
            try:
                activities = self.get_recent_activities(days_back=days_back)
            except TokenExpiredError:
                self.disconnect()
                self.token_expired.emit()
            except requests.RequestException as exc:
                logger.exception("Failed to fetch Strava activities")
                self.fetch_failed.emit(str(exc))
            else:
                self.activities_fetched.emit(activities)

        threading.Thread(target=worker, daemon=True).start()

    def _fetch_page(self, access_token: str, page: int, after_ts: Optional[int]) -> list[dict]:
        """Fetches one page of activities, retrying on HTTP 429 with backoff."""
        params = {"page": page, "per_page": SYNC_PAGE_SIZE}
        if after_ts is not None:
            params["after"] = after_ts

        backoff = INITIAL_BACKOFF_SEC
        for _attempt in range(MAX_RETRIES_PER_PAGE):
            resp = requests.get(
                f"{API_BASE}/athlete/activities",
                headers={"Authorization": f"Bearer {access_token}"},
                params=params,
                timeout=15,
            )
            if resp.status_code == 429:
                retry_after = resp.headers.get("Retry-After")
                wait_sec = float(retry_after) if retry_after else backoff
                time.sleep(min(wait_sec, MAX_BACKOFF_SEC))
                backoff = min(backoff * 2, MAX_BACKOFF_SEC)
                continue
            resp.raise_for_status()
            return resp.json()

        raise requests.RequestException(f"Rate limited after {MAX_RETRIES_PER_PAGE} retries")

    def _fetch_all_pages(self, after_ts: Optional[int], progress_cb) -> None:
        """Paginates through /athlete/activities, upserting each page immediately
        so full-history syncs don't accumulate everything in memory."""
        access_token = self._get_valid_access_token()
        if not access_token:
            return
        page = 1
        total = 0
        while True:
            batch = self._fetch_page(access_token, page, after_ts)
            if not batch:
                break
            activity_store.upsert_activities(batch)
            total += len(batch)
            progress_cb(total)
            page += 1

    def _sync_async(self, after_ts: Optional[int]) -> None:
        def worker():
            try:
                self._fetch_all_pages(after_ts=after_ts, progress_cb=self.sync_progress.emit)
            except TokenExpiredError:
                self.disconnect()
                self.token_expired.emit()
            except requests.RequestException as exc:
                logger.exception("Strava sync failed")
                self.sync_failed.emit(str(exc))
            else:
                activity_store.set_last_sync_at(datetime.utcnow())
                self.sync_completed.emit(activity_store.count_activities())

        threading.Thread(target=worker, daemon=True).start()

    def sync_full_history_async(self) -> None:
        """Full-history sync: paginates with no `after` bound."""
        self._sync_async(after_ts=None)

    def sync_incremental_async(self) -> None:
        """Fetches only activities since the last sync (with a 1h safety overlap
        for clock skew / Strava indexing lag)."""
        last_sync = activity_store.get_last_sync_at()
        after_ts = None
        if last_sync is not None:
            after_ts = int((last_sync - timedelta(hours=1)).timestamp())
        self._sync_async(after_ts=after_ts)
