"""Shared value normalization for text controls."""


def single_line(text):
    """Flatten editor text for the single-line TextField display.

    The field keeps the real edited value (including EXE newlines); its
    compact presentation shows those breaks as spaces.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")
