"""Compact Home-screen summary: this week's totals + a mileage sparkline,
click-through to the full Stats tab."""
from datetime import date as Date, timedelta

import pyqtgraph as pg
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from app import stats as stats_module
from app.ui import theme


class StatsSummaryCard(QFrame):
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "light"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(100)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(20)

        totals_col = QVBoxLayout()
        title = QLabel("This week")
        title.setStyleSheet("font-weight: 600;")
        self.totals_label = QLabel("No data yet")
        self.totals_label.setWordWrap(True)
        totals_col.addWidget(title)
        totals_col.addWidget(self.totals_label)
        totals_col.addStretch()

        self.sparkline = pg.PlotWidget()
        self.sparkline.setFixedWidth(160)
        self.sparkline.hideAxis("bottom")
        self.sparkline.hideAxis("left")
        self.sparkline.setMouseEnabled(x=False, y=False)
        self.sparkline.setMenuEnabled(False)

        layout.addLayout(totals_col, 1)
        layout.addWidget(self.sparkline)

    def mousePressEvent(self, event):  # noqa: N802 (Qt override)
        self.clicked.emit()
        super().mousePressEvent(event)

    def apply_mode(self, mode: str) -> None:
        self.mode = mode
        palette = theme.PALETTES[mode]
        self.setStyleSheet(theme.card_qss(mode))
        self.totals_label.setStyleSheet(f"color: {palette['text_secondary']};")
        self.sparkline.setBackground(palette["surface_bg"])

    def update_data(self, cache: stats_module.StatsCache) -> None:
        weekly_totals = stats_module.totals_by_period(cache.activities, "week")
        if not weekly_totals:
            self.totals_label.setText("No activities synced yet.")
            self.sparkline.clear()
            return

        this_week = weekly_totals[-1]
        self.totals_label.setText(
            f"{this_week.distance_km:.1f} km  ·  {this_week.moving_time_min:.0f} min  ·  "
            f"{this_week.elevation_gain_m:.0f} m gain"
        )

        recent = weekly_totals[-8:]
        xs = list(range(len(recent)))
        ys = [w.distance_km for w in recent]
        self.sparkline.clear()
        pen = pg.mkPen(color=theme.PALETTES[self.mode]["accent"], width=2)
        self.sparkline.plot(xs, ys, pen=pen, symbol=None)
