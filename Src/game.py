import pygame
from .constants import *
from .camera import Camera
from .starfield import create_starfield, render_starfield
from .world.world_generator import generate_world

def process_command_line_args(args):
    return {}

def initialize_game():
    state = {
        "running": True,
        "player": {
            "x": WORLD_WIDTH / 2,
            "y": WORLD_HEIGHT / 2,
            "speed": 400
        }
    }
    state.update(generate_world())
    return state

def load_assets():
    return {"starfield": create_starfield()}

def handle_events(state):
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            state["running"] = False

def update(state, dt):
    p = state["player"]
    keys = pygame.key.get_pressed()
    if keys[pygame.K_a]: p["x"] -= p["speed"] * dt
    if keys[pygame.K_d]: p["x"] += p["speed"] * dt
    if keys[pygame.K_w]: p["y"] -= p["speed"] * dt
    if keys[pygame.K_s]: p["y"] += p["speed"] * dt
    p["x"] = max(0, min(p["x"], WORLD_WIDTH))
    p["y"] = max(0, min(p["y"], WORLD_HEIGHT))
    for planet in state["planets"]:
        planet.update(dt)
    for station in state["stations"]:
        station.update(dt)

def render(screen, state, camera, assets):
    screen.fill(BACKGROUND_COLOR)
    render_starfield(
        screen,
        camera,
        assets["starfield"]
    )
    # PLANETS
    for planet in state["planets"]:
        sx = planet.x - camera.x
        sy = planet.y - camera.y
        pygame.draw.circle(
            screen,
            (0, 180, 0),
            (int(sx), int(sy)),
            planet.radius
        )
    # STATIONS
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
    # PLAYER
    player = state["player"]
    sx = player["x"] - camera.x
    sy = player["y"] - camera.y
    pygame.draw.circle(
        screen,
        (0, 200, 255),
        (int(sx), int(sy)),
        15
    )

def cleanup():
    pygame.quit()

def main(args=None):
    process_command_line_args(args or [])
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
    pygame.display.set_caption("Space Game")
    clock = pygame.time.Clock()

    state = initialize_game()
    assets = load_assets()
    camera = Camera()

    while state["running"]:
        dt = clock.tick(FPS)/1000.0
        handle_events(state)
        update(state, dt)
        camera.update(state["player"]["x"], state["player"]["y"])
        render(screen, state, camera, assets)
        pygame.display.flip()

    cleanup()
