import logging
import threading
import time
from datetime import date as Date, timedelta

import flet as ft

from app import activity_store
from app import config as config_module
from app import matching
from app import stats as stats_module
from app.garmin_client import GarminClient
from app.hevy_client import HevyClient
from app.models import TrainingPlan
from app.plan_loader import PlanLoader
from app.ui import theme
from app.ui.home_view import HomeView
from app.ui.settings_view import SettingsView
from app.ui.stats_view import StatsView

logger = logging.getLogger(__name__)

REFRESH_INTERVAL_SEC = 15 * 60  # Garmin's unofficial API is more rate-limit-sensitive than Strava's was
RECENT_WINDOW_DAYS = 14


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        page.title = "Training Dashboard"
        page.window.width = 900
        page.window.height = 720

        config_module.seed_credentials_from_env_if_empty()
        activity_store.init_db()

        self.config = config_module.load_config()
        self.plan: TrainingPlan | None = None
        self.theme_mode = theme.resolve_mode(page, self.config.get("theme", "system"))

        self.garmin_client = GarminClient()
        self.hevy_client = HevyClient()
        self.stats_controller = stats_module.StatsController()

        self.garmin_client.sync_completed.connect(lambda _total: self._on_sync_completed())
        self.garmin_client.sync_failed.connect(self._on_sync_failed)
        self.hevy_client.sync_completed.connect(lambda _total: self._on_sync_completed())
        self.hevy_client.sync_failed.connect(self._on_sync_failed)

        self.plan_loader = PlanLoader(self.config["plan_path"])
        self.plan_loader.plan_updated.connect(self._on_plan_updated)
        self.plan_loader.load_error.connect(self._on_plan_error)

        self.home_view = HomeView(on_summary_click=self._go_to_stats)
        self.stats_view = StatsView()
        self.settings_view = SettingsView(page, self.config, self.garmin_client, self.hevy_client, on_saved=self._on_settings_saved)

        self._build_ui()
        self._apply_theme()

        self.plan_loader.reload()
        if activity_store.count_garmin_activities() > 0 or activity_store.count_hevy_workouts() > 0:
            self._rebuild_stats()
        self._render()

        self._start_refresh_loop()

    def _build_ui(self) -> None:
        self.theme_toggle_btn = ft.IconButton(icon=ft.Icons.DARK_MODE, on_click=self._toggle_theme)
        self.refresh_btn = ft.IconButton(icon=ft.Icons.REFRESH, on_click=self._on_refresh_clicked)
        settings_btn = ft.IconButton(icon=ft.Icons.SETTINGS, on_click=lambda _e: self.settings_view.open())

        header_row = ft.Row(
            controls=[
                ft.Text("Training Dashboard", size=14, weight=ft.FontWeight.W_600),
                ft.Container(expand=True),
                self.theme_toggle_btn,
                self.refresh_btn,
                settings_btn,
            ]
        )

        self.content_container = ft.Container(content=self.home_view.view, expand=True)

        self.page.navigation_bar = ft.NavigationBar(
            selected_index=0,
            on_change=self._on_nav_change,
            destinations=[
                ft.NavigationBarDestination(icon=ft.Icons.HOME, label="Home"),
                ft.NavigationBarDestination(icon=ft.Icons.BAR_CHART, label="Stats"),
            ],
        )

        self.page.add(
            ft.Column(
                controls=[header_row, self.content_container],
                spacing=16,
                expand=True,
            )
        )

    def _on_nav_change(self, e: ft.ControlEvent) -> None:
        index = e.control.selected_index
        self.content_container.content = self.home_view.view if index == 0 else self.stats_view.view
        self.page.update()

    def _go_to_stats(self) -> None:
        self.page.navigation_bar.selected_index = 1
        self.content_container.content = self.stats_view.view
        self.page.update()

    # ---- theme ----

    def _toggle_theme(self, _e) -> None:
        self.theme_mode = "dark" if self.theme_mode == "light" else "light"
        self.config["theme"] = self.theme_mode
        config_module.save_config(self.config)
        self._apply_theme()
        self._render()

    def _apply_theme(self) -> None:
        theme.apply_theme(self.page, self.theme_mode)
        self.home_view.apply_mode(self.theme_mode)
        self.stats_view.apply_mode(self.theme_mode)
        self.theme_toggle_btn.icon = ft.Icons.LIGHT_MODE if self.theme_mode == "dark" else ft.Icons.DARK_MODE
        self.page.update()

    # ---- settings ----

    def _on_settings_saved(self) -> None:
        self.config = config_module.load_config()
        self.plan_loader.set_path(self.config["plan_path"])
        self._rebuild_stats()
        self._render()

    # ---- plan file ----

    def _on_plan_updated(self, plan: TrainingPlan) -> None:
        self.plan = plan
        self._render()

    def _on_plan_error(self, message: str) -> None:
        logger.warning(message)
        from pathlib import Path

        if not Path(self.plan_loader.plan_path).exists():
            self.plan = None
        self._render()
        if self.plan is not None:
            self.home_view.show_error(message)
            self.page.update()

    # ---- sync ----

    def _on_refresh_clicked(self, _e) -> None:
        self.plan_loader.check_for_changes()
        if self.garmin_client.is_connected():
            self.home_view.show_loading()
            self.page.update()
            self.page.run_thread(self.garmin_client.sync_incremental)
        if self.hevy_client.is_configured():
            self.page.run_thread(self.hevy_client.sync_incremental)
        if not self.garmin_client.is_connected() and not self.hevy_client.is_configured():
            self._render()

    def _on_sync_completed(self) -> None:
        self._rebuild_stats()
        self._render()

    def _on_sync_failed(self, message: str) -> None:
        self.home_view.show_error(f"Sync failed: {message}")
        self.page.update()

    def _rebuild_stats(self) -> None:
        cache = self.stats_controller.rebuild()
        self.stats_view.refresh(cache)
        self.home_view.update_summary(cache, self.theme_mode)

    def _start_refresh_loop(self) -> None:
        def loop():
            while True:
                time.sleep(REFRESH_INTERVAL_SEC)
                self.page.run_thread(self._periodic_refresh)

        threading.Thread(target=loop, daemon=True).start()

    def _periodic_refresh(self) -> None:
        self.plan_loader.check_for_changes()
        if self.garmin_client.is_connected():
            self.garmin_client.sync_incremental()
        if self.hevy_client.is_configured():
            self.hevy_client.sync_incremental()

    # ---- rendering ----

    def _render(self) -> None:
        today = Date.today()
        self.home_view.set_date(today)

        if self.plan is None:
            self.home_view.show_empty(self.config["plan_path"])
            self.home_view.set_badge(None, None)
            self.home_view.update_week(today, {}, self.theme_mode)
            self.page.update()
            return

        recent_start = today - timedelta(days=RECENT_WINDOW_DAYS)
        garmin_recent = activity_store.get_all_garmin_activities(start=recent_start, end=today)
        hevy_recent = activity_store.get_all_hevy_workouts(start=recent_start, end=today)
        hevy_configured = self.hevy_client.is_configured()

        today_plan = self.plan.day_for_date(today)
        if today_plan is None:
            self.home_view.show_normal(
                "No workout", "No plan entry for today.", "", "", theme.PALETTES[self.theme_mode]["surface_border"]
            )
            self.home_view.set_badge(matching.STATUS_LABELS["no_data"], theme.status_color("no_data", self.theme_mode))
        else:
            tm = today_plan.target_metrics
            target_parts = []
            if tm.distance_km:
                target_parts.append(f"{tm.distance_km} km")
            if tm.duration_min:
                target_parts.append(f"{tm.duration_min} min")
            if tm.intensity:
                target_parts.append(tm.intensity)
            target_text = "Target: " + ", ".join(target_parts) if target_parts else ""

            if today_plan.workout_type == "lift":
                match = matching.find_hevy_match(today, hevy_recent) if hevy_configured else None
                if match:
                    dur = matching.hevy_duration_min(match)
                    actual_text = f"{match.get('title', 'Workout')}: {dur:.0f} min, {len(match.get('sets', []))} sets"
                elif hevy_configured:
                    actual_text = "No matching Hevy workout found yet."
                else:
                    actual_text = "Connect Hevy in Settings to track lift days."
            else:
                match = matching.find_garmin_match(today_plan.workout_type, today, garmin_recent)
                if match:
                    dist_km = (match.get("distance", 0) or 0) / 1000
                    dur_min = (match.get("duration", 0) or 0) / 60
                    actual_text = f"{match.get('name', 'Activity')}: {dist_km:.1f} km, {dur_min:.0f} min"
                else:
                    actual_text = "No matching Garmin activity found yet."

            status = matching.compute_status(today_plan.workout_type, tm, match, hevy_configured=hevy_configured)
            intensity = matching.normalize_intensity(today_plan.workout_type, tm.intensity)
            accent = theme.intensity_color(intensity, self.theme_mode)

            self.home_view.show_normal(today_plan.workout_type, today_plan.description, target_text, actual_text, accent)
            self.home_view.set_badge(
                matching.STATUS_LABELS.get(status, "Unknown"), theme.status_color(status, self.theme_mode)
            )

        self._render_weekly_strip(today, garmin_recent, hevy_recent, hevy_configured)
        self.page.update()

    def _render_weekly_strip(self, today: Date, garmin_recent: list, hevy_recent: list, hevy_configured: bool) -> None:
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=6)
        day_infos = {}
        for day in self.plan.days_in_range(start, end):
            if day.workout_type == "lift":
                match = matching.find_hevy_match(day.date, hevy_recent) if hevy_configured else None
            else:
                match = matching.find_garmin_match(day.workout_type, day.date, garmin_recent)
            status = matching.compute_status(day.workout_type, day.target_metrics, match, hevy_configured=hevy_configured)
            day_infos[day.date] = (day.workout_type, status)
        self.home_view.update_week(today, day_infos, self.theme_mode)


def main(page: ft.Page):
    logging.basicConfig(level=logging.INFO)
    App(page)


if __name__ == "__main__":
    ft.run(main)
