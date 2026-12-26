class IDisplay:
    """The two presentation calls the renderer is allowed to make."""

    def show(self, surface):
        """Upload a complete 320 x 240 RGB565 frame."""
        raise NotImplementedError

    def show_region(self, surface, x, y):
        """Upload a surface containing only the replacement rectangle at x, y."""
        raise NotImplementedError
