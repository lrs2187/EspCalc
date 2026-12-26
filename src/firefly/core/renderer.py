class IRenderer:
    """Initial renderer boundary; NativeRenderer will implement it in step 2."""

    def render(self, root, surface, clip=None):
        """Draw root into surface, optionally limited to clip (x, y, width, height)."""
        raise NotImplementedError
