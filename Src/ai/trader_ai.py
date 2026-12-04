import math

from ..constants import ENGINE_FUEL_RATE

TRADE_RANGE = 50
SHIP_REFUEL_RANGE = 50

# ---------------------------------------------------------------------------
# Fuel levers
#
# REFUEL_THRESHOLD     - below this fraction of the tank the ship stops trading
#                        and heads for a fuel port.
# REFUEL_TARGET_RATIO  - how full a ship fills up when fuel is NOT cheap.
#                        MUST be higher than REFUEL_THRESHOLD, otherwise the
#                        ship "refuels" for 0 units and deadlocks (the original bug).
# FUEL_RESERVE_RATIO   - reserve the route planner wants left on arrival.
# FUEL_SAFETY_MARGIN   - multiplier on the physics-based fuel estimate.
# ---------------------------------------------------------------------------
REFUEL_THRESHOLD = 0.40
REFUEL_TARGET_RATIO = 0.60
FUEL_RESERVE_RATIO = 0.30
CHEAP_FUEL_THRESHOLD = 0.90
FUEL_SAFETY_MARGIN = 1.15
REFUEL_COOLDOWN = 60.0          # seconds to avoid a port that couldn't supply fuel
REFUEL_MAX_SPEND_RATIO = 0.50   # discretionary top-ups may spend at most this share of cash
REPOSITION_MAX_COST_RATIO = 0.10  # don't reposition if the fuel costs more than this share of cash
REPLAN_INTERVAL = 2.0           # seconds between replans when nothing is feasible
FILL_UP_COOLDOWN = 60.0         # min seconds between "no route, fill the tank" detours

STRANDED_RISK_PENALTY = 10000
WORKING_CAPITAL_RATIO = 0.25
LOADING_TIME_PER_UNIT = 0.05
UNLOADING_TIME_PER_UNIT = 0.05
POSITION_VALUE_RADIUS = 1000
POSITION_VALUE_WEIGHT = 5

assert REFUEL_TARGET_RATIO > REFUEL_THRESHOLD, (
    "REFUEL_TARGET_RATIO must exceed REFUEL_THRESHOLD or ships deadlock at ports"
)


