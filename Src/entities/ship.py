import math

from .captain import Captain
from .entity import Entity
from ..constants import (
    ENGINE_THRUST,
    ENGINE_FUEL_RATE
)
from ..economy.commodities import (
    get_mass
)


class Ship(Entity):

    # Upgrade effects and limits
    CARGO_UPGRADE_CAPACITY = 10     # extra cargo slots per cargo upgrade
    MAX_CARGO_CAPACITY = 200
    MAX_WEAPON_LEVEL = 5
    MAX_ENGINE_LEVEL = max(ENGINE_THRUST)    # as many levels as the thrust table has

    def __init__(self, name, x, y):
        super().__init__(name, x, y)

        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.heading = 0.0
        self.credits = 1000
        self.cargo_capacity = 100
        self.weapon_level = 1
        self.engine_level = 1
        self.fuel_capacity = 100
        self.current_fuel = self.fuel_capacity
        self.inventory = {
            "food": 0,
            "minerals": 0,
            "fuel": 0,

            "cargo_upgrade": 0,
            "weapon_upgrade": 0,
            "engine_upgrade": 0
        }

        self.target = None
        self.route = None
        self.state = "idle"
        self.trade_memory = {}
        self.reposition_history = []
        self.distress = False
        self.current_route_score = 0.0
        self.current_profit_per_day = 0.0

        # (gross margin, fuel cost, duration) of the current plan; lets the
        # AI estimate what an upgrade would be worth. None = no plan.
        self.plan_economics = None

        # The captain's permanent personality (see captain.py). Each ship gets
        # its own random one, so a fleet does not behave identically.
        self.captain = Captain.random()

        # The chain of (commodity, destination name, quantity) the AI last
        # planned. Only its first leg is executed before the ship replans.
        self.plan_chain = []

        # Trader AI working state
        self.replan_timer = 0.0     # seconds until a idle ship replans
        self.pause_timer = 0.0      # >0 while holding position for a transfer
        self.rescue_timer = 0.0     # seconds until a seller re-offers fuel
        self.stranded = False       # out of fuel and waiting for help
        self.busy_fraction = 1.0    # recent share of time spent working (not idle)

        # Statistics
        self.times_stranded = 0
        self.rescues_given = 0
        self.rescues_received = 0
        self.self_rescues = 0

    # The captain's traits, readable and writable straight from the ship.
    intelligence = property(
        lambda self: self.captain.intelligence,
        lambda self, v: setattr(self.captain, "intelligence", v)
    )
    risk_tolerance = property(
        lambda self: self.captain.risk_tolerance,
        lambda self, v: setattr(self.captain, "risk_tolerance", v)
    )
    greed = property(
        lambda self: self.captain.greed,
        lambda self, v: setattr(self.captain, "greed", v)
    )
    patience = property(
        lambda self: self.captain.patience,
        lambda self, v: setattr(self.captain, "patience", v)
    )
    personality_seed = property(
        lambda self: self.captain.personality_seed,
        lambda self, v: setattr(self.captain, "personality_seed", v)
    )

    @property
    def hull_mass(self):
        return 100

    @property
    def cargo_mass(self):
        mass = 0

        for commodity, quantity in (
            self.inventory.items()
        ):
            mass += (
                quantity * get_mass(commodity)
            )

        return mass

    def upgrade_mass_for(self, cargo_capacity, engine_level=None):
        """Upgrade mass if the hold had `cargo_capacity` slots and the engine
        were at `engine_level` (defaults to the current level)."""

        if engine_level is None:
            engine_level = self.engine_level

        return (
            (cargo_capacity - 10) * 2
            +
            self.weapon_level * 10
            +
            engine_level * 15
        )

    @property
    def upgrade_mass(self):

        return self.upgrade_mass_for(
            self.cargo_capacity
        )

    @property
    def mass(self):

        return (
            self.hull_mass + self.cargo_mass + self.upgrade_mass

        )

    @property
    def engine_thrust(self):

        return ENGINE_THRUST[
            self.engine_level
        ]

    @property
    def max_speed(self):

        return (

            5

            +

            (
                self.engine_thrust
                / self.mass
            )

            * 20

        )

    #
    # Upgrades
    #

    def can_install(self, upgrade):
        """Would this upgrade have any effect (i.e. are we below its limit)?"""

        if upgrade == "cargo_upgrade":
            return (
                self.cargo_capacity
                + self.CARGO_UPGRADE_CAPACITY
                <= self.MAX_CARGO_CAPACITY
            )

        if upgrade == "weapon_upgrade":
            return self.weapon_level < self.MAX_WEAPON_LEVEL

        if upgrade == "engine_upgrade":
            return self.engine_level < self.MAX_ENGINE_LEVEL

        return False

    def install_upgrade(self, upgrade):
        """Fit an upgrade to the ship. Installed upgrades become part of the
        ship (they raise upgrade_mass) and do not use cargo space."""

        if not self.can_install(upgrade):
            return False

        if upgrade == "cargo_upgrade":
            self.cargo_capacity += self.CARGO_UPGRADE_CAPACITY

        elif upgrade == "weapon_upgrade":
            self.weapon_level += 1

        elif upgrade == "engine_upgrade":
            # More thrust and a faster ship, but also more mass and a higher
            # fuel burn rate (see ENGINE_THRUST / ENGINE_FUEL_RATE).
            self.engine_level += 1

        return True

    def buy_upgrade(self, post, upgrade):
        """Buy one upgrade from a planet or station and fit it.
        Returns the price paid, or None if the purchase didn't happen."""

        if not self.can_install(upgrade):
            return None

        if post.inventory.get(upgrade, 0) < 1:
            return None

        price = post.quote(upgrade, 1, "buy")

        if self.credits < price:
            return None

        post.inventory[upgrade] -= 1
        self.credits -= price
        self.install_upgrade(upgrade)

        return price

    def apply_thrust(
        self,
        ax,
        ay,
        dt
    ):

        if self.current_fuel <= 0:
            self.current_fuel = 0
            self.distress = True
            return

        self.velocity_x += ax * dt
        self.velocity_y += ay * dt

        speed = math.hypot(
            self.velocity_x,
            self.velocity_y
        )

        if speed > self.max_speed:
            scale = (
                self.max_speed / speed
            )

            self.velocity_x *= scale
            self.velocity_y *= scale

        fuel_rate = (
            ENGINE_FUEL_RATE[
                self.engine_level
            ]
        )

        self.current_fuel -= (
            fuel_rate * dt
        )

        self.current_fuel = max(
            0,
            self.current_fuel
        )

    def update_motion(
        self,
        dt
    ):
        self.x += (
            self.velocity_x * dt
        )

        self.y += (
            self.velocity_y * dt
        )
