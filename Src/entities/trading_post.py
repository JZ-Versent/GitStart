import os
import random

import pygame

from .entity import Entity
from ..economy.market import get_price as market_price


ASSET_DIR = "./Assets"

#
# Goods that cost extra to buy at a post with a higher manufacturing_multiplier.
# Planets have to lift everything they build out of a gravity well, so their
# upgrades cost more than a station's.
#
UPGRADE_GOODS = (
    "cargo_upgrade",
    "weapon_upgrade",
    "engine_upgrade"
)

#
# What it costs to build ONE of each good. Every trading post (planet or
# station) can build everything in this table.
#
RECIPES = {
    "cargo_upgrade": {"minerals": 10, "food": 5},
    "weapon_upgrade": {"minerals": 15},
    "engine_upgrade": {"minerals": 20, "fuel": 10}
}


#
# Ship repairs. Credits per point of damage, scaled by the post's
# repair_multiplier. Ships that were disabled in a fight get a discount.
#
REPAIR_COST_PER_POINT = 4.0
DISABLED_REPAIR_DISCOUNT = 0.5


class TradingPost(Entity):
    """Common behaviour of planets and stations: they hold stock, quote prices
    that depend on that stock, and manufacture upgrades from raw goods."""

    def __init__(
        self,
        name,
        x,
        y,
        stock_range,
        manufacturing_multiplier=1.0,
        manufacturing_capacity=None,
        repair_multiplier=1.0
    ):
        super().__init__(name, x, y)

        low, high = stock_range

        self.inventory = {
            "food": random.randint(low, high),
            "minerals": random.randint(low, high),
            "fuel": random.randint(low, high),
            "cargo_upgrade": 0,
            "weapon_upgrade": 0,
            "engine_upgrade": 0
        }

        # Price multiplier on upgrades (launch cost).
        self.manufacturing_multiplier = manufacturing_multiplier

        # Most units of each manufactured good this post will keep in stock.
        # Stops manufacturing from swallowing all the raw goods.
        if manufacturing_capacity is None:
            manufacturing_capacity = random.randint(3, 8)
        self.manufacturing_capacity = manufacturing_capacity

        # Price multiplier on ship repairs (planets cost more than stations).
        self.repair_multiplier = repair_multiplier

        self.manufacturing_timer = 0.0
        self.manufacturing_interval = 10.0

        self.image_surface = None

    #
    # Sprite
    #

    def load_sprite(self, filename, size):
        path = os.path.join(ASSET_DIR, filename)

        if not os.path.isfile(path):
            raise FileNotFoundError(
                f"Image file '{path}' not found "
                f"(working directory: {os.getcwd()})"
            )

        surface = pygame.image.load(path).convert_alpha()

        return pygame.transform.scale(surface, size)

    def draw(self, screen, pos):
        """Draw the sprite centred on the screen position `pos`."""
        rect = self.image_surface.get_rect(center=pos)
        screen.blit(self.image_surface, rect)

    #
    # Simulation
    #

    def update(self, dt):
        self.manufacturing_timer += dt

        while (
            self.manufacturing_timer >=
            self.manufacturing_interval
        ):
            self.manufacturing_timer -= (
                self.manufacturing_interval
            )

            self.manufacture()

    def manufacturing_reserve(self, commodity):
        """Stock of `commodity` that manufacturing must leave untouched.
        Zero by default; stations keep their operating costs covered."""
        return 0

    def manufacture(self):
        """Build one of each good in RECIPES, if the post has the raw goods
        (beyond its reserve) and is below its stock cap for that good."""

        for good, recipe in RECIPES.items():

            if (
                self.inventory[good] >=
                self.manufacturing_capacity
            ):
                continue

            if all(
                self.inventory[ingredient] - amount
                >= self.manufacturing_reserve(ingredient)
                for ingredient, amount in recipe.items()
            ):

                for ingredient, amount in recipe.items():
                    self.inventory[ingredient] -= amount

                self.inventory[good] += 1

    #
    # Market
    #

    def price_at_stock(self, commodity, stock):
        price = market_price(commodity, stock)

        if commodity in UPGRADE_GOODS:
            price *= self.manufacturing_multiplier

        return int(price)

    def get_price(self, commodity):
        return self.price_at_stock(
            commodity,
            self.inventory[commodity]
        )

    def quote(self, commodity, quantity, side):
        """Unit price for trading `quantity` units, priced at the MIDPOINT of
        the stock change the trade causes ("buy" = the ship buys from us and
        stock falls, "sell" = the ship sells to us and stock rises).

        Quoting the pre-trade price lets a ship sell at the old price and then
        buy back at the new, cheaper one for free profit."""

        stock = self.inventory[commodity]

        if side == "sell":
            stock += quantity / 2.0
        else:
            stock -= quantity / 2.0

        return max(
            0.01,
            self.price_at_stock(commodity, stock)
        )

    #
    # Ship repairs
    #

    def repair_price_per_point(self, ship):
        price = REPAIR_COST_PER_POINT * self.repair_multiplier

        if ship.repair_discount:
            price *= DISABLED_REPAIR_DISCOUNT

        return price

    def repair_quote(self, ship):
        """Credits to remove all of `ship`'s damage here."""
        return ship.damage * self.repair_price_per_point(ship)

    def repair_ship(self, ship, budget=None):
        """Repair as much damage as `budget` credits (default: all the ship's
        credits) pays for. Returns the price paid."""
        if ship.damage <= 0:
            return 0.0

        if budget is None:
            budget = ship.credits

        budget = min(budget, ship.credits)
        per_point = self.repair_price_per_point(ship)

        points = min(ship.damage, budget / per_point)
        if points <= 0:
            return 0.0

        cost = points * per_point
        ship.credits = max(0.0, ship.credits - cost)
        ship.repair(points)

        return cost

    def get_market_summary(self):
        return {
            commodity: self.get_price(commodity)
            for commodity in (
                "food",
                "minerals",
                "fuel",
                "cargo_upgrade",
                "weapon_upgrade",
                "engine_upgrade"
            )
        }
