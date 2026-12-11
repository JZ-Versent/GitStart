import pygame
import math
from .constants import *
from .camera import Camera
from .display import Display
from .starfield import create_starfield, render_starfield
from .world.world_generator import generate_world
from .ai.trader_ai import TraderAI
from .world.population import Population, SALVAGE_RANGE
from .ai.piracy import (
    ENCOUNTER_RANGE,
    DISTRESS_MAX_DISTANCE,
    SALVAGE_DETOUR_MIN_VALUE
)
from .ai.trader_ai import SHIP_TRADE_RANGE
from .entities.combat import PORT_PROTECTION_RANGE
from .entities.ship_profile import profile_of
from .ship_visuals import (
    draw_ship,
    draw_wreck,
    draw_legend,
    count_profiles,
    view_scale
)

#
# Shared Font Cache
#
FONT_SMALL = None
FONT_MEDIUM = None

#
# Debug Panel Cache
#
# Key:
# tuple(lines)
#
PANEL_CACHE = {}

#
# Entity Colours
#
PLANET_COLOUR = (0, 180, 0)
STATION_COLOUR = (220, 140, 0)
SHIP_COLOUR = (255, 255, 0)
PLAYER_COLOUR = (0, 200, 255)
PLANET_LABEL_COLOUR = (100, 255, 100)
STATION_LABEL_COLOUR = (255, 200, 100)
SHIP_LABEL_COLOUR = (255, 255, 150)
WORLD_BORDER_COLOUR = (60, 60, 90)

#
# Interaction zone overlay (F2). Radii come from the AI code, so the
# circles always match what the AI actually uses.
#
#   (name, colour, key text)
ZONE_STYLES = {
    "protected": ((60, 170, 130), f"Port protection ({PORT_PROTECTION_RANGE:.0f}): no attacks"),
    "encounter": ((150, 150, 200), f"Encounter range ({ENCOUNTER_RANGE:.0f}): attacks"),
    "trade": ((110, 200, 150), f"Ship trade range ({SHIP_TRADE_RANGE:.0f}): rescues, repairs"),
    "disabled": ((255, 60, 60), f"Disabled: help answered within {DISTRESS_MAX_DISTANCE:.0f}"),
    "stranded": ((80, 140, 255), f"Out of fuel: help answered within {DISTRESS_MAX_DISTANCE:.0f}"),
    "salvage": ((200, 200, 90), f"Salvage pickup range ({SALVAGE_RANGE:.0f})"),
    "detour": ((200, 200, 90), f"Wreck worth a detour: ships come from {DISTRESS_MAX_DISTANCE:.0f}"),
    "detour_idle": ((90, 90, 100), "Wreck not worth a detour (dim)"),
}

def process_command_line_args(args):
    return {}

def initialize_game():
    state = {
        "running": True,
        "show_debug": True,
        "show_zones": False,
        "economy_timer": 0.0,
        "economy_tick_interval": 1.0,
        "player": {
            "x": WORLD_WIDTH / 2,
            "y": WORLD_HEIGHT / 2,
            "speed": 400
        }
    }
    state.update(
        generate_world()
    )
    state["trader_ai"] = TraderAI()
    # Births (planet shipyards), deaths (ships adrift for days) and wrecks.
    state["population"] = Population(state)
    return state

def load_assets():
    return {
        "starfield": create_starfield()
    }

def handle_events(state, display, camera):
    for event in pygame.event.get():
        if display.handle_event(event) or camera.handle_event(event):
            continue
        if event.type == pygame.QUIT:
            state["running"] = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F1:
                state["show_debug"] = (
                    not state["show_debug"]
                )
            elif event.key == pygame.K_F2:
                state["show_zones"] = (
                    not state["show_zones"]
                )

