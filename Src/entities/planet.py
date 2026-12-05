import random

from .trading_post import TradingPost
from ..constants import SECONDS_PER_GAME_DAY


class Planet(TradingPost):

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
                rate * day_fraction
            )

        super().update(dt)
