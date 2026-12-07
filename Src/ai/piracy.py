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

PROPENSITY_AGGRESSION = 1.1     # appetite for robbery from character alone: this x aggression^2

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
FIELD_REPAIR_MAX_SHARE = 0.4    # a helper never takes more than this share of a victim's cash...
DISTRESS_SOFTENING_SECONDS = 600.0   # ...but the longer a ship has waited, the more a helper
                                     # gives way: its time cost fades and the cap rises to 100%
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
# This creates a few credits; with piracy on it keeps robbed ships from dropping out.
RELIEF_ENABLED = True
RELIEF_BELOW_CREDITS = 100.0
RELIEF_AMOUNT = 300.0
RELIEF_COOLDOWN = 600.0

# --- Dangerous lanes -----------------------------------------------------------
# Every attack leaves a mark on the map. Captains weigh the marks near a route
# when they plan it. Marks fade: each one halves every RISK_HALF_LIFE seconds,
# and is forgotten once it is too faint to matter.
RISK_HALF_LIFE = 600.0          # seconds (two game days) for an incident to fade by half
RISK_CORRIDOR = 200.0           # an incident this close to a route's line affects it fully...
RISK_REACH = 300.0              # ...fading to nothing at this distance from the route
RISK_SCALE = 0.30               # chance of trouble on a route = 1 - exp(-SCALE x danger)
RISK_FORGET_BELOW = 0.03
INCIDENT_SEVERITY = {"robbery": 1.0, "repelled": 0.7, "escape": 0.5}
TYPICAL_PIRATE_POWER = 2.0      # how strong captains assume a lurking pirate is
RISK_CACHE_SECONDS = 5.0

# --- Answering distress calls --------------------------------------------------
# A ship with nothing profitable to do will fly out to a disabled or stranded
# ship and offer help. (It still has to be worth the fuel, and the victim may
# turn out to be unable to pay.)
GRATITUDE_SECONDS = 600.0           # a ship won't attack someone who has just helped it
DISTRESS_MAX_DISTANCE = 1500.0
SALVAGE_DETOUR_MIN_VALUE = 200.0   # idle ships fly out to derelicts holding at least this much cargo
DISTRESS_IGNORE_SECONDS = 600.0     # after a fruitless trip, don't answer the same ship again for this long

# --- Weapons -------------------------------------------------------------------
WEAPON_UPGRADES_ENABLED = True
WEAPON_BURN_BUMP_AFTER = 2      # times disabled before a victim also wants a better gun
WEAPON_DESIRE_SCALE = 1.5       # desired extra levels = SCALE x aggression^2 (rounded)
UPGRADE_WORKING_CAPITAL = 300.0   # cash a ship keeps after buying any upgrade


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