class TraderAI:

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def update(self, ship, world, dt):
        entities = world["planets"] + world["stations"]

        if not hasattr(ship, "refuel_cooldowns"):
            ship.refuel_cooldowns = {}
            ship.fill_up = False
            ship.replan_timer = 0.0
            ship.fill_up_timer = 0.0
        ship.replan_timer = max(0.0, ship.replan_timer - dt)
        ship.fill_up_timer = max(0.0, ship.fill_up_timer - dt)
        for port in list(ship.refuel_cooldowns):
            ship.refuel_cooldowns[port] -= dt
            if ship.refuel_cooldowns[port] <= 0:
                del ship.refuel_cooldowns[port]

        # 1. Tank empty -------------------------------------------------
        if ship.current_fuel <= 0:
            ship.current_fuel = 0
            # A ship that runs dry while docked can still buy fuel.
            docked = self.get_docked_entity(ship, entities)
            if docked is not None:
                self.refuel(ship, docked, world)
                if ship.current_fuel > 0:
                    self.resume_trip(ship)
            if ship.current_fuel <= 0:
                ship.distress = True
                ship.state = "distress"
                self.seek_fuel_rescue(ship, world)
                return
        ship.distress = False

        # 2. Decide what to do -------------------------------------------
        fuel_percent = ship.current_fuel / ship.fuel_capacity

        if fuel_percent < REFUEL_THRESHOLD and ship.state != "refuel":
            # Always (re)choose a port: never keep a stale trade target.
            ship.state = "refuel"
            ship.target = self.choose_refuel_location(ship, world)
        elif ship.state == "refuel" and ship.target is None:
            ship.target = self.choose_refuel_location(ship, world)
        elif (
            ship.state != "refuel"
            and ship.target is None
            and ship.replan_timer <= 0
        ):
            self.plan_next_move(ship, world)

        # 3. Move / act on arrival -----------------------------------------
        self.move_to_target(ship, dt)

        if (
            ship.target is not None
            and ship.distance_to(ship.target) < TRADE_RANGE
        ):
            if ship.state == "refuel":
                self.dock_for_fuel(ship, world)
            elif ship.state == "reposition":
                ship.target = None
                ship.state = "idle"
            else:
                self.trade(ship, world)

    def plan_next_move(self, ship, world):
        if self.select_trade_route(ship, world):
            return

        reposition_target = self.choose_reposition_target(ship, world)
        if reposition_target:
            ship.target = reposition_target
            ship.reposition_history.append(reposition_target)
            ship.reposition_history = ship.reposition_history[-5:]
            ship.state = "reposition"
            return

        # Nothing feasible. If the blocker was fuel, top the tank up fully
        # rather than idling forever at 40%. Otherwise (e.g. no cash) just wait.
        entities = world["planets"] + world["stations"]
        average_price = (
            sum(e.get_price("fuel") for e in entities) / max(1, len(entities))
        )
        fill_cost = (ship.fuel_capacity - ship.current_fuel) * average_price
        if (
            getattr(ship, "plan_fuel_limited", False)
            and ship.current_fuel < ship.fuel_capacity * 0.90
            and ship.fill_up_timer <= 0
            and fill_cost <= ship.credits * REFUEL_MAX_SPEND_RATIO   # affordable
        ):
            ship.fill_up = True
            ship.state = "refuel"
            ship.target = self.choose_refuel_location(ship, world)
        else:
            ship.replan_timer = REPLAN_INTERVAL   # nothing to do (e.g. no cash); wait

    # ------------------------------------------------------------------
    # Physics-consistent estimates (match move_to_target / apply_thrust)
    # ------------------------------------------------------------------
    def travel_time_for_distance(self, ship, distance):
        """Accelerate -> cruise -> decelerate, using the same numbers as move_to_target()."""
        accel = max(0.01, ship.engine_thrust / ship.mass * 20)
        vmax = max(1.0, ship.max_speed)
        ramp_distance = vmax * vmax / accel          # accel + decel distance
        if distance >= ramp_distance:
            return 2 * vmax / accel + (distance - ramp_distance) / vmax
        return 2 * math.sqrt(distance / accel)

    def fuel_for_distance(self, ship, distance):
        # apply_thrust() burns fuel every frame the engine is on, so
        # fuel = burn rate x time under thrust.
        rate = ENGINE_FUEL_RATE[ship.engine_level]
        return (
            rate
            * self.travel_time_for_distance(ship, distance)
            * FUEL_SAFETY_MARGIN
        )

    def estimate_fuel_needed(self, ship, destination):
        return self.fuel_for_distance(ship, ship.distance_to(destination))

    def estimate_trip_time(self, ship, source, destination):
        leg1 = ship.distance_to(source)
        leg2 = math.hypot(destination.x - source.x, destination.y - source.y)

        travel_time = (
            self.travel_time_for_distance(ship, leg1)
            + self.travel_time_for_distance(ship, leg2)
        )
        loading_time = ship.cargo_capacity * LOADING_TIME_PER_UNIT
        unloading_time = ship.cargo_capacity * UNLOADING_TIME_PER_UNIT
        return travel_time + loading_time + unloading_time

    def get_position_value(self, location, world):
        value = 0
        for other in world["planets"] + world["stations"]:
            if other is location:
                continue
            distance = math.hypot(other.x - location.x, other.y - location.y)
            if distance < POSITION_VALUE_RADIUS:
                value += 1
        return value

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def get_docked_entity(self, ship, entities):
        best, best_d = None, TRADE_RANGE
        for entity in entities:
            d = ship.distance_to(entity)
            if d < best_d:
                best, best_d = entity, d
        return best

    def cargo_load(self, ship):
        return sum(ship.inventory.values())

    def resume_trip(self, ship):
        """After a refuel/rescue, go back to selling cargo if we still hold it,
        otherwise replan from scratch."""
        route = ship.route
        if route and ship.inventory.get(route["commodity"], 0) > 0:
            ship.state = "sell"
            ship.target = route["sell"]
        else:
            ship.state = "idle"
            ship.target = None

    def find_nearest_fuel_source(self, ship, world):
        nearest, nearest_distance = None, float("inf")
        for entity in world["planets"] + world["stations"]:
            distance = ship.distance_to(entity)
            if distance < nearest_distance:
                nearest_distance, nearest = distance, entity
        return nearest

    # ------------------------------------------------------------------
    # Refuelling
    # ------------------------------------------------------------------
    def choose_refuel_location(self, ship, world):
        entities = world["planets"] + world["stations"]
        average_price = (
            sum(e.get_price("fuel") for e in entities) / max(1, len(entities))
        )
        fuel_needed = ship.fuel_capacity - ship.current_fuel

        reachable = []
        for entity in entities:
            travel_fuel = self.estimate_fuel_needed(ship, entity)
            if travel_fuel < ship.current_fuel:
                reachable.append((entity, travel_fuel))

        # Prefer ports that actually have fuel and that didn't just fail us.
        candidates = [
            (e, t) for e, t in reachable
            if e not in ship.refuel_cooldowns
            # needs real stock, not just 1 unit - other ships drain ports too
            and e.inventory.get("fuel", 0) >= min(fuel_needed, 30)
        ]
        pool = candidates or reachable
        if not pool:
            return self.find_nearest_fuel_source(ship, world)

        best_entity, best_score = None, float("inf")
        for entity, travel_fuel in pool:
            score = (
                fuel_needed * entity.get_price("fuel")
                + travel_fuel * average_price
            )
            if score < best_score:
                best_score, best_entity = score, entity
        return best_entity

    def refuel(self, ship, entity, world):
        """Buy fuel. Returns units bought. Does NOT touch ship.state/target."""
        fuel_price = max(0.01, entity.get_price("fuel"))
        entities = world["planets"] + world["stations"]
        regional_average = (
            sum(e.get_price("fuel") for e in entities) / max(1, len(entities))
        )

        if (
            ship.fill_up
            or fuel_price <= regional_average * CHEAP_FUEL_THRESHOLD
        ):
            desired_level = ship.fuel_capacity
        else:
            desired_level = ship.fuel_capacity * REFUEL_TARGET_RATIO

        fuel_needed = max(0, desired_level - ship.current_fuel)
        if fuel_needed <= 0:
            return 0

        # Can't even afford enough to get back above the threshold? Sell cargo here.
        minimum_needed = max(
            0, ship.fuel_capacity * REFUEL_THRESHOLD - ship.current_fuel
        )
        if ship.credits < minimum_needed * fuel_price:
            self.liquidate_cargo(ship, entity)

        # Getting above the threshold is mandatory and may use all our cash;
        # anything beyond that (cheap-fuel top-ups) must leave working capital,
        # otherwise ships fill up, can't afford cargo, and go bankrupt.
        mandatory_cost = minimum_needed * fuel_price
        allowed_spend = min(
            ship.credits,
            max(mandatory_cost, ship.credits * REFUEL_MAX_SPEND_RATIO),
        )

        amount = min(
            fuel_needed,
            allowed_spend / fuel_price,
            entity.inventory["fuel"],
        )
        if amount <= 0:
            return 0

        entity.inventory["fuel"] -= amount  # Remove fuel from stock at port
        ship.current_fuel += amount         # Add purchased fuel to tank
        ship.credits -= amount * fuel_price
        return amount

    def dock_for_fuel(self, ship, world):
        port = ship.target
        self.refuel(ship, port, world)
        if ship.fill_up:
            ship.fill_up_timer = FILL_UP_COOLDOWN
        ship.fill_up = False

        if ship.current_fuel / ship.fuel_capacity >= REFUEL_THRESHOLD:
            self.resume_trip(ship)
        else:
            # This port couldn't supply enough. Remember that and pick another
            # (state stays "refuel", target None -> re-chosen next frame).
            ship.refuel_cooldowns[port] = REFUEL_COOLDOWN
            ship.target = None

    def liquidate_cargo(self, ship, entity):
        for commodity in ("food", "minerals", "fuel"):
            quantity = ship.inventory.get(commodity, 0)
            if quantity > 0:
                ship.credits += quantity * entity.get_price(commodity)
                entity.inventory[commodity] += quantity
                ship.inventory[commodity] = 0

    def negotiate_fuel_sale(self, buyer, seller, world):
        nearest_source = self.find_nearest_fuel_source(seller, world)
        if nearest_source is None:
            return 0, 0

        fuel_required = 0
        if seller.target is not None:
            fuel_required += self.estimate_fuel_needed(seller, seller.target)
        fuel_required += self.estimate_fuel_needed(seller, nearest_source)
        fuel_required += 20

        fuel_available = seller.current_fuel - fuel_required
        if fuel_available <= 0:
            return 0, 0

        replacement_cost = nearest_source.get_price("fuel")
        minimum_price = replacement_cost * 1.5

        buyer_source = self.find_nearest_fuel_source(buyer, world)
        if buyer_source is None:
            return 0, 0

        fuel_needed = max(
            self.estimate_fuel_needed(buyer, buyer_source) + 10, 1
        )
        maximum_price = buyer.credits / fuel_needed
        if maximum_price < minimum_price:
            return 0, 0

        negotiated_price = (minimum_price + maximum_price) / 2
        amount = min(
            fuel_available,
            fuel_needed,
            buyer.credits / negotiated_price,
        )
        return amount, negotiated_price

    def seek_fuel_rescue(self, ship, world):
        for other in world["ships"]:
            if other is ship:
                continue
            distance = math.hypot(other.x - ship.x, other.y - ship.y)
            if distance > SHIP_REFUEL_RANGE:
                continue
            amount, price = self.negotiate_fuel_sale(ship, other, world)
            if amount <= 0:
                continue
            cost = amount * price
            other.current_fuel -= amount
            ship.current_fuel += amount
            ship.credits -= cost
            other.credits += cost
            ship.distress = False
            self.resume_trip(ship)
            return

    # ------------------------------------------------------------------
    # Repositioning
    # ------------------------------------------------------------------
    def choose_reposition_target(self, ship, world, _retry=True):
        best_score = -999999
        best_location = None

        for location in world["planets"] + world["stations"]:
            if location in ship.reposition_history:
                continue

            distance = ship.distance_to(location)
            if distance < TRADE_RANGE:
                continue

            # Don't reposition somewhere we can't reach with a safety buffer.
            if (
                self.estimate_fuel_needed(ship, location)
                > ship.current_fuel - ship.fuel_capacity * 0.10
            ):
                continue

            # Repositioning earns nothing directly - only do it when it's cheap
            # relative to our cash, or we spiral into bankruptcy.
            reposition_cost = (
                self.estimate_fuel_needed(ship, location)
                * location.get_price("fuel")
            )
            if reposition_cost > ship.credits * REPOSITION_MAX_COST_RATIO:
                continue

            position_value = self.get_position_value(location, world)
            fuel_bonus = max(0, 20 - location.get_price("fuel"))

            score = (
                position_value * POSITION_VALUE_WEIGHT
                + fuel_bonus
                - distance * 0.01
            )
            if score > best_score:
                best_score, best_location = score, location

        # History used to exhaust all ports on small maps -> ship idled forever.
        if best_location is None and _retry and ship.reposition_history:
            ship.reposition_history = []
            return self.choose_reposition_target(ship, world, _retry=False)

        return best_location

    # ------------------------------------------------------------------
    # Trade planning
    # ------------------------------------------------------------------
    def select_trade_route(self, ship, world, origin=None):
        """Pick the best buy->sell route. If `origin` is given, only routes
        that buy at `origin` are considered (used to chain trades after a sale).
        Returns True if a route was set."""
        entities = world["planets"] + world["stations"]
        sources = [origin] if origin is not None else entities
        commodities = ["food", "minerals", "fuel"]
        ship.plan_fuel_limited = False

        average_fuel_price = (
            sum(e.get_price("fuel") for e in entities) / max(1, len(entities))
        )
        reserve_fuel = ship.fuel_capacity * FUEL_RESERVE_RATIO

        free_capacity = ship.cargo_capacity - self.cargo_load(ship)
        if free_capacity <= 0:
            return False

        # Keep some cash back, but never so much that a refuel can leave the
        # ship unable to trade at all (the old hard filter caused a poverty trap).
        emergency_budget = max(
            min(reserve_fuel * average_fuel_price, ship.credits * 0.5),
            ship.credits * WORKING_CAPITAL_RATIO,
        )
        spendable = ship.credits - emergency_budget
        if spendable <= 0:
            return False

        best = None
        best_score = -999999

        for commodity in commodities:
            for source in sources:
                buy_price = max(0.01, source.get_price(commodity))
                available = int(source.inventory.get(commodity, 0))
                if available <= 0:
                    continue

                quantity = min(free_capacity, available, int(spendable / buy_price))
                if quantity <= 0:
                    continue

                purchase_cost = quantity * buy_price
                fuel_to_source = self.estimate_fuel_needed(ship, source)

                for destination in entities:
                    if destination is source:
                        continue

                    sell_price = destination.get_price(commodity)
                    sell_value = quantity * sell_price

                    leg = math.hypot(
                        destination.x - source.x, destination.y - source.y
                    )
                    total_fuel_required = (
                        fuel_to_source + self.fuel_for_distance(ship, leg)
                    )
                    if total_fuel_required >= ship.current_fuel:
                        ship.plan_fuel_limited = True   # a fuller tank might unlock this
                        continue

                    arrival_fuel = ship.current_fuel - total_fuel_required
                    fuel_cost = total_fuel_required * source.get_price("fuel")

                    destination_fuel_price = destination.get_price("fuel")
                    future_refuel_cost = 0
                    if arrival_fuel < reserve_fuel:
                        future_refuel_cost = (
                            (reserve_fuel - arrival_fuel) * destination_fuel_price
                        )

                    trip_profit = (
                        sell_value - purchase_cost - fuel_cost - future_refuel_cost
                    )
                    # Never take a route we expect to lose money on. The old code
                    # just picked the "least bad" route (best_score started at
                    # -999999), which slowly bled ships dry.
                    if trip_profit <= 0:
                        continue

                    trip_time = self.estimate_trip_time(ship, source, destination)
                    profit_per_day = trip_profit / max(1.0, trip_time)

                    route_score = (
                        profit_per_day
                        + self.get_position_value(destination, world)
                        * POSITION_VALUE_WEIGHT
                    )

                    if destination_fuel_price > average_fuel_price * 1.25:
                        route_score -= (
                            (destination_fuel_price - average_fuel_price) * 20
                        )

                    if arrival_fuel < reserve_fuel:
                        route_score -= STRANDED_RISK_PENALTY * (
                            (reserve_fuel - arrival_fuel) / reserve_fuel
                        )

                    if route_score > best_score:
                        best_score = route_score
                        best = (source, destination, commodity, route_score,
                                profit_per_day)

        if best is None:
            return False

        source, destination, commodity, score, ppd = best
        ship.route = {"buy": source, "sell": destination, "commodity": commodity}
        ship.target = source
        ship.state = "buy"
        ship.current_route_score = score
        ship.current_profit_per_day = ppd
        return True

    def trade(self, ship, world):
        route = ship.route

        # Safety net: a ship with a target but no buy/sell job used to sit
        # at the target forever.
        if route is None or ship.state not in ("buy", "sell"):
            ship.target = None
            ship.state = "idle"
            return

        commodity = route["commodity"]

        if ship.state == "buy":
            source = route["buy"]
            price = max(0.01, source.get_price(commodity))
            free = max(0, ship.cargo_capacity - self.cargo_load(ship))
            quantity = int(min(
                free,
                source.inventory[commodity],
                ship.credits // price,
            ))

            if quantity > 0:
                source.inventory[commodity] -= quantity
                ship.inventory[commodity] += quantity
                ship.credits -= quantity * price
                ship.target = route["sell"]
                ship.state = "sell"
            else:
                # Nothing bought: don't fly an empty hold to the sell port.
                ship.route = None
                ship.target = None
                ship.state = "idle"

        elif ship.state == "sell":
            destination = route["sell"]
            quantity = ship.inventory[commodity]
            if quantity > 0:
                revenue = quantity * destination.get_price(commodity)
                destination.inventory[commodity] += quantity
                ship.inventory[commodity] = 0
                ship.credits += revenue

            ship.target = None
            ship.state = "idle"
            # Chain the next trade from here using the SAME scorer (fuel, cash
            # and time aware) instead of the old profit-only local search.
            self.select_trade_route(ship, world, origin=destination)

    # ------------------------------------------------------------------
    # Movement (unchanged)
    # ------------------------------------------------------------------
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
                ship.apply_thrust(
                    brake_x * acceleration, brake_y * acceleration, dt
                )
        else:
            ship.apply_thrust(
                direction_x * acceleration, direction_y * acceleration, dt
            )
        ship.update_motion(dt)
