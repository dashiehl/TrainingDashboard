"""Full-detail analytics tab: totals, personal records, trend charts,
activity-type breakdown, strength (Hevy) summary, and a custom date-range filter."""
from datetime import date as Date, timedelta

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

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


class StatsView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "light"
        self.cache: stats_module.StatsCache | None = None
        self.period = "week"
        self._slider_days = 1
        self._earliest = Date.today()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(16, 16, 16, 16)
        self.content_layout.setSpacing(20)

        self._build_range_section()
        self._build_totals_section()
        self._build_pr_section()
        self._build_trend_section()
        self._build_breakdown_section()
        self._build_strength_section()
        self.content_layout.addStretch()

    # ---- section builders ----

    def _build_range_section(self):
        self.range_card = QFrame()
        layout = QVBoxLayout(self.range_card)
        title = QLabel("Date range")
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)

        slider_row = QHBoxLayout()
        self.range_min_slider = QSlider(Qt.Orientation.Horizontal)
        self.range_max_slider = QSlider(Qt.Orientation.Horizontal)
        self.range_min_slider.valueChanged.connect(self._on_range_changed)
        self.range_max_slider.valueChanged.connect(self._on_range_changed)
        slider_row.addWidget(self.range_min_slider)
        slider_row.addWidget(self.range_max_slider)
        layout.addLayout(slider_row)

        self.range_label = QLabel()
        self.range_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.range_label)

        self.content_layout.addWidget(self.range_card)

    def _build_totals_section(self):
        self.totals_card = QFrame()
        layout = QVBoxLayout(self.totals_card)

        header_row = QHBoxLayout()
        title = QLabel("Totals")
        title.setStyleSheet("font-weight: 600;")
        header_row.addWidget(title)
        header_row.addStretch()

        self.period_buttons = {}
        self.period_button_group = QButtonGroup(self)
        self.period_button_group.setExclusive(True)
        for period in PERIODS:
            btn = QPushButton(period.title())
            btn.setCheckable(True)
            btn.setChecked(period == self.period)
            btn.clicked.connect(lambda _checked, p=period: self._on_period_changed(p))
            self.period_button_group.addButton(btn)
            header_row.addWidget(btn)
            self.period_buttons[period] = btn
        layout.addLayout(header_row)

        self.totals_table = QTableWidget(0, 4)
        self.totals_table.setHorizontalHeaderLabels(["Period", "Distance (km)", "Time (min)", "Elevation (m)"])
        self.totals_table.verticalHeader().setVisible(False)
        self.totals_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.totals_table)

        self.content_layout.addWidget(self.totals_card)

    def _build_pr_section(self):
        self.pr_card = QFrame()
        layout = QVBoxLayout(self.pr_card)
        title = QLabel("Personal records")
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)

        self.pr_grid = QGridLayout()
        layout.addLayout(self.pr_grid)

        self.content_layout.addWidget(self.pr_card)

    def _build_trend_section(self):
        self.trend_card = QFrame()
        layout = QVBoxLayout(self.trend_card)
        title = QLabel("Trends")
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)

        self.mileage_plot = pg.PlotWidget(title="Mileage (km/day)")
        self.pace_plot = pg.PlotWidget(title="Pace (min/km, running)")
        self.hr_plot = pg.PlotWidget(title="Average heart rate (bpm)")
        for plot in (self.mileage_plot, self.pace_plot, self.hr_plot):
            plot.setMinimumHeight(160)
            layout.addWidget(plot)

        self.content_layout.addWidget(self.trend_card)

    def _build_breakdown_section(self):
        self.breakdown_card = QFrame()
        layout = QVBoxLayout(self.breakdown_card)
        title = QLabel("Breakdown by type")
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)

        self.breakdown_plot = pg.PlotWidget()
        self.breakdown_plot.setFixedHeight(60)
        self.breakdown_plot.hideAxis("left")
        self.breakdown_plot.hideAxis("bottom")
        self.breakdown_plot.setMouseEnabled(x=False, y=False)
        self.breakdown_plot.setMenuEnabled(False)
        layout.addWidget(self.breakdown_plot)

        self.breakdown_table = QTableWidget(0, 4)
        self.breakdown_table.setHorizontalHeaderLabels(["Type", "Distance (km)", "Time (min)", "% of time"])
        self.breakdown_table.verticalHeader().setVisible(False)
        self.breakdown_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.breakdown_table)

        self.content_layout.addWidget(self.breakdown_card)

    def _build_strength_section(self):
        self.strength_card = QFrame()
        layout = QVBoxLayout(self.strength_card)
        title = QLabel("Strength (Hevy)")
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)

        self.strength_rows_layout = QVBoxLayout()
        layout.addLayout(self.strength_rows_layout)

        self.content_layout.addWidget(self.strength_card)

    # ---- theming ----

    def apply_mode(self, mode: str) -> None:
        self.mode = mode
        card_style = theme.card_qss(mode)
        for card in (self.range_card, self.totals_card, self.pr_card, self.trend_card, self.breakdown_card, self.strength_card):
            card.setStyleSheet(card_style)
        palette = theme.PALETTES[mode]
        for plot in (self.mileage_plot, self.pace_plot, self.hr_plot, self.breakdown_plot):
            plot.setBackground(palette["surface_bg"])
        if self.cache is not None:
            self._redraw()

    # ---- data ----

    def refresh(self, cache: stats_module.StatsCache) -> None:
        self.cache = cache
        earliest = stats_module.earliest_activity_date(cache.garmin_activities, cache.hevy_workouts)
        today = Date.today()

        prev_min, prev_max = self.range_min_slider.value(), self.range_max_slider.value()
        had_range_before = self.range_min_slider.maximum() > 0

        self._earliest = earliest or today
        self._slider_days = max((today - self._earliest).days, 1)
        self.range_min_slider.setRange(0, self._slider_days)
        self.range_max_slider.setRange(0, self._slider_days)
        if had_range_before:
            self.range_min_slider.setValue(min(prev_min, self._slider_days))
            self.range_max_slider.setValue(min(max(prev_max, prev_min), self._slider_days))
        else:
            self.range_min_slider.setValue(0)
            self.range_max_slider.setValue(self._slider_days)

        self._redraw()

    def _on_period_changed(self, period: str) -> None:
        self.period = period
        self._update_totals_table()

    def _on_range_changed(self, _value: int) -> None:
        sender = self.sender()
        if self.range_min_slider.value() > self.range_max_slider.value():
            sender.blockSignals(True)
            if sender is self.range_min_slider:
                self.range_min_slider.setValue(self.range_max_slider.value())
            else:
                self.range_max_slider.setValue(self.range_min_slider.value())
            sender.blockSignals(False)
        self._redraw()

    def _resolved_range(self) -> tuple[Date, Date]:
        if self.cache is None:
            today = Date.today()
            return today, today
        start = self._earliest + timedelta(days=self.range_min_slider.value())
        end = self._earliest + timedelta(days=self.range_max_slider.value())
        return start, end

    def _redraw(self) -> None:
        if self.cache is None:
            return
        start, end = self._resolved_range()
        self.range_label.setText(f"{start.strftime('%b %d, %Y')} — {end.strftime('%b %d, %Y')}")
        self._update_totals_table()
        self._update_pr_section()
        self._update_trend_charts(start, end)
        self._update_breakdown(start, end)
        self._update_strength()

    def _hevy_in_range(self, start: Date, end: Date) -> list[dict]:
        return [
            w
            for w in self.cache.hevy_workouts
            if w.get("start_time") and start.isoformat() <= w["start_time"][:10] <= end.isoformat()
        ]

    def _update_totals_table(self) -> None:
        if self.cache is None:
            return
        start, end = self._resolved_range()
        garmin = stats_module.filter_by_date_range(self.cache.garmin_activities, start, end)
        hevy = self._hevy_in_range(start, end)
        totals = stats_module.totals_by_period(garmin, hevy, self.period)
        self.totals_table.setRowCount(len(totals))
        for row, t in enumerate(totals):
            self.totals_table.setItem(row, 0, QTableWidgetItem(t.period_label))
            self.totals_table.setItem(row, 1, QTableWidgetItem(f"{t.distance_km:.1f}"))
            self.totals_table.setItem(row, 2, QTableWidgetItem(f"{t.moving_time_min:.0f}"))
            self.totals_table.setItem(row, 3, QTableWidgetItem(f"{t.elevation_gain_m:.0f}"))

    def _update_pr_section(self) -> None:
        while self.pr_grid.count():
            item = self.pr_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        prs = self.cache.prs
        streak = self.cache.streak
        cards = []

        for bucket, title in PACE_BUCKET_TITLES.items():
            pr = prs.pace_buckets.get(bucket)
            if pr:
                minutes = int(pr.pace_min_per_km)
                seconds = int(round((pr.pace_min_per_km % 1) * 60))
                value = f"{minutes}:{seconds:02d} /km"
                sub = f"{pr.name} · {pr.date.strftime('%b %d, %Y')}"
            else:
                value, sub = "—", "No qualifying activity yet"
            cards.append((title, value, sub))

        for sport_type, pr in prs.sport_speed.items():
            cards.append(
                (f"Fastest {sport_type}", f"{pr.avg_speed_kmh:.1f} km/h", f"{pr.name} · {pr.date.strftime('%b %d, %Y')}")
            )

        if prs.longest_run:
            lr = prs.longest_run
            cards.append(("Longest run", f"{lr['distance_km']:.1f} km", f"{lr['name']} · {lr['date'].strftime('%b %d, %Y')}"))
        if prs.most_elevation:
            me = prs.most_elevation
            cards.append(
                ("Most elevation gain", f"{me['elevation_gain_m']:.0f} m", f"{me['name']} · {me['date'].strftime('%b %d, %Y')}")
            )

        streak_sub = "Not currently active" if streak.current_length == 0 else f"Current streak: {streak.current_length} days"
        cards.append(("Longest streak", f"{streak.longest_length} days", streak_sub))

        cols = 3
        accent = theme.PALETTES[self.mode]["accent"]
        for i, (title, value, sub) in enumerate(cards):
            card = QFrame()
            card.setStyleSheet(theme.card_qss(self.mode, accent))
            card_layout = QVBoxLayout(card)
            title_lbl = QLabel(title)
            title_lbl.setStyleSheet(f"color: {theme.PALETTES[self.mode]['text_secondary']}; font-size: 11px;")
            value_lbl = QLabel(value)
            value_lbl.setStyleSheet("font-size: 16px; font-weight: 600;")
            sub_lbl = QLabel(sub)
            sub_lbl.setWordWrap(True)
            sub_lbl.setStyleSheet(f"color: {theme.PALETTES[self.mode]['text_muted']}; font-size: 10px;")
            card_layout.addWidget(title_lbl)
            card_layout.addWidget(value_lbl)
            card_layout.addWidget(sub_lbl)
            self.pr_grid.addWidget(card, i // cols, i % cols)

    def _update_trend_charts(self, start: Date, end: Date) -> None:
        accent = theme.PALETTES[self.mode]["accent"]
        pen = pg.mkPen(color=accent, width=2)

        for plot, metric in (
            (self.mileage_plot, "distance_km"),
            (self.pace_plot, "pace_min_per_km"),
            (self.hr_plot, "avg_heartrate"),
        ):
            plot.clear()
            points = stats_module.trend_series(self.cache.garmin_activities, metric, start, end)
            xs = list(range(len(points)))
            ys = [p.value for p in points]
            plotted_xs = [x for x, y in zip(xs, ys) if y is not None]
            plotted_ys = [y for y in ys if y is not None]
            if plotted_xs:
                plot.plot(plotted_xs, plotted_ys, pen=pen, symbol=None)

    def _update_breakdown(self, start: Date, end: Date) -> None:
        garmin = stats_module.filter_by_date_range(self.cache.garmin_activities, start, end)
        hevy = self._hevy_in_range(start, end)
        breakdown = stats_module.type_breakdown(garmin, hevy)

        self.breakdown_plot.clear()
        x_offset = 0.0
        for bucket in BUCKET_ORDER:
            total = breakdown.get(bucket)
            if not total or total.moving_time_min <= 0:
                continue
            color = theme.chart_categorical_color(bucket, self.mode)
            bar = pg.BarGraphItem(
                x0=[x_offset], x1=[x_offset + total.pct_of_total_time], y0=[0], y1=[1], brush=color, pen=None
            )
            self.breakdown_plot.addItem(bar)
            x_offset += total.pct_of_total_time
        self.breakdown_plot.setXRange(0, 100)
        self.breakdown_plot.setYRange(-0.5, 1.5)

        self.breakdown_table.setRowCount(len(BUCKET_ORDER))
        for row, bucket in enumerate(BUCKET_ORDER):
            total = breakdown.get(bucket)
            self.breakdown_table.setItem(row, 0, QTableWidgetItem(bucket.title()))
            if total:
                self.breakdown_table.setItem(row, 1, QTableWidgetItem(f"{total.distance_km:.1f}"))
                self.breakdown_table.setItem(row, 2, QTableWidgetItem(f"{total.moving_time_min:.0f}"))
                self.breakdown_table.setItem(row, 3, QTableWidgetItem(f"{total.pct_of_total_time:.0f}%"))
            else:
                for col in (1, 2, 3):
                    self.breakdown_table.setItem(row, col, QTableWidgetItem("—"))

    def _update_strength(self) -> None:
        while self.strength_rows_layout.count():
            item = self.strength_rows_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        palette = theme.PALETTES[self.mode]
        heaviest = self.cache.hevy_prs.heaviest_set_by_exercise
        weekly_volume = self.cache.hevy_prs.weekly_volume_kg

        if not heaviest:
            lbl = QLabel("No Hevy data synced yet.")
            lbl.setStyleSheet(f"color: {palette['text_muted']};")
            self.strength_rows_layout.addWidget(lbl)
            return

        for name, info in sorted(heaviest.items()):
            date_text = info["date"].strftime("%b %d, %Y") if info["date"] else ""
            lbl = QLabel(f"{name}: {info['weight_kg']:.1f} kg × {info.get('reps') or '?'} ({date_text})")
            self.strength_rows_layout.addWidget(lbl)

        if weekly_volume:
            latest = weekly_volume[-1]
            vol_lbl = QLabel(f"This week's volume: {latest['volume_kg']:.0f} kg")
            vol_lbl.setStyleSheet("font-weight: 600;")
            self.strength_rows_layout.addWidget(vol_lbl)
