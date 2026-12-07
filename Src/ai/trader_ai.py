import math

from ..constants import ENGINE_FUEL_RATE, ENGINE_THRUST
from ..economy.commodities import get_mass
from ..entities import ship as ship_module
from .chain_planner import ChainPlanner
from .piracy import PiracyAI

#
# TraderAI - "dock and plan" model
#
# A ship is either travelling or in port. Every time it is in port it:
#
#   1. decides what to do with any cargo it holds (sell here, or carry on),
#   2. plans its next leg - cargo AND the fuel for that leg are one decision,
#   3. optionally tops up fuel if it is unusually cheap here,
#   4. departs.
#
# There is no "refuel" state. Fuel is a cost and a constraint inside the plan.
# Ships are allowed to strand (run dry). Stranded ships can be rescued by
# a passing ship selling them fuel, or by moving their own fuel cargo into
# their tank.
#

TRADE_RANGE = 50
SHIP_TRADE_RANGE = 50

GOODS = ("food", "minerals", "fuel", "dark_matter")

# --- Fuel planning ---------------------------------------------------------
BASE_FUEL_MARGIN = 1.15        # safety multiplier on physics-based fuel estimates
BASE_RESERVE_RATIO = 0.10      # tank fraction a captain wants left on arrival
MIN_PORT_FUEL_STOCK = 50       # a port counts as a usable fuel stop above this
STRANDING_COST = 500           # credit-equivalent cost of being stranded (soft penalty)
MIN_DOCK_FUEL_RATIO = 0.20     # never sit in a port that sells fuel on a (nearly) empty tank
CHEAP_FUEL_THRESHOLD = 0.90    # top up when fuel is this much cheaper than average...
TOPUP_MAX_SPEND_RATIO = 0.25   # ...spending at most this share of cash

# --- Trade planning ----------------------------------------------------------
POSITION_VALUE_RADIUS = 1000
POSITION_VALUE_WEIGHT = 5
REPLAN_INTERVAL = 2.0          # seconds between replans when nothing is feasible
REPOSITION_MAX_COST_RATIO = 0.10
REPOSITION_MIN_GAIN = 5.0      # a move must beat staying put by this much (5 = one extra neighbour)

# --- Ship-to-ship fuel sales --------------------------------------------------
RESCUE_TRANSFER_TIME = 3.0     # seconds the transfer itself takes
RESCUE_MIN_AMOUNT = 1.0
RESCUE_RETRY_INTERVAL = 2.0    # seconds before a seller re-evaluates a declined deal
RESCUE_MAX_PREMIUM = 5.0       # a stranded buyer won't pay more than this x the seller's cost


AI_SHIP_DEFAULTS = {
    "replan_timer": 0.0,
    "pause_timer": 0.0,
    "rescue_timer": 0.0,
    "stranded": False,
    "times_stranded": 0,
    "rescues_given": 0,
    "rescues_received": 0,
    "self_rescues": 0,
    "plan_economics": None,
    "busy_fraction": 1.0,
    "plan_chain": [],
    "damage": 0.0,
    "disabled": False,
    "limping": False,
    "fill_ratio": 1.0,
    "distress_ignore": {},
    "helpers": {},
}

# --- Upgrades ----------------------------------------------------------------
UPGRADE_CANDIDATES = ("cargo_upgrade", "engine_upgrade")   # weapons have no economic value yet
ROUTE_COMPETITION_AWARE = True   # price in other ships' cargo already heading to the same port
BUSY_TIME_CONSTANT = 300.0       # seconds over which a ship's "busy" average moves
UPGRADES_ENABLED = True
# How long a captain will wait for an upgrade to pay for itself. The base is
# stretched or squeezed by patience (x0.5 .. x1.5) and by the captain's own
# taste for that kind of upgrade (x0.6 .. x1.4), so the same offer tempts some
# captains and not others. A typical cargo upgrade repays in 2,000-7,000 s, so
# only patient captains who favour it buy early.
UPGRADE_PAYBACK_BASE = 300.0
UPGRADE_TASTE_SPREAD = 0.4
UPGRADE_SPEND_RATIO_BASE = 0.35  # share of cash one upgrade may cost: 0.35 .. 0.65 with risk tolerance
UPGRADE_SPEND_RATIO_RISK = 0.30
UPGRADE_WORKING_CAPITAL = 300.0  # cash left after buying, so the ship can still trade
SALVAGE_SETTLE = 1.0                # seconds to wait after reaching a wreck before replanning
FILL_TIME_CONSTANT = 0.3         # how quickly fill_ratio follows the latest trip


