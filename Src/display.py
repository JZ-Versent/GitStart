"""Window / fullscreen handling.

The game renders at a fixed logical resolution (SCREEN_WIDTH x SCREEN_HEIGHT).
pygame.SCALED makes SDL stretch that to the window or the monitor (with
letterboxing), so all game code keeps using the same coordinates in both
modes, and mouse positions are mapped back automatically.
"""
import pygame

from .constants import SCREEN_WIDTH, SCREEN_HEIGHT, WINDOW_TITLE


class Display:
    def __init__(self, fullscreen=False):
        pygame.display.set_caption(WINDOW_TITLE)
        self.fullscreen = False
        self.screen = self._set_mode(fullscreen=False)
        if fullscreen:
            self.toggle_fullscreen()

    def _set_mode(self, fullscreen):
        flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else 0)
        try:
            return pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT), flags, vsync=1)
        except pygame.error:
            return pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT), flags)

    def toggle_fullscreen(self):
        """Switch between windowed and fullscreen. Returns the screen surface."""
        try:
            ok = pygame.display.toggle_fullscreen() == 1
        except pygame.error:
            ok = False
        self.fullscreen = not self.fullscreen
        if ok:
            self.screen = pygame.display.get_surface()
        else:
            # Some drivers can't toggle in place; recreate the window instead.
            try:
                self.screen = self._set_mode(self.fullscreen)
            except pygame.error as exc:
                print(f"Fullscreen switch failed ({exc}); staying windowed.")
                self.fullscreen = False
                self.screen = self._set_mode(False)
        return self.screen

    def handle_event(self, event):
        """F11 or Alt+Enter toggles fullscreen. Returns True if handled."""
        if event.type == pygame.KEYDOWN:
            alt_enter = event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and event.mod & pygame.KMOD_ALT
            if event.key == pygame.K_F11 or alt_enter:
                self.toggle_fullscreen()
                return True
        return False