def update(state, dt):
    #
    # Player Movement
    #
    p = state["player"]
    keys = pygame.key.get_pressed()
    if keys[pygame.K_a]:
        p["x"] -= p["speed"] * dt
    if keys[pygame.K_d]:
        p["x"] += p["speed"] * dt
    if keys[pygame.K_w]:
        p["y"] -= p["speed"] * dt
    if keys[pygame.K_s]:
        p["y"] += p["speed"] * dt
    p["x"] = max(
        0,
        min(
            p["x"],
            WORLD_WIDTH
        )
    )
    p["y"] = max(
        0,
        min(
            p["y"],
            WORLD_HEIGHT
        )
    )
    #
    # Economy Simulation
    #
    state["economy_timer"] += dt
    while (
        state["economy_timer"] >=
        state["economy_tick_interval"]
    ):
        state["economy_timer"] -= (
            state["economy_tick_interval"]
        )
        for planet in state["planets"]:
            planet.update(
                state["economy_tick_interval"]
            )
        for station in state["stations"]:
            station.update(
                state["economy_tick_interval"]
            )
    #
    # Trader AI
    #
    for ship in state["ships"]:
        state["trader_ai"].update(
            ship,
            state,
            dt
        )
    state["population"].update(
        state,
        dt
    )

def get_cached_panel(
    lines,
    border_colour
):
    if len(PANEL_CACHE) > 500: 
        PANEL_CACHE.clear()
    key = (
        tuple(lines),
        border_colour
    )
    if key in PANEL_CACHE:
        return PANEL_CACHE[key]
    padding = 4
    line_height = 16
    max_width = 0
    for line in lines:
        width = FONT_SMALL.size(line)[0]
        max_width = max(
            max_width,
            width
        )
    panel_width = (
        max_width +
        padding * 2
    )
    panel_height = (
        len(lines) *
        line_height
        +
        padding * 2
    )
    surface = pygame.Surface(
        (
            panel_width,
            panel_height
        )
    )
    surface.fill(
        (0, 0, 0)
    )
    pygame.draw.rect(
        surface,
        border_colour,
        surface.get_rect(),
        1
    )
    y = padding
    for line in lines:
        text = FONT_SMALL.render(
            line,
            True,
            border_colour
        )
        surface.blit(
            text,
            (
                padding,
                y
            )
        )
        y += line_height
    PANEL_CACHE[key] = surface
    return surface

def draw_info_panel(
    screen,
    center_x,
    top_y,
    lines,
    colour
):
    panel = get_cached_panel(
        lines,
        colour
    )
    rect = panel.get_rect()
    rect.centerx = center_x
    rect.y = top_y
    screen.blit(
        panel,
        rect
    )

LABEL_CACHE = {}

def draw_label(screen, text, center_x, top_y, colour):
    """Small one-line text, centred horizontally. Cached per text/colour."""
    key = (text, colour)
    surface = LABEL_CACHE.get(key)
    if surface is None:
        if len(LABEL_CACHE) > 500:
            LABEL_CACHE.clear()
        surface = FONT_SMALL.render(text, True, colour)
        LABEL_CACHE[key] = surface
    rect = surface.get_rect()
    rect.centerx = center_x
    rect.y = top_y
    screen.blit(surface, rect)

def draw_zone(screen, camera, x, y, radius, style, width=1):
    """One interaction zone: a circle of `radius` world units around (x, y)."""
    if not camera.is_visible(x, y, radius):
        return
    sx, sy = camera.world_to_screen(x, y)
    pygame.draw.circle(
        screen,
        ZONE_STYLES[style][0],
        (int(sx), int(sy)),
        max(1, round(camera.scale(radius))),
        width
    )

