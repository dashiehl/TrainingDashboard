"""App configuration: plan file path, misc settings, and one-time credential
seeding from a developer .env file. Garmin/Hevy secrets themselves live in the
OS keyring (see app.credentials), never in this JSON config."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from app import credentials

CONFIG_DIR = Path.home() / ".training-dashboard"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = {
    "plan_path": str(Path.home() / "training-plan.json"),
    "theme": "system",
}


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        return dict(DEFAULT_CONFIG)
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULT_CONFIG)
    merged = dict(DEFAULT_CONFIG)
    merged.update(data)
    return merged


def save_config(config: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, indent=2), encoding="utf-8")


def seed_credentials_from_env_if_empty() -> None:
    """One-time convenience for local development: if a repo-root .env provides
    Garmin/Hevy credentials and the keyring doesn't have them yet, copy them in.
    Never reads .env again after this, and never writes back to it."""
    load_dotenv()

    email = os.getenv("GARMIN_EMAIL")
    password = os.getenv("GARMIN_PASSWORD")
    if email and password and credentials.load_garmin_credentials() is None:
        credentials.save_garmin_credentials(email, password)

    hevy_key = os.getenv("HEVY_API_KEY")
    if hevy_key and credentials.load_hevy_api_key() is None:
        credentials.save_hevy_api_key(hevy_key)
