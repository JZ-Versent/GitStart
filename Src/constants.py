SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720

WORLD_WIDTH = 3180*5
WORLD_HEIGHT = 1080*5

FPS = 60

BACKGROUND_COLOR = (0, 0, 0)

SECONDS_PER_GAME_DAY = 300

PHYSICS_SCALE = 25

ENGINE_THRUST = {
    1: 100,
    2: 150,
    3: 225,
    4: 340,
    5: 500
}

ENGINE_FUEL_RATE = {
    1: 0.1,
    2: 0.2,
    3: 0.3,
    4: 0.4,
    5: 0.5
}

# --- Viewport / zoom ---------------------------------------------------------
# Zoom is "screen pixels per world unit". 1.0 is the current default scale.
DEFAULT_ZOOM = 1.0
MAX_ZOOM = DEFAULT_ZOOM            # closest the player can zoom in
# Furthest the player can zoom out: the whole world fits in the window.
# The window renders at a fixed logical resolution (see display.py), so this
# stays correct in fullscreen as well.
MIN_ZOOM = min(SCREEN_WIDTH / WORLD_WIDTH, SCREEN_HEIGHT / WORLD_HEIGHT)
ZOOM_STEP = 1.15                   # zoom multiplier per wheel notch / key press
ZOOM_SMOOTHING = 12.0              # higher = snappier, 0 = instant

WINDOW_TITLE = "Space Trading Simulation"

# Info panels above planets, stations, ships and wrecks are hidden below this
# zoom (they're fixed-size text and would bury the map when zoomed out).
# Planet names are still shown as small labels.
PANEL_MIN_ZOOM = 0.5

# Smallest on-screen size for world objects when zoomed out, so they stay
# visible as markers instead of shrinking to nothing.
MIN_SHIP_SCALE = 0.4        # ships/wrecks never drawn below 40% of full size
MIN_SPRITE_PIXELS = 10      # planet/station sprites never smaller than this
MIN_PLAYER_RADIUS = 5
