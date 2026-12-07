import math
import random

from ..constants import SECONDS_PER_GAME_DAY
from ..entities.ship import Ship
from ..entities.combat import LOOTABLE_GOODS, good_value, loot_time

#
# Births and deaths of ships.
#
#   Death    A ship that sits adrift in empty space for DEAD_AFTER_DAYS is dead:
#            a derelict that plans nothing and cannot be rescued. "Adrift" means
#            disabled, out of fuel, or simply not moving, while far from any port.
#   Salvage  Whatever cargo a derelict still holds can be taken by any ship that
#            passes close enough. An emptied wreck is cleared away after a while.
#   Birth    Planets turn dark matter (harvested by stations and brought to them
#            by traders) into new ships, which start exactly like the first ones.
#
# Births follow deaths in two ways. The fleet is never allowed to grow past its
# starting size (times MAX_POPULATION_FACTOR), so a ship is built only once one
# is lost. And dark matter is scarce: each ship costs SHIPYARD_DM_COST, stations
# harvest only a trickle (entities/station.py), and a planet launches at most
# one ship per SHIPYARD_COOLDOWN_DAYS. Heavy losses therefore shrink the fleet
# until supply catches up, rather than being replaced without limit.
#

# --- Death ------------------------------------------------------------------------
DEAD_AFTER_DAYS = 1
DRIFT_PORT_DISTANCE = 120.0     # "in space" = at least this far from every planet and station
IDLE_SPEED = 0.05               # slower than this counts as not moving

# --- Wrecks -----------------------------------------------------------------------
SALVAGE_RANGE = 50.0
SALVAGE_MIN_VALUE = 40.0        # not worth stopping for less than this
WRECK_LINGER_DAYS = 3           # an emptied wreck is cleared this long after it was emptied
MAX_WRECKS = 60

# --- Birth ------------------------------------------------------------------------
SHIPYARD_DM_COST = 30
SHIPYARD_COOLDOWN_DAYS = 1.0
MAX_POPULATION_FACTOR = 1.25       # 1.0 = ships are only built to replace losses
LAUNCH_DISTANCE = (20.0, 45.0)  # new ships appear this far from their planet's centre


