"""Settings dialog: plan path, Garmin credentials + connect/MFA/re-sync,
optional Hevy API key + validate/re-sync."""
from PySide6.QtWidgets import (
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

from app import activity_store, credentials
from app import config as config_module
from app.garmin_client import GarminClient
from app.hevy_client import HevyClient


class MfaDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Garmin verification code")
        self.setMinimumWidth(320)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Enter the verification code Garmin sent you:"))
        self.code_edit = QLineEdit()
        layout.addWidget(self.code_edit)

        buttons_row = QHBoxLayout()
        ok_btn = QPushButton("Submit")
        ok_btn.clicked.connect(self.accept)
        buttons_row.addStretch()
        buttons_row.addWidget(ok_btn)
        layout.addLayout(buttons_row)

        self.code_edit.setFocus()

    def code(self) -> str:
        return self.code_edit.text().strip()


class SettingsDialog(QDialog):
    def __init__(self, garmin_client: GarminClient, hevy_client: HevyClient, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(440)
        self.config = config_module.load_config()
        self.garmin_client = garmin_client
        self.hevy_client = hevy_client

        layout = QVBoxLayout(self)

        path_form = QFormLayout()
        self.plan_path_edit = QLineEdit(self.config["plan_path"])
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse_plan_path)
        path_row = QHBoxLayout()
        path_row.addWidget(self.plan_path_edit)
        path_row.addWidget(browse_btn)
        path_form.addRow("Training plan file:", path_row)
        layout.addLayout(path_form)

        # -- Garmin --
        garmin_title = QLabel("Garmin")
        garmin_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(garmin_title)

        garmin_form = QFormLayout()
        garmin_stored = credentials.load_garmin_credentials()
        self.garmin_email_edit = QLineEdit(garmin_stored[0] if garmin_stored else "")
        self.garmin_password_edit = QLineEdit(garmin_stored[1] if garmin_stored else "")
        self.garmin_password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        garmin_form.addRow("Email:", self.garmin_email_edit)
        garmin_form.addRow("Password:", self.garmin_password_edit)
        layout.addLayout(garmin_form)

        garmin_btn_row = QHBoxLayout()
        connect_btn = QPushButton("Connect")
        connect_btn.clicked.connect(self._connect_garmin)
        disconnect_btn = QPushButton("Disconnect")
        disconnect_btn.clicked.connect(self._disconnect_garmin)
        garmin_btn_row.addWidget(connect_btn)
        garmin_btn_row.addWidget(disconnect_btn)
        garmin_btn_row.addStretch()
        layout.addLayout(garmin_btn_row)

        self.garmin_status_label = QLabel()
        layout.addWidget(self.garmin_status_label)
        self._refresh_garmin_status()

        garmin_resync_row = QHBoxLayout()
        garmin_resync_btn = QPushButton("Full re-sync")
        garmin_resync_btn.clicked.connect(self._garmin_resync)
        self.garmin_resync_status = QLabel()
        garmin_resync_row.addWidget(garmin_resync_btn)
        garmin_resync_row.addWidget(self.garmin_resync_status)
        garmin_resync_row.addStretch()
        layout.addLayout(garmin_resync_row)

        # -- Hevy --
        hevy_title = QLabel("Hevy (optional)")
        hevy_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(hevy_title)

        hevy_form = QFormLayout()
        hevy_key = credentials.load_hevy_api_key()
        self.hevy_key_edit = QLineEdit(hevy_key or "")
        self.hevy_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        hevy_form.addRow("API key:", self.hevy_key_edit)
        layout.addLayout(hevy_form)

        validate_btn = QPushButton("Validate key")
        validate_btn.clicked.connect(self._validate_hevy)
        layout.addWidget(validate_btn)

        self.hevy_status_label = QLabel()
        layout.addWidget(self.hevy_status_label)
        self._refresh_hevy_status()

        hevy_resync_row = QHBoxLayout()
        hevy_resync_btn = QPushButton("Full re-sync")
        hevy_resync_btn.clicked.connect(self._hevy_resync)
        self.hevy_resync_status = QLabel()
        hevy_resync_row.addWidget(hevy_resync_btn)
        hevy_resync_row.addWidget(self.hevy_resync_status)
        hevy_resync_row.addStretch()
        layout.addLayout(hevy_resync_row)

        # -- Save/Cancel --
        buttons_row = QHBoxLayout()
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        buttons_row.addStretch()
        buttons_row.addWidget(cancel_btn)
        buttons_row.addWidget(save_btn)
        layout.addLayout(buttons_row)

        self.garmin_client.auth_succeeded.connect(self._on_garmin_auth_succeeded)
        self.garmin_client.auth_failed.connect(self._on_garmin_auth_failed)
        self.garmin_client.mfa_requested.connect(self._on_mfa_requested)
        self.garmin_client.sync_progress.connect(self._on_garmin_sync_progress)
        self.garmin_client.sync_completed.connect(self._on_garmin_sync_completed)
        self.garmin_client.sync_failed.connect(self._on_garmin_sync_failed)

        self.hevy_client.auth_succeeded.connect(self._on_hevy_auth_succeeded)
        self.hevy_client.auth_failed.connect(self._on_hevy_auth_failed)
        self.hevy_client.sync_progress.connect(self._on_hevy_sync_progress)
        self.hevy_client.sync_completed.connect(self._on_hevy_sync_completed)
        self.hevy_client.sync_failed.connect(self._on_hevy_sync_failed)

        self.finished.connect(self._disconnect_signals)

    def _disconnect_signals(self):
        self.garmin_client.auth_succeeded.disconnect(self._on_garmin_auth_succeeded)
        self.garmin_client.auth_failed.disconnect(self._on_garmin_auth_failed)
        self.garmin_client.mfa_requested.disconnect(self._on_mfa_requested)
        self.garmin_client.sync_progress.disconnect(self._on_garmin_sync_progress)
        self.garmin_client.sync_completed.disconnect(self._on_garmin_sync_completed)
        self.garmin_client.sync_failed.disconnect(self._on_garmin_sync_failed)

        self.hevy_client.auth_succeeded.disconnect(self._on_hevy_auth_succeeded)
        self.hevy_client.auth_failed.disconnect(self._on_hevy_auth_failed)
        self.hevy_client.sync_progress.disconnect(self._on_hevy_sync_progress)
        self.hevy_client.sync_completed.disconnect(self._on_hevy_sync_completed)
        self.hevy_client.sync_failed.disconnect(self._on_hevy_sync_failed)

    def _browse_plan_path(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select training plan JSON", filter="JSON files (*.json)")
        if path:
            self.plan_path_edit.setText(path)

    def _refresh_garmin_status(self):
        connected = self.garmin_client.is_connected()
        self.garmin_status_label.setText("Garmin: Connected" if connected else "Garmin: Not connected")

    def _refresh_hevy_status(self):
        configured = self.hevy_client.is_configured()
        self.hevy_status_label.setText("Hevy: Configured" if configured else "Hevy: Not configured")

    def _connect_garmin(self):
        email = self.garmin_email_edit.text().strip()
        password = self.garmin_password_edit.text().strip()
        self.garmin_status_label.setText("Garmin: Connecting…")
        self.garmin_client.connect_async(email, password)

    def _disconnect_garmin(self):
        self.garmin_client.disconnect()
        self._refresh_garmin_status()

    def _on_garmin_auth_succeeded(self):
        self._refresh_garmin_status()

    def _on_garmin_auth_failed(self, message: str):
        self.garmin_status_label.setText(f"Garmin: {message}")

    def _on_mfa_requested(self):
        dialog = MfaDialog(self)
        if dialog.exec():
            self.garmin_client.provide_mfa_code(dialog.code())
        else:
            self.garmin_client.provide_mfa_code("")

    def _garmin_resync(self):
        answer = QMessageBox.question(
            self,
            "Full re-sync",
            "This clears all locally stored Garmin history and refetches everything from Garmin. Continue?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        activity_store.clear_garmin_activities()
        self.garmin_resync_status.setText("Syncing…")
        self.garmin_client.sync_full_history_async()

    def _on_garmin_sync_progress(self, count: int):
        self.garmin_resync_status.setText(f"Syncing… {count} activities")

    def _on_garmin_sync_completed(self, total: int):
        self.garmin_resync_status.setText(f"Sync complete: {total} activities")

    def _on_garmin_sync_failed(self, message: str):
        self.garmin_resync_status.setText("Sync failed")
        QMessageBox.warning(self, "Garmin sync", message)

    def _validate_hevy(self):
        key = self.hevy_key_edit.text().strip()
        if key:
            credentials.save_hevy_api_key(key)
        self.hevy_status_label.setText("Hevy: Validating…")
        self.hevy_client.validate_key_async()

    def _on_hevy_auth_succeeded(self):
        self._refresh_hevy_status()

    def _on_hevy_auth_failed(self, message: str):
        self.hevy_status_label.setText(f"Hevy: {message}")

    def _hevy_resync(self):
        activity_store.clear_hevy_workouts()
        self.hevy_resync_status.setText("Syncing…")
        self.hevy_client.sync_full_history_async()

    def _on_hevy_sync_progress(self, count: int):
        self.hevy_resync_status.setText(f"Syncing… {count} workouts")

    def _on_hevy_sync_completed(self, total: int):
        self.hevy_resync_status.setText(f"Sync complete: {total} workouts")

    def _on_hevy_sync_failed(self, message: str):
        self.hevy_resync_status.setText("Sync failed")
        QMessageBox.warning(self, "Hevy sync", message)

    def _save(self):
        self.config["plan_path"] = self.plan_path_edit.text().strip()
        config_module.save_config(self.config)
        self.accept()
