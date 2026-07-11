"""App configuration: plan file path, Strava app credentials, misc settings."""
import json
from pathlib import Path

CONFIG_DIR = Path.home() / ".training-dashboard"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = {
    "plan_path": str(Path.home() / "training-plan.json"),
    "strava_client_id": "",
    "strava_client_secret": "",
    "strava_redirect_uri": "http://localhost:8765/callback",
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