class PiracyAI:

    def __init__(self, ai, seed=None):
        self.ai = ai
        self.rng = random.Random(seed)
        self.log = []                 # (event, details...) of the most recent events
        self.enabled = True

        self.clock = 0.0              # game seconds, advanced by advance()
        self.incidents = []           # [x, y, severity, time] of recent attacks
        self._risk_cache = {}

    # ======================================================================
    # Bookkeeping
    # ======================================================================
    def record(self, *event):
        self.log.append(event)
        if len(self.log) > 500:
            del self.log[:100]

    def advance(self, ship, world, dt):
        """Keeps the world clock. Every ship calls this each update; only the
        first ship in the world moves the clock, so it ticks once per frame."""
        ships = world["ships"]
        if ships and ship is ships[0]:
            self.clock += dt

    # ======================================================================
    # The map of dangerous lanes
    # ======================================================================
    def mark_incident(self, x, y, kind):
        self.incidents.append([x, y, INCIDENT_SEVERITY.get(kind, 0.5), self.clock])
        self._risk_cache.clear()

    def incident_weight(self, incident):
        age = max(0.0, self.clock - incident[3])
        return incident[2] * 0.5 ** (age / RISK_HALF_LIFE)

    def forget_faded(self):
        before = len(self.incidents)
        self.incidents = [
            i for i in self.incidents if self.incident_weight(i) >= RISK_FORGET_BELOW
        ]
        if len(self.incidents) != before:
            self._risk_cache.clear()

    @staticmethod
    def distance_to_segment(px, py, ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        length_sq = dx * dx + dy * dy
        if length_sq <= 1e-9:
            return math.hypot(px - ax, py - ay)
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
        return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

    def route_danger(self, a, b):
        """Faded sum of recent incidents near the lane from a to b."""
        total = 0.0
        for incident in self.incidents:
            weight = self.incident_weight(incident)
            if weight < RISK_FORGET_BELOW:
                continue
            d = self.distance_to_segment(incident[0], incident[1], a.x, a.y, b.x, b.y)
            if d >= RISK_REACH:
                continue
            nearness = 1.0 if d <= RISK_CORRIDOR else (RISK_REACH - d) / (RISK_REACH - RISK_CORRIDOR)
            total += weight * nearness
        return total

    def route_risk(self, a, b):
        """Chance (0..1) of an attack on the lane a -> b. Cached for a few
        seconds because planners ask the same question thousands of times."""
        key = (id(a), id(b))
        cached = self._risk_cache.get(key)
        if cached is not None and self.clock - cached[0] < RISK_CACHE_SECONDS:
            return cached[1]
        risk = 1.0 - math.exp(-RISK_SCALE * self.route_danger(a, b))
        self._risk_cache[key] = (self.clock, risk)
        return risk

    def vulnerability(self, ship):
        """How likely this ship is to lose, if it meets a typical pirate."""
        return combat.win_probability(TYPICAL_PIRATE_POWER, combat.combat_power(ship))

    def route_penalty(self, ship, a, b, at_stake=0.0):
        """Expected credits lost to piracy on the lane a -> b. Well-armed
        ships fear it less, cautious ones more, and dim captains notice less."""
        if not self.enabled or not self.incidents:
            return 0.0
        risk = self.route_risk(a, b)
        if risk <= 0.0:
            return 0.0
        awareness = 0.5 + 0.5 * ship.intelligence
        caution = 1.5 - ship.risk_tolerance
        return (
            risk * self.vulnerability(ship)
            * (at_stake + LOSS_IF_DEFEATED)
            * caution * awareness
        )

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
        if self.clock < ship.helpers.get(other.name, 0.0):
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
        base = PROPENSITY_AGGRESSION * ship.aggression ** 2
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
        self.forget_faded()

        if choice == "flee":
            if self.rng.random() < flee_p:
                self.escape(defender, attacker, world)
                self.mark_incident(defender.x, defender.y, "escape")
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

        kind = "robbery" if result.attacker_won else "repelled"
        self.mark_incident(result.defender.x, result.defender.y, kind)
        self.record(
            kind,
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
        waited = _clamp(victim.disabled_time / DISTRESS_SOFTENING_SECONDS)
        minimum = (
            FIELD_REPAIR_MIN_FEE * (1.0 - 0.5 * waited)
            + stop_and_restart * replacement
            + delay * opportunity * (1.0 - waited)
        )
        share = FIELD_REPAIR_MAX_SHARE + (1.0 - FIELD_REPAIR_MAX_SHARE) * waited
        affordable = victim.credits * share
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
        victim.helpers[helper.name] = self.clock + GRATITUDE_SECONDS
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

    def thank(self, victim, helper):
        victim.helpers[helper.name] = self.clock + GRATITUDE_SECONDS

    def choose_distress_call(self, ship, world):
        """The nearest disabled or fuel-stranded ship this one can reach with
        fuel to spare, or None."""
        ai = self.ai
        best, best_d = None, float("inf")
        for other in world["ships"]:
            if other is ship or not (other.disabled or other.stranded):
                continue
            if other.last_attacker is ship:
                continue
            if self.clock < ship.distress_ignore.get(other.name, 0.0):
                continue
            d = ship.distance_to(other)
            if d > DISTRESS_MAX_DISTANCE or d >= best_d:
                continue
            outbound = ai.fuel_for_distance(ship, d)
            home = ai.fuel_to_safety(ship, other.x, other.y, world)
            if outbound + home > ship.current_fuel * 0.9:
                continue
            best, best_d = other, d
        return best

    def choose_salvage(self, ship, world):
        """The nearest derelict with cargo worth the trip, or None."""
        ai = self.ai
        best, best_score = None, 0.0
        free = ship.cargo_capacity - sum(ship.inventory.get(c, 0) for c in LOOTABLE_GOODS)
        if free < 5:
            return None
        for wreck in world.get("wrecks", ()):
            value = sum(wreck.inventory.get(c, 0) * good_value(c) for c in LOOTABLE_GOODS)
            if value < SALVAGE_DETOUR_MIN_VALUE:
                continue
            d = ship.distance_to(wreck)
            if d > DISTRESS_MAX_DISTANCE:
                continue
            outbound = ai.fuel_for_distance(ship, d)
            home = ai.fuel_to_safety(ship, wreck.x, wreck.y, world)
            if outbound + home > ship.current_fuel * 0.9:
                continue
            fuel_cost = outbound * ai.average_fuel_price(world)
            score = value - fuel_cost
            if score > best_score:
                best, best_score = wreck, score
        return best

    def arrive_assist(self, ship, world):
        """Reached the victim: do the deal (or learn it is not on)."""
        victim = ship.target
        ship.target = None
        ship.state = "idle"
        ship.replan_timer = 0.0

        helped = False
        if victim.disabled:
            helped = self.try_field_repair(ship, victim, world)
        elif victim.stranded:
            helped = self.ai.try_rescue(ship, victim, world)

        if not helped:
            ship.distress_ignore[victim.name] = self.clock + DISTRESS_IGNORE_SECONDS
        return helped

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
        """Aggressive captains want guns; so do ships that have been burned."""
        want = 1 + int(WEAPON_DESIRE_SCALE * ship.aggression ** 2 + 0.5)
        if ship.times_disabled >= WEAPON_BURN_BUMP_AFTER:
            want += 1
        return min(ship.MAX_WEAPON_LEVEL, want)

    def weapon_budget_ratio(self, ship):
        """Share of cash a captain will put into one weapon upgrade."""
        ratio = 0.25 + 0.45 * ship.aggression
        if ship.times_disabled > 0:
            ratio += 0.15
        return min(0.8, ratio)

    def consider_weapon_upgrade(self, ship, port):
        if not WEAPON_UPGRADES_ENABLED:
            return
        if ship.weapon_level >= self.desired_weapon_level(ship):
            return
        if port.inventory.get("weapon_upgrade", 0) < 1 or not ship.can_install("weapon_upgrade"):
            return
        price = port.quote("weapon_upgrade", 1, "buy")
        if price > ship.credits * self.weapon_budget_ratio(ship):
            return
        if ship.credits - price < UPGRADE_WORKING_CAPITAL:
            return
        ship.buy_upgrade(port, "weapon_upgrade")


def ai_margin(ship):
    """A ship only shops around if the other port is clearly cheaper; careful
    (low-risk) captains want a bigger saving."""
    return 0.85 - 0.1 * (0.5 - ship.risk_tolerance)