def draw_interaction_zones(screen, state, camera):
    """F2 overlay. Drawn under the ships so the icons stay on top."""
    #
    # Ports: no ship inside this range of a planet or station may
    # attack or be attacked (either ship being inside is enough).
    #
    for post in state["planets"] + state["stations"]:
        draw_zone(screen, camera, post.x, post.y, PORT_PROTECTION_RANGE, "protected")
    #
    # Active ships: where they can attack, and trade fuel / repairs
    # with another ship. Distressed ships: how far away a helper
    # will come from (measured from the helper, so the circle shows
    # where a ship must be to answer).
    #
    for ship in state["ships"]:
        if ship.disabled or ship.stranded:
            style = "disabled" if ship.disabled else "stranded"
            draw_zone(screen, camera, ship.x, ship.y, DISTRESS_MAX_DISTANCE, style, 2)
        draw_zone(screen, camera, ship.x, ship.y, ENCOUNTER_RANGE, "encounter")
        if SHIP_TRADE_RANGE != ENCOUNTER_RANGE:
            draw_zone(screen, camera, ship.x, ship.y, SHIP_TRADE_RANGE, "trade")
    #
    # Wrecks: passing ships take cargo within the salvage range; idle
    # ships fly out from up to DISTRESS_MAX_DISTANCE, but only for a
    # wreck holding enough cargo to be worth the trip.
    #
    population = state["population"]
    for wreck in state["wrecks"]:
        worth_detour = population.cargo_value(wreck) >= SALVAGE_DETOUR_MIN_VALUE
        draw_zone(
            screen, camera, wreck.x, wreck.y, DISTRESS_MAX_DISTANCE,
            "detour" if worth_detour else "detour_idle"
        )
        draw_zone(screen, camera, wreck.x, wreck.y, SALVAGE_RANGE, "salvage")

