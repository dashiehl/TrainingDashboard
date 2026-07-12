"""Home tab: today's date + status badge, the today card (planned vs actual,
with empty/loading/error states), a compact stats summary, and the 7-day
mini strip."""
from datetime import date as Date, timedelta

import flet as ft
import flet_charts as fc

from app import stats as stats_module
from app.ui import theme


class HomeView:
    def __init__(self, on_summary_click=None):
        self._mode = "light"
        self._on_summary_click = on_summary_click

        self.date_label = ft.Text(size=20, weight=ft.FontWeight.W_600)
        self.badge_label = ft.Container(
            content=ft.Text(size=12, weight=ft.FontWeight.W_600, color="#ffffff"),
            padding=ft.Padding(12, 4, 12, 4),
            border_radius=10,
            visible=False,
        )
        date_row = ft.Row(
            controls=[self.date_label, ft.Container(expand=True), self.badge_label],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        )

        # -- today card: banner (loading/error) + planned/actual columns, or an empty-state page --
        self.today_banner = ft.Text(visible=False, italic=True)
        self.workout_type_label = ft.Text(size=18, weight=ft.FontWeight.W_600)
        self.description_label = ft.Text()
        self.target_label = ft.Text()
        self.actual_label = ft.Text()

        self._content_page = ft.Row(
            controls=[
                ft.Column(
                    controls=[ft.Text("Planned", size=12), self.workout_type_label, self.description_label, self.target_label],
                    expand=1,
                ),
                ft.Column(controls=[ft.Text("Actual", size=12), self.actual_label], expand=1),
            ],
            spacing=24,
        )
        self._empty_message = ft.Text("No training plan found.", size=16, weight=ft.FontWeight.W_600)
        self._empty_path = ft.Text()
        self._empty_page = ft.Column(
            controls=[
                self._empty_message,
                self._empty_path,
                ft.Text("Set the plan file location in Settings."),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            visible=False,
        )
        self._today_card_inner = ft.Column(controls=[self.today_banner, self._content_page, self._empty_page])
        self.today_card = theme.card_container("light", self._today_card_inner)

        # -- stats summary --
        self.summary_totals_label = ft.Text("No data yet", color=None)
        self.summary_sparkline = fc.LineChart(data_series=[], height=60, width=160)
        summary_row = ft.Row(
            controls=[
                ft.Column(controls=[ft.Text("This week", weight=ft.FontWeight.W_600), self.summary_totals_label], expand=1),
                self.summary_sparkline,
            ],
        )
        self.summary_card = ft.Container(
            content=summary_row,
            on_click=self._handle_summary_click,
            border_radius=9,
            padding=12,
        )

        # -- weekly strip --
        self.week_label = ft.Text("This week", size=12)
        self.weekly_strip_row = ft.Row(spacing=8)

        self.view = ft.Column(
            controls=[
                date_row,
                self.today_card,
                self.summary_card,
                self.week_label,
                self.weekly_strip_row,
            ],
            spacing=16,
            expand=True,
        )

    def _handle_summary_click(self, _e):
        if self._on_summary_click:
            self._on_summary_click()

    def apply_mode(self, mode: str) -> None:
        self._mode = mode
        p = theme.PALETTES[mode]
        self.description_label.color = p["text_secondary"]
        self.target_label.color = p["text_secondary"]
        self.today_banner.color = p["text_secondary"]
        self._empty_path.color = p["text_muted"]
        self.week_label.color = p["text_muted"]
        self.summary_card.bgcolor = p["surface_bg"]
        self.summary_card.border = ft.Border(
            top=ft.BorderSide(1, p["surface_border"]),
            right=ft.BorderSide(1, p["surface_border"]),
            bottom=ft.BorderSide(1, p["surface_border"]),
            left=ft.BorderSide(1, p["surface_border"]),
        )
        self.summary_totals_label.color = p["text_secondary"]

    def show_normal(self, workout_type: str, description: str, target_text: str, actual_text: str, accent_color: str) -> None:
        self.today_card.border = theme.card_border(self._mode, accent_color)
        self.today_banner.visible = False
        self.workout_type_label.value = workout_type.title()
        self.description_label.value = description
        self.target_label.value = target_text
        self.actual_label.value = actual_text
        self._content_page.visible = True
        self._empty_page.visible = False

    def show_loading(self) -> None:
        self.today_banner.value = "Loading activity data..."
        self.today_banner.visible = True

    def show_error(self, message: str) -> None:
        self.today_card.border = theme.card_border(self._mode, theme.status_color("behind", self._mode))
        self.today_banner.value = message
        self.today_banner.visible = True

    def show_empty(self, plan_path: str) -> None:
        self.today_card.border = theme.card_border(self._mode)
        self.today_banner.visible = False
        self._empty_path.value = plan_path
        self._content_page.visible = False
        self._empty_page.visible = True

    def set_badge(self, status_text: str | None, color: str | None) -> None:
        if status_text is None:
            self.badge_label.visible = False
            return
        self.badge_label.content.value = status_text
        self.badge_label.bgcolor = color
        self.badge_label.visible = True

    def set_date(self, today: Date) -> None:
        self.date_label.value = today.strftime("%A, %B %d")

    def update_week(self, today: Date, day_infos: dict, mode: str) -> None:
        p = theme.PALETTES[mode]
        self.weekly_strip_row.controls.clear()
        start = today - timedelta(days=today.weekday())
        for offset in range(7):
            d = start + timedelta(days=offset)
            workout_type, status = day_infos.get(d, ("", "no_data"))
            is_today = d == today
            border_color = p["accent"] if is_today else p["surface_border"]
            border_width = 2 if is_today else 1
            side = ft.BorderSide(border_width, border_color)
            tile = ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(d.strftime("%a\n%m/%d"), size=11, text_align=ft.TextAlign.CENTER, weight=ft.FontWeight.W_600),
                        ft.Text((workout_type or "-").title(), size=10, text_align=ft.TextAlign.CENTER, color=p["text_secondary"]),
                        ft.Text("●", size=14, text_align=ft.TextAlign.CENTER, color=theme.status_color(status, mode)),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=2,
                ),
                bgcolor=p["surface_bg"],
                border=ft.Border(top=side, right=side, bottom=side, left=side),
                border_radius=8,
                padding=6,
                expand=1,
            )
            self.weekly_strip_row.controls.append(tile)

    def update_summary(self, cache: stats_module.StatsCache, mode: str) -> None:
        weekly_totals = stats_module.totals_by_period(cache.garmin_activities, cache.hevy_workouts, "week")
        if not weekly_totals:
            self.summary_totals_label.value = "No activities synced yet."
            self.summary_sparkline.data_series = []
            return

        this_week = weekly_totals[-1]
        self.summary_totals_label.value = (
            f"{this_week.distance_km:.1f} km  ·  {this_week.moving_time_min:.0f} min  ·  "
            f"{this_week.elevation_gain_m:.0f} m gain"
        )

        recent = weekly_totals[-8:]
        points = [fc.LineChartDataPoint(i, w.distance_km) for i, w in enumerate(recent)]
        self.summary_sparkline.data_series = [
            fc.LineChartData(points=points, color=theme.PALETTES[mode]["accent"], curved=True, stroke_width=2)
        ]
