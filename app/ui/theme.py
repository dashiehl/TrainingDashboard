"""Central light/dark palette and style-token module.

Colors live here as data, never hardcoded per-widget, so switching themes
just means re-resolving lookups and rebuilding the global stylesheet.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

PALETTES = {
    "light": {
        "window_bg": "#f5f5f7",
        "surface_bg": "#ffffff",
        "surface_border": "#e2e2e5",
        "text_primary": "#1a1a1a",
        "text_secondary": "#5f6368",
        "text_muted": "#9aa0a6",
        "accent": "#1565c0",
        "divider": "#e8e8ea",
    },
    "dark": {
        "window_bg": "#1e1e20",
        "surface_bg": "#2a2a2d",
        "surface_border": "#3c3c40",
        "text_primary": "#f0f0f0",
        "text_secondary": "#b0b3b8",
        "text_muted": "#7a7d82",
        "accent": "#64b5f6",
        "divider": "#3a3a3d",
    },
}

# On-track vs behind vs ahead: separate axis from workout-type/intensity color.
STATUS_COLORS = {
    "ahead": {"light": "#2e7d32", "dark": "#66bb6a"},
    "on_track": {"light": "#1565c0", "dark": "#64b5f6"},
    "behind": {"light": "#c62828", "dark": "#ef5350"},
    "rest_day": {"light": "#757575", "dark": "#9aa0a6"},
    "no_data": {"light": "#bdbdbd", "dark": "#5a5d61"},
    "no_source": {"light": "#8e8e93", "dark": "#98989d"},
}

# Workout-type/intensity axis: independent of on-track status.
INTENSITY_COLORS = {
    "rest": {"light": "#9e9e9e", "dark": "#7a7d82"},
    "easy": {"light": "#1e88e5", "dark": "#4fc3f7"},
    "moderate": {"light": "#f9a825", "dark": "#ffb74d"},
    "hard": {"light": "#e53935", "dark": "#ff7043"},
}

# Categorical colors for the Stats tab's activity-type breakdown chart.
CHART_CATEGORICAL = {
    "run": {"light": "#2a78d6", "dark": "#3987e5"},
    "ride": {"light": "#1baf7a", "dark": "#199e70"},
    "lift": {"light": "#eda100", "dark": "#c98500"},
    "other": {"light": "#8e8e93", "dark": "#98989d"},
}


def detect_system_mode() -> str:
    scheme = QGuiApplication.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Dark:
        return "dark"
    return "light"


def resolve_mode(config_theme: str) -> str:
    if config_theme == "system":
        return detect_system_mode()
    if config_theme in PALETTES:
        return config_theme
    return "light"


def status_color(status: str, mode: str) -> str:
    return STATUS_COLORS.get(status, STATUS_COLORS["no_data"])[mode]


def intensity_color(intensity: str, mode: str) -> str:
    return INTENSITY_COLORS.get(intensity, INTENSITY_COLORS["moderate"])[mode]


def chart_categorical_color(bucket: str, mode: str) -> str:
    return CHART_CATEGORICAL.get(bucket, CHART_CATEGORICAL["other"])[mode]


def build_stylesheet(mode: str) -> str:
    p = PALETTES[mode]
    return f"""
        QMainWindow, QDialog {{
            background: {p['window_bg']};
        }}
        QWidget {{
            color: {p['text_primary']};
        }}
        QLabel {{
            background: transparent;
        }}
        QPushButton {{
            background: {p['surface_bg']};
            border: 1px solid {p['surface_border']};
            border-radius: 6px;
            padding: 6px 14px;
            color: {p['text_primary']};
        }}
        QPushButton:hover {{
            border-color: {p['accent']};
        }}
        QPushButton:pressed {{
            background: {p['divider']};
        }}
        QLineEdit {{
            background: {p['surface_bg']};
            border: 1px solid {p['surface_border']};
            border-radius: 6px;
            padding: 4px 8px;
            color: {p['text_primary']};
        }}
        QGroupBox {{
            border: 1px solid {p['surface_border']};
            border-radius: 8px;
            margin-top: 10px;
            padding-top: 10px;
        }}
        QStatusBar {{
            color: {p['text_muted']};
        }}
    """


def card_qss(mode: str, accent_color: str | None = None, radius: int = 9) -> str:
    p = PALETTES[mode]
    left_border = accent_color or p["surface_border"]
    return (
        f"QFrame {{ background: {p['surface_bg']}; border: 1px solid {p['surface_border']}; "
        f"border-radius: {radius}px; border-left: 3px solid {left_border}; }}"
    )


def apply_theme(mode: str) -> None:
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(build_stylesheet(mode))
