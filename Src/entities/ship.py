import math

from ..constants import (
    ENGINE_THRUST,
    ENGINE_FUEL_RATE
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

        self.cargo_capacity = 10

        self.weapon_level = 1

        self.engine_level = 1

        self.fuel_capacity = 100

        self.fuel = 100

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

    @property
    def hull_mass(self):

        return 100

    @property
    def cargo_mass(self):

        mass = 0

        mass += self.inventory["food"] * 1
        mass += self.inventory["minerals"] * 2
        mass += self.inventory["fuel"] * 1

        mass += self.inventory["cargo_upgrade"] * 5
        mass += self.inventory["weapon_upgrade"] * 5
        mass += self.inventory["engine_upgrade"] * 5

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

            self.hull_mass

            +

            self.cargo_mass

            +

            self.upgrade_mass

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

        if self.fuel <= 0:

            return

        self.velocity_x += ax * dt
        self.velocity_y += ay * dt

        speed = math.hypot(
            self.velocity_x,
            self.velocity_y
        )

        if speed > self.max_speed:

            scale = (
                self.max_speed
                / speed
            )

            self.velocity_x *= scale
            self.velocity_y *= scale

        fuel_rate = (
            ENGINE_FUEL_RATE[
                self.engine_level
            ]
        )

        self.fuel -= (
            fuel_rate * dt
        )

        self.fuel = max(
            0,
            self.fuel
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