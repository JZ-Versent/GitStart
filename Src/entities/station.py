import random

from .trading_post import TradingPost
from ..constants import SECONDS_PER_GAME_DAY


#
# Stations produce nothing, but keeping the lights on costs food and minerals.
# Each station draws its own cost from these ranges (units per game day), so
# planets have to keep sending supplies or the station runs dry.
#
OPERATING_COSTS = {
    "food": (40, 90),
    "minerals": (20, 50)
}

# Manufacturing never dips into this many game days of operating costs.
OPERATING_RESERVE_DAYS = 2


class Station(TradingPost):

    def __init__(self, name, x, y):
        super().__init__(
            name,
            x,
            y,
            stock_range=(100, 500),
            manufacturing_multiplier=1.0,
            repair_multiplier=1.0
        )

        self.size = 60

        # Units consumed per game day just to operate.
        self.operating_costs = {
            commodity: random.uniform(low, high)
            for commodity, (low, high) in OPERATING_COSTS.items()
        }

        self.image_surface = self.load_sprite(
            "station.png",
            (self.size, self.size)
        )

    def manufacturing_reserve(self, commodity):
        return (
            self.operating_costs.get(commodity, 0)
            * OPERATING_RESERVE_DAYS
        )

    def update(self, dt):

        day_fraction = (
            dt /
            SECONDS_PER_GAME_DAY
        )

        # Operating costs come first; stock never goes below zero.
        for commodity, rate in self.operating_costs.items():
            self.inventory[commodity] = max(
                0.0,
                self.inventory[commodity] - rate * day_fraction
            )

        super().update(dt)
