from collections import defaultdict
import random
import math

from ..constants import (
    WORLD_WIDTH,
    WORLD_HEIGHT
)

from ..entities.planet import Planet
from ..entities.station import Station
from ..entities.ship import Ship

# Small seed list — changes here will change the "vibe" of the generated names.
PLANET_ROOTS = {
    "nature": [
        "oak", "ash", "elm", "pine", "willow", "maple",
        "cedar", "thorn", "rose", "heather", "fern",
        "briar", "ivy", "moss"
    ],

    "terrain": [
        "stone", "flint", "granite", "cliff", "hill",
        "ridge", "brook", "river", "lake", "mist",
        "wind", "storm", "frost", "snow"
    ],

    "celestial": [
        "star", "sun", "moon", "dawn", "dusk",
        "nova", "comet", "aurora", "ember", "shadow",
        "eclipse", "orbit"
    ],

    "color": [
        "red", "green", "blue", "gold", "silver",
        "white", "black", "amber", "crimson",
        "scarlet", "azure", "violet"
    ],

    "fantasy": [
        "dragon", "griffin", "wyvern", "raven",
        "wolf", "stag", "falcon", "phoenix",
        "serpent", "lion"
    ]
}

PLANET_SUFFIXES = [
    "ton", "bury", "ford", "field", "haven",
    "shire", "crest", "vale", "moor", "point",
    "ridge", "brook", "gate", "port", "cross",
    "watch", "keep", "mere", "holm", "reach",
    "peak", "fall", "rock", "view"
]

STATION_ROOTS = [
    "Helix", "Atlas", "Pioneer", "Quantum", "Vertex", "Gamma", "Orion", "Zenith",
    "Solace", "Meridian", "Apex", "Horizon", "Titan"
]

STATION_SUFFIXES = [
    "Station", "Platform", "Hub", "Complex", "Terminal",
    "Outpost", "Facility", "Operations", "Center", "Gate"
]

AVG_PLANET_COUNT = 20
AVG_STATION_COUNT = 30
MIN_ENTITY_SEPARATION = 200

MIN_FLEET_SIZE = 40

#
# Helper functions for generating world names.
#
def make_planet_name():
    category = random.choice(list(PLANET_ROOTS.keys()))
    prefix = random.choice(PLANET_ROOTS[category])
    suffix = random.choice(PLANET_SUFFIXES)

    return (prefix + suffix).capitalize()


#
# Helper functions for generating world positions.
#
def distance(x1, y1, x2, y2):
    return math.hypot(
        x2 - x1,
        y2 - y1
    )

def find_clear_position(existing_positions):
    max_attempts = 100

    for _ in range(max_attempts):
        x = random.randint(
            100,
            WORLD_WIDTH - 100
        )

        y = random.randint(
            100,
            WORLD_HEIGHT - 100
        )
        valid = True

        for px, py in existing_positions:
            if (
                distance(
                    x, y,
                    px, py
                )
                < MIN_ENTITY_SEPARATION
            ):
                valid = False
                break
        if valid:
            return x, y

    # Fallback if we somehow fail
    return (
        random.randint(
            100,
            WORLD_WIDTH - 100
        ),
        random.randint(
            100,
            WORLD_HEIGHT - 100
        )
    )

#
# World generation function.
# 
def generate_world():
    planets = []
    stations = []
    ships = []

    occupied_positions = []

    #
    # PLANETS
    #

    # Create a list of planet names based on the number of planets to generate.
    # +/- 20% of the average planet count.
    planet_count = random.randint((AVG_PLANET_COUNT * 8) // 10, (AVG_PLANET_COUNT * 12) // 10)
    planet_names = [make_planet_name() for _ in range(planet_count)]

    for i in range(planet_count):
        x, y = find_clear_position(
            occupied_positions
        )
        occupied_positions.append(
            (x, y)
        )
        planets.append(
            Planet(
                planet_names[i],
                x,
                y
            )
        )

    #
    # STATIONS
    #
    # +/- 20% of the average station count.
    station_count = random.randint((AVG_STATION_COUNT * 8) // 10, (AVG_STATION_COUNT * 12) // 10)
    for i in range(station_count):
        x, y = find_clear_position(
            occupied_positions
        )
        occupied_positions.append(
            (x, y)
        )
        stations.append(
            Station(
                f"{random.choice(STATION_ROOTS)} {random.choice(STATION_SUFFIXES)}",
                x,
                y
            )
        )

    #
    # TRADER SHIPS
    #
    # Ships are allowed to spawn
    # near other entities.
    #
    for i in range(MIN_FLEET_SIZE):
        x = random.randint(
            100,
            WORLD_WIDTH - 100
        )
        y = random.randint(
            100,
            WORLD_HEIGHT - 100
        )
        ships.append(
            Ship(
                f"Trader-{i + 1}",
                x,
                y
            )
        )

    return {
        "planets": planets,
        "stations": stations,
        "ships": ships
    }