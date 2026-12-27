"""Blue LT Firefly theme: the complete Figma M3 colour schema in Blue LT mode."""
from .theme import ThemeBase


class BlueLTTheme(ThemeBase):
    """The 49 Material 3 Schemes roles and kit-only add-ons captured from Figma."""
    __slots__ = ()
    THEME_NAME = "blue-lt"
    SCHEMA_VERSION = 1
    FIGMA_FILE = "Material 3 Design Kit (Community)"
    FIGMA_COLLECTION = "M3"
    FIGMA_MODE = "Blue LT"
    IS_DEFAULT_MODE = False
    CAPTURED_AT = "2026-12-27T13:11:09.593Z"
    DEFAULT_SCHEME = {
        "primary": "#485E92",
        "surface-tint": "#485E92",
        "on-primary": "#FFFFFF",
        "primary-container": "#ADC3FE",
        "on-primary-container": "#324574",
        "secondary": "#585F72",
        "on-secondary": "#FFFFFF",
        "secondary-container": "#D9DFF6",
        "on-secondary-container": "#404659",
        "tertiary": "#735573",
        "on-tertiary": "#FFFFFF",
        "tertiary-container": "#FBD4F7",
        "on-tertiary-container": "#593D5A",
        "error": "#B3261E",
        "on-error": "#FFFFFF",
        "error-container": "#F9DEDC",
        "on-error-container": "#8C1D18",
        "background": "#FDF7FF",
        "on-background": "#1D1B20",
        "surface": "#FAF8FF",
        "on-surface": "#1A1B21",
        "surface-variant": "#E2E2E9",
        "on-surface-variant": "#44464F",
        "outline": "#757780",
        "outline-variant": "#C5C6D0",
        "shadow": "#000000",
        "scrim": "#000000",
        "inverse-surface": "#282A2F",
        "inverse-on-surface": "#EEEDF4",
        "inverse-primary": "#B0C6FF",
        "primary-fixed": "#ADC3FE",
        "on-primary-fixed": "#001946",
        "primary-fixed-dim": "#92A8E1",
        "on-primary-fixed-variant": "#324574",
        "secondary-fixed": "#D9DFF6",
        "on-secondary-fixed": "#151B2C",
        "secondary-fixed-dim": "#C0C6DC",
        "on-secondary-fixed-variant": "#404659",
        "tertiary-fixed": "#FBD4F7",
        "on-tertiary-fixed": "#2A122C",
        "tertiary-fixed-dim": "#E0BBDD",
        "on-tertiary-fixed-variant": "#593D5A",
        "surface-dim": "#DAD9E0",
        "surface-bright": "#FAF8FF",
        "surface-container-lowest": "#FFFFFF",
        "surface-container-low": "#F4F3FA",
        "surface-container": "#EEEDF4",
        "surface-container-high": "#E8E7EF",
        "surface-container-highest": "#E2E2E9",
    }
    ADD_ONS = {
        "section-background": "#F5F5F5",
    }
