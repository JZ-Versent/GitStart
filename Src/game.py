import pygame
from .constants import *
from .camera import Camera
from .starfield import create_starfield, render_starfield

def process_command_line_args(args):
    return {}

def initialize_game():
    return {
        "running": True,
        "player": {
            "x": WORLD_WIDTH / 2,
            "y": WORLD_HEIGHT / 2,
            "speed": 400
        }
    }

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

def render(screen, state, camera, assets):
    screen.fill(BACKGROUND_COLOR)
    render_starfield(screen, camera, assets["starfield"])
    player = state["player"]
    sx = player["x"] - camera.x
    sy = player["y"] - camera.y
    pygame.draw.circle(screen,(0,200,255),(int(sx),int(sy)),16)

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
