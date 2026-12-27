"""Light Firefly theme: the complete Figma M3 colour schema in Light mode."""
from .theme import ThemeBase


class LightTheme(ThemeBase):
    """The 49 Material 3 Schemes roles and kit-only add-ons captured from Figma."""
    __slots__ = ()
    THEME_NAME = "light"
    SCHEMA_VERSION = 1
    FIGMA_FILE = "Material 3 Design Kit (Community)"
    FIGMA_COLLECTION = "M3"
    FIGMA_MODE = "Light"
    IS_DEFAULT_MODE = True
    CAPTURED_AT = "2026-12-27T13:11:09.593Z"
    DEFAULT_SCHEME = {
        "primary": "#6750A4",
        "surface-tint": "#6750A4",
        "on-primary": "#FFFFFF",
        "primary-container": "#EADDFF",
        "on-primary-container": "#4F378A",
        "secondary": "#625B71",
        "on-secondary": "#FFFFFF",
        "secondary-container": "#E8DEF8",
        "on-secondary-container": "#4A4459",
        "tertiary": "#7D5260",
        "on-tertiary": "#FFFFFF",
        "tertiary-container": "#FFD8E4",
        "on-tertiary-container": "#633B48",
        "error": "#B3261E",
        "on-error": "#FFFFFF",
        "error-container": "#F9DEDC",
        "on-error-container": "#852221",
        "background": "#FEF7FF",
        "on-background": "#1D1B20",
        "surface": "#FEF7FF",
        "on-surface": "#1D1B20",
        "surface-variant": "#E7E0EC",
        "on-surface-variant": "#49454F",
        "outline": "#79747E",
        "outline-variant": "#CAC4D0",
        "shadow": "#000000",
        "scrim": "#000000",
        "inverse-surface": "#322F35",
        "inverse-on-surface": "#F5EFF7",
        "inverse-primary": "#D0BCFF",
        "primary-fixed": "#EADDFF",
        "on-primary-fixed": "#21005D",
        "primary-fixed-dim": "#D0BCFF",
        "on-primary-fixed-variant": "#4F378B",
        "secondary-fixed": "#E8DEF8",
        "on-secondary-fixed": "#1D192B",
        "secondary-fixed-dim": "#CCC2DC",
        "on-secondary-fixed-variant": "#4A4458",
        "tertiary-fixed": "#FFD8E4",
        "on-tertiary-fixed": "#31111D",
        "tertiary-fixed-dim": "#EFB8C8",
        "on-tertiary-fixed-variant": "#633B48",
        "surface-dim": "#DED8E1",
        "surface-bright": "#FEF7FF",
        "surface-container-lowest": "#FFFFFF",
        "surface-container-low": "#F7F2FA",
        "surface-container": "#F3EDF7",
        "surface-container-high": "#ECE6F0",
        "surface-container-highest": "#E6E0E9",
    }
    ADD_ONS = {
        "section-background": "#F5F5F5",
    }
