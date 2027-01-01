"""Thin Python boundary over the native C clipped engine."""
from ..core.renderer import IRenderer
from ..core.surface import RGB565Surface, RGB666Surface
from .scene import compile_controls, compile_node_clips


class NativeRenderer(IRenderer):
    """Compile retained controls lazily and ask the C backend to paint a clip."""
    __slots__ = ("_backend", "_root", "_scene", "_clips")

    def __init__(self, backend=None):
        self._backend = backend
        self._root = None
        self._scene = None
        self._clips = None

    def _get_backend(self):
        if self._backend is None:
            import firefly_native
            self._backend = firefly_native
        return self._backend

    def invalidate(self, root=None):
        if root is not None:
            self._root = root
        self._scene = None
        self._clips = None

    def _scene_for(self, root):
        if root is not self._root or self._scene is None:
            self._scene = compile_controls(root)
            self._root = root
        return self._scene

    def render(self, root, surface, clip=None):
        width = surface.width
        height = surface.height
        if clip is None:
            clip = (0, 0, width, height)
        if isinstance(surface, RGB666Surface):
            render_nodes = getattr(self._get_backend(), "render_nodes_clip_rgb666", None)
            if render_nodes is None:
                raise RuntimeError("native backend has no RGB666 renderer; rebuild firmware")
            scene = self._scene_for(root)
            if self._clips is None:
                self._clips = compile_node_clips(root, width, height)
            render_nodes(scene, width, height, surface.pixels, surface.width,
                         surface.height, clip, self._clips)
            return
        if not isinstance(surface, RGB565Surface):
            raise TypeError("NativeRenderer needs an RGB565Surface or RGB666Surface")
        scene = self._scene_for(root)
        if self._clips is None:
            self._clips = compile_node_clips(root, width, height)
        backend = self._get_backend()
        render_nodes = getattr(backend, "render_nodes_clip", None)
        if render_nodes is not None:
            render_nodes(scene, width, height, surface.pixels, surface.width,
                         surface.height, clip, self._clips)
        else:
            # A legacy backend has only a scene-wide clip.  Controls without a
            # subtree clip still render identically there; ScrollViewer needs
            # the per-node entry point on the real native backend.
            backend.render_clip(scene, width, height, surface.pixels,
                                surface.width, surface.height, clip)
