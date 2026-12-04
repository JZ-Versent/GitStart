import math

from ..constants import (
    ENGINE_THRUST,
    ENGINE_FUEL_RATE
)
from ..economy.commodities import (
    get_mass
)

class Ship:

    def __init__(self, name, x, y):
        self.name = name

        self.x = x
        self.y = y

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
        # Dynamic ship values
        self.refuel_cooldowns = {}   # dict: port object -> seconds remaining (float)
        self.fill_up = False         # bool
        self.fill_up_timer = 0.0     # float, seconds
        self.replan_timer = 0.0      # float, seconds
        self.plan_fuel_limited = False  # bool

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

    @property
    def upgrade_mass(self):

        return (
            (self.cargo_capacity - 10) * 2
            +
            self.weapon_level * 10
            +
            self.engine_level * 15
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

    def distance_to(self, entity):

        return math.hypot(

            entity.x - self.x,

            entity.y - self.y

        )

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

        self.current_fuel-= (
            fuel_rate * dt
        )

        self.current_fuel= max(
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