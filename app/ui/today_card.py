"""The large, primary-focus card showing today's plan vs actual, plus the
empty-plan and loading/error inline states."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.ui import theme


class TodayCard(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "light"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(10)

        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.hide()
        outer.addWidget(self.banner)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack)

        self._content_page = self._build_content_page()
        self._empty_page = self._build_empty_page()
        self.stack.addWidget(self._content_page)
        self.stack.addWidget(self._empty_page)

    def _build_content_page(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)

        planned_col = QVBoxLayout()
        self.workout_type_label = QLabel()
        self.workout_type_label.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.description_label = QLabel()
        self.description_label.setWordWrap(True)
        self.target_label = QLabel()
        planned_col.addWidget(QLabel("Planned"))
        planned_col.addWidget(self.workout_type_label)
        planned_col.addWidget(self.description_label)
        planned_col.addWidget(self.target_label)
        planned_col.addStretch()

        actual_col = QVBoxLayout()
        self.actual_label = QLabel()
        self.actual_label.setWordWrap(True)
        actual_col.addWidget(QLabel("Actual"))
        actual_col.addWidget(self.actual_label)
        actual_col.addStretch()

        layout.addLayout(planned_col, 1)
        layout.addLayout(actual_col, 1)
        return page

    def _build_empty_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message = QLabel("No training plan found.")
        message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        message.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.empty_path_label = QLabel()
        self.empty_path_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_path_label.setWordWrap(True)
        hint = QLabel("Set the plan file location in Settings.")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(message)
        layout.addWidget(self.empty_path_label)
        layout.addWidget(hint)
        return page

    def apply_mode(self, mode: str) -> None:
        self.mode = mode
        palette = theme.PALETTES[mode]
        self.banner.setStyleSheet(
            f"color: {palette['text_secondary']}; font-style: italic;"
        )
        self.description_label.setStyleSheet(f"color: {palette['text_secondary']};")
        self.target_label.setStyleSheet(f"color: {palette['text_secondary']};")
        self.empty_path_label.setStyleSheet(f"color: {palette['text_muted']};")

    def show_normal(
        self,
        workout_type: str,
        description: str,
        target_text: str,
        actual_text: str,
        accent_color: str,
    ) -> None:
        self.setStyleSheet(theme.card_qss(self.mode, accent_color))
        self.banner.hide()
        self.workout_type_label.setText(workout_type.title())
        self.description_label.setText(description)
        self.target_label.setText(target_text)
        self.actual_label.setText(actual_text)
        self.stack.setCurrentWidget(self._content_page)

    def show_loading(self) -> None:
        self.banner.setText("Loading activity data…")
        self.banner.show()

    def show_error(self, message: str) -> None:
        self.setStyleSheet(theme.card_qss(self.mode, theme.status_color("behind", self.mode)))
        self.banner.setText(message)
        self.banner.show()

    def show_empty(self, plan_path: str) -> None:
        self.setStyleSheet(theme.card_qss(self.mode))
        self.banner.hide()
        self.empty_path_label.setText(plan_path)
        self.stack.setCurrentWidget(self._empty_page)
