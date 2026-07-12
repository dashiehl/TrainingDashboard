"""Full-detail analytics tab: totals, personal records, trend charts,
activity-type breakdown, and a custom date-range filter."""
from datetime import date as Date, timedelta

import flet as ft
import flet_charts as fc

from app import stats as stats_module
from app.ui import theme

PERIODS = ["week", "month", "year"]
BUCKET_ORDER = ["run", "ride", "lift", "other"]
PACE_BUCKET_TITLES = {
    "5k": "Fastest 5k",
    "10k": "Fastest 10k",
    "half_marathon": "Fastest half marathon",
    "marathon": "Fastest marathon",
}


class StatsView:
    def __init__(self):
        self.mode = "light"
        self.cache: stats_module.StatsCache | None = None
        self.period = "week"
        self._earliest = Date.today()
        self._slider_days = 1

        self.range_min_slider = ft.Slider(min=0, max=1, value=0, on_change=self._on_range_changed, expand=True)
        self.range_max_slider = ft.Slider(min=0, max=1, value=1, on_change=self._on_range_changed, expand=True)
        self.range_label = ft.Text(text_align=ft.TextAlign.CENTER)
        self.range_card = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text("Date range", weight=ft.FontWeight.W_600),
                    ft.Row(controls=[self.range_min_slider, self.range_max_slider]),
                    self.range_label,
                ]
            ),
            border_radius=9,
            padding=16,
        )

        self.period_buttons = {
            period: ft.FilledButton(period.title(), on_click=lambda _e, p=period: self._on_period_changed(p))
            if period == self.period
            else ft.OutlinedButton(period.title(), on_click=lambda _e, p=period: self._on_period_changed(p))
            for period in PERIODS
        }
        self.totals_rows = ft.Column(spacing=4)
        self.totals_card = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Text("Totals", weight=ft.FontWeight.W_600),
                            ft.Container(expand=True),
                            *self.period_buttons.values(),
                        ]
                    ),
                    ft.Row(
                        controls=[
                            ft.Text("Period", weight=ft.FontWeight.W_600, expand=1),
                            ft.Text("Distance (km)", weight=ft.FontWeight.W_600, expand=1),
                            ft.Text("Time (min)", weight=ft.FontWeight.W_600, expand=1),
                            ft.Text("Elevation (m)", weight=ft.FontWeight.W_600, expand=1),
                        ]
                    ),
                    self.totals_rows,
                ]
            ),
            border_radius=9,
            padding=16,
        )

        self.pr_grid = ft.Row(wrap=True, spacing=12, run_spacing=12)
        self.pr_card = ft.Container(
            content=ft.Column(controls=[ft.Text("Personal records", weight=ft.FontWeight.W_600), self.pr_grid]),
            border_radius=9,
            padding=16,
        )

        self.mileage_chart = fc.LineChart(data_series=[], height=140)
        self.pace_chart = fc.LineChart(data_series=[], height=140)
        self.hr_chart = fc.LineChart(data_series=[], height=140)
        self.trend_card = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text("Trends", weight=ft.FontWeight.W_600),
                    ft.Text("Mileage (km/day)", size=12),
                    self.mileage_chart,
                    ft.Text("Pace (min/km, running)", size=12),
                    self.pace_chart,
                    ft.Text("Average heart rate (bpm)", size=12),
                    self.hr_chart,
                ]
            ),
            border_radius=9,
            padding=16,
        )

        self.breakdown_chart = fc.PieChart(sections=[], height=160)
        self.breakdown_rows = ft.Column(spacing=4)
        self.breakdown_card = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text("Breakdown by type", weight=ft.FontWeight.W_600),
                    self.breakdown_chart,
                    self.breakdown_rows,
                ]
            ),
            border_radius=9,
            padding=16,
        )

        self.strength_rows = ft.Column(spacing=4)
        self.strength_card = ft.Container(
            content=ft.Column(controls=[ft.Text("Strength (Hevy)", weight=ft.FontWeight.W_600), self.strength_rows]),
            border_radius=9,
            padding=16,
        )

        self.view = ft.Column(
            controls=[
                self.range_card,
                self.totals_card,
                self.pr_card,
                self.trend_card,
                self.breakdown_card,
                self.strength_card,
            ],
            spacing=20,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
        )

    # ---- theming ----

    def apply_mode(self, mode: str) -> None:
        self.mode = mode
        p = theme.PALETTES[mode]
        for card in (
            self.range_card,
            self.totals_card,
            self.pr_card,
            self.trend_card,
            self.breakdown_card,
            self.strength_card,
        ):
            card.bgcolor = p["surface_bg"]
            card.border = theme.card_border(mode)
        for chart in (self.mileage_chart, self.pace_chart, self.hr_chart, self.breakdown_chart):
            chart.bgcolor = p["surface_bg"]
        if self.cache is not None:
            self._redraw()

    # ---- data ----

    def refresh(self, cache: stats_module.StatsCache) -> None:
        self.cache = cache
        earliest = stats_module.earliest_activity_date(cache.garmin_activities, cache.hevy_workouts)
        today = Date.today()

        had_range_before = self.range_min_slider.max > 0
        prev_min, prev_max = self.range_min_slider.value, self.range_max_slider.value

        self._earliest = earliest or today
        self._slider_days = max((today - self._earliest).days, 1)
        self.range_min_slider.max = self._slider_days
        self.range_max_slider.max = self._slider_days
        if had_range_before:
            self.range_min_slider.value = min(prev_min, self._slider_days)
            self.range_max_slider.value = min(max(prev_max, prev_min), self._slider_days)
        else:
            self.range_min_slider.value = 0
            self.range_max_slider.value = self._slider_days

        self._redraw()

    def _on_period_changed(self, period: str) -> None:
        self.period = period
        self._update_totals()
        self.view.update()

    def _on_range_changed(self, _e) -> None:
        if self.range_min_slider.value > self.range_max_slider.value:
            self.range_min_slider.value, self.range_max_slider.value = (
                self.range_max_slider.value,
                self.range_min_slider.value,
            )
        self._redraw()

    def _resolved_range(self) -> tuple[Date, Date]:
        if self.cache is None:
            today = Date.today()
            return today, today
        start = self._earliest + timedelta(days=int(self.range_min_slider.value))
        end = self._earliest + timedelta(days=int(self.range_max_slider.value))
        return start, end

    def _redraw(self) -> None:
        if self.cache is None:
            return
        start, end = self._resolved_range()
        self.range_label.value = f"{start.strftime('%b %d, %Y')} - {end.strftime('%b %d, %Y')}"
        self._update_totals()
        self._update_prs()
        self._update_trends(start, end)
        self._update_breakdown(start, end)
        self._update_strength()
        self.view.update()

    def _update_totals(self) -> None:
        start, end = self._resolved_range()
        garmin = stats_module.filter_by_date_range(self.cache.garmin_activities, start, end)
        totals = stats_module.totals_by_period(garmin, [], self.period)
        self.totals_rows.controls = [
            ft.Row(
                controls=[
                    ft.Text(t.period_label, expand=1),
                    ft.Text(f"{t.distance_km:.1f}", expand=1),
                    ft.Text(f"{t.moving_time_min:.0f}", expand=1),
                    ft.Text(f"{t.elevation_gain_m:.0f}", expand=1),
                ]
            )
            for t in totals
        ]

    def _update_prs(self) -> None:
        prs = self.cache.prs
        streak = self.cache.streak
        cards = []

        for bucket, title in PACE_BUCKET_TITLES.items():
            pr = prs.pace_buckets.get(bucket)
            if pr:
                minutes = int(pr.pace_min_per_km)
                seconds = int(round((pr.pace_min_per_km % 1) * 60))
                value = f"{minutes}:{seconds:02d} /km"
                sub = f"{pr.name} - {pr.date.strftime('%b %d, %Y')}"
            else:
                value, sub = "-", "No qualifying activity yet"
            cards.append((title, value, sub))

        for sport_type, pr in prs.sport_speed.items():
            cards.append((f"Fastest {sport_type}", f"{pr.avg_speed_kmh:.1f} km/h", f"{pr.name} - {pr.date.strftime('%b %d, %Y')}"))

        if prs.longest_run:
            lr = prs.longest_run
            cards.append(("Longest run", f"{lr['distance_km']:.1f} km", f"{lr['name']} - {lr['date'].strftime('%b %d, %Y')}"))
        if prs.most_elevation:
            me = prs.most_elevation
            cards.append(("Most elevation gain", f"{me['elevation_gain_m']:.0f} m", f"{me['name']} - {me['date'].strftime('%b %d, %Y')}"))

        streak_sub = "Not currently active" if streak.current_length == 0 else f"Current streak: {streak.current_length} days"
        cards.append(("Longest streak", f"{streak.longest_length} days", streak_sub))

        p = theme.PALETTES[self.mode]
        self.pr_grid.controls = [
            ft.Container(
                content=ft.Column(
                    controls=[
                        ft.Text(title, size=11, color=p["text_secondary"]),
                        ft.Text(value, size=16, weight=ft.FontWeight.W_600),
                        ft.Text(sub, size=10, color=p["text_muted"]),
                    ],
                    spacing=2,
                ),
                bgcolor=p["surface_bg"],
                border=theme.card_border(self.mode, p["accent"]),
                border_radius=9,
                padding=10,
                width=180,
            )
            for title, value, sub in cards
        ]

    def _update_trends(self, start: Date, end: Date) -> None:
        accent = theme.PALETTES[self.mode]["accent"]
        for chart, metric in (
            (self.mileage_chart, "distance_km"),
            (self.pace_chart, "pace_min_per_km"),
            (self.hr_chart, "avg_heartrate"),
        ):
            points_data = stats_module.trend_series(self.cache.garmin_activities, metric, start, end)
            points = [fc.LineChartDataPoint(i, pt.value) for i, pt in enumerate(points_data) if pt.value is not None]
            chart.data_series = [fc.LineChartData(points=points, color=accent, curved=True, stroke_width=2)] if points else []

    def _update_breakdown(self, start: Date, end: Date) -> None:
        garmin = stats_module.filter_by_date_range(self.cache.garmin_activities, start, end)
        hevy = [
            w
            for w in self.cache.hevy_workouts
            if w.get("start_time") and start.isoformat() <= w["start_time"][:10] <= end.isoformat()
        ]
        breakdown = stats_module.type_breakdown(garmin, hevy)

        sections = []
        rows = []
        for bucket in BUCKET_ORDER:
            total = breakdown.get(bucket)
            if not total or total.moving_time_min <= 0:
                continue
            color = theme.chart_categorical_color(bucket, self.mode)
            sections.append(fc.PieChartSection(value=total.pct_of_total_time, color=color, title=bucket.title()))
            rows.append(
                ft.Row(
                    controls=[
                        ft.Text(bucket.title(), expand=1),
                        ft.Text(f"{total.distance_km:.1f}", expand=1),
                        ft.Text(f"{total.moving_time_min:.0f}", expand=1),
                        ft.Text(f"{total.pct_of_total_time:.0f}%", expand=1),
                    ]
                )
            )
        self.breakdown_chart.sections = sections
        self.breakdown_rows.controls = rows

    def _update_strength(self) -> None:
        heaviest = self.cache.hevy_prs.heaviest_set_by_exercise
        weekly_volume = self.cache.hevy_prs.weekly_volume_kg
        rows = []
        if not heaviest:
            rows.append(ft.Text("No Hevy data synced yet.", color=theme.PALETTES[self.mode]["text_muted"]))
        else:
            for name, info in sorted(heaviest.items()):
                date_text = info["date"].strftime("%b %d, %Y") if info["date"] else ""
                rows.append(ft.Text(f"{name}: {info['weight_kg']:.1f} kg x {info.get('reps') or '?'} ({date_text})"))
            if weekly_volume:
                latest = weekly_volume[-1]
                rows.append(ft.Text(f"This week's volume: {latest['volume_kg']:.0f} kg", weight=ft.FontWeight.W_600))
        self.strength_rows.controls = rows
