"""Secure local storage for Garmin/Hevy secrets, backed by the OS keychain
(Windows Credential Manager / macOS Keychain / Secret Service on Linux).

This is the real store for these credentials. A repo-root .env is only ever
used to seed these values on first run (see app.config.seed_credentials_from_env_if_empty)
-- the app never writes back to .env.
"""
import json
from typing import Optional

import keyring

SERVICE_NAME = "training-dashboard-credentials"
GARMIN_ACCOUNT = "garmin"
HEVY_ACCOUNT = "hevy"


def save_garmin_credentials(email: str, password: str) -> None:
    payload = json.dumps({"email": email, "password": password})
    keyring.set_password(SERVICE_NAME, GARMIN_ACCOUNT, payload)


def load_garmin_credentials() -> Optional[tuple[str, str]]:
    raw = keyring.get_password(SERVICE_NAME, GARMIN_ACCOUNT)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data["email"], data["password"]
    except (json.JSONDecodeError, KeyError):
        return None


def clear_garmin_credentials() -> None:
    try:
        keyring.delete_password(SERVICE_NAME, GARMIN_ACCOUNT)
    except keyring.errors.PasswordDeleteError:
        pass


def save_hevy_api_key(api_key: str) -> None:
    keyring.set_password(SERVICE_NAME, HEVY_ACCOUNT, api_key)


def load_hevy_api_key() -> Optional[str]:
    return keyring.get_password(SERVICE_NAME, HEVY_ACCOUNT)


def clear_hevy_api_key() -> None:
    try:
        keyring.delete_password(SERVICE_NAME, HEVY_ACCOUNT)
    except keyring.errors.PasswordDeleteError:
        pass
