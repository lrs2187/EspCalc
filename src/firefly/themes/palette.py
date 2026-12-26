"""Firefly colour atoms: raw 8-bit sRGB values, never used directly by UI.

A palette hue/tone is the smallest reusable colour decision.  Atoms carry no
widget or screen meaning: semantic roles (theme.py) and then component tokens
(for example ``status_back_foreground``) point at them.  A future colour
scheme only has to remap semantic roles; raster assets stay unchanged.
"""

PALETTE = {
    # Neutral ramp, from darkest ink to lightest paper.
    "neutral-0": (0, 0, 0),          # #000000
    "neutral-10": (29, 27, 32),      # #1D1B20
    "neutral-30": (73, 69, 79),      # #49454F
    "neutral-40": (98, 91, 113),     # #625B71
    "neutral-50": (121, 116, 126),   # #79747E
    "neutral-80": (202, 196, 208),   # #CAC4D0
    "neutral-90": (231, 224, 236),   # #E7E0EC
    "neutral-96": (243, 237, 247),   # #F3EDF7 (TextField / light containers)
    "neutral-98": (254, 247, 255),   # #FEF7FF
    "neutral-100": (255, 255, 255),  # #FFFFFF
    "purple-40": (103, 80, 164),     # #6750A4
}