class Population:

    def __init__(self, world, dead_after_days=None, max_population_factor=None):
        world.setdefault("wrecks", [])

        self.dead_after = (
            DEAD_AFTER_DAYS if dead_after_days is None else dead_after_days
        ) * SECONDS_PER_GAME_DAY

        self.initial = len(world["ships"])
        factor = MAX_POPULATION_FACTOR if max_population_factor is None else max_population_factor
        self.max_ships = max(self.initial, math.ceil(self.initial * factor))

        self.next_id = 1 + max(
            [self.ship_number(s.name) for s in world["ships"]] + [0]
        )

        self.rng = random.Random()
        self.births = 0
        self.deaths = 0
        self.salvaged_value = 0.0
        self.salvages = 0
        self.log = []                   # ("birth"/"death"/"salvage", name, ...)

    @staticmethod
    def ship_number(name):
        digits = "".join(ch for ch in name.rsplit("-", 1)[-1] if ch.isdigit())
        return int(digits) if digits else 0

    def record(self, *event):
        self.log.append(event)
        if len(self.log) > 500:
            del self.log[:100]

    # ==========================================================================
    def update(self, world, dt):
        self.update_drift(world, dt)
        self.update_wrecks(world, dt)
        self.update_shipyards(world, dt)

    # ==========================================================================
    # Death
    # ==========================================================================
    @staticmethod
    def port_distance(ship, world):
        return min(
            (ship.distance_to(p) for p in world["planets"] + world["stations"]),
            default=float("inf")
        )

    def is_adrift(self, ship, world):
        if self.port_distance(ship, world) < DRIFT_PORT_DISTANCE:
            return False

        if ship.disabled or ship.current_fuel <= 0:
            return True

        # Nothing wrong with it, but it isn't going anywhere (a transfer or a
        # looting pause is short, so those never reach days).
        speed = math.hypot(ship.velocity_x, ship.velocity_y)
        return speed < IDLE_SPEED and ship.pause_timer <= 0

    def update_drift(self, world, dt):
        ships = world["ships"]
        for ship in list(ships):
            if self.is_adrift(ship, world):
                ship.drift_time += dt
            else:
                ship.drift_time = 0.0

            if ship.drift_time >= self.dead_after:
                ship.die()
                ships.remove(ship)
                world["wrecks"].append(ship)
                self.deaths += 1
                self.record("death", ship.name, round(ship.x), round(ship.y))

    # ==========================================================================
    # Wrecks and salvage
    # ==========================================================================
    @staticmethod
    def cargo_value(ship):
        return sum(
            ship.inventory.get(c, 0) * good_value(c) for c in LOOTABLE_GOODS
        )

    def salvage(self, ship, wreck):
        """Take whatever fits from a derelict's hold, most valuable first.
        (Fuel in a dead ship's tank is not cargo and stays put.)"""
        free = ship.cargo_capacity - sum(
            ship.inventory.get(c, 0) for c in LOOTABLE_GOODS
        )
        taken, value = {}, 0.0
        for commodity in sorted(LOOTABLE_GOODS, key=good_value, reverse=True):
            quantity = int(min(wreck.inventory.get(commodity, 0), free))
            if quantity <= 0:
                continue
            wreck.inventory[commodity] -= quantity
            ship.inventory[commodity] += quantity
            free -= quantity
            taken[commodity] = quantity
            value += quantity * good_value(commodity)

        if value > 0:
            ship.pause_timer = max(ship.pause_timer, loot_time(taken, 0.0))
            ship.velocity_x = 0.0
            ship.velocity_y = 0.0
            ship.salvage_value += value
            self.salvaged_value += value
            self.salvages += 1
            self.record("salvage", ship.name, wreck.name, round(value, 1))
        return value

    def update_wrecks(self, world, dt):
        wrecks = world["wrecks"]
        linger = WRECK_LINGER_DAYS * SECONDS_PER_GAME_DAY

        for wreck in list(wrecks):
            wreck.dead_time += dt
            value = self.cargo_value(wreck)

            if value >= SALVAGE_MIN_VALUE:
                wreck.empty_time = 0.0
                for ship in world["ships"]:
                    if ship.disabled or ship.pause_timer > 0:
                        continue
                    if ship.distance_to(wreck) > SALVAGE_RANGE:
                        continue
                    self.salvage(ship, wreck)
                    if self.cargo_value(wreck) < SALVAGE_MIN_VALUE:
                        break
            else:
                wreck.empty_time += dt
                if wreck.empty_time >= linger:
                    wrecks.remove(wreck)

        # Never let junk pile up without limit: the oldest empties go first.
        if len(wrecks) > MAX_WRECKS:
            empties = sorted(
                (w for w in wrecks if self.cargo_value(w) < SALVAGE_MIN_VALUE),
                key=lambda w: -w.dead_time
            )
            for w in empties[: len(wrecks) - MAX_WRECKS]:
                wrecks.remove(w)

    # ==========================================================================
    # Birth
    # ==========================================================================
    def create_ship(self, planet):
        """A brand-new ship, with the same starting values as the original fleet."""
        angle = self.rng.uniform(0, 2 * math.pi)
        radius = self.rng.uniform(*LAUNCH_DISTANCE)
        name = f"Trader-{self.next_id}"
        self.next_id += 1
        return Ship(
            name,
            planet.x + math.cos(angle) * radius,
            planet.y + math.sin(angle) * radius
        )

    def update_shipyards(self, world, dt):
        ships = world["ships"]
        cooldown = SHIPYARD_COOLDOWN_DAYS * SECONDS_PER_GAME_DAY

        for planet in world["planets"]:
            planet.shipyard_timer = max(0.0, planet.shipyard_timer - dt)

        if len(ships) >= self.max_ships:
            return

        # The best-stocked yard launches first.
        for planet in sorted(
            world["planets"],
            key=lambda p: -p.inventory.get("dark_matter", 0)
        ):
            if len(ships) >= self.max_ships:
                break
            if planet.shipyard_timer > 0:
                continue
            if planet.inventory.get("dark_matter", 0) < SHIPYARD_DM_COST:
                continue

            planet.inventory["dark_matter"] -= SHIPYARD_DM_COST
            planet.shipyard_timer = cooldown
            planet.ships_built += 1

            ship = self.create_ship(planet)
            ships.append(ship)
            self.births += 1
            self.record("birth", ship.name, planet.name)
