"""Backlight level model shared by firmware, driver and settings UI.

The panel backlight is a 16-level setting.  Levels are spaced evenly in
CIE 1976 lightness (L* 20..100) and converted to the relative luminance
that the LED must produce; the PWM duty cycle implements that luminance.
That keeps each step looking similar to the eye instead of bunching the
visible change at the dim end.
"""

BACKLIGHT_KEY = "backlight"
BACKLIGHT_LEVELS = 16
BACKLIGHT_MIN = 1
BACKLIGHT_MAX = 16
BACKLIGHT_DEFAULT = 16
# The AO3400A + LED load switches cleanly at 20 kHz, above audible hiss.
BACKLIGHT_PWM_HZ = 20000
BACKLIGHT_DUTY_MAX = 65535
# Index i -> level i+1.  L* = 20 + 80*i/15, Y = ((L*+16)/116)**3,
# duty = round(65535 * Y).  Level 16 is exactly 100 %.
BACKLIGHT_DUTY = (
    1959, 2965, 4267, 5903, 7913, 10333, 13202, 16558,
    20440, 24885, 29932, 35620, 41986, 49068, 56905, 65535,
)


def normalize_backlight_level(value):
    """Return a valid level, falling back to full brightness."""
    if (isinstance(value, int) and not isinstance(value, bool) and
            BACKLIGHT_MIN <= value <= BACKLIGHT_MAX):
        return value
    return BACKLIGHT_DEFAULT


def read_backlight_level(settings):
    """Read the saved level without mutating the store."""
    if settings is None:
        return BACKLIGHT_DEFAULT
    try:
        data = settings.load()
    except Exception:
        return BACKLIGHT_DEFAULT
    if not isinstance(data, dict):
        return BACKLIGHT_DEFAULT
    return normalize_backlight_level(data.get(BACKLIGHT_KEY))


def backlight_duty(value):
    """Map a level, or legacy True/False enable, to a 16-bit PWM duty."""
    if isinstance(value, bool):
        return BACKLIGHT_DUTY_MAX if value else 0
    if isinstance(value, int):
        if value == 0:
            return 0
        if BACKLIGHT_MIN <= value <= BACKLIGHT_MAX:
            return BACKLIGHT_DUTY[value - 1]
    # Unknown input fails safe to fully lit; a black screen is unrecoverable.
    return BACKLIGHT_DUTY_MAX


__all__ = [
    "BACKLIGHT_KEY", "BACKLIGHT_LEVELS", "BACKLIGHT_MIN", "BACKLIGHT_MAX",
    "BACKLIGHT_DEFAULT", "BACKLIGHT_PWM_HZ", "BACKLIGHT_DUTY_MAX",
    "BACKLIGHT_DUTY", "normalize_backlight_level", "read_backlight_level",
    "backlight_duty",
]
