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
CONSONANTS = ["b","c","d","f","g","h","j","k","l","m","n","p","r","s","t","v","z"]
VOWELS = ["a","e","i","o","u", "y"]

NAME_TEMPLATES = ["CV", "CVC", "VC"]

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
def build_syllable():
    pattern = random.choice(NAME_TEMPLATES)
    out = ""
    for ch in pattern:
        out += random.choice(CONSONANTS) if ch == "C" else random.choice(VOWELS)
    return out

def make_planet_name():
    name = "".join(build_syllable() for _ in range(random.randint(2,4)))
    return name.capitalize()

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