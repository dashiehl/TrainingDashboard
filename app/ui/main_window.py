import logging
from datetime import date as Date, timedelta
from pathlib import Path

from PySide6.QtCore import QPropertyAnimation, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QGraphicsColorizeEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import activity_store
from app import config as config_module
from app import matching
from app import stats as stats_module
from app.garmin_client import GarminClient
from app.hevy_client import HevyClient
from app.models import TrainingPlan
from app.plan_loader import PlanLoader
from app.ui import theme
from app.ui.settings_dialog import SettingsDialog
from app.ui.stats_summary_card import StatsSummaryCard
from app.ui.stats_view import StatsView
from app.ui.today_card import TodayCard
from app.ui.weekly_strip import WeeklyStripWidget

logger = logging.getLogger(__name__)

REFRESH_INTERVAL_MS = 15 * 60 * 1000  # 15 min; Garmin's unofficial API is more rate-limit-sensitive than Strava's was
RECENT_WINDOW_DAYS = 14


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Training Dashboard")
        self.resize(760, 600)

        self.config = config_module.load_config()
        self.plan: TrainingPlan | None = None
        self._manual_refresh = False
        self.theme_mode = theme.resolve_mode(self.config.get("theme", "system"))

        activity_store.init_db()
        self.stats_controller = stats_module.StatsController()

        self.garmin_client = GarminClient(self)
        self.garmin_client.auth_succeeded.connect(self._on_garmin_auth_succeeded)
        self.garmin_client.auth_failed.connect(lambda msg: QMessageBox.warning(self, "Garmin", msg))
        self.garmin_client.sync_progress.connect(self._on_sync_progress)
        self.garmin_client.sync_completed.connect(self._on_sync_completed)
        self.garmin_client.sync_failed.connect(self._on_sync_failed)

        self.hevy_client = HevyClient(self)
        self.hevy_client.sync_progress.connect(self._on_sync_progress)
        self.hevy_client.sync_completed.connect(self._on_sync_completed)
        self.hevy_client.sync_failed.connect(self._on_sync_failed)

        self.plan_loader = PlanLoader(self.config["plan_path"])
        self.plan_loader.plan_updated.connect(self._on_plan_updated)
        self.plan_loader.load_error.connect(self._on_plan_error)

        self._build_ui()
        self._apply_theme()

        QGuiApplication.instance().styleHints().colorSchemeChanged.connect(self._on_system_scheme_changed)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._periodic_refresh)
        self.timer.start(REFRESH_INTERVAL_MS)

        self.plan_loader.reload()

        if activity_store.count_garmin_activities() > 0 or activity_store.count_hevy_workouts() > 0:
            self._rebuild_stats()
        self._render()

        if self.garmin_client.is_connected():
            self.garmin_client.sync_incremental_async()
        if self.hevy_client.is_configured():
            self.hevy_client.sync_incremental_async()

    def _build_ui(self):
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        home_tab = QWidget()
        layout = QVBoxLayout(home_tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        header_row = QHBoxLayout()
        app_title = QLabel("Training Dashboard")
        app_title.setStyleSheet("font-size: 14px; font-weight: 600;")
        header_row.addWidget(app_title)
        header_row.addStretch()

        self.theme_toggle_btn = QPushButton()
        self.theme_toggle_btn.setToolTip("Toggle light/dark theme")
        self.theme_toggle_btn.clicked.connect(self._toggle_theme)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)
        settings_btn = QPushButton("Settings")
        settings_btn.clicked.connect(self._open_settings)
        header_row.addWidget(self.theme_toggle_btn)
        header_row.addWidget(self.refresh_btn)
        header_row.addWidget(settings_btn)
        layout.addLayout(header_row)

        date_row = QHBoxLayout()
        self.date_label = QLabel()
        self.date_label.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.badge_label = QLabel()
        self.badge_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        date_row.addWidget(self.date_label)
        date_row.addStretch()
        date_row.addWidget(self.badge_label)
        layout.addLayout(date_row)

        self.today_card = TodayCard()
        layout.addWidget(self.today_card, 1)

        self.stats_summary_card = StatsSummaryCard()
        self.stats_summary_card.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        layout.addWidget(self.stats_summary_card)

        week_label = QLabel("This week")
        week_label.setStyleSheet("font-size: 12px;")
        layout.addWidget(week_label)
        self.week_label = week_label

        self.weekly_strip = WeeklyStripWidget()
        layout.addWidget(self.weekly_strip)

        self.tabs.addTab(home_tab, "Home")

        self.stats_view = StatsView()
        self.tabs.addTab(self.stats_view, "Stats")

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

    def _open_settings(self):
        dialog = SettingsDialog(self.garmin_client, self.hevy_client, self)
        if dialog.exec():
            self.config = config_module.load_config()
            self.plan_loader.set_path(self.config["plan_path"])
            self._rebuild_stats()
            self._render()

    def _toggle_theme(self):
        self.theme_mode = "dark" if self.theme_mode == "light" else "light"
        self.config["theme"] = self.theme_mode
        config_module.save_config(self.config)
        self._apply_theme()
        self._render()

    def _on_system_scheme_changed(self, _scheme):
        if self.config.get("theme", "system") == "system":
            self.theme_mode = theme.detect_system_mode()
            self._apply_theme()
            self._render()

    def _apply_theme(self):
        theme.apply_theme(self.theme_mode)
        self.today_card.apply_mode(self.theme_mode)
        self.stats_summary_card.apply_mode(self.theme_mode)
        self.stats_view.apply_mode(self.theme_mode)
        self.theme_toggle_btn.setText("☀" if self.theme_mode == "dark" else "🌙")
        palette = theme.PALETTES[self.theme_mode]
        self.week_label.setStyleSheet(f"font-size: 12px; color: {palette['text_muted']};")

    def _on_plan_updated(self, plan: TrainingPlan):
        self.plan = plan
        self.status_bar.showMessage(f"Loaded plan: {plan.plan_name}", 5000)
        self._render()

    def _on_plan_error(self, message: str):
        self.status_bar.showMessage(message, 8000)
        if not Path(self.plan_loader.plan_path).exists():
            self.plan = None
            self._render()
        else:
            # Plan file exists but failed to parse; keep last known-good data
            # visible and surface the parse error as a banner on top of it.
            self._render()
            self.today_card.show_error(message)

    def _on_garmin_auth_succeeded(self):
        if activity_store.count_garmin_activities() == 0:
            self.garmin_client.sync_full_history_async()
        else:
            self.garmin_client.sync_incremental_async()

    def _on_refresh_clicked(self):
        self._manual_refresh = True
        self.plan_loader.reload()
        did_sync = False
        if self.garmin_client.is_connected():
            self.today_card.show_loading()
            self.garmin_client.sync_incremental_async()
            did_sync = True
        if self.hevy_client.is_configured():
            self.hevy_client.sync_incremental_async()
            did_sync = True
        if not did_sync:
            self._render()
            self._flash_refresh_button()
            self._manual_refresh = False

    def _periodic_refresh(self):
        if self.garmin_client.is_connected():
            self.garmin_client.sync_incremental_async()
        if self.hevy_client.is_configured():
            self.hevy_client.sync_incremental_async()

    def _rebuild_stats(self):
        cache = self.stats_controller.rebuild()
        self.stats_view.refresh(cache)
        self.stats_summary_card.update_data(cache)

    def _on_sync_progress(self, count: int):
        self.status_bar.showMessage(f"Syncing… {count} items", 2000)

    def _on_sync_completed(self, total: int):
        self.status_bar.showMessage(f"Sync complete: {total} items", 5000)
        self._rebuild_stats()
        self._render()
        if self._manual_refresh:
            self._flash_refresh_button()
        self._manual_refresh = False

    def _on_sync_failed(self, message: str):
        self.status_bar.showMessage(f"Sync failed: {message}", 8000)
        self.today_card.show_error(f"Sync failed: {message}")
        self._manual_refresh = False

    def _render(self):
        today = Date.today()
        self.date_label.setText(today.strftime("%A, %B %d"))

        if self.plan is None:
            self.today_card.show_empty(self.config["plan_path"])
            self._set_badge(None)
            self.weekly_strip.update_week(today, {}, self.theme_mode)
            self._fade_in_today_card()
            return

        recent_start = today - timedelta(days=RECENT_WINDOW_DAYS)
        garmin_recent = activity_store.get_all_garmin_activities(start=recent_start, end=today)
        hevy_recent = activity_store.get_all_hevy_workouts(start=recent_start, end=today)
        hevy_configured = self.hevy_client.is_configured()

        today_plan = self.plan.day_for_date(today)
        if today_plan is None:
            self.today_card.show_normal(
                "No workout",
                "No plan entry for today.",
                "",
                "",
                theme.PALETTES[self.theme_mode]["surface_border"],
            )
            self._set_badge("no_data")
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

            self.today_card.show_normal(
                today_plan.workout_type, today_plan.description, target_text, actual_text, accent
            )
            self._set_badge(status)

        self._render_weekly_strip(today, garmin_recent, hevy_recent, hevy_configured)
        self._fade_in_today_card()

    def _set_badge(self, status: str | None):
        if status is None:
            self.badge_label.hide()
            return
        color = theme.status_color(status, self.theme_mode)
        self.badge_label.setText(matching.STATUS_LABELS.get(status, "Unknown"))
        self.badge_label.setStyleSheet(
            f"background: {color}; color: white; border-radius: 10px; padding: 4px 12px; font-weight: 600;"
        )
        self.badge_label.show()

    def _render_weekly_strip(self, today: Date, garmin_recent: list, hevy_recent: list, hevy_configured: bool):
        if not self.plan:
            self.weekly_strip.update_week(today, {}, self.theme_mode)
            return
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
        self.weekly_strip.update_week(today, day_infos, self.theme_mode)

    def _fade_in_today_card(self):
        effect = QGraphicsOpacityEffect(self.today_card)
        self.today_card.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(180)
        anim.setStartValue(0.4)
        anim.setEndValue(1.0)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _flash_refresh_button(self):
        effect = QGraphicsColorizeEffect(self.refresh_btn)
        effect.setColor(QColor(theme.status_color("ahead", self.theme_mode)))
        self.refresh_btn.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"strength", self)
        anim.setDuration(450)
        anim.setKeyValueAt(0.0, 0.0)
        anim.setKeyValueAt(0.5, 1.0)
        anim.setKeyValueAt(1.0, 0.0)
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
