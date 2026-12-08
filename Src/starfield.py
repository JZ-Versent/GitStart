import random, pygame
from .constants import WORLD_WIDTH, WORLD_HEIGHT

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

def render_starfield(screen, camera, layers):
    """Draw parallax star layers, taking camera zoom into account.

    Each layer is zoomed by zoom ** parallax, so distant layers shrink less
    than the world when zooming out (a layer with parallax 1.0 would move and
    scale exactly like world objects). Layers wrap around the world size, so
    there are never gaps at the edges at any zoom level.
    """
    sw, sh = screen.get_size()
    half_w, half_h = sw / 2, sh / 2
    half_ww, half_wh = WORLD_WIDTH / 2, WORLD_HEIGHT / 2

    zoom = getattr(camera, "zoom", 1.0)
    cx = camera.x + half_w / zoom
    cy = camera.y + half_h / zoom

    draw_circle = pygame.draw.circle
    for layer in layers:
        if not layer:
            continue
        parallax = layer[0]["parallax"]
        lz = zoom ** parallax
        ox = cx * parallax - half_ww      # shift so wrapped offsets are centred
        oy = cy * parallax - half_wh
        for star in layer:
            r = max(1, round(star["size"] * lz))
            sx = half_w + ((star["x"] - ox) % WORLD_WIDTH - half_ww) * lz
            if sx < -r or sx > sw + r:
                continue
            sy = half_h + ((star["y"] - oy) % WORLD_HEIGHT - half_wh) * lz
            if sy < -r or sy > sh + r:
                continue
            draw_circle(screen, star["colour"], (int(sx), int(sy)), r)