def draw_zone_key(screen):
    """Key for the F2 overlay, top right."""
    if SHIP_TRADE_RANGE == ENCOUNTER_RANGE:
        entries = [("encounter", f"Encounter / ship trade range ({ENCOUNTER_RANGE:.0f})")]
    else:
        entries = [("encounter", ZONE_STYLES["encounter"][1]),
                   ("trade", ZONE_STYLES["trade"][1])]
    entries += [
        (style, ZONE_STYLES[style][1])
        for style in ("disabled", "stranded", "salvage", "detour", "detour_idle")
    ]
    entries.insert(0, ("protected", ZONE_STYLES["protected"][1]))
    line = 18
    width = max(FONT_SMALL.size(text)[0] for _, text in entries) + 40
    height = line * len(entries) + 10
    x = SCREEN_WIDTH - width - 16
    y = 16
    pygame.draw.rect(screen, (0, 0, 0), (x, y, width, height))
    pygame.draw.rect(screen, (90, 90, 90), (x, y, width, height), 1)
    row = y + 5
    for style, text in entries:
        colour = ZONE_STYLES[style][0]
        pygame.draw.circle(screen, colour, (x + 14, row + line // 2), 6, 1)
        screen.blit(FONT_SMALL.render(text, True, colour), (x + 28, row + 3))
        row += line

def render(screen, state, camera, assets):
    screen.fill(
        BACKGROUND_COLOR
    )
    render_starfield(
        screen,
        camera,
        assets["starfield"]
    )
    zoom = camera.zoom
    #
    # World boundary (faint), so the edges show when zoomed out
    #
    left, top = camera.world_to_screen(0, 0)
    pygame.draw.rect(
        screen,
        WORLD_BORDER_COLOUR,
        pygame.Rect(
            int(left),
            int(top),
            int(WORLD_WIDTH * zoom),
            int(WORLD_HEIGHT * zoom)
        ),
        1
    )
    #
    # Planets
    #
    show_panels = zoom >= PANEL_MIN_ZOOM

    for planet in state["planets"]:
        if not camera.is_visible(planet.x, planet.y, planet.radius + 200):
            continue
        sx, sy = camera.world_to_screen(planet.x, planet.y)
        planet.draw(
            screen,
            (
                int(sx),
                int(sy)
            ),
            zoom
        )

        if not show_panels:
            # Zoomed out: just the name under the planet.
            draw_label(
                screen,
                planet.name,
                int(sx),
                int(sy + planet.screen_radius(zoom) + 2),
                PLANET_LABEL_COLOUR
            )
        elif 1 or state["show_debug"]:
            prices = (planet.get_market_summary())
            draw_info_panel(
                screen,
                int(sx),
                int(sy - planet.screen_radius(zoom) - 106),
                [
                    planet.name,
                    f"F: {int(planet.inventory['food'])} @ $: {prices['food']}",
                    f"M: {int(planet.inventory['minerals'])} @ $: {prices['minerals']}",
                    f"Fuel: {int(planet.inventory['fuel'])} @ $: {prices['fuel']}",
                    f"DM: {int(planet.inventory['dark_matter'])} @ $: {prices['dark_matter']}  Built: {planet.ships_built}"
                ],
                PLANET_LABEL_COLOUR
            )
    #
    # Stations
    #
    for station in state["stations"]:
        if not camera.is_visible(station.x, station.y, station.size + 200):
            continue
        sx, sy = camera.world_to_screen(station.x, station.y)
        station.draw(
            screen,
            (
                int(sx),
                int(sy)
            ),
            zoom
        )
        if show_panels and (1 or state["show_debug"]):
            prices = (station.get_market_summary())
            draw_info_panel(
                screen,
                int(sx),
                int(sy - station.screen_radius(zoom) - 76),
                [
                    station.name,
                    f"F: {int(station.inventory['food'])} @ $: {prices['food']}",
                    f"M: {int(station.inventory['minerals'])} @ $: {prices['minerals']}",
                    f"Fuel: {int(station.inventory['fuel'])} @ $: {prices['fuel']}",
                    f"DM: {int(station.inventory['dark_matter'])} @ $: {prices['dark_matter']}"
                ],
                STATION_LABEL_COLOUR
            )
    #
    # Interaction zones (F2), under the ships
    #
    if state["show_zones"]:
        draw_interaction_zones(screen, state, camera)
    #
    # Derelicts
    #
    for wreck in state["wrecks"]:
        if not camera.is_visible(wreck.x, wreck.y, 200):
            continue
        sx, sy = camera.world_to_screen(wreck.x, wreck.y)
        draw_wreck(
            screen,
            wreck,
            sx,
            sy,
            zoom
        )
        if show_panels and state["show_debug"]:
            held = ", ".join(
                f"{c} {int(q)}"
                for c, q in wreck.inventory.items()
                if q > 0
            ) or "empty"
            draw_info_panel(
                screen,
                int(sx),
                int(sy - 50 * view_scale(zoom)),
                [
                    f"{wreck.name} (derelict)",
                    f"Cargo: {held}"
                ],
                (130, 130, 140)
            )
    #
    # AI Ships
    #
    seconds = pygame.time.get_ticks() / 1000.0
    for ship in state["ships"]:
        if not camera.is_visible(ship.x, ship.y, 300):
            continue
        sx, sy = camera.world_to_screen(ship.x, ship.y)
        draw_ship(
            screen,
            ship,
            sx,
            sy,
            seconds,
            zoom
        )
        if show_panels and state["show_debug"]:
            cargo_total = sum(
                ship.inventory.values()
            )
            target_name = "-"
            if ship.target:
                target_name = (
                    ship.target.name
                )
            current_speed = math.hypot(
                ship.velocity_x,
                ship.velocity_y
            )
            cargo_items = []
            for commodity, amount in ship.inventory.items():
                if amount > 0:
                    cargo_items.append(f"{commodity}")
            cargo_text = ", ".join(cargo_items)
            if not cargo_text:
                cargo_text = "Empty"
            draw_info_panel(
                screen,
                int(sx),
                int(
                    sy - 20 * view_scale(zoom) - 230
                ),
                [
                    f"{ship.name} [{profile_of(ship)}]",
                    (
                        f"Cargo L{ship.cargo_capacity}  "
                        f"Wpn L{ship.weapon_level}  "
                        f"Eng L{ship.engine_level}"
                    ),
                    f"Damage: {ship.damage:.0f}",
                    (
                        f"Captain: I{ship.intelligence:.1f} "
                        f"G{ship.greed:.1f} "
                        f"P{ship.patience:.1f} "
                        f"R{ship.risk_tolerance:.1f} "
                        f"A{ship.aggression:.1f}"
                    ),
                    f"Plan: {len(ship.plan_chain)} legs",
                    f"${int(ship.credits)}",
                    f"Fuel: {ship.current_fuel:.0f}",
                    f"Mass: {ship.mass:.0f}",
                    f"PPD: {ship.current_profit_per_day:.2f}",
                    f"Score: {ship.current_route_score:.2f}",
                    f"Speed: {current_speed:.1f}/{ship.max_speed:.1f}",
                    f"State: {ship.state}",
                    (
                        f"Cargo: ({cargo_text}) "
                        f"{cargo_total}/"
                        f"{ship.cargo_capacity}"
                    ),
                    f"Target: {target_name}"
                ],
                SHIP_LABEL_COLOUR
            )
    #
    # Player
    #
    player = state["player"]
    sx, sy = camera.world_to_screen(player["x"], player["y"])
    pygame.draw.circle(
        screen,
        PLAYER_COLOUR,
        (
            int(sx),
            int(sy)
        ),
        max(MIN_PLAYER_RADIUS, round(15 * zoom))
    )
    #
    # Status
    #
    y = 10
    status_lines = [
        f"Planets: {len(state['planets'])}",
        f"Stations: {len(state['stations'])}",
        f"Ships: {len(state['ships'])}",
        (
            f"Born: {state['population'].births}  "
            f"Lost: {state['population'].deaths}  "
            f"Derelicts: {len(state['wrecks'])}"
        ),
        (
            f"Debug(F1): "
            f"{'ON' if state['show_debug'] else 'OFF'}  "
            f"Zones(F2): "
            f"{'ON' if state['show_zones'] else 'OFF'}"
        ),
        (
            f"Zoom: {zoom * 100:.0f}%  "
            f"(wheel / +- / Z map / Home)  "
            f"Fullscreen: F11"
        )
    ]
    for line in status_lines:
        text = FONT_MEDIUM.render(
            line,
            True,
            (255, 255, 255)
        )
        screen.blit(
            text,
            (
                10,
                y
            )
        )
        y += 22
    draw_legend(
        screen,
        FONT_SMALL,
        state["ships"],
        state["wrecks"],
        16,
        SCREEN_HEIGHT - 20 * 11 - 16
    )
    if state["show_zones"]:
        draw_zone_key(screen)

def cleanup():
    pygame.quit()

def main(args=None):
    global FONT_SMALL
    global FONT_MEDIUM
    process_command_line_args(
        args or []
    )
    pygame.init()
    FONT_SMALL = pygame.font.SysFont(
        None,
        16
    )
    FONT_MEDIUM = pygame.font.SysFont(
        None,
        24
    )
    # Fixed 1280x720 logical screen, scaled to the window or monitor.
    # F11 / Alt+Enter toggles fullscreen.
    display = Display()
    clock = pygame.time.Clock()
    state = initialize_game()
    assets = load_assets()
    camera = Camera()
    camera.follow(
        state["player"]["x"],
        state["player"]["y"]
    )
    while state["running"]:
        dt = (
            clock.tick(FPS)
            / 1000.0
        )
        handle_events(
            state,
            display,
            camera
        )
        update(
            state,
            dt
        )
        camera.update(dt)
        camera.follow(
            state["player"]["x"],
            state["player"]["y"]
        )
        # Fetched every frame: toggling fullscreen can replace the surface.
        screen = display.screen
        render(
            screen,
            state,
            camera,
            assets
        )
        pygame.display.flip()
    cleanup()