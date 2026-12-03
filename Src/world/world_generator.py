import random

from ..entities.planet import Planet
from ..entities.station import Station

from ..constants import (
    WORLD_WIDTH,
    WORLD_HEIGHT
)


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


def generate_world():
    planets = []
    for i in range(random.randint(3, 5)):
        planets.append(
            Planet(
                PLANET_NAMES[i],
                random.randint(100, WORLD_WIDTH - 100),
                random.randint(100, WORLD_HEIGHT - 100)
            )
        )
    stations = []
    for i in range(random.randint(4, 5)):
        stations.append(
            Station(
                STATION_NAMES[i],
                random.randint(100, WORLD_WIDTH - 100),
                random.randint(100, WORLD_HEIGHT - 100)
            )
        )

    return {
        "planets": planets,
        "stations": stations
    }