import math

from ..economy.commodities import COMMODITIES

#
# Ship-to-ship combat rules.
#
# These are GAME RULES, not AI: they decide what happens, not what a captain
# chooses to do. (The decisions live in ai/piracy.py.)
#
# Combat power depends on weapon level and accumulated damage. The attacker
# gets a small surprise edge. One roll decides the fight; the loser is not
# destroyed - it is disabled (stranded with zero velocity) and can be looted
# by the winner.
#

MAX_DAMAGE = 100.0

# A ship that loses is left at least this damaged, however little it had.
CRIPPLE_DAMAGE = 60.0

# At full damage a ship has only (1 - DAMAGE_WEAKENING) of its weapon power.
DAMAGE_WEAKENING = 0.6

# How sharply a power advantage turns into a win. At 2.5, being twice as strong
# wins about 85% of the time.
ODDS_STEEPNESS = 2.5

# The attacker chooses the moment, so it fights slightly above its weight.
ATTACKER_EDGE = 1.15

# Damage dealt. The loser takes a lot; the winner takes a little, more if the
# fight was close.
LOSER_DAMAGE = (35.0, 55.0)
WINNER_DAMAGE_BASE = (3.0, 10.0)
WINNER_DAMAGE_SCALE = 25.0
WINNER_DAMAGE_CAP = 95.0

# Open space only: nobody may attack a ship within this distance of a port.
PORT_PROTECTION_RANGE = 150.0

# Looting.
LOOT_FUEL_FRACTION = 0.8      # most of a loser's TANK a winner can siphon
LOOT_TIME_BASE = 3.0          # seconds a winner spends taking its spoils...
LOOT_TIME_PER_UNIT = 0.05     # ...plus this per unit moved

LOOTABLE_GOODS = ("food", "minerals", "fuel", "dark_matter")


def combat_power(ship):
    """Weapon level, weakened by accumulated damage."""
    fraction = min(1.0, max(0.0, ship.damage / MAX_DAMAGE))
    return ship.weapon_level * (1.0 - DAMAGE_WEAKENING * fraction)


def win_probability(attacker_power, defender_power, defender_penalty=1.0):
    """Chance the attacker wins. `defender_penalty` < 1 weakens a defender who
    was caught while running away."""
    a = max(1e-6, attacker_power * ATTACKER_EDGE)
    d = max(1e-6, defender_power * defender_penalty)

    return 1.0 / (1.0 + (d / a) ** ODDS_STEEPNESS)


def attack_odds(attacker, defender, defender_penalty=1.0):
    """Chance `attacker` beats `defender`, from the true weapon levels and damage."""
    return win_probability(
        combat_power(attacker),
        combat_power(defender),
        defender_penalty
    )


class CombatResult:
    def __init__(self, attacker, defender, attacker_won, probability):
        self.attacker = attacker
        self.defender = defender
        self.attacker_won = attacker_won
        self.probability = probability      # the true chance the attacker had

    @property
    def winner(self):
        return self.attacker if self.attacker_won else self.defender

    @property
    def loser(self):
        return self.defender if self.attacker_won else self.attacker


def resolve(attacker, defender, rng, defender_penalty=1.0):
    """Fight it out. Damages both ships and disables the loser."""
    probability = attack_odds(attacker, defender, defender_penalty)
    attacker_won = rng.random() < probability

    result = CombatResult(attacker, defender, attacker_won, probability)
    winner, loser = result.winner, result.loser

    winner_power = combat_power(winner)
    loser_power = combat_power(loser)

    # The winner is scratched in proportion to how strong the loser was.
    closeness = loser_power / max(1e-6, winner_power + loser_power)
    winner.damage = min(
        WINNER_DAMAGE_CAP,
        winner.damage
        + rng.uniform(*WINNER_DAMAGE_BASE)
        + WINNER_DAMAGE_SCALE * closeness
    )

    loser.damage = min(
        MAX_DAMAGE,
        max(
            CRIPPLE_DAMAGE,
            loser.damage + rng.uniform(*LOSER_DAMAGE)
        )
    )
    loser.cripple(by=winner)

    winner.fights_won += 1
    loser.fights_lost += 1

    return result


def good_value(commodity):
    return COMMODITIES[commodity]["base_price"]


def take_spoils(winner, loser, value_of=None, siphon_fuel=True):
    """The winner takes whatever it can use from the loser: cargo that fits in
    its hold (most valuable first) and fuel siphoned from the loser's tank.
    Credits are not taken.

    Returns (goods_taken, fuel_siphoned, value)."""
    value_of = value_of or good_value

    taken = {}
    value = 0.0

    free = winner.cargo_capacity - sum(
        winner.inventory.get(c, 0) for c in LOOTABLE_GOODS
    )

    for commodity in sorted(LOOTABLE_GOODS, key=value_of, reverse=True):
        quantity = min(loser.inventory.get(commodity, 0), free)
        quantity = int(quantity)
        if quantity <= 0:
            continue

        loser.inventory[commodity] -= quantity
        winner.inventory[commodity] += quantity
        free -= quantity

        taken[commodity] = quantity
        value += quantity * value_of(commodity)

    siphoned = min(
        loser.current_fuel * LOOT_FUEL_FRACTION,
        winner.fuel_capacity - winner.current_fuel
    )
    siphoned = max(0.0, siphoned) if siphon_fuel else 0.0

    loser.current_fuel -= siphoned
    winner.current_fuel += siphoned
    value += siphoned * value_of("fuel")

    winner.loot_value += value
    loser.robbed_value += value

    return taken, siphoned, value


def loot_time(taken, siphoned):
    units = sum(taken.values()) + siphoned
    return LOOT_TIME_BASE + LOOT_TIME_PER_UNIT * units
