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

#
# Only stations can harvest dark matter. Each station gets its own harvest
# rate (units per game day) and stores at most DARK_MATTER_CAP.
#
DARK_MATTER_RATE = (0.60, 1.00)
DARK_MATTER_CAP = 200

# Manufacturing never dips into this many game days of operating costs.
OPERATING_RESERVE_DAYS = 2


class Station(TradingPost):

    # Brighter orange halo: stations are small and easy to lose when zoomed out.
    GLOW_COLOUR = (255, 140, 40)
    GLOW_STRENGTH = 0.15
    GLOW_SIZE = 2.2
    GLOW_MIN_RADIUS = 12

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

        self.dark_matter_rate = random.uniform(*DARK_MATTER_RATE)
        self._dark_matter_progress = 0.0     # fraction of a unit harvested so far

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

        # Harvest dark matter, one whole unit at a time.
        self._dark_matter_progress += self.dark_matter_rate * day_fraction
        whole = int(self._dark_matter_progress)
        if whole > 0:
            self._dark_matter_progress -= whole
            self.inventory["dark_matter"] = min(
                DARK_MATTER_CAP,
                self.inventory["dark_matter"] + whole
            )

        super().update(dt)
