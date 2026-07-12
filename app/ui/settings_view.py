"""Settings dialog: plan path, Garmin credentials + connect/MFA/re-sync,
optional Hevy API key + validate/re-sync.

Created once in main.py (not re-created per open), so signal connections to
the shared garmin_client/hevy_client are made exactly once -- no accumulation
across repeated opens.
"""
import flet as ft

from app import activity_store, credentials
from app import config as config_module


class SettingsView:
    def __init__(self, page: ft.Page, config: dict, garmin_client, hevy_client, on_saved=None):
        self.page = page
        self.config = config
        self.garmin_client = garmin_client
        self.hevy_client = hevy_client
        self.on_saved = on_saved

        self.plan_path_field = ft.TextField(label="Training plan file", value=config["plan_path"])

        garmin_stored = credentials.load_garmin_credentials()
        self.garmin_email_field = ft.TextField(label="Garmin email", value=garmin_stored[0] if garmin_stored else "")
        self.garmin_password_field = ft.TextField(
            label="Garmin password", password=True, can_reveal_password=True,
            value=garmin_stored[1] if garmin_stored else "",
        )
        self.garmin_status_label = ft.Text(self._garmin_status_text())
        self.garmin_resync_status = ft.Text()

        hevy_key = credentials.load_hevy_api_key()
        self.hevy_key_field = ft.TextField(
            label="Hevy API key (optional)", password=True, can_reveal_password=True, value=hevy_key or ""
        )
        self.hevy_status_label = ft.Text(self._hevy_status_text())
        self.hevy_resync_status = ft.Text()

        self.mfa_code_field = ft.TextField(label="Verification code", autofocus=True)
        self.mfa_dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Garmin verification code"),
            content=self.mfa_code_field,
            actions=[ft.TextButton("Submit", on_click=self._on_mfa_submit)],
        )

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

        self.dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Settings"),
            content=ft.Container(
                width=440,
                height=520,
                content=ft.Column(
                    controls=[
                        self.plan_path_field,
                        ft.Divider(),
                        ft.Text("Garmin", weight=ft.FontWeight.W_600),
                        self.garmin_email_field,
                        self.garmin_password_field,
                        ft.Row(
                            controls=[
                                ft.ElevatedButton("Connect", on_click=self._on_connect_garmin_click),
                                ft.TextButton("Disconnect", on_click=self._on_disconnect_garmin_click),
                            ]
                        ),
                        self.garmin_status_label,
                        ft.Row(
                            controls=[
                                ft.TextButton("Full re-sync", on_click=self._on_garmin_resync_click),
                                self.garmin_resync_status,
                            ]
                        ),
                        ft.Divider(),
                        ft.Text("Hevy (optional)", weight=ft.FontWeight.W_600),
                        self.hevy_key_field,
                        ft.ElevatedButton("Validate key", on_click=self._on_validate_hevy_click),
                        self.hevy_status_label,
                        ft.Row(
                            controls=[
                                ft.TextButton("Full re-sync", on_click=self._on_hevy_resync_click),
                                self.hevy_resync_status,
                            ]
                        ),
                    ],
                    scroll=ft.ScrollMode.AUTO,
                    spacing=8,
                ),
            ),
            actions=[
                ft.TextButton("Cancel", on_click=self._on_cancel),
                ft.FilledButton("Save", on_click=self._on_save),
            ],
        )

    def open(self) -> None:
        self.page.show_dialog(self.dialog)

    def _garmin_status_text(self) -> str:
        return "Garmin: Connected" if self.garmin_client.is_connected() else "Garmin: Not connected"

    def _hevy_status_text(self) -> str:
        return "Hevy: Configured" if self.hevy_client.is_configured() else "Hevy: Not configured"

    def _on_connect_garmin_click(self, _e) -> None:
        email = self.garmin_email_field.value.strip()
        password = self.garmin_password_field.value.strip()
        self.garmin_status_label.value = "Connecting..."
        self.page.update()
        self.page.run_thread(self.garmin_client.connect, email, password)

    def _on_mfa_requested(self) -> None:
        self.mfa_code_field.value = ""
        self.page.show_dialog(self.mfa_dialog)
        self.page.update()

    def _on_mfa_submit(self, _e) -> None:
        code = self.mfa_code_field.value.strip()
        self.page.pop_dialog()
        self.page.update()
        self.garmin_client.provide_mfa_code(code)

    def _on_garmin_auth_succeeded(self) -> None:
        self.garmin_status_label.value = self._garmin_status_text()
        self.page.update()
        if activity_store.count_garmin_activities() == 0:
            self.page.run_thread(self.garmin_client.sync_full_history)
        else:
            self.page.run_thread(self.garmin_client.sync_incremental)

    def _on_garmin_auth_failed(self, message: str) -> None:
        self.garmin_status_label.value = f"Garmin: {message}"
        self.page.update()

    def _on_disconnect_garmin_click(self, _e) -> None:
        self.garmin_client.disconnect()
        self.garmin_status_label.value = self._garmin_status_text()
        self.page.update()

    def _on_garmin_resync_click(self, _e) -> None:
        answer = ft.AlertDialog(
            modal=True,
            title=ft.Text("Full re-sync"),
            content=ft.Text("This refetches your entire Garmin activity history. Continue?"),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _e: self.page.pop_dialog()),
                ft.FilledButton("Continue", on_click=self._confirm_garmin_resync),
            ],
        )
        self.page.show_dialog(answer)

    def _confirm_garmin_resync(self, _e) -> None:
        self.page.pop_dialog()
        activity_store.clear_garmin_activities()
        self.garmin_resync_status.value = "Syncing..."
        self.page.update()
        self.page.run_thread(self.garmin_client.sync_full_history)

    def _on_garmin_sync_progress(self, count: int) -> None:
        self.garmin_resync_status.value = f"Syncing... {count} activities"
        self.page.update()

    def _on_garmin_sync_completed(self, total: int) -> None:
        self.garmin_resync_status.value = f"Sync complete: {total} activities"
        self.page.update()
        if self.on_saved:
            self.on_saved()

    def _on_garmin_sync_failed(self, message: str) -> None:
        self.garmin_resync_status.value = f"Sync failed: {message}"
        self.page.update()

    def _on_validate_hevy_click(self, _e) -> None:
        key = self.hevy_key_field.value.strip()
        if key:
            credentials.save_hevy_api_key(key)
        self.hevy_status_label.value = "Validating..."
        self.page.update()
        self.page.run_thread(self.hevy_client.validate_key)

    def _on_hevy_auth_succeeded(self) -> None:
        self.hevy_status_label.value = self._hevy_status_text()
        self.page.update()
        if activity_store.count_hevy_workouts() == 0:
            self.page.run_thread(self.hevy_client.sync_full_history)
        else:
            self.page.run_thread(self.hevy_client.sync_incremental)

    def _on_hevy_auth_failed(self, message: str) -> None:
        self.hevy_status_label.value = f"Hevy: {message}"
        self.page.update()

    def _on_hevy_resync_click(self, _e) -> None:
        activity_store.clear_hevy_workouts()
        self.hevy_resync_status.value = "Syncing..."
        self.page.update()
        self.page.run_thread(self.hevy_client.sync_full_history)

    def _on_hevy_sync_progress(self, count: int) -> None:
        self.hevy_resync_status.value = f"Syncing... {count} workouts"
        self.page.update()

    def _on_hevy_sync_completed(self, total: int) -> None:
        self.hevy_resync_status.value = f"Sync complete: {total} workouts"
        self.page.update()
        if self.on_saved:
            self.on_saved()

    def _on_hevy_sync_failed(self, message: str) -> None:
        self.hevy_resync_status.value = f"Sync failed: {message}"
        self.page.update()

    def _on_cancel(self, _e) -> None:
        self.page.pop_dialog()

    def _on_save(self, _e) -> None:
        self.config["plan_path"] = self.plan_path_field.value.strip()
        config_module.save_config(self.config)
        self.page.pop_dialog()
        if self.on_saved:
            self.on_saved()
