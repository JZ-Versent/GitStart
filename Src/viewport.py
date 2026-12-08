"""Zoomable camera.

Camera.x / Camera.y keep their existing meaning (world coordinates of the
top-left corner of the view), so code that does `world - camera.x` keeps
working at the default zoom. Anything drawn in world space should go through
`world_to_screen()` and `scale()` so it also works when zoomed out.
"""
import math
import pygame

from .constants import (
    SCREEN_WIDTH, SCREEN_HEIGHT, WORLD_WIDTH, WORLD_HEIGHT,
    DEFAULT_ZOOM, MIN_ZOOM, MAX_ZOOM, ZOOM_STEP, ZOOM_SMOOTHING,
)

ZOOM_IN_KEYS = (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS)
ZOOM_OUT_KEYS = (pygame.K_MINUS, pygame.K_KP_MINUS)
OVERVIEW_KEYS = (pygame.K_z,)      # toggle: whole world <-> default scale
RESET_ZOOM_KEYS = (pygame.K_HOME,)


class Camera:
    def __init__(self, x=0.0, y=0.0, zoom=DEFAULT_ZOOM):
        self.x = float(x)
        self.y = float(y)
        self.zoom = self._clamp_zoom(zoom)
        self.target_zoom = self.zoom
        self._clamp_position()

    # --- view geometry -----------------------------------------------------
    @property
    def view_width(self):
        """Width of the visible area in world units."""
        return SCREEN_WIDTH / self.zoom

    @property
    def view_height(self):
        return SCREEN_HEIGHT / self.zoom

    @property
    def center(self):
        return (self.x + self.view_width / 2, self.y + self.view_height / 2)

    def center_on(self, wx, wy):
        self.x = wx - self.view_width / 2
        self.y = wy - self.view_height / 2
        self._clamp_position()

    def follow(self, wx, wy):
        """Call once per frame with the player's world position."""
        self.center_on(wx, wy)

    def _clamp_position(self):
        vw, vh = self.view_width, self.view_height
        # If the view is bigger than the world on an axis, centre the world.
        if vw >= WORLD_WIDTH:
            self.x = (WORLD_WIDTH - vw) / 2
        else:
            self.x = min(max(self.x, 0.0), WORLD_WIDTH - vw)
        if vh >= WORLD_HEIGHT:
            self.y = (WORLD_HEIGHT - vh) / 2
        else:
            self.y = min(max(self.y, 0.0), WORLD_HEIGHT - vh)

    # --- zoom control ------------------------------------------------------
    @staticmethod
    def _clamp_zoom(z):
        return max(MIN_ZOOM, min(MAX_ZOOM, z))

    def set_zoom(self, z, smooth=True):
        self.target_zoom = self._clamp_zoom(z)
        if not smooth or ZOOM_SMOOTHING <= 0:
            self._apply_zoom(self.target_zoom)

    def zoom_in(self, steps=1):
        self.set_zoom(self.target_zoom * ZOOM_STEP ** steps)

    def zoom_out(self, steps=1):
        self.set_zoom(self.target_zoom / ZOOM_STEP ** steps)

    def reset_zoom(self):
        self.set_zoom(DEFAULT_ZOOM)

    def toggle_overview(self):
        if self.target_zoom > MIN_ZOOM * 1.001:
            self.set_zoom(MIN_ZOOM)
        else:
            self.set_zoom(DEFAULT_ZOOM)

    def _apply_zoom(self, z):
        cx, cy = self.center          # zoom around the centre of the view
        self.zoom = z
        self.center_on(cx, cy)

    def update(self, dt):
        """Ease the zoom toward its target. dt in seconds."""
        if self.zoom == self.target_zoom:
            return
        cur, tgt = math.log(self.zoom), math.log(self.target_zoom)
        t = 1.0 - math.exp(-ZOOM_SMOOTHING * dt)
        nxt = cur + (tgt - cur) * t
        self._apply_zoom(self.target_zoom if abs(tgt - nxt) < 1e-3 else math.exp(nxt))

    # --- coordinate conversion ---------------------------------------------
    def world_to_screen(self, wx, wy):
        return ((wx - self.x) * self.zoom, (wy - self.y) * self.zoom)

    def screen_to_world(self, sx, sy):
        return (sx / self.zoom + self.x, sy / self.zoom + self.y)

    def scale(self, length):
        """World length -> screen pixels."""
        return length * self.zoom

    def is_visible(self, wx, wy, radius=0.0):
        sx, sy = self.world_to_screen(wx, wy)
        r = radius * self.zoom
        return -r <= sx <= SCREEN_WIDTH + r and -r <= sy <= SCREEN_HEIGHT + r

    # --- input -------------------------------------------------------------
    def handle_event(self, event):
        """Returns True if the event was a zoom control."""
        if event.type == pygame.MOUSEWHEEL:
            if event.y > 0:
                self.zoom_in(event.y)
            elif event.y < 0:
                self.zoom_out(-event.y)
            return True
        if event.type == pygame.KEYDOWN:
            if event.key in ZOOM_IN_KEYS:
                self.zoom_in()
            elif event.key in ZOOM_OUT_KEYS:
                self.zoom_out()
            elif event.key in OVERVIEW_KEYS:
                self.toggle_overview()
            elif event.key in RESET_ZOOM_KEYS:
                self.reset_zoom()
            else:
                return False
            return True
        return False


class ScaledImageCache:
    """Caches rescaled sprites so they aren't resized every frame.

    Zoom is bucketed so a smooth zoom only creates a few dozen scaled copies.
    """
    def __init__(self, buckets_per_doubling=8):
        self._cache = {}
        self._k = buckets_per_doubling

    def get(self, image, zoom):
        bucket = round(math.log2(zoom) * self._k)
        key = (id(image), bucket)
        surf = self._cache.get(key)
        if surf is None:
            z = 2 ** (bucket / self._k)
            w = max(1, round(image.get_width() * z))
            h = max(1, round(image.get_height() * z))
            surf = pygame.transform.smoothscale(image, (w, h)) if z != 1 else image
            self._cache[key] = surf
        return surf
