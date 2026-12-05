import math
import random

from ..constants import ENGINE_FUEL_RATE
from ..entities import combat
from ..entities.combat import (
    PORT_PROTECTION_RANGE,
    MAX_DAMAGE,
    LOOTABLE_GOODS,
    good_value,
)

#
# Piracy: who decides to attack, who decides to fight or run, and what happens
# afterwards (looting, field repairs, repair trips).
#
# The RULES of a fight live in entities/combat.py. This file is the captains'
# judgement. What a captain can see of another ship:
#
#     weapon level, damage, cargo     visible
#     fuel in the tank, credits       hidden
#
# (A ship that has run dry broadcasts distress, so its empty tank is public.)
#

# --- Encounters ---------------------------------------------------------------
ENCOUNTER_RANGE = 50            # ships this close can threaten each other
CHECK_INTERVAL = 1.0            # seconds between a ship's looks around
ATTACK_COOLDOWN = 60.0          # after any fight, an attacker lies low this long
DECLINE_COOLDOWN = 20.0         # after deciding NOT to attack, don't re-think for this long
PERCEPTION_NOISE = 0.30         # worst-case error in judging the other ship's strength (dim captains)

# --- Why a captain attacks -----------------------------------------------------
MIN_LOOT_VALUE = 150.0          # not worth the fuss below this (unless desperate)
ASSUMED_TANK_FRACTION = 0.30    # a pirate cannot see fuel: guesses a typical tank
FUEL_DESPERATE_BELOW = 0.35     # tank fraction at which fuel worry starts
CASH_DESPERATE_BELOW = 300.0    # credits at which money worry starts
LOSS_IF_DEFEATED = 500.0        # repairs, lost time and being left stranded

# --- Fight or flee --------------------------------------------------------------
FLEE_CAUGHT_PENALTY = 0.7       # a ship caught while running fights at this fraction of power
FLEE_FUEL_BURN = 3.0            # fuel spent on a successful getaway
MAX_FLEE_SUCCESS = 0.9
MIN_FLEE_SUCCESS = 0.05

# --- Field repairs and repair trips ----------------------------------------------
FIELD_REPAIR_TIME = 6.0         # seconds a helper spends patching up a disabled ship
FIELD_REPAIR_MIN_FEE = 20.0
FIELD_REPAIR_MAX_PREMIUM = 5.0
FIELD_REPAIR_MAX_SHARE = 0.4    # a helper never takes more than this share of a victim's cash
REPAIR_MIN_DAMAGE = 10.0        # below this a ship doesn't bother (unless it's cheap)
REPAIR_CHEAP_RATIO = 0.05       # ...cheap = at most this share of its cash
REPAIR_MAX_SPEND = 0.8          # share of its spare cash a ship spends on repairs at once
REPAIR_WORKING_CAPITAL = 250.0  # cash a ship keeps back for trading when it repairs
LIMP_WORKING_CAPITAL = 100.0    # ...a limping ship needs repairs more, and keeps less
REPAIR_SHOP_AROUND_MIN = 40.0   # damage above which a ship shops around for cheaper repairs

# --- Relief (optional safety net) ---------------------------------------------
# A ship that is robbed after spending its cash on cargo can end up with no money
# and nothing to trade, and then it sits in port forever. With RELIEF_ENABLED a
# port lends such a ship a small sum (at most once per RELIEF_COOLDOWN seconds).
# This creates credits, so it is OFF by default.
RELIEF_ENABLED = False
RELIEF_BELOW_CREDITS = 100.0
RELIEF_AMOUNT = 300.0
RELIEF_COOLDOWN = 600.0

# --- Weapons -------------------------------------------------------------------
WEAPON_UPGRADES_ENABLED = True
WEAPON_MAX_SPEND_RATIO = 0.35


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


