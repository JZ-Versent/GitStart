import pygame
import math

from .constants import *
from .camera import Camera
from .starfield import create_starfield, render_starfield
from .world.world_generator import generate_world
from .ai.trader_ai import TraderAI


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


def process_command_line_args(args):
    return {}


def initialize_game():

    state = {

        "running": True,

        "show_debug": True,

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

    return state


def load_assets():

    return {

        "starfield": create_starfield()

    }


def handle_events(state):

    for event in pygame.event.get():

        if event.type == pygame.QUIT:

            state["running"] = False

        elif event.type == pygame.KEYDOWN:

            if event.key == pygame.K_F1:

                state["show_debug"] = (
                    not state["show_debug"]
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


def get_cached_panel(
    lines,
    border_colour
):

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


def render(screen, state, camera, assets):

    screen.fill(
        BACKGROUND_COLOR
    )

    render_starfield(
        screen,
        camera,
        assets["starfield"]
    )

    #
    # Planets
    #
    for planet in state["planets"]:

        sx = planet.x - camera.x
        sy = planet.y - camera.y

        planet.draw(
            screen,
            (
                int(sx),
                int(sy)
            )
        )
#        pygame.draw.circle(
#            screen,
#            PLANET_COLOUR,
#            (
#                int(sx),
#                int(sy)
#            ),
#            planet.radius
#        )

        if state["show_debug"]:
            prices = (planet.get_market_summary())
            draw_info_panel(
                screen,
                int(sx),
                int(sy - planet.radius - 90),
                [
                    planet.name,
                    f"F: {int(planet.inventory['food'])} @ $: {prices['food']}",
                    f"M: {int(planet.inventory['minerals'])} @ $: {prices['minerals']}",
                    f"Fuel: {int(planet.inventory['fuel'])} @ $: {prices['fuel']}"
                ],
                PLANET_LABEL_COLOUR
            )

    #
    # Stations
    #
    for station in state["stations"]:
        sx = station.x - camera.x
        sy = station.y - camera.y
        pygame.draw.rect(
            screen,
            STATION_COLOUR,
            pygame.Rect(
                sx - 20,
                sy - 20,
                40,
                40
            )
        )

        if state["show_debug"]:
            prices = (station.get_market_summary())
            draw_info_panel(
                screen,
                int(sx),
                int(sy - 90),
                [
                    station.name,
                    f"F: {int(station.inventory['food'])} @ $: {prices['food']}",
                    f"M: {int(station.inventory['minerals'])} @ $: {prices['minerals']}",
                    f"Fuel: {int(station.inventory['fuel'])} @ $: {prices['fuel']}"
                ],
                STATION_LABEL_COLOUR
            )

    #
    # AI Ships
    #
    for ship in state["ships"]:
        sx = ship.x - camera.x
        sy = ship.y - camera.y
        speed = math.hypot(
            ship.velocity_x,
            ship.velocity_y
        )
        if speed > 0:
            angle = math.atan2(
                ship.velocity_y,
                ship.velocity_x
            )
        else:
            angle = 0
        nose = (
            sx + math.cos(angle) * 12,
            sy + math.sin(angle) * 12
        )
        left = (
            sx + math.cos(angle + 2.4) * 8,
            sy + math.sin(angle + 2.4) * 8
        )
        right = (
            sx + math.cos(angle - 2.4) * 8,
            sy + math.sin(angle - 2.4) * 8
        )
        pygame.draw.polygon(
            screen,
            SHIP_COLOUR,
            [
                nose,
                left,
                right
            ]
        )

        if state["show_debug"]:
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
                    sy - 150
                ),
                [
                    ship.name,
                    f"${int(ship.credits)}",
                    f"Fuel: {ship.current_fuel:.0f}",
                    f"Mass: {ship.mass:.0f}",
                    f"PPD: {ship.current_profit_per_day:.2f}"
                    f"Score: {ship.current_route_score:.2f}"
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

    sx = player["x"] - camera.x
    sy = player["y"] - camera.y

    pygame.draw.circle(

        screen,

        PLAYER_COLOUR,

        (
            int(sx),
            int(sy)
        ),

        15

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
            f"Debug(F1): "
            f"{'ON' if state['show_debug'] else 'OFF'}"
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

    screen = pygame.display.set_mode(

        (
            SCREEN_WIDTH,
            SCREEN_HEIGHT
        )

    )

    pygame.display.set_caption(
        "Space Trading Simulation"
    )

    clock = pygame.time.Clock()

    state = initialize_game()

    assets = load_assets()

    camera = Camera()

    while state["running"]:

        dt = (
            clock.tick(FPS)
            / 1000.0
        )

        handle_events(
            state
        )

        update(
            state,
            dt
        )

        camera.update(

            state["player"]["x"],

            state["player"]["y"]

        )

        render(

            screen,

            state,

            camera,

            assets

        )

        pygame.display.flip()

    cleanup()