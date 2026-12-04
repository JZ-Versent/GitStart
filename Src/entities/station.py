import random

from ..economy.market import get_price


class Station:

    def __init__(self, name, x, y):

        self.name = name

        self.x = x
        self.y = y

        self.size = 40

        self.manufacturing_multiplier = 1.0

        self.inventory = {

            "food":
                random.randint(100, 500),

            "minerals":
                random.randint(100, 500),

            "fuel":
                random.randint(100, 500),

            "cargo_upgrade": 0,
            "weapon_upgrade": 0,
            "engine_upgrade": 0

        }

        self.manufacturing_timer = 0.0

        self.manufacturing_interval = 10.0

    def update(self, dt):

        self.manufacturing_timer += dt

        if (

            self.manufacturing_timer >=
            self.manufacturing_interval

        ):

            self.manufacturing_timer = 0

            self.manufacture()

    def manufacture(self):

        if self.inventory["minerals"] >= 15:

            self.inventory["minerals"] -= 15

            self.inventory[
                "weapon_upgrade"
            ] += 1

    def get_price(
        self,
        commodity
    ):

        return get_price(

            commodity,

            self.inventory[commodity]

        )

    def get_market_summary(self):
        return {
            "food": self.get_price(
                "food"
            ),
            "minerals": self.get_price(
                "minerals"
            ),
            "fuel": self.get_price(
                "fuel"
            )
        }