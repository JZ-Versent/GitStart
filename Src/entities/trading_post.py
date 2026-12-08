import os
import random

import pygame

from .entity import Entity
from ..constants import SECONDS_PER_GAME_DAY, MIN_SPRITE_PIXELS
from ..economy.market import get_price as market_price
from ..camera import ScaledImageCache

# Rescaled sprites, shared by all planets and stations.
_SPRITE_CACHE = ScaledImageCache()
_LOADED_SPRITES = {}


ASSET_DIR = "./Assets"

# Ambient trade: each game day a post's raw stock drifts this fraction of the
# way back toward its natural (starting) level, as local traffic we don't
# simulate buys surpluses and fills shortages. 0 disables it.
STOCK_RELAXATION_PER_DAY = 0.03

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
            "dark_matter": 0,
            "cargo_upgrade": 0,
            "weapon_upgrade": 0,
            "engine_upgrade": 0
        }

        # Where ambient trade pulls raw stock back to.
        self.natural_stock = {
            good: float(self.inventory[good])
            for good in ("food", "minerals", "fuel")
        }

        # Price multiplier on upgrades (launch cost).
        self.manufacturing_multiplier = manufacturing_multiplier

        # Most units of each manufactured good this post will keep in stock.
        # Stops manufacturing from swallowing all the raw goods.
        if manufacturing_capacity is None:
            manufacturing_capacity = random.randint(3, 8)
        self.manufacturing_capacity = manufacturing_capacity

        # Price multiplier on dark matter. Planets need it for shipbuilding.
        self.dark_matter_premium = 1.0

        # Price multiplier on ship repairs (planets cost more than stations).
        self.repair_multiplier = repair_multiplier

        self.manufacturing_timer = 0.0
        self.manufacturing_interval = 10.0

        self.image_surface = None

    #
    # Sprite
    #

    def load_sprite(self, filename, size):
        # All posts with the same sprite share one surface.
        key = (filename, tuple(size))
        if key not in _LOADED_SPRITES:
            _LOADED_SPRITES[key] = self._load_sprite_file(filename, size)
        return _LOADED_SPRITES[key]

    def _load_sprite_file(self, filename, size):
        path = os.path.join(ASSET_DIR, filename)

        if not os.path.isfile(path):
            raise FileNotFoundError(
                f"Image file '{path}' not found "
                f"(working directory: {os.getcwd()})"
            )

        surface = pygame.image.load(path).convert_alpha()

        return pygame.transform.scale(surface, size)

    def draw(self, screen, pos, zoom=1.0):
        """Draw the sprite centred on the screen position `pos`, scaled by
        the camera zoom (never smaller than MIN_SPRITE_PIXELS)."""
        image = self.image_surface
        if zoom != 1.0:
            size = max(image.get_width(), image.get_height())
            zoom = max(zoom, MIN_SPRITE_PIXELS / size)
            image = _SPRITE_CACHE.get(image, zoom)
        rect = image.get_rect(center=pos)
        screen.blit(image, rect)

    def screen_radius(self, zoom=1.0):
        """Half the drawn sprite size in screen pixels at this zoom."""
        size = max(self.image_surface.get_width(), self.image_surface.get_height())
        return max(size * zoom, MIN_SPRITE_PIXELS) / 2

    #
    # Simulation
    #

    def update(self, dt):
        if STOCK_RELAXATION_PER_DAY > 0:
            pull = min(1.0, STOCK_RELAXATION_PER_DAY * dt / SECONDS_PER_GAME_DAY)
            for good, natural in self.natural_stock.items():
                self.inventory[good] = max(
                    0.0,
                    self.inventory[good] + (natural - self.inventory[good]) * pull
                )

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

        # Dark matter is worth more where it is used (planets) than where
        # it is harvested (stations).
        if commodity == "dark_matter":
            price *= self.dark_matter_premium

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
                "dark_matter",
                "cargo_upgrade",
                "weapon_upgrade",
                "engine_upgrade"
            )
        }
