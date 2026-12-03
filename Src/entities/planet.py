import random

from ..economy.market import get_price


class Planet:

    def __init__(self, name, x, y):

        self.name = name

        self.x = x
        self.y = y

        self.radius = 50

        self.manufacturing_multiplier = 1.5

        self.inventory = {

            "food":
                random.randint(100, 1000),

            "minerals":
                random.randint(100, 1000),

            "fuel":
                random.randint(100, 1000),

            "cargo_upgrade": 0,
            "weapon_upgrade": 0,
            "engine_upgrade": 0
        }

        self.production_rates = {

            "food":
                random.uniform(50, 150),

            "minerals":
                random.uniform(20, 100),

            "fuel":
                random.uniform(40, 120)
        }

    def update(self, dt):

        day_fraction = dt / 60.0

        self.inventory["food"] += (
            self.production_rates["food"] * day_fraction
        )

        self.inventory["minerals"] += (
            self.production_rates["minerals"] * day_fraction
        )

        self.inventory["fuel"] += (
            self.production_rates["fuel"] * day_fraction
        )

        self.manufacture()

    def manufacture(self):

        if (
            self.inventory["minerals"] >= 10 and
            self.inventory["food"] >= 5
        ):

            self.inventory["minerals"] -= 10
            self.inventory["food"] -= 5

            self.inventory["cargo_upgrade"] += 1

    def get_price(self, commodity):

        return get_price(
            commodity,
            self.inventory[commodity]
        )