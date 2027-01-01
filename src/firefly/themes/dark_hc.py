"""Dark High Contrast Firefly theme: the complete Figma M3 colour schema in Dark High Contrast mode."""
from .theme import ThemeBase


class DarkHCTheme(ThemeBase):
    """The 49 Material 3 Schemes roles and kit-only add-ons captured from Figma."""
    __slots__ = ()
    THEME_NAME = "dark-hc"
    SCHEMA_VERSION = 1
    FIGMA_FILE = "Material 3 Design Kit (Community)"
    FIGMA_COLLECTION = "M3"
    FIGMA_MODE = "Dark High Contrast"
    IS_DEFAULT_MODE = False
    CAPTURED_AT = "2026-12-27T13:11:09.593Z"
    DEFAULT_SCHEME = {
        "primary": "#FFF9FF",
        "surface-tint": "#CFBDFE",
        "on-primary": "#000000",
        "primary-container": "#D3C1FF",
        "on-primary-container": "#000000",
        "secondary": "#FFF9FF",
        "on-secondary": "#000000",
        "secondary-container": "#D3C1FF",
        "on-secondary-container": "#000000",
        "tertiary": "#FFF9F9",
        "on-tertiary": "#000000",
        "tertiary-container": "#FFB7CD",
        "on-tertiary-container": "#000000",
        "error": "#FFF9F9",
        "on-error": "#000000",
        "error-container": "#FFB9B3",
        "on-error-container": "#000000",
        "background": "#141218",
        "on-background": "#E6E0E9",
        "surface": "#141218",
        "on-surface": "#FFFFFF",
        "surface-variant": "#49454E",
        "on-surface-variant": "#FFF9FF",
        "outline": "#CEC8D4",
        "outline-variant": "#CEC8D4",
        "shadow": "#000000",
        "scrim": "#000000",
        "inverse-surface": "#E6E0E9",
        "inverse-on-surface": "#000000",
        "inverse-primary": "#2F2056",
        "primary-fixed": "#EDE2FF",
        "on-primary-fixed": "#000000",
        "primary-fixed-dim": "#D3C1FF",
        "on-primary-fixed-variant": "#1B0942",
        "secondary-fixed": "#EDE2FF",
        "on-secondary-fixed": "#000000",
        "secondary-fixed-dim": "#D3C1FF",
        "on-secondary-fixed-variant": "#1B0942",
        "tertiary-fixed": "#FFDFE7",
        "on-tertiary-fixed": "#000000",
        "tertiary-fixed-dim": "#FFB7CD",
        "on-tertiary-fixed-variant": "#330218",
        "surface-dim": "#141218",
        "surface-bright": "#3B383E",
        "surface-container-lowest": "#0F0D13",
        "surface-container-low": "#1D1B20",
        "surface-container": "#211F24",
        "surface-container-high": "#2B292F",
        "surface-container-highest": "#36343A",
    }
    ADD_ONS = {
        "section-background": "#000000",
    }
