import random
import math

from ..constants import (
    WORLD_WIDTH,
    WORLD_HEIGHT
)

from ..entities.planet import Planet
from ..entities.station import Station
from ..entities.ship import Ship


PLANET_NAMES = [
    "Ares",
    "Terra",
    "Nova",
    "Helios",
    "Vega"
]

STATION_NAMES = [
    "Atlas",
    "Titan",
    "Gamma",
    "Orion",
    "Zenith"
]


MIN_ENTITY_SEPARATION = 200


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


def generate_world():

    planets = []
    stations = []
    ships = []

    occupied_positions = []

    #
    # PLANETS
    #

    planet_count = random.randint(3, 5)

    for i in range(planet_count):

        x, y = find_clear_position(
            occupied_positions
        )

        occupied_positions.append(
            (x, y)
        )

        planets.append(

            Planet(
                PLANET_NAMES[i],
                x,
                y
            )

        )

    #
    # STATIONS
    #

    station_count = random.randint(4, 5)

    for i in range(station_count):

        x, y = find_clear_position(
            occupied_positions
        )

        occupied_positions.append(
            (x, y)
        )

        stations.append(

            Station(
                STATION_NAMES[i],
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

    for i in range(8):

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