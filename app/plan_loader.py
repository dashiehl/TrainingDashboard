"""Loads the training plan JSON file and detects external edits via mtime
polling (checked periodically from main.py's refresh loop) -- framework
agnostic, no GUI-toolkit file-watcher dependency."""
import json
import logging
from pathlib import Path
from typing import Optional

from app.events import Signal
from app.models import TrainingPlan

logger = logging.getLogger(__name__)


class PlanLoader:
    def __init__(self, plan_path: str):
        self.plan_updated = Signal()
        self.load_error = Signal()
        self.plan_path = plan_path
        self._last_mtime: Optional[float] = None

    def set_path(self, plan_path: str) -> None:
        self.plan_path = plan_path
        self._last_mtime = None
        self.reload()

    def check_for_changes(self) -> None:
        """Call periodically; reloads only if the file's mtime changed since
        the last check (or if it just appeared/disappeared)."""
        path = Path(self.plan_path)
        if not path.exists():
            if self._last_mtime is not None:
                self._last_mtime = None
                self.load_error.emit(f"Plan file not found: {path}")
            return
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return
        if mtime != self._last_mtime:
            self.reload()

    def reload(self) -> Optional[TrainingPlan]:
        path = Path(self.plan_path)
        if not path.exists():
            self.load_error.emit(f"Plan file not found: {path}")
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            plan = TrainingPlan.from_dict(raw)
        except (json.JSONDecodeError, KeyError, OSError) as exc:
            logger.exception("Failed to load training plan")
            self.load_error.emit(f"Failed to read plan file: {exc}")
            return None
        try:
            self._last_mtime = path.stat().st_mtime
        except OSError:
            pass
        self.plan_updated.emit(plan)
        return plan