class TraderAI:

    def __init__(self):
        self.planner = ChainPlanner(self)
        self.piracy = PiracyAI(self)

    # ======================================================================
    # Captain profile (hook for the PDF's personality system)
    # ======================================================================
    def captain(self, ship):
        """Returns (risk_tolerance, reserve_ratio, fuel_margin).
        Risk-tolerant captains keep thinner reserves and trust their estimates more.
        Set ship.risk_tolerance (0..1) to vary behaviour; default 0.5."""
        risk = min(1.0, max(0.0, getattr(ship, "risk_tolerance", 0.5)))
        reserve_ratio = BASE_RESERVE_RATIO * (1.5 - risk)
        margin = BASE_FUEL_MARGIN - 0.15 * risk
        return risk, reserve_ratio, margin

    def init_ship(self, ship):
        """Ship declares all of these itself; this only fills in any that are missing."""
        for name, default in AI_SHIP_DEFAULTS.items():
            if not hasattr(ship, name):
                setattr(ship, name, default)

    # ======================================================================
    # Main loop
    # ======================================================================
    def update(self, ship, world, dt):
        self.init_ship(ship)
        entities = world["planets"] + world["stations"]

        ship.replan_timer = max(0.0, ship.replan_timer - dt)
        ship.rescue_timer = max(0.0, ship.rescue_timer - dt)
        ship.attack_cooldown = max(0.0, ship.attack_cooldown - dt)
        self.piracy.advance(ship, world, dt)
        ship.relief_timer = max(0.0, ship.relief_timer - dt)

        # Lost a fight: dead in space until another ship patches us up.
        if ship.disabled:
            ship.state = "disabled"
            ship.target = None
            ship.velocity_x = 0.0
            ship.velocity_y = 0.0
            ship.disabled_time += dt
            return

        # Running average of how much of its time the ship spends working.
        busy = 1.0 if ship.state in ("buy", "sell", "reposition", "divert", "repair", "assist", "salvage") else 0.0
        ship.busy_fraction += (busy - ship.busy_fraction) * min(1.0, dt / BUSY_TIME_CONSTANT)

        # Holding position while a fuel transfer completes.
        if ship.pause_timer > 0:
            ship.pause_timer -= dt
            ship.velocity_x = 0.0
            ship.velocity_y = 0.0
            return

        # Out of fuel.
        if ship.current_fuel <= 0:
            self.handle_stranded(ship, world, entities)
            return

        if ship.stranded:
            # Fuel arrived from somewhere (rescue / self-rescue).
            self.resume_after_fuel(ship)

        # Spot a victim? (Also the way a "rescue" can turn into a robbery.)
        if self.piracy.scan(ship, world, dt):
            return

        # Offer fuel to any stranded ship we happen to be next to.
        if ship.rescue_timer <= 0:
            self.offer_rescues(ship, world)
            if ship.pause_timer > 0:
                return

        if ship.target is None:
            if ship.replan_timer <= 0:
                docked = self.get_docked_entity(ship, entities)
                if docked is not None:
                    self.dock(ship, docked, world)
                else:
                    self.head_for_port(ship, world)
                if ship.target is None:
                    ship.replan_timer = REPLAN_INTERVAL
        else:
            if ship.state == "salvage" and getattr(ship.target, "dead", False) and not any(
                ship.target.inventory.get(c, 0) > 0 for c in GOODS
            ):
                ship.target = None          # picked clean already
                ship.state = "idle"
            elif ship.state == "assist" and not (ship.target.disabled or ship.target.stranded):
                ship.target = None          # somebody else got there first
                ship.state = "idle"
            else:
                self.monitor_fuel(ship, world)

        self.move_to_target(ship, dt)

        if (
            ship.target is not None
            and ship.distance_to(ship.target) < TRADE_RANGE
        ):
            if ship.state == "salvage":
                # The population manager takes the cargo as we pass.
                ship.target = None
                ship.state = "idle"
                ship.replan_timer = SALVAGE_SETTLE
            elif ship.state == "assist":
                self.piracy.arrive_assist(ship, world)
            else:
                self.dock(ship, ship.target, world)

    # ======================================================================
    # Physics-consistent estimates (match move_to_target / apply_thrust)
    # ======================================================================
    def travel_time_for_distance(self, ship, distance, mass=None):
        """Accelerate -> cruise -> decelerate. `mass` prices a loaded leg."""
        mass = mass or ship.mass
        accel = max(0.01, ship.engine_thrust / mass * 20)
        vmax = max(1.0, (5 + ship.engine_thrust / mass * 20) * ship.speed_factor)   # = Ship.max_speed
        ramp_distance = vmax * vmax / accel
        if distance >= ramp_distance:
            return 2 * vmax / accel + (distance - ramp_distance) / vmax
        return 2 * math.sqrt(distance / accel)

    def fuel_for_distance(self, ship, distance, mass=None):
        # Mirrors Ship.apply_thrust(): full burn while changing velocity,
        # CRUISE_BURN_FRACTION of it while coasting at top speed.
        _, _, margin = self.captain(ship)
        rate = ENGINE_FUEL_RATE[ship.engine_level] * ship.fuel_rate_factor
        mass = mass or ship.mass
        accel = max(0.01, ship.engine_thrust / mass * 20)
        vmax = max(1.0, (5 + ship.engine_thrust / mass * 20) * ship.speed_factor)
        ramp_distance = vmax * vmax / accel
        if distance >= ramp_distance:
            maneuver = 2 * vmax / accel
            cruise = (distance - ramp_distance) / vmax
        else:
            maneuver = 2 * math.sqrt(distance / accel)
            cruise = 0.0
        frac = ship_module.CRUISE_BURN_FRACTION
        return rate * (maneuver + frac * cruise) * margin

    def estimate_fuel_needed(self, ship, destination):
        return self.fuel_for_distance(ship, ship.distance_to(destination))

    def get_position_value(self, location, world):
        value = 0
        for other in world["planets"] + world["stations"]:
            if other is location:
                continue
            if math.hypot(other.x - location.x, other.y - location.y) < POSITION_VALUE_RADIUS:
                value += 1
        return value

    # ======================================================================
    # Helpers
    # ======================================================================
    def get_docked_entity(self, ship, entities):
        best, best_d = None, TRADE_RANGE
        for entity in entities:
            d = ship.distance_to(entity)
            if d < best_d:
                best, best_d = entity, d
        return best

    def cargo_load(self, ship):
        return sum(ship.inventory.values())

    def average_fuel_price(self, world):
        entities = world["planets"] + world["stations"]
        return sum(e.get_price("fuel") for e in entities) / max(1, len(entities))

    def nearest_stocked_port(self, x, y, world):
        best, best_d = None, float("inf")
        for e in world["planets"] + world["stations"]:
            if e.inventory.get("fuel", 0) < MIN_PORT_FUEL_STOCK:
                continue
            d = math.hypot(e.x - x, e.y - y)
            if d < best_d:
                best, best_d = e, d
        return best, best_d

    def fuel_to_safety(self, ship, x, y, world, mass=None):
        """Fuel needed to get from (x, y) to the nearest port that has fuel."""
        port, d = self.nearest_stocked_port(x, y, world)
        if port is None:
            return 0.0
        return self.fuel_for_distance(ship, d, mass)

    def quote(self, port, commodity, quantity, side):
        """Unit price for trading `quantity` (midpoint pricing lives on the post)."""
        return max(0.01, port.quote(commodity, quantity, side))

    def quote_at(self, port, commodity, quantity, side, pending=0.0):
        """Like quote(), but as if `pending` more units were already in the port's
        stock (positive: other ships' cargo on its way in; negative: ships on
        their way to load it). Used for PLANNING; real trades use quote()."""
        stock = port.inventory[commodity] + pending
        stock += quantity / 2.0 if side == "sell" else -quantity / 2.0
        return max(0.01, port.price_at_stock(commodity, stock))

    def pending_flows(self, ship, world):
        """(incoming, outgoing): units other ships are about to deliver to /
        take from each (port, commodity), judged from their declared routes."""
        incoming, outgoing = {}, {}
        if not ROUTE_COMPETITION_AWARE:
            return incoming, outgoing
        for other in world["ships"]:
            if other is ship or other.route is None:
                continue
            route = other.route
            key_c = route["commodity"]
            if other.state == "sell":
                key = (route["sell"], key_c)
                incoming[key] = incoming.get(key, 0) + other.inventory.get(key_c, 0)
            elif other.state == "buy":
                key = (route["buy"], key_c)
                outgoing[key] = outgoing.get(key, 0) + max(
                    0, other.cargo_capacity - self.cargo_load(other)
                )
        return incoming, outgoing

    def sell_goods(self, ship, port, commodity, quantity):
        if quantity <= 0:
            return 0.0
        revenue = quantity * self.quote(port, commodity, quantity, "sell")
        port.inventory[commodity] += quantity
        ship.inventory[commodity] -= quantity
        ship.credits += revenue
        return revenue

    def buy_fuel(self, ship, port, amount):
        spot = max(0.01, port.get_price("fuel"))
        amount = min(
            amount,
            port.inventory["fuel"],
            ship.credits / spot,
            ship.fuel_capacity - ship.current_fuel,
        )
        if amount <= 0:
            return 0.0
        price = self.quote(port, "fuel", amount, "buy")
        amount = min(amount, ship.credits / price)
        if amount <= 0:
            return 0.0
        port.inventory["fuel"] -= amount
        ship.current_fuel += amount
        ship.credits -= amount * price
        return amount

    # ======================================================================
    # Fuel planning: fuel is part of the leg, not a separate mode
    # ======================================================================
    def plan_fuel(self, ship, stock, current_fuel, fuel_required, destination, world,
                  reserve_target=None):
        """How much fuel to buy at a port holding `stock` so a leg needing
        `fuel_required` can be flown, leaving the captain's preferred reserve on
        arrival. Returns None if the destination is unreachable. A thin reserve
        is allowed - it just carries an expected stranding cost."""
        cap = ship.fuel_capacity
        risk, reserve_ratio, _ = self.captain(ship)
        if reserve_target is None:
            empty_mass = ship.hull_mass + ship.upgrade_mass
            reserve_target = (
                self.fuel_to_safety(ship, destination.x, destination.y, world, empty_mass)
                + cap * reserve_ratio
            )
        ideal = min(cap, fuel_required + reserve_target)
        buy = max(0.0, ideal - current_fuel)
        buy = min(buy, cap - current_fuel, stock)

        if current_fuel + buy < fuel_required:
            return None

        arrival = current_fuel + buy - fuel_required
        shortfall = max(0.0, reserve_target - arrival)
        strand_probability = min(1.0, shortfall / max(reserve_target, 1e-6))
        strand_cost = strand_probability * STRANDING_COST * (1.0 - 0.5 * risk)
        return {"buy": buy, "arrival": arrival, "strand_cost": strand_cost}

    def opportunistic_topup(self, ship, port, world):
        """Evaluating is not buying: only top up if fuel is clearly cheap here,
        within a spend cap, and without draining the port."""
        price = max(0.01, port.get_price("fuel"))
        if price > self.average_fuel_price(world) * CHEAP_FUEL_THRESHOLD:
            return
        spare_stock = port.inventory["fuel"] - MIN_PORT_FUEL_STOCK
        room = ship.fuel_capacity - ship.current_fuel
        budget = ship.credits * TOPUP_MAX_SPEND_RATIO
        amount = min(room, budget / price, spare_stock)
        if amount >= 1.0:
            self.buy_fuel(ship, port, amount)

    # ======================================================================
    # In port
    # ======================================================================
    def dock(self, ship, port, world):
        ship.target = None
        ship.state = "idle"
        ship.distress = False

        # 1. Cargo: sell here or carry on (carrying on buys fuel for that leg).
        self.handle_cargo(ship, port, world)

        self.piracy.relief(ship, port)

        # 1a. Repairs (may send a badly damaged ship to a cheaper port instead).
        self.piracy.service_ship(ship, port, world, allow_trip=ship.target is None)

        # 1b. Invest in the ship if it will pay off (changes capacity before planning).
        self.consider_upgrades(ship, port)
        self.piracy.consider_weapon_upgrade(ship, port)

        # 2. Nothing left to deliver: plan the next leg (cargo + fuel together).
        if ship.target is None:
            if not self.plan_next_leg(ship, port, world):
                self.fallback(ship, port, world)

        # 3. Cheap fuel? (optional)
        self.opportunistic_topup(ship, port, world)

        # 4. Operating floor: with no plan there is no fuel purchase, and a ship
        #    docked at a fuel port must not stay stranded for lack of one.
        floor = ship.fuel_capacity * MIN_DOCK_FUEL_RATIO
        if ship.current_fuel < floor:
            self.buy_fuel(ship, port, floor - ship.current_fuel)

    def profit_rate_after(self, ship, upgrade):
        """Estimated change in profit per second if `upgrade` were fitted,
        projected from the economics of the ship's last plan:

          gross margin  scales with hold size
          trip time     shrinks with speed (which falls as mass rises)
          fuel burned   = burn rate x time, so a faster engine burns faster
                          but for less time
        """
        gross, fuel_cost, duration = ship.plan_economics
        capacity, level = ship.cargo_capacity, ship.engine_level
        if upgrade == "cargo_upgrade":
            capacity += ship.CARGO_UPGRADE_CAPACITY
        elif upgrade == "engine_upgrade":
            level += 1

        new_mass = (
            ship.hull_mass + ship.cargo_mass
            + ship.upgrade_mass_for(capacity, level)
        )
        speed_ratio = (
            (5 + ENGINE_THRUST[level] / new_mass * 20)
            / (5 + ship.engine_thrust / ship.mass * 20)
        )

        new_duration = duration / speed_ratio
        new_gross = gross * capacity / ship.cargo_capacity
        new_fuel = (
            fuel_cost
            * (ENGINE_FUEL_RATE[level] / ENGINE_FUEL_RATE[ship.engine_level])
            / speed_ratio
        )
        old_rate = (gross - fuel_cost) / duration
        new_rate = (new_gross - new_fuel) / new_duration
        return new_rate - old_rate

    def upgrade_payback_limit(self, ship, upgrade):
        """Seconds this captain will wait for `upgrade` to repay itself. Each
        kind of upgrade appeals to a different temperament:
          cargo   patient captains (long hauls, big holds)
          engine  impatient captains (fast couriers)
        and every captain has a personal taste for each, on top of that."""
        if upgrade == "cargo_upgrade":
            temperament = 0.2 + 1.6 * ship.patience
        else:
            temperament = 0.2 + 1.6 * (1.0 - ship.patience)
        taste = 1.0 + UPGRADE_TASTE_SPREAD * ship.captain.bias("upgrade:" + upgrade)
        return UPGRADE_PAYBACK_BASE * temperament * taste

    def upgrade_gain(self, ship, upgrade):
        """Credits per second the upgrade should add, from the last plan. A
        ship that rarely fills its hold gains nothing from a bigger one, and a
        ship that is often idle can't use more speed."""
        gain = self.profit_rate_after(ship, upgrade) * ship.busy_fraction
        if upgrade == "cargo_upgrade":
            gain *= ship.fill_ratio
        return gain

    def consider_upgrades(self, ship, port):
        """Buy the upgrade (if any) that repays itself fastest, provided that
        is within this captain's patience and leaves working capital. Weapons
        are bought separately, by temperament (piracy.py)."""
        if not UPGRADES_ENABLED or ship.plan_economics is None:
            return

        spend_ratio = UPGRADE_SPEND_RATIO_BASE + UPGRADE_SPEND_RATIO_RISK * ship.risk_tolerance

        best = None
        for upgrade in UPGRADE_CANDIDATES:
            if port.inventory.get(upgrade, 0) < 1 or not ship.can_install(upgrade):
                continue
            price = port.quote(upgrade, 1, "buy")
            if price > ship.credits * spend_ratio:
                continue
            if ship.credits - price < UPGRADE_WORKING_CAPITAL:
                continue
            gain = self.upgrade_gain(ship, upgrade)
            if gain <= 0:
                continue
            payback = price / gain
            if payback <= self.upgrade_payback_limit(ship, upgrade) and (
                best is None or payback < best[0]
            ):
                best = (payback, upgrade)

        if best is not None:
            ship.buy_upgrade(port, best[1])

    def handle_cargo(self, ship, port, world):
        route = ship.route

        # Goods that are not part of a route are leftovers: sell them here.
        for commodity in GOODS:
            quantity = ship.inventory.get(commodity, 0)
            if quantity > 0 and (route is None or commodity != route["commodity"]):
                self.sell_goods(ship, port, commodity, quantity)

        if route is None:
            return
        commodity = route["commodity"]
        quantity = ship.inventory.get(commodity, 0)
        if quantity <= 0:
            return

        incoming, _ = self.pending_flows(ship, world)

        # Where is this cargo worth most, net of getting it there?
        opportunity = max(0.0, ship.current_profit_per_day)
        port_fuel_price = max(0.01, port.get_price("fuel"))
        best_net = quantity * self.quote(port, commodity, quantity, "sell")
        best_destination = port
        best_plan = None

        for destination in world["planets"] + world["stations"]:
            if destination is port:
                continue
            distance = math.hypot(destination.x - port.x, destination.y - port.y)
            fuel_leg = self.fuel_for_distance(ship, distance)      # hold is loaded
            plan = self.plan_fuel(
                ship, port.inventory.get("fuel", 0), ship.current_fuel,
                fuel_leg, destination, world,
            )
            if plan is None:
                continue
            net = (
                quantity * self.quote_at(
                    destination, commodity, quantity, "sell",
                    incoming.get((destination, commodity), 0))
                - fuel_leg * port_fuel_price
                - self.travel_time_for_distance(ship, distance) * opportunity
                - plan["strand_cost"]
                - self.piracy.route_penalty(ship, port, destination, quantity * self.quote(
                    port, commodity, quantity, "sell"))
            )
            if net > best_net:
                best_net, best_destination, best_plan = net, destination, plan

        if best_destination is port:
            self.sell_goods(ship, port, commodity, quantity)
            return

        # Carry on (possibly to a different port than first planned).
        self.buy_fuel(ship, port, best_plan["buy"])
        ship.route = {
            "buy": route["buy"],
            "sell": best_destination,
            "commodity": commodity,
        }
        ship.target = best_destination
        ship.state = "sell"

    def plan_next_leg(self, ship, port, world):
        """Plan a multi-port chain with the captain's own depth and judgement,
        then execute ONLY its first leg. (We replan on arrival, with real prices.)"""
        chain = self.planner.plan(ship, port, world)
        if chain is None:
            return False

        first = chain.legs[0]

        ship.current_route_score = chain.score
        ship.current_profit_per_day = chain.raw_profit / max(1.0, chain.elapsed)
        ship.plan_economics = (chain.gross, chain.burn, chain.elapsed)
        ship.plan_chain = [
            (leg.commodity, leg.destination.name, leg.quantity)
            for leg in chain.legs
        ]

        # Fuel for this leg is bought now, as part of the plan.
        self.buy_fuel(ship, port, first.fuel_buy)

        if first.commodity is None:
            # An empty deadhead: the chain's next leg starts at its destination.
            following = chain.legs[1]
            ship.route = {
                "buy": first.destination,
                "sell": following.destination,
                "commodity": following.commodity,
            }
            ship.target = first.destination
            ship.state = "buy"
            return True

        commodity = first.commodity
        quantity = int(min(
            first.quantity,
            port.inventory[commodity],
            ship.cargo_capacity - self.cargo_load(ship),
        ))
        price = self.quote(port, commodity, max(quantity, 1), "buy")
        quantity = int(min(quantity, ship.credits // price))
        if quantity <= 0:
            ship.route = None
            ship.plan_chain = []
            return False
        price = self.quote(port, commodity, quantity, "buy")

        port.inventory[commodity] -= quantity
        ship.inventory[commodity] += quantity
        ship.credits -= quantity * price

        # How full are the holds this ship sails with? (Decides whether a
        # bigger hold would actually earn anything.)
        ship.fill_ratio += (
            min(1.0, quantity / max(1, ship.cargo_capacity)) - ship.fill_ratio
        ) * FILL_TIME_CONSTANT

        ship.route = {"buy": port, "sell": first.destination, "commodity": commodity}
        ship.target = first.destination
        ship.state = "sell"
        return True

    def fallback(self, ship, port, world):
        """No profitable trade from here."""
        # No plan means no income to count on (also keeps stale rates from
        # justifying upgrades or inflating the value of a rescue stop).
        ship.current_profit_per_day = 0.0
        ship.plan_economics = None
        ship.plan_chain = []
        entities = world["planets"] + world["stations"]

        # Nothing worth hauling: is somebody in trouble out there?
        victim = self.piracy.choose_distress_call(ship, world)
        if victim is not None:
            ship.target = victim
            ship.state = "assist"
            return

        wreck = self.piracy.choose_salvage(ship, world)
        if wreck is not None:
            ship.target = wreck
            ship.state = "salvage"
            return

        target = self.choose_reposition_target(ship, port, world)
        if target is not None:
            fuel_needed = self.estimate_fuel_needed(ship, target)
            plan = self.plan_fuel(
                ship, port.inventory.get("fuel", 0), ship.current_fuel,
                fuel_needed, target, world,
            )
            if plan is not None:
                self.buy_fuel(ship, port, plan["buy"])
                ship.target = target
                ship.reposition_history.append(target)
                ship.reposition_history = ship.reposition_history[-5:]
                ship.state = "reposition"
                return

        # Low on fuel at a port that can't help? Go to one that can.
        if (
            ship.current_fuel < ship.fuel_capacity * 0.5
            and port.inventory.get("fuel", 0) < MIN_PORT_FUEL_STOCK
        ):
            stop = self.choose_fuel_stop(ship, world, exclude=port)
            if stop is not None:
                ship.target = stop
                ship.state = "divert"
                return

        ship.state = "idle"

    def choose_reposition_target(self, ship, port, world, _retry=True):
        best_score = -float("inf")
        best_location = None
        port_fuel_price = max(0.01, port.get_price("fuel"))

        # Staying put is an option. Without this, a ship already sitting at the
        # best hub still wandered off, burning fuel for nothing.
        here_score = (
            self.get_position_value(port, world) * POSITION_VALUE_WEIGHT
            + max(0, 20 - port.get_price("fuel"))
        )

        for location in world["planets"] + world["stations"]:
            if location is port or location in ship.reposition_history:
                continue
            fuel_needed = self.estimate_fuel_needed(ship, location)
            if fuel_needed * port_fuel_price > (
                ship.credits * REPOSITION_MAX_COST_RATIO * (0.5 + ship.patience)
            ):
                continue
            if self.plan_fuel(
                ship, port.inventory.get("fuel", 0), ship.current_fuel,
                fuel_needed, location, world,
            ) is None:
                continue

            score = (
                self.get_position_value(location, world) * POSITION_VALUE_WEIGHT
                + max(0, 20 - location.get_price("fuel"))
                - ship.distance_to(location) * 0.01
            )
            # Patient captains will pay more, and accept less, to reposition.
            if score <= here_score + REPOSITION_MIN_GAIN * (1.5 - ship.patience):
                continue
            if score > best_score:
                best_score, best_location = score, location

        if best_location is None and _retry and ship.reposition_history:
            ship.reposition_history = []
            return self.choose_reposition_target(ship, port, world, _retry=False)
        return best_location

    # ======================================================================
    # Travelling
    # ======================================================================
    def head_for_port(self, ship, world):
        """Not docked and nothing planned (spawn, rescued mid-space...)."""
        route = ship.route
        if route and ship.inventory.get(route["commodity"], 0) > 0:
            ship.target = route["sell"]
            ship.state = "sell"
            return
        # Limping or damaged? Head where repairs are cheapest.
        if ship.limping or ship.damage >= 10.0:
            stop = self.piracy.choose_repair_stop(ship, world)
            if stop is not None:
                ship.target = stop
                ship.state = "repair"
                return
        stop = self.choose_fuel_stop(ship, world)
        if stop is not None:
            ship.target = stop
            ship.state = "divert"

    def choose_fuel_stop(self, ship, world, exclude=None):
        """Cheapest reachable port that actually has fuel; nearest port as a last resort."""
        entities = world["planets"] + world["stations"]
        average = self.average_fuel_price(world)
        needed = ship.fuel_capacity - ship.current_fuel

        best, best_score = None, float("inf")
        for e in entities:
            if e is exclude or e.inventory.get("fuel", 0) < MIN_PORT_FUEL_STOCK:
                continue
            travel = self.estimate_fuel_needed(ship, e)
            if travel >= ship.current_fuel:
                continue
            score = needed * e.get_price("fuel") + travel * average
            if score < best_score:
                best, best_score = e, score
        if best is not None:
            return best

        nearest, nearest_d = None, float("inf")
        for e in entities:
            if e is exclude:
                continue
            d = ship.distance_to(e)
            if d < nearest_d:
                nearest, nearest_d = e, d
        return nearest

    def monitor_fuel(self, ship, world):
        """If we can no longer reach our target, divert to the nearest reachable
        port with fuel. (Estimate error, or a port that was drained.)"""
        if ship.current_fuel >= self.estimate_fuel_needed(ship, ship.target):
            return
        best, best_d = None, float("inf")
        for e in world["planets"] + world["stations"]:
            if e is ship.target or e.inventory.get("fuel", 0) < MIN_PORT_FUEL_STOCK:
                continue
            if self.estimate_fuel_needed(ship, e) >= ship.current_fuel:
                continue
            d = ship.distance_to(e)
            if d < best_d:
                best, best_d = e, d
        if best is not None:
            ship.target = best
            ship.state = "divert"

    # ======================================================================
    # Stranded ships
    # ======================================================================
    def handle_stranded(self, ship, world, entities):
        ship.current_fuel = 0.0
        ship.distress = True
        ship.velocity_x = 0.0
        ship.velocity_y = 0.0
        if not ship.stranded:
            ship.stranded = True
            ship.times_stranded += 1
        ship.target = None

        # In port? Then it's just a normal docking: buy fuel there.
        docked = self.get_docked_entity(ship, entities)
        if docked is not None and ship.replan_timer <= 0:
            self.dock(ship, docked, world)
            if ship.current_fuel > 0:
                ship.stranded = False
                return
            ship.replan_timer = REPLAN_INTERVAL

        # Hauling fuel? Move some of it into the tank.
        if self.self_rescue_from_cargo(ship, world):
            ship.state = "stranded"
            return

        # Otherwise wait for a passing ship (their update() offers us fuel).
        ship.state = "stranded"

    def self_rescue_from_cargo(self, ship, world):
        cargo_fuel = ship.inventory.get("fuel", 0)
        if cargo_fuel <= 0:
            return False
        port, distance = self.nearest_stocked_port(ship.x, ship.y, world)
        if port is not None:
            needed = self.fuel_for_distance(ship, distance)
        else:
            needed = ship.fuel_capacity * 0.25
        needed += ship.fuel_capacity * 0.05

        amount = min(cargo_fuel, needed, ship.fuel_capacity)
        if amount <= 0:
            return False
        ship.inventory["fuel"] -= amount
        ship.current_fuel += amount
        ship.self_rescues += 1
        return True

    def resume_after_fuel(self, ship):
        ship.stranded = False
        ship.distress = False
        route = ship.route
        if route and ship.inventory.get(route["commodity"], 0) > 0:
            ship.state = "sell"
            ship.target = route["sell"]
        else:
            ship.state = "idle"
            ship.target = None

    def offer_rescues(self, ship, world):
        for other in world["ships"]:
            if other is ship:
                continue
            disabled = getattr(other, "disabled", False)
            if not disabled and not getattr(other, "stranded", False):
                continue
            if ship.distance_to(other) > SHIP_TRADE_RANGE:
                continue
            if disabled:
                helped = self.piracy.try_field_repair(ship, other, world)
            else:
                helped = self.try_rescue(ship, other, world)
            if helped:
                return
            ship.rescue_timer = RESCUE_RETRY_INTERVAL

    def try_rescue(self, seller, buyer, world):
        """Seller stops, sells fuel to a stranded buyer, then accelerates again.
        The seller prices in: fuel for the transfer, the fuel to stop and
        restart, replacement cost, and the time lost (at its own profit rate)."""
        cap_b = buyer.fuel_capacity
        port_b, d_b = self.nearest_stocked_port(buyer.x, buyer.y, world)
        need = (
            self.fuel_for_distance(buyer, d_b) if port_b is not None else cap_b * 0.25
        ) + cap_b * 0.05
        need = min(need, cap_b)

        # Cost of stopping and getting going again.
        speed = math.hypot(seller.velocity_x, seller.velocity_y)
        accel = max(0.01, seller.engine_thrust / seller.mass * 20)
        rate = ENGINE_FUEL_RATE[seller.engine_level] * seller.fuel_rate_factor
        stop_and_restart_fuel = rate * (2 * speed / accel)
        decel_fuel = rate * (speed / accel)
        delay = speed / accel + RESCUE_TRANSFER_TIME

        _, reserve_ratio, _ = self.captain(seller)
        own_leg = (
            self.estimate_fuel_needed(seller, seller.target)
            if seller.target is not None else 0.0
        )
        spare = (
            seller.current_fuel
            - stop_and_restart_fuel
            - own_leg
            - seller.fuel_capacity * reserve_ratio
        )
        amount = min(spare, need)
        if amount < RESCUE_MIN_AMOUNT:
            return False

        port_s, _ = self.nearest_stocked_port(seller.x, seller.y, world)
        replacement = (
            port_s.get_price("fuel") if port_s is not None
            else self.average_fuel_price(world)
        )
        opportunity = max(0.0, seller.current_profit_per_day)
        seller_minimum = (amount + stop_and_restart_fuel) * replacement + delay * opportunity
        if buyer.credits < seller_minimum:
            return False
        # Cash-rich buyers aren't gouged for everything they own: the most they
        # will pay is a premium over the seller's real cost.
        buyer_maximum = min(buyer.credits, seller_minimum * RESCUE_MAX_PREMIUM)

        price = (seller_minimum + buyer_maximum) / 2
        # Seller pays for the deceleration now; the re-acceleration is burned
        # for real by apply_thrust() as it speeds up again.
        seller.current_fuel -= amount + decel_fuel
        buyer.current_fuel += amount
        buyer.credits -= price
        seller.credits += price

        seller.velocity_x = 0.0
        seller.velocity_y = 0.0
        seller.pause_timer = delay
        seller.rescues_given += 1
        buyer.rescues_received += 1
        self.piracy.thank(buyer, seller)
        return True

    # ======================================================================
    # Movement (unchanged)
    # ======================================================================
    def move_to_target(self, ship, dt):
        if not ship.target:
            return
        dx = ship.target.x - ship.x
        dy = ship.target.y - ship.y
        distance = math.hypot(dx, dy)
        speed = math.hypot(ship.velocity_x, ship.velocity_y)
        if distance < TRADE_RANGE and speed < 1.0:
            ship.velocity_x = 0.0
            ship.velocity_y = 0.0
            return
        if distance < 0.001:
            return
        direction_x = dx / distance
        direction_y = dy / distance
        acceleration = (ship.engine_thrust / ship.mass) * 20
        stopping_distance = (speed * speed) / max(0.001, 2 * acceleration)
        if distance <= stopping_distance:
            brake_x = -ship.velocity_x
            brake_y = -ship.velocity_y
            magnitude = math.hypot(brake_x, brake_y)
            if magnitude > 0:
                brake_x /= magnitude
                brake_y /= magnitude
                ship.apply_thrust(brake_x * acceleration, brake_y * acceleration, dt)
        else:
            ship.apply_thrust(direction_x * acceleration, direction_y * acceleration, dt)
        ship.update_motion(dt)
