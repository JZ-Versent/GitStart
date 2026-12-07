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


# Fraction of full fuel burn while cruising at top speed (1.0 = old behaviour).
CRUISE_BURN_FRACTION = 0.15


class Ship(Entity):

    # Upgrade effects and limits
    CARGO_UPGRADE_CAPACITY = 10     # extra cargo slots per cargo upgrade
    MAX_CARGO_CAPACITY = 200
    MAX_WEAPON_LEVEL = 5
    MAX_ENGINE_LEVEL = max(ENGINE_THRUST)    # as many levels as the thrust table has

    # A ship patched up in the field limps: slower, but it also burns less fuel.
    # The limp lasts until damage is repaired at a port.
    LIMP_SPEED_FACTOR = 0.4
    LIMP_FUEL_FACTOR = 0.5
    LIMP_CLEARS_BELOW_DAMAGE = 30.0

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
            "dark_matter": 0,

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
        self.fill_ratio = 1.0       # recent share of the hold filled on loaded trips

        # Adrift too long: the ship is a derelict (see world/population.py).
        self.dead = False
        self.drift_time = 0.0       # seconds spent stranded or idle in empty space
        self.dead_time = 0.0        # seconds since it died
        self.salvage_value = 0.0    # value of cargo taken from derelicts
        self.empty_time = 0.0       # seconds a wreck has had nothing worth taking

        # Combat state
        self.damage = 0.0           # 0 (pristine) .. 100 (wreck)
        self.disabled = False       # lost a fight: dead in space, no thrust
        self.limping = False        # field-repaired: reduced speed and fuel burn
        self.repair_discount = False  # was disabled: ports give cheaper repairs
        self.loot_timer = 0.0       # >0 while a winner is busy taking spoils
        self.attack_cooldown = 0.0  # seconds before this ship may attack again
        self.encounter_timer = 0.0  # seconds until it next looks around for targets
        self.last_attacker = None
        self.disabled_time = 0.0    # seconds spent waiting for a field repair
        self.helpers = {}           # name of a ship that helped us -> game time until which we won't attack it
        self.distress_ignore = {}   # victim name -> game time before which we won't answer it again
        self.upgrade_spend = 0.0    # credits spent on upgrades so far
        self.fuel_burned = 0.0      # total fuel burned so far

        # Statistics
        self.relief_timer = 0.0     # seconds until a port will lend to this ship again
        self.reliefs_received = 0
        self.attacks_made = 0
        self.escapes = 0
        self.fights_won = 0
        self.fights_lost = 0
        self.times_disabled = 0
        self.field_repairs_given = 0
        self.loot_value = 0.0       # value of goods taken from victims
        self.robbed_value = 0.0     # value of goods lost to pirates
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
    aggression = property(
        lambda self: self.captain.aggression,
        lambda self, v: setattr(self.captain, "aggression", v)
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
    def speed_factor(self):
        return self.LIMP_SPEED_FACTOR if self.limping else 1.0

    @property
    def fuel_rate_factor(self):
        return self.LIMP_FUEL_FACTOR if self.limping else 1.0

    @property
    def max_speed(self):

        return (
            (
                5
                +
                (
                    self.engine_thrust
                    / self.mass
                )
                * 20
            )
            * self.speed_factor
        )

    #
    # Combat damage
    #

    def cripple(self, by=None):
        """Lose a fight: dead in space until someone patches the ship up."""
        self.disabled = True
        self.limping = False
        self.repair_discount = True
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.target = None
        self.route = None
        self.plan_chain = []
        self.plan_economics = None
        self.state = "disabled"
        self.pause_timer = 0.0
        self.loot_timer = 0.0
        self.times_disabled += 1
        self.disabled_time = 0.0
        self.last_attacker = by

    def die(self):
        """Left adrift for days: now space junk. It plans nothing, cannot be
        rescued or repaired, and its cargo can be salvaged by passing ships."""
        self.dead = True
        self.disabled = False
        self.limping = False
        self.stranded = False
        self.velocity_x = 0.0
        self.velocity_y = 0.0
        self.target = None
        self.route = None
        self.plan_chain = []
        self.plan_economics = None
        self.pause_timer = 0.0
        self.state = "dead"
        self.dead_time = 0.0
        self.empty_time = 0.0

    def field_repair(self):
        """Another ship gets the engines turning again. The ship can move, but
        only slowly, until it is properly repaired at a port."""
        if not self.disabled:
            return False

        self.disabled = False
        self.limping = True
        self.state = "idle"
        self.replan_timer = 0.0

        return True

    def repair(self, amount):
        """Remove `amount` damage. Clears the limp once the worst is fixed."""
        self.damage = max(0.0, self.damage - amount)

        if self.damage < self.LIMP_CLEARS_BELOW_DAMAGE:
            self.limping = False

        if self.damage <= 0.0:
            self.repair_discount = False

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
        self.upgrade_spend += price
        self.install_upgrade(upgrade)

        return price

    def apply_thrust(
        self,
        ax,
        ay,
        dt
    ):

        if self.disabled:
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            return

        if self.current_fuel <= 0:
            self.current_fuel = 0
            self.distress = True
            return

        old_vx, old_vy = self.velocity_x, self.velocity_y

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
            * self.fuel_rate_factor
        )

        # Hybrid burn: full rate for the share of the thrust that actually
        # changed velocity (accelerating, braking, turning); a trickle
        # (CRUISE_BURN_FRACTION) while coasting at top speed.
        commanded = math.hypot(ax, ay) * dt
        if commanded > 1e-9:
            realized = math.hypot(
                self.velocity_x - old_vx,
                self.velocity_y - old_vy
            )
            share = min(1.0, realized / commanded)
        else:
            share = 0.0
        burn = fuel_rate * dt * (
            CRUISE_BURN_FRACTION
            + (1.0 - CRUISE_BURN_FRACTION) * share
        )
        self.fuel_burned += burn
        self.current_fuel -= burn

        self.current_fuel = max(
            0,
            self.current_fuel
        )

    def update_motion(
        self,
        dt
    ):
        if self.disabled:
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            return

        self.x += (
            self.velocity_x * dt
        )

        self.y += (
            self.velocity_y * dt
        )
