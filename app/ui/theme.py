"""Central light/dark palette and style-token module for the Flet UI.

Colors live here as data, never hardcoded per-control, so switching themes
just means re-resolving lookups and rebuilding the page's ft.Theme/dark_theme.
"""
import flet as ft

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


def detect_system_mode(page: ft.Page) -> str:
    brightness = page.platform_brightness
    if brightness == ft.Brightness.DARK:
        return "dark"
    return "light"


def resolve_mode(page: ft.Page, config_theme: str) -> str:
    if config_theme == "system":
        return detect_system_mode(page)
    if config_theme in PALETTES:
        return config_theme
    return "light"


def status_color(status: str, mode: str) -> str:
    return STATUS_COLORS.get(status, STATUS_COLORS["no_data"])[mode]


def intensity_color(intensity: str, mode: str) -> str:
    return INTENSITY_COLORS.get(intensity, INTENSITY_COLORS["moderate"])[mode]


def chart_categorical_color(bucket: str, mode: str) -> str:
    return CHART_CATEGORICAL.get(bucket, CHART_CATEGORICAL["other"])[mode]


def build_theme(mode: str) -> ft.Theme:
    p = PALETTES[mode]
    color_scheme = ft.ColorScheme(
        primary=p["accent"],
        on_primary="#ffffff",
        surface=p["surface_bg"],
        on_surface=p["text_primary"],
        on_surface_variant=p["text_secondary"],
        outline=p["surface_border"],
    )
    return ft.Theme(color_scheme=color_scheme, use_material3=True)


def apply_theme(page: ft.Page, mode: str) -> None:
    p = PALETTES[mode]
    page.theme_mode = ft.ThemeMode.DARK if mode == "dark" else ft.ThemeMode.LIGHT
    page.theme = build_theme("light")
    page.dark_theme = build_theme("dark")
    page.bgcolor = p["window_bg"]


def card_border(mode: str, accent_color: str | None = None) -> ft.Border:
    """Flat card border: subtle 1px all around, optional colored 3px left-accent."""
    p = PALETTES[mode]
    default_side = ft.BorderSide(1, p["surface_border"])
    if accent_color:
        return ft.Border(left=ft.BorderSide(3, accent_color), top=default_side, right=default_side, bottom=default_side)
    return ft.Border(top=default_side, right=default_side, bottom=default_side, left=default_side)


def card_container(mode: str, content: ft.Control, accent_color: str | None = None, padding: int = 16) -> ft.Container:
    """A card-styled container: flat, rounded corners, subtle border, optional
    colored left-accent-border for status/category."""
    p = PALETTES[mode]
    return ft.Container(
        content=content,
        bgcolor=p["surface_bg"],
        border=card_border(mode, accent_color),
        border_radius=9,
        padding=padding,
        animate_opacity=200,
    )
