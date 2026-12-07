import random, pygame
from .constants import WORLD_WIDTH, WORLD_HEIGHT, SCREEN_WIDTH, SCREEN_HEIGHT

def generate_star_layer(count, size, colour, parallax):
    return [{
        "x": random.randint(0, WORLD_WIDTH), 
        "y": random.randint(0, WORLD_HEIGHT), 
        "size": size,
        "colour": colour,
        "parallax": parallax
        } for _ in range(count)]

def create_starfield():
    return [
        generate_star_layer(WORLD_WIDTH // 6, 1, (64,64,64), 0.2),
        generate_star_layer(WORLD_WIDTH // 7, 2, (99,99,99), 0.5),
        generate_star_layer(WORLD_WIDTH // 8, 3, (128,128,128), 0.8),
    ]

def render_starfield(screen,camera,layers):
    for layer in layers:
        for star in layer:
            sx = star["x"] - camera.x * star["parallax"]
            sy = star["y"] - camera.y * star["parallax"]
            if -5 <= sx <= SCREEN_WIDTH+5 and -5 <= sy <= SCREEN_HEIGHT+5:
                pygame.draw.circle(screen, star["colour"], (int(sx),int(sy)), star["size"])
