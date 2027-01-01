"""Decimal result formatting: 16 significant digits, trailing zeros trimmed."""

from math import isfinite

DISPLAY_DIGITS = 16
# Fixed notation for 10^-9 <= |x| < 10^16; scientific otherwise.
MIN_FIXED_EXPONENT = -9
MAX_FIXED_EXPONENT = 15
# Built once: MicroPython does not reliably support the dynamic "%.*e" form.
_SCI_FORMAT = "%." + str(DISPLAY_DIGITS - 1) + "e"


def format_result(value):
    """Format a finite float for the result line."""
    if not isfinite(value):
        raise ValueError("cannot format a non-finite value")
    if value == 0.0:
        return "0"  # also turns -0.0 into "0"
    sign = "-" if value < 0 else ""
    magnitude = -value if value < 0 else value
    # Rounding to DISPLAY_DIGITS significant digits hides binary noise such as
    # 0.1 + 0.2 == 0.30000000000000004 while keeping double precision.
    sci = _SCI_FORMAT % magnitude
    mantissa, exponent_text = sci.split("e")
    exponent = int(exponent_text)
    digits = mantissa.replace(".", "").rstrip("0")
    if MIN_FIXED_EXPONENT <= exponent <= MAX_FIXED_EXPONENT:
        if exponent >= 0:
            integer_digits = exponent + 1
            if len(digits) <= integer_digits:
                body = digits + "0" * (integer_digits - len(digits))
            else:
                body = digits[:integer_digits] + "." + digits[integer_digits:]
        else:
            body = "0." + "0" * (-exponent - 1) + digits
        return sign + body
    if len(digits) > 1:
        mantissa = digits[0] + "." + digits[1:]
    else:
        mantissa = digits
    exponent_sign = "+" if exponent >= 0 else "-"
    return sign + mantissa + "E" + exponent_sign + str(abs(exponent))