class PiracyAI:

    def __init__(self, ai, seed=None):
        self.ai = ai
        self.rng = random.Random(seed)
        self.log = []                 # (event, details...) of the most recent events
        self.enabled = True

    # ======================================================================
    # Bookkeeping
    # ======================================================================
    def record(self, *event):
        self.log.append(event)
        if len(self.log) > 500:
            del self.log[:100]

    # ======================================================================
    # What a captain can see and estimate
    # ======================================================================
    def perceived_power(self, observer, other):
        """Another ship's combat power as the observer judges it. Weapon level
        and damage are visible, but dim captains misjudge them."""
        noise = (1.0 - observer.intelligence) * PERCEPTION_NOISE
        error = self.rng.gauss(0.0, noise / 2.0)
        return max(0.05, combat.combat_power(other) * (1.0 + error))

    def cargo_value(self, ship, limit=None):
        """Value of the goods a winner could actually carry away from `ship`."""
        free = limit if limit is not None else float("inf")
        total = 0.0
        for commodity in sorted(LOOTABLE_GOODS, key=good_value, reverse=True):
            quantity = min(ship.inventory.get(commodity, 0), free)
            if quantity <= 0:
                continue
            total += quantity * good_value(commodity)
            free -= quantity
        return total

    def hold_space(self, ship):
        return ship.cargo_capacity - sum(
            ship.inventory.get(c, 0) for c in LOOTABLE_GOODS
        )

    def desperation(self, ship):
        """0..1: how badly the ship needs fuel or money right now."""
        ratio = ship.current_fuel / max(1.0, ship.fuel_capacity)
        fuel = _clamp((FUEL_DESPERATE_BELOW - ratio) / FUEL_DESPERATE_BELOW)
        cash = _clamp((CASH_DESPERATE_BELOW - ship.credits) / CASH_DESPERATE_BELOW)
        return max(fuel, cash)

    def expected_loot(self, attacker, target):
        """Estimated value of robbing `target`. The tank is unseen, so its
        fuel is a guess - unless the ship is visibly out of fuel."""
        goods = self.cargo_value(target, self.hold_space(attacker))

        room = attacker.fuel_capacity - attacker.current_fuel
        if target.stranded or target.current_fuel <= 0:
            guessed_fuel = 0.0
        else:
            guessed_fuel = (
                target.fuel_capacity * ASSUMED_TANK_FRACTION * combat.LOOT_FUEL_FRACTION
            )
        fuel = min(room, guessed_fuel)

        return goods + fuel * good_value("fuel"), goods, fuel

    # ======================================================================
    # Is this ship fair game, and where?
    # ======================================================================
    def near_port(self, x, y, world):
        for post in world["planets"] + world["stations"]:
            if math.hypot(post.x - x, post.y - y) < PORT_PROTECTION_RANGE:
                return True
        return False

    def can_attack(self, ship):
        return not (
            ship.disabled
            or ship.attack_cooldown > 0
            or ship.pause_timer > 0
        )

    def attackable(self, ship, other, world):
        if other is ship:
            return False
        if ship.distance_to(other) > ENCOUNTER_RANGE:
            return False
        # Open space only: ports are protected, and so is traffic next to them.
        if self.near_port(ship.x, ship.y, world) or self.near_port(other.x, other.y, world):
            return False
        return True

    # ======================================================================
    # The attacker's decision
    # ======================================================================
    def propensity(self, ship):
        """0..1 appetite for robbery from character and need."""
        base = 0.9 * ship.aggression ** 2
        need = 0.7 * self.desperation(ship)
        daring = 0.15 * max(0.0, ship.risk_tolerance - 0.5)
        return _clamp(base + need + daring)

    def assess(self, ship, target):
        """Returns (win probability, expected loot, expected loss) as the
        attacker sees it, or None if the target is clearly not worth it."""
        mine = max(0.05, combat.combat_power(ship))
        theirs = self.perceived_power(ship, target)
        p = combat.win_probability(mine, theirs)

        loot, _, _ = self.expected_loot(ship, target)
        # A bold captain discounts the downside.
        loss = (self.cargo_value(ship) + LOSS_IF_DEFEATED) * (1.5 - ship.risk_tolerance)
        return p, loot, loss

    def decide_attack(self, ship, target):
        """Would this captain rob this ship? Returns a score > 0 if yes."""
        propensity = self.propensity(ship)
        desperate = self.desperation(ship)
        p, loot, loss = self.assess(ship, target)

        if loot < MIN_LOOT_VALUE * (1.0 - desperate):
            return 0.0

        # Needier, bolder captains take worse odds.
        minimum_odds = 0.85 - 0.40 * propensity
        if p < minimum_odds:
            return 0.0

        edge = p * loot - (1.0 - p) * loss * (1.0 - 0.5 * propensity)
        if edge <= 0:
            return 0.0

        # Finally, temperament: even a good opportunity is not always taken.
        if self.rng.random() > propensity:
            return -1.0          # saw it, passed on it

        return edge

    def scan(self, ship, world, dt):
        """Called every update. Looks around once a second and may attack.
        Returns True if the ship did something (fought) and should stop."""
        if not self.enabled:
            return False

        ship.encounter_timer = max(0.0, ship.encounter_timer - dt)

        if ship.encounter_timer > 0 or not self.can_attack(ship):
            return False
        ship.encounter_timer = CHECK_INTERVAL

        best, best_edge, saw_target = None, 0.0, False
        for other in world["ships"]:
            if not self.attackable(ship, other, world):
                continue
            saw_target = True
            edge = self.decide_attack(ship, other)
            if edge > best_edge:
                best, best_edge = other, edge

        if best is None:
            if saw_target:
                ship.attack_cooldown = DECLINE_COOLDOWN
            return False

        self.attack(ship, best, world)
        return True

    # ======================================================================
    # The defender's decision, and the fight
    # ======================================================================
    def flee_success(self, defender, attacker, world):
        """Chance the defender gets clear. Depends on relative speed and on
        whether its own fuel can carry it to protected space (it knows its own
        tank; the attacker's is hidden)."""
        if defender.disabled or defender.current_fuel <= 0 or defender.pause_timer > 0:
            return 0.0

        speed_ratio = defender.max_speed / max(1.0, attacker.max_speed)
        chance = _clamp(0.5 + 1.0 * (speed_ratio - 1.0), MIN_FLEE_SUCCESS, MAX_FLEE_SUCCESS)

        # Can it reach a port's protection zone on what it has?
        port, distance = self.nearest_port(defender, world)
        if port is not None:
            run = max(0.0, distance - PORT_PROTECTION_RANGE)
            if self.ai.fuel_for_distance(defender, run) > defender.current_fuel:
                chance *= 0.25

        return chance

    def nearest_port(self, ship, world):
        best, best_d = None, float("inf")
        for post in world["planets"] + world["stations"]:
            d = ship.distance_to(post)
            if d < best_d:
                best, best_d = post, d
        return best, best_d

    def defender_choice(self, defender, attacker, world):
        """'fight' or 'flee', from what the defender can see. Intelligence
        sharpens the judgement; risk tolerance and aggression add pride."""
        mine = max(0.05, combat.combat_power(defender))
        theirs = self.perceived_power(defender, attacker)

        # Odds as the defender sees them: they have the attacker's edge to beat.
        p_attacker = combat.win_probability(theirs, mine)
        p_fight = 1.0 - p_attacker

        flee_p = self.flee_success(defender, attacker, world)
        # Caught while running: the same fight, but from a worse position.
        p_caught = combat.win_probability(theirs, mine, FLEE_CAUGHT_PENALTY)

        stake = self.cargo_value(defender) + LOSS_IF_DEFEATED
        # Fuel burned getting away is the cost of a successful flight.
        flee_cost = FLEE_FUEL_BURN * good_value("fuel")

        fight_loss = (1.0 - p_fight) * stake
        flee_loss = (1.0 - flee_p) * p_caught * stake + flee_p * flee_cost

        fight_score = -fight_loss / stake
        flee_score = -flee_loss / stake

        # Pride and nerve push toward fighting; clever captains add less noise.
        fight_score += 0.4 * (defender.risk_tolerance - 0.5)
        fight_score += 0.3 * (defender.aggression - 0.5)
        noise = (1.0 - defender.intelligence) * 0.5
        fight_score += self.rng.gauss(0.0, noise)

        return "fight" if fight_score >= flee_score else "flee", flee_p

    def attack(self, attacker, defender, world):
        """The attacker commits. The defender chooses to fight or run."""
        attacker.attack_cooldown = ATTACK_COOLDOWN
        attacker.attacks_made += 1

        choice, flee_p = self.defender_choice(defender, attacker, world)

        if choice == "flee":
            if self.rng.random() < flee_p:
                self.escape(defender, attacker, world)
                self.record("escape", attacker.name, defender.name)
                return None
            result = combat.resolve(
                attacker, defender, self.rng, FLEE_CAUGHT_PENALTY
            )
        else:
            result = combat.resolve(attacker, defender, self.rng)

        self.aftermath(result, choice, world)
        return result

    def escape(self, defender, attacker, world):
        """The defender gets clear and makes for the nearest port."""
        defender.escapes += 1
        defender.current_fuel = max(0.0, defender.current_fuel - FLEE_FUEL_BURN)

        port, _ = self.nearest_port(defender, world)
        if port is not None and defender.current_fuel > 0:
            defender.target = port
            defender.state = "divert"

    def aftermath(self, result, choice, world):
        winner, loser = result.winner, result.loser

        taken, siphoned, value = combat.take_spoils(winner, loser)
        winner.pause_timer = max(
            winner.pause_timer, combat.loot_time(taken, siphoned)
        )
        winner.velocity_x = 0.0
        winner.velocity_y = 0.0

        # The winner's captain got what he wanted; others pay for it later.
        winner.attack_cooldown = max(winner.attack_cooldown, ATTACK_COOLDOWN)

        self.record(
            "robbery" if result.attacker_won else "repelled",
            result.attacker.name, result.defender.name,
            choice, round(result.probability, 2), round(value, 1),
        )

    # ======================================================================
    # Helping a disabled ship
    # ======================================================================
    def try_field_repair(self, helper, victim, world):
        """The helper stops, patches the victim's engines so it can limp away
        (slowly, but burning less fuel), and charges a fee. Same economics as a
        fuel rescue: the helper prices in stopping, restarting and its own time."""
        ai = self.ai

        if helper.disabled or victim.last_attacker is helper:
            return False

        speed = math.hypot(helper.velocity_x, helper.velocity_y)
        accel = max(0.01, helper.engine_thrust / helper.mass * 20)
        burn = ENGINE_FUEL_RATE[helper.engine_level] * helper.fuel_rate_factor
        stop_and_restart = burn * (2 * speed / accel)
        delay = speed / accel + FIELD_REPAIR_TIME

        _, reserve_ratio, _ = ai.captain(helper)
        own_leg = (
            ai.estimate_fuel_needed(helper, helper.target)
            if helper.target is not None else 0.0
        )
        spare = (
            helper.current_fuel - stop_and_restart - own_leg
            - helper.fuel_capacity * reserve_ratio
        )
        if spare < 0:
            return False

        port, _ = ai.nearest_stocked_port(helper.x, helper.y, world)
        replacement = (
            port.get_price("fuel") if port is not None else ai.average_fuel_price(world)
        )
        opportunity = max(0.0, helper.current_profit_per_day)
        minimum = (
            FIELD_REPAIR_MIN_FEE
            + stop_and_restart * replacement
            + delay * opportunity
        )
        affordable = victim.credits * FIELD_REPAIR_MAX_SHARE
        if affordable < minimum:
            return False

        maximum = min(affordable, minimum * FIELD_REPAIR_MAX_PREMIUM)
        price = (minimum + maximum) / 2

        helper.current_fuel -= (speed / accel) * burn      # braking
        helper.velocity_x = 0.0
        helper.velocity_y = 0.0
        helper.pause_timer = delay
        helper.credits += price
        helper.field_repairs_given += 1

        victim.credits -= price
        victim.field_repair()
        self.record("field_repair", helper.name, victim.name, round(price, 1))
        return True

    # ======================================================================
    # Repairs at port
    # ======================================================================
    def repair_cost_to_reach(self, ship, port, world):
        """Everything a repair at `port` costs the ship: the repair itself plus
        getting there (fuel and time)."""
        ai = self.ai
        distance = ship.distance_to(port)
        fuel = ai.fuel_for_distance(ship, distance)
        if fuel > ship.current_fuel:
            return None

        fuel_price = ai.average_fuel_price(world)
        time = ai.travel_time_for_distance(ship, distance)
        opportunity = max(0.0, ship.current_profit_per_day)
        return port.repair_quote(ship) + fuel * fuel_price + time * opportunity

    def choose_repair_stop(self, ship, world, exclude=None):
        """The port where repairs (including the trip) are cheapest."""
        best, best_cost = None, float("inf")
        for port in world["planets"] + world["stations"]:
            if port is exclude:
                continue
            cost = self.repair_cost_to_reach(ship, port, world)
            if cost is not None and cost < best_cost:
                best, best_cost = port, cost
        return best

    def service_ship(self, ship, port, world, allow_trip=True):
        """Repairs at a port. A badly damaged ship will go elsewhere if repairs
        are enough cheaper there to pay for the trip (stations are cheaper than
        planets). Returns True if the ship set off on a repair trip."""
        if ship.damage <= 0:
            return False

        quote = port.repair_quote(ship)
        worth_it = (
            ship.limping
            or ship.damage >= REPAIR_MIN_DAMAGE
            or quote <= ship.credits * REPAIR_CHEAP_RATIO
        )
        if not worth_it:
            return False

        if allow_trip and ship.damage >= REPAIR_SHOP_AROUND_MIN:
            other = self.choose_repair_stop(ship, world, exclude=port)
            if other is not None:
                cost = self.repair_cost_to_reach(ship, other, world)
                if cost is not None and cost < quote * ai_margin(ship):
                    ship.target = other
                    ship.state = "repair"
                    return True

        self.pay_for_repairs(ship, port)
        return False

    def pay_for_repairs(self, ship, port):
        keep = LIMP_WORKING_CAPITAL if ship.limping else REPAIR_WORKING_CAPITAL
        budget = max(0.0, ship.credits - keep) * REPAIR_MAX_SPEND
        if budget > 0:
            port.repair_ship(ship, budget)

    def relief(self, ship, port):
        """Emergency loan for a ship with no cash and no cargo."""
        if not RELIEF_ENABLED or ship.relief_timer > 0:
            return False
        if ship.credits >= RELIEF_BELOW_CREDITS:
            return False
        if any(ship.inventory.get(c, 0) > 0 for c in LOOTABLE_GOODS):
            return False

        ship.credits += RELIEF_AMOUNT
        ship.relief_timer = RELIEF_COOLDOWN
        ship.reliefs_received += 1
        return True

    # ======================================================================
    # Weapons
    # ======================================================================
    def desired_weapon_level(self, ship):
        want = 1 + round(2.5 * ship.aggression) + (1 if ship.times_disabled > 0 else 0)
        return min(ship.MAX_WEAPON_LEVEL, want)

    def consider_weapon_upgrade(self, ship, port):
        if not WEAPON_UPGRADES_ENABLED:
            return
        if ship.weapon_level >= self.desired_weapon_level(ship):
            return
        if port.inventory.get("weapon_upgrade", 0) < 1 or not ship.can_install("weapon_upgrade"):
            return
        price = port.quote("weapon_upgrade", 1, "buy")
        if price > ship.credits * WEAPON_MAX_SPEND_RATIO:
            return
        ship.buy_upgrade(port, "weapon_upgrade")


def ai_margin(ship):
    """A ship only shops around if the other port is clearly cheaper; careful
    (low-risk) captains want a bigger saving."""
    return 0.85 - 0.1 * (0.5 - ship.risk_tolerance)
