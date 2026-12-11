import random

from .trading_post import TradingPost
from ..constants import SECONDS_PER_GAME_DAY

# Planets pay this much more for dark matter than a station would.
DARK_MATTER_PREMIUM = 1.5

# Multiplies every planet's raw-goods output.
PRODUCTION_SCALE = 1.5


class Planet(TradingPost):

    # Subtle blue halo.
    GLOW_COLOUR = (70, 130, 255)
    GLOW_STRENGTH = 0.35
    GLOW_SIZE = 1.6
    GLOW_MIN_RADIUS = 14

    def __init__(self, name, x, y):
        super().__init__(
            name,
            x,
            y,
            stock_range=(100, 1000),
            # Everything a planet builds has to be launched into space,
            # so its upgrades cost more than a station's.
            manufacturing_multiplier=1.5,
            # Repairs need orbital docks and shuttles: dearer than a station.
            repair_multiplier=1.5
        )

        self.radius = 60

        # Shipyard: planets turn dark matter into ships (see world/population.py).
        self.dark_matter_premium = DARK_MATTER_PREMIUM
        self.shipyard_timer = 0.0      # seconds until the yard can launch another ship
        self.ships_built = 0

        # Raw goods produced per game day. (Stations produce none.)
        self.production_rates = {
            "food":
                random.uniform(50, 150),
            "minerals":
                random.uniform(20, 100),
            "fuel":
                random.uniform(40, 120)
        }

        self.image_surface = self.load_sprite(
            "planet.png",
            (self.radius * 2, self.radius * 2)
        )

    def update(self, dt):

        day_fraction = (
            dt /
            SECONDS_PER_GAME_DAY
        )

        for commodity, rate in self.production_rates.items():
            self.inventory[commodity] += (
                rate * PRODUCTION_SCALE * day_fraction
            )

        super().update(dt)
