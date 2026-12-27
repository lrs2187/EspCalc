"""Blue DT Firefly theme: the complete Figma M3 colour schema in Blue DT mode."""
from .theme import ThemeBase


class BlueDTTheme(ThemeBase):
    """The 49 Material 3 Schemes roles and kit-only add-ons captured from Figma."""
    __slots__ = ()
    THEME_NAME = "blue-dt"
    SCHEMA_VERSION = 1
    FIGMA_FILE = "Material 3 Design Kit (Community)"
    FIGMA_COLLECTION = "M3"
    FIGMA_MODE = "Blue DT"
    IS_DEFAULT_MODE = False
    CAPTURED_AT = "2026-12-27T13:11:09.593Z"
    DEFAULT_SCHEME = {
        "primary": "#B0C6FF",
        "surface-tint": "#B0C6FF",
        "on-primary": "#152E60",
        "primary-container": "#2E4578",
        "on-primary-container": "#D9E2FF",
        "secondary": "#C0C6DC",
        "on-secondary": "#293042",
        "secondary-container": "#404659",
        "on-secondary-container": "#DCE2F9",
        "tertiary": "#E0BBDD",
        "on-tertiary": "#412742",
        "tertiary-container": "#593D5A",
        "on-tertiary-container": "#FDD7FA",
        "error": "#F2B8B5",
        "on-error": "#601410",
        "error-container": "#8C1D18",
        "on-error-container": "#F9DEDC",
        "background": "#141218",
        "on-background": "#E6E0E9",
        "surface": "#121318",
        "on-surface": "#E2E2E9",
        "surface-variant": "#33343A",
        "on-surface-variant": "#C5C6D0",
        "outline": "#8F909A",
        "outline-variant": "#44464F",
        "shadow": "#000000",
        "scrim": "#000000",
        "inverse-surface": "#E2E2E9",
        "inverse-on-surface": "#33343A",
        "inverse-primary": "#485E92",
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
        "surface-dim": "#121318",
        "surface-bright": "#38393F",
        "surface-container-lowest": "#0C0E13",
        "surface-container-low": "#1A1B21",
        "surface-container": "#1E1F25",
        "surface-container-high": "#282A2F",
        "surface-container-highest": "#33343A",
    }
    ADD_ONS = {
        "section-background": "#000000",
    }
