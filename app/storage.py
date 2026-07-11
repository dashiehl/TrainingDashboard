"""Secure local storage for Strava OAuth tokens, backed by the OS keychain
(Windows Credential Manager / macOS Keychain / Secret Service on Linux)."""
import json
from typing import Optional

import keyring

SERVICE_NAME = "training-dashboard-strava"
ACCOUNT_NAME = "default"


def save_tokens(access_token: str, refresh_token: str, expires_at: int) -> None:
    payload = json.dumps(
        {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": expires_at,
        }
    )
    keyring.set_password(SERVICE_NAME, ACCOUNT_NAME, payload)


def load_tokens() -> Optional[dict]:
    raw = keyring.get_password(SERVICE_NAME, ACCOUNT_NAME)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def clear_tokens() -> None:
    try:
        keyring.delete_password(SERVICE_NAME, ACCOUNT_NAME)
    except keyring.errors.PasswordDeleteError:
        pass
