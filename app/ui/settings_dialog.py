from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app import activity_store
from app import config as config_module
from app.strava_client import StravaClient


class SettingsDialog(QDialog):
    def __init__(self, strava_client: StravaClient, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(420)
        self.config = config_module.load_config()
        self.strava_client = strava_client

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.plan_path_edit = QLineEdit(self.config["plan_path"])
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse_plan_path)
        path_row = QHBoxLayout()
        path_row.addWidget(self.plan_path_edit)
        path_row.addWidget(browse_btn)
        form.addRow("Training plan file:", path_row)

        self.client_id_edit = QLineEdit(self.config["strava_client_id"])
        self.client_secret_edit = QLineEdit(self.config["strava_client_secret"])
        self.client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Strava Client ID:", self.client_id_edit)
        form.addRow("Strava Client Secret:", self.client_secret_edit)

        layout.addLayout(form)

        self.strava_client.auth_succeeded.connect(self._refresh_strava_status)
        self.strava_client.auth_failed.connect(self._on_auth_failed)
        self.strava_client.sync_progress.connect(self._on_sync_progress)
        self.strava_client.sync_completed.connect(self._on_sync_completed)
        self.strava_client.sync_failed.connect(self._on_sync_failed)

        strava_row = QHBoxLayout()
        self.strava_status_label = QLabel()
        self._refresh_strava_status()
        connect_btn = QPushButton("Connect Strava")
        connect_btn.clicked.connect(self._connect_strava)
        disconnect_btn = QPushButton("Disconnect")
        disconnect_btn.clicked.connect(self._disconnect_strava)
        strava_row.addWidget(self.strava_status_label)
        strava_row.addStretch()
        strava_row.addWidget(connect_btn)
        strava_row.addWidget(disconnect_btn)
        layout.addLayout(strava_row)

        sync_row = QHBoxLayout()
        self.sync_status_label = QLabel("")
        self.resync_btn = QPushButton("Full re-sync")
        self.resync_btn.clicked.connect(self._full_resync)
        sync_row.addWidget(self.sync_status_label)
        sync_row.addStretch()
        sync_row.addWidget(self.resync_btn)
        layout.addLayout(sync_row)

        buttons_row = QHBoxLayout()
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        buttons_row.addStretch()
        buttons_row.addWidget(cancel_btn)
        buttons_row.addWidget(save_btn)
        layout.addLayout(buttons_row)

        self.finished.connect(self._disconnect_strava_signals)

    def _disconnect_strava_signals(self):
        self.strava_client.auth_succeeded.disconnect(self._refresh_strava_status)
        self.strava_client.auth_failed.disconnect(self._on_auth_failed)
        self.strava_client.sync_progress.disconnect(self._on_sync_progress)
        self.strava_client.sync_completed.disconnect(self._on_sync_completed)
        self.strava_client.sync_failed.disconnect(self._on_sync_failed)

    def _on_auth_failed(self, message: str):
        QMessageBox.warning(self, "Strava", message)

    def _full_resync(self):
        answer = QMessageBox.question(
            self,
            "Full re-sync",
            "This clears all locally stored Strava history and refetches everything "
            "from Strava. Continue?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.resync_btn.setEnabled(False)
        self.sync_status_label.setText("Syncing…")
        activity_store.clear_all()
        self.strava_client.sync_full_history_async()

    def _on_sync_progress(self, count: int):
        self.sync_status_label.setText(f"Syncing… {count} activities")

    def _on_sync_completed(self, total: int):
        self.sync_status_label.setText(f"Sync complete: {total} activities")
        self.resync_btn.setEnabled(True)

    def _on_sync_failed(self, message: str):
        self.sync_status_label.setText("Sync failed")
        self.resync_btn.setEnabled(True)
        QMessageBox.warning(self, "Strava sync", message)

    def _browse_plan_path(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select training plan JSON", filter="JSON files (*.json)")
        if path:
            self.plan_path_edit.setText(path)

    def _refresh_strava_status(self):
        connected = self.strava_client.is_connected()
        self.strava_status_label.setText("Strava: Connected" if connected else "Strava: Not connected")

    def _connect_strava(self):
        self._apply_credentials_to_client()
        self.strava_client.start_oauth_flow()
        QMessageBox.information(self, "Strava", "A browser window has opened to authorize access.")

    def _disconnect_strava(self):
        self.strava_client.disconnect()
        self._refresh_strava_status()

    def _apply_credentials_to_client(self):
        self.config["strava_client_id"] = self.client_id_edit.text().strip()
        self.config["strava_client_secret"] = self.client_secret_edit.text().strip()
        config_module.save_config(self.config)
        self.strava_client.client_id = self.config["strava_client_id"]
        self.strava_client.client_secret = self.config["strava_client_secret"]

    def _save(self):
        self.config["plan_path"] = self.plan_path_edit.text().strip()
        self._apply_credentials_to_client()
        self.accept()
