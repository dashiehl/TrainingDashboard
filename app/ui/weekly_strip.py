"""Compact 7-day mini view shown below the main today card."""
from datetime import date as Date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.ui import theme


class DayTile(QFrame):
    def __init__(self, day_label: str, workout_type: str, status: str, is_today: bool, mode: str):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        palette = theme.PALETTES[mode]
        border_color = palette["accent"] if is_today else palette["surface_border"]
        border_width = 2 if is_today else 1
        self.setStyleSheet(
            f"QFrame {{ background: {palette['surface_bg']}; "
            f"border: {border_width}px solid {border_color}; border-radius: 8px; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        day_lbl = QLabel(day_label)
        day_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        day_lbl.setStyleSheet(f"font-weight: 600; color: {palette['text_primary']};")

        type_lbl = QLabel(workout_type.title())
        type_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        type_lbl.setStyleSheet(f"color: {palette['text_secondary']};")

        dot = QLabel("●")
        dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dot.setStyleSheet(f"color: {theme.status_color(status, mode)}; font-size: 16px;")

        layout.addWidget(day_lbl)
        layout.addWidget(type_lbl)
        layout.addWidget(dot)


class WeeklyStripWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)

    def update_week(self, today: Date, day_infos: dict[Date, tuple[str, str]], mode: str) -> None:
        """day_infos maps date -> (workout_type, status) for the 7-day window."""
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        start = today - timedelta(days=today.weekday())
        for offset in range(7):
            d = start + timedelta(days=offset)
            workout_type, status = day_infos.get(d, ("", "no_data"))
            label = d.strftime("%a\n%m/%d")
            tile = DayTile(label, workout_type or "-", status, is_today=(d == today), mode=mode)
            self._layout.addWidget(tile)
