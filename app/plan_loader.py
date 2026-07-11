"""Loads the training plan JSON file and watches it for changes."""
import json
import logging
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QFileSystemWatcher, QObject, pyqtSignal

from app.models import TrainingPlan

logger = logging.getLogger(__name__)


class PlanLoader(QObject):
    plan_updated = pyqtSignal(object)  # TrainingPlan
    load_error = pyqtSignal(str)

    def __init__(self, plan_path: str, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_file_changed)
        self.plan_path = plan_path
        self._watch_current_path()

    def set_path(self, plan_path: str) -> None:
        if self._watcher.files():
            self._watcher.removePaths(self._watcher.files())
        self.plan_path = plan_path
        self._watch_current_path()
        self.reload()

    def _watch_current_path(self) -> None:
        if Path(self.plan_path).exists():
            self._watcher.addPath(self.plan_path)

    def _on_file_changed(self, path: str) -> None:
        # Editors often replace the file (rename+write), which drops it from
        # the watch list, so re-add it after each change event.
        if Path(path).exists() and path not in self._watcher.files():
            self._watcher.addPath(path)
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
        self.plan_updated.emit(plan)
        return plan
