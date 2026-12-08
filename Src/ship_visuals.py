import math

import pygame

from .entities.ship_profile import profile_of, PROFILES
from .constants import MIN_SHIP_SCALE

#
# Ship drawing. Each profile has its own silhouette and colour, so the kinds of
# ships in the fleet can be told apart at a glance:
#
#   trader   yellow triangle             stock ship
#   hauler   orange bulky hexagon        big hold
#   courier  cyan long thin dart         fast engines
#   armed    green triangle, gun barrels carries weapons
#   pirate   red swept-wing              armed and aggressive
#   dead     grey X                      derelict
#
# Overlays show condition: a red hull outline for damage, an orange ring for a
# limping ship, a flashing red ring for a disabled one, and a blue ring for a
# ship out of fuel.
#

COLOURS = {
    "trader": (255, 235, 60),
    "hauler": (255, 150, 40),
    "courier": (60, 220, 255),
    "armed": (130, 230, 90),
    "pirate": (255, 60, 60),
    "dead": (110, 110, 120),
}

LABELS = {
    "trader": "Trader",
    "hauler": "Hauler (big hold)",
    "courier": "Courier (fast)",
    "armed": "Armed trader",
    "pirate": "Pirate",
    "dead": "Derelict",
}

# Outlines in ship space: +x is the nose, one unit = 1 pixel at size 1.
SHAPES = {
    "trader": [(12, 0), (-8, 7), (-8, -7)],
    "hauler": [(11, 0), (6, 8), (-9, 9), (-12, 0), (-9, -9), (6, -8)],
    "courier": [(17, 0), (-4, 4), (-10, 3), (-10, -3), (-4, -4)],
    "armed": [(12, 0), (-8, 7), (-8, -7)],
    "pirate": [(13, 0), (2, 4), (-7, 11), (-4, 0), (-7, -11), (2, -4)],
}

PALE_RED = (255, 80, 80)
LIMP_COLOUR = (255, 150, 0)
FUEL_COLOUR = (80, 140, 255)


def _transform(points, sx, sy, angle, scale=1.0):
    c, s = math.cos(angle), math.sin(angle)
    return [
        (sx + (x * c - y * s) * scale, sy + (x * s + y * c) * scale)
        for x, y in points
    ]


def _heading(ship):
    speed = math.hypot(ship.velocity_x, ship.velocity_y)
    if speed > 0.5:
        ship.heading = math.atan2(ship.velocity_y, ship.velocity_x)
    return ship.heading


def view_scale(zoom):
    """On-screen scale for ship icons: follows the camera zoom, but never
    smaller than MIN_SHIP_SCALE so ships stay visible when zoomed out."""
    return max(zoom, MIN_SHIP_SCALE)


def draw_wreck(screen, wreck, sx, sy, zoom=1.0):
    colour = COLOURS["dead"]
    k = view_scale(zoom)
    r = max(2, round(7 * k))
    width = 2 if k > 0.6 else 1
    pygame.draw.line(screen, colour, (sx - r, sy - r), (sx + r, sy + r), width)
    pygame.draw.line(screen, colour, (sx - r, sy + r), (sx + r, sy - r), width)
    pygame.draw.circle(screen, colour, (int(sx), int(sy)), r + 2, 1)

    # A dot marks a wreck that still has cargo worth salvaging.
    if any(wreck.inventory.get(g, 0) > 0 for g in ("food", "minerals", "fuel", "dark_matter")):
        pygame.draw.circle(screen, (200, 200, 90), (int(sx), int(sy)), max(1, round(3 * k)))


def draw_ship(screen, ship, sx, sy, seconds=0.0, zoom=1.0):
    """Draw one live ship centred on (sx, sy). `seconds` drives the flashing,
    `zoom` is the camera zoom."""
    profile = profile_of(ship)
    colour = COLOURS[profile]
    angle = _heading(ship)

    # Bigger holds look bigger.
    scale = (1.0 + max(0, ship.cargo_capacity - 100) / 400.0) * view_scale(zoom)

    if ship.disabled:
        colour = tuple(int(c * 0.45) for c in colour)

    outline = _transform(SHAPES[profile], sx, sy, angle, scale)
    pygame.draw.polygon(screen, colour, outline)

    # Weapons: a barrel per weapon level above the first, on armed ships.
    if profile in ("armed", "pirate"):
        for i in range(ship.weapon_level - 1):
            offset = (i - (ship.weapon_level - 2) / 2.0) * 5
            gun = _transform([(8, offset), (15, offset)], sx, sy, angle, scale)
            pygame.draw.line(screen, colour, gun[0], gun[1], 2)

    # Engines: bright exhaust dots on fast ships.
    if ship.engine_level >= 3:
        for i in range(ship.engine_level - 2):
            flame = _transform([(-12 - 3 * i, 0)], sx, sy, angle, scale)[0]
            pygame.draw.circle(screen, (255, 200, 120), (int(flame[0]), int(flame[1])), 2 if scale > 0.6 else 1)

    # Condition.
    if ship.damage >= 30:
        width = 1 if ship.damage < 60 else 2
        pygame.draw.polygon(screen, PALE_RED, outline, width)

    ring_r = int(15 * scale)
    centre = (int(sx), int(sy))
    if ship.disabled:
        if int(seconds * 2) % 2 == 0:
            pygame.draw.circle(screen, (255, 40, 40), centre, ring_r, 2)
    elif ship.limping:
        pygame.draw.circle(screen, LIMP_COLOUR, centre, ring_r, 1)
    elif ship.current_fuel <= 0:
        pygame.draw.circle(screen, FUEL_COLOUR, centre, ring_r, 1)


def count_profiles(ships, wrecks):
    counts = {name: 0 for name in PROFILES}
    for ship in ships:
        counts[profile_of(ship)] += 1
    counts["dead"] = len(wrecks)
    return counts


def draw_legend(screen, font, ships, wrecks, x, y):
    """A key to the ship shapes, with how many of each are flying."""
    counts = count_profiles(ships, wrecks)
    line = 20
    pygame.draw.rect(screen, (0, 0, 0), (x - 6, y - 6, 190, line * (len(LABELS) + 4) + 6))
    pygame.draw.rect(screen, (90, 90, 90), (x - 6, y - 6, 190, line * (len(LABELS) + 4) + 6), 1)

    row = y
    for name in ("trader", "hauler", "courier", "armed", "pirate", "dead"):
        cx, cy = x + 14, row + line // 2
        if name == "dead":
            class _W:
                inventory = {}
            draw_wreck(screen, _W, cx, cy)
        else:
            pygame.draw.polygon(screen, COLOURS[name], _transform(SHAPES[name], cx, cy, 0.0, 0.8))
        text = font.render(f"{LABELS[name]}: {counts[name]}", True, COLOURS[name])
        screen.blit(text, (x + 36, row + 3))
        row += line

    notes = (
        ("red outline = damaged", PALE_RED),
        ("orange ring = limping", LIMP_COLOUR),
        ("flashing red = disabled", (255, 40, 40)),
        ("blue ring = out of fuel", FUEL_COLOUR),
    )
    for text, colour in notes:
        screen.blit(font.render(text, True, colour), (x, row + 3))
        row += line
