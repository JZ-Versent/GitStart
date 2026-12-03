import pygame

from .constants import *
from .camera import Camera
from .starfield import create_starfield, render_starfield
from .world.world_generator import generate_world
from .ai.trader_ai import TraderAI


def process_command_line_args(args):
    return {}


def initialize_game():

    state = {

        "running": True,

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


def update(state, dt):

    #
    # Player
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
        min(p["x"], WORLD_WIDTH)
    )

    p["y"] = max(
        0,
        min(p["y"], WORLD_HEIGHT)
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
    # AI Traders
    #

    for ship in state["ships"]:

        state["trader_ai"].update(
            ship,
            state,
            dt
        )


def render(screen, state, camera, assets):

    screen.fill(
        BACKGROUND_COLOR
    )

    #
    # Starfield
    #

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

        pygame.draw.circle(
            screen,
            (0, 180, 0),
            (int(sx), int(sy)),
            planet.radius
        )

    #
    # Stations
    #

    for station in state["stations"]:

        sx = station.x - camera.x
        sy = station.y - camera.y

        pygame.draw.rect(
            screen,
            (220, 140, 0),
            pygame.Rect(
                sx - 20,
                sy - 20,
                40,
                40
            )
        )

    #
    # AI Ships
    #

    font = pygame.font.SysFont(
        None,
        18
    )

    for ship in state["ships"]:

        sx = ship.x - camera.x
        sy = ship.y - camera.y

        pygame.draw.polygon(

            screen,

            (255, 255, 0),

            [

                (sx + 10, sy),
                (sx - 8, sy - 6),
                (sx - 8, sy + 6)

            ]

        )

        screen.blit(

            font.render(
                ship.name,
                True,
                (255, 255, 255)
            ),

            (
                sx + 12,
                sy - 8
            )

        )

    #
    # Player Ship
    #

    player = state["player"]

    sx = player["x"] - camera.x
    sy = player["y"] - camera.y

    pygame.draw.circle(

        screen,

        (0, 200, 255),

        (
            int(sx),
            int(sy)
        ),

        15

    )

    #
    # Debug Overlay
    #

    debug_font = pygame.font.SysFont(
        None,
        24
    )

    lines = [

        f"Planets: {len(state['planets'])}",

        f"Stations: {len(state['stations'])}",

        f"Ships: {len(state['ships'])}",

        f"Economic Tick: {state['economy_timer']:.2f}"

    ]

    y = 10

    for line in lines:

        text = debug_font.render(
            line,
            True,
            (255, 255, 255)
        )

        screen.blit(
            text,
            (10, y)
        )

        y += 25


def cleanup():

    pygame.quit()


def main(args=None):

    process_command_line_args(
        args or []
    )

    pygame.init()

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

        handle_events(state)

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