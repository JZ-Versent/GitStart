
import math

TRADE_RANGE = 50
REFUEL_THRESHOLD = 0.40
SHIP_REFUEL_RANGE = 50

## Fuel calculation levers
FUEL_RESERVE_RATIO = 0.30
CHEAP_FUEL_THRESHOLD = 0.90
STRANDED_RISK_PENALTY = 10000
WORKING_CAPITAL_RATIO = 0.25
LOADING_TIME_PER_UNIT = 0.05
UNLOADING_TIME_PER_UNIT = 0.05
POSITION_VALUE_RADIUS = 1000
POSITION_VALUE_WEIGHT = 5

class TraderAI:
    def update(self, ship, world, dt):
        if ship.current_fuel <= 0:
            ship.current_fuel = 0
            ship.distress = True
            ship.state = "distress"
            self.seek_fuel_rescue(ship, world)
            return
        ship.distress = False
        fuel_percent = ship.current_fuel / ship.fuel_capacity
        if fuel_percent < REFUEL_THRESHOLD:
            ship.state = "refuel"
            if (
                ship.target is None
                or ship.target not in (world["planets"] + world["stations"])
            ):
                ship.target = self.choose_refuel_location(
                    ship,
                    world
                )
        elif ship.target is None:
            self.select_trade_route(
                ship,
                world
            )

            if ship.target is None:
                reposition_target = (
                    self.choose_reposition_target(
                        ship,
                        world
                    )
                )

                if reposition_target:

                    ship.target = (
                        reposition_target
                    )

                    ship.reposition_history.append(
                        reposition_target
                    )

                    ship.reposition_history = (
                        ship.reposition_history[-5:]
                    )

                    ship.state = (
                        "reposition"
                    )

        self.move_to_target(
            ship,
            dt
        )
        if (
            ship.target
            and ship.distance_to(
                ship.target
            ) < TRADE_RANGE
        ):
            self.trade(
                ship,
                world
            )
            if ship.state == "refuel":
                self.refuel(
                    ship,
                    ship.target,
                    world
                )
                ship.state = "idle"
            elif ship.state == "reposition":
                ship.target = None
                ship.state = "idle"

    def estimate_trip_time(
        self,
        ship,
        source,
        destination
    ):
        distance_to_source = ship.distance_to(
            source
        )

        trade_distance = math.hypot(
            destination.x - source.x,
            destination.y - source.y
        )

        total_distance = (
            distance_to_source
            + trade_distance
        )

        acceleration = max(
            0.01,
            ship.engine_thrust / ship.mass
        )

        effective_speed = max(
            1.0,
            ship.max_speed * (
                acceleration / 2.0
            )
        )

        travel_time = (
            total_distance
            / effective_speed
        )

        loading_time = (
            ship.cargo_capacity
            * LOADING_TIME_PER_UNIT
        )

        unloading_time = (
            ship.cargo_capacity
            * UNLOADING_TIME_PER_UNIT
        )

        return (
            travel_time
            + loading_time
            + unloading_time
        )

    def get_position_value(
        self,
        location,
        world
    ):
        value = 0

        entities = (
            world["planets"]
            + world["stations"]
        )

        for other in entities:
            if other is location:
                continue

            distance = math.hypot(
                other.x - location.x,
                other.y - location.y
            )

            if distance < POSITION_VALUE_RADIUS:
                value += 1

        return value

    def estimate_fuel_needed(
        self,
        ship,
        destination
    ):
        distance = ship.distance_to(
            destination
        )
        return distance / 100.0

    def find_nearest_fuel_source(
        self,
        ship,
        world
    ):
        entities = (
            world["planets"]
            + world["stations"]
        )
        nearest = None
        nearest_distance = float("inf")
        for entity in entities:
            distance = ship.distance_to(
                entity
            )
            if distance < nearest_distance:
                nearest_distance = distance
                nearest = entity
        return nearest

    def choose_refuel_location(
        self,
        ship,
        world
    ):
        best_score = float("inf")
        best_entity = None
        entities = (
            world["planets"]
            + world["stations"]
        )
        for entity in entities:
            travel_fuel = self.estimate_fuel_needed(
                ship,
                entity
            )
            if travel_fuel >= ship.current_fuel:
                continue
            fuel_price = entity.get_price(
                "fuel"
            )
            fuel_needed = (
                ship.fuel_capacity
                - ship.current_fuel
            )
            purchase_cost = (
                fuel_needed
                * fuel_price
            )
            travel_cost = (
                travel_fuel
                * fuel_price
            )
            score = (
                purchase_cost
                + travel_cost
            )
            if score < best_score:
                best_score = score
                best_entity = entity
        return best_entity

    def refuel(self, ship, entity, world):
        fuel_price = entity.get_price("fuel")

        entities = (
            world["planets"]
            + world["stations"]
        )

        regional_average = (
            sum(
                e.get_price("fuel")
                for e in entities
            )
            / max(1, len(entities))
        )

        if (
            fuel_price
            <= regional_average
            * CHEAP_FUEL_THRESHOLD
        ):
            desired_level = ship.fuel_capacity
        else:
            desired_level = (
                ship.fuel_capacity
                * FUEL_RESERVE_RATIO
            )

        fuel_needed = max(
            0,
            desired_level
            - ship.current_fuel
        )

        affordable = (
            ship.credits
            // fuel_price
        )

        amount = min(
            fuel_needed,
            affordable,
            entity.inventory["fuel"]
        )

        if amount <= 0:
            return

        entity.inventory["fuel"] -= amount
        ship.current_fuel += amount
        ship.credits -= amount * fuel_price

        ship.state = "idle"
        ship.target = None
        
    def negotiate_fuel_sale(
        self,
        buyer,
        seller,
        world
    ):
        nearest_source = self.find_nearest_fuel_source(
            seller,
            world
        )
        if nearest_source is None:
            return 0, 0
        fuel_required = 0
        if seller.target is not None:
            fuel_required += self.estimate_fuel_needed(
                seller,
                seller.target
            )
        fuel_required += self.estimate_fuel_needed(
            seller,
            nearest_source
        )
        fuel_required += 20
        fuel_available = (
            seller.current_fuel
            - fuel_required
        )
        if fuel_available <= 0:
            return 0, 0
        replacement_cost = (
            nearest_source.get_price(
                "fuel"
            )
        )
        minimum_price = (
            replacement_cost
            * 1.5
        )
        buyer_source = self.find_nearest_fuel_source(
            buyer,
            world
        )
        if buyer_source is None:
            return 0, 0
        fuel_needed = (
            self.estimate_fuel_needed(
                buyer,
                buyer_source
            )
            + 10
        )
        fuel_needed = max(
            fuel_needed,
            1
        )
        maximum_price = (
            buyer.credits
            / fuel_needed
        )
        if maximum_price < minimum_price:
            return 0, 0
        negotiated_price = (
            minimum_price
            + maximum_price
        ) / 2
        amount = min(
            fuel_available,
            fuel_needed,
            buyer.credits / negotiated_price
        )
        return amount, negotiated_price

    def seek_fuel_rescue(
        self,
        ship,
        world
    ):
        for other in world["ships"]:
            if other is ship:
                continue
            distance = math.hypot(
                other.x - ship.x,
                other.y - ship.y
            )
            if distance > SHIP_REFUEL_RANGE:
                continue
            amount, price = self.negotiate_fuel_sale(
                ship,
                other,
                world
            )
            if amount <= 0:
                continue
            cost = amount * price
            other.current_fuel -= amount
            ship.current_fuel += amount
            ship.credits -= cost
            other.credits += cost
            ship.distress = False
            ship.state = "idle"
            return

    def choose_reposition_target(
        self,
        ship,
        world
    ):
        best_score = -999999
        best_location = None

        entities = (
            world["planets"]
            + world["stations"]
        )

        for location in entities:
            if (
                location in ship.reposition_history
            ):
                continue

            distance = ship.distance_to(
                location
            )

            if distance < TRADE_RANGE:
                continue

            position_value = (
                self.get_position_value(
                    location,
                    world
                )
            )

            fuel_price = (
                location.get_price(
                    "fuel"
                )
            )

            fuel_bonus = max(
                0,
                20 - fuel_price
            )

            score = (
                position_value
                * POSITION_VALUE_WEIGHT
            ) + fuel_bonus

            score -= (
                distance * 0.01
            )

            if score > best_score:
                best_score = score
                best_location = location

        return best_location

    def select_trade_route(self, ship, world):
        best_score = -999999
        best_buy = None
        best_sell = None
        best_commodity = None

        entities = (
            world["planets"]
            + world["stations"]
        )

        commodities = [
            "food",
            "minerals",
            "fuel"
        ]

        fuel_prices = [
            e.get_price("fuel")
            for e in entities
        ]

        average_fuel_price = (
            sum(fuel_prices)
            / max(1, len(fuel_prices))
        )

        for commodity in commodities:

            for source in entities:

                buy_price = source.get_price(
                    commodity
                )

                available_quantity = (
                    source.inventory.get(
                        commodity,
                        0
                    )
                )

                if available_quantity <= 0:
                    continue

                for destination in entities:

                    if source is destination:
                        continue

                    sell_price = (
                        destination.get_price(
                            commodity
                        )
                    )

                    max_affordable = int(
                        ship.credits / buy_price
                    )

                    quantity = min(
                        ship.cargo_capacity,
                        available_quantity,
                        max_affordable
                    )

                    if quantity <= 0:
                        continue

                    purchase_cost = (
                        quantity * buy_price
                    )

                    sell_value = (
                        quantity * sell_price
                    )

                    fuel_to_source = (
                        self.estimate_fuel_needed(
                            ship,
                            source
                        )
                    )

                    source_to_destination = (
                        math.hypot(
                            destination.x - source.x,
                            destination.y - source.y
                        ) / 100.0
                    )

                    total_fuel_required = (
                        fuel_to_source
                        + source_to_destination
                    )

                    if (
                        total_fuel_required
                        >= ship.current_fuel
                    ):
                        continue

                    arrival_fuel = (
                        ship.current_fuel
                        - total_fuel_required
                    )

                    reserve_fuel = (
                        ship.fuel_capacity
                        * FUEL_RESERVE_RATIO
                    )

                    fuel_cost = (
                        total_fuel_required
                        * source.get_price("fuel")
                    )

                    future_refuel_cost = 0

                    destination_fuel_price = (
                        destination.get_price(
                            "fuel"
                        )
                    )

                    if arrival_fuel < reserve_fuel:
                        future_refuel_cost = (
                            reserve_fuel
                            - arrival_fuel
                        ) * destination_fuel_price

                    trip_profit = (
                        sell_value
                        - purchase_cost
                        - fuel_cost
                        - future_refuel_cost
                    )

                    trip_time = (
                        self.estimate_trip_time(
                            ship,
                            source,
                            destination
                        )
                    )

                    profit_per_day = (
                        trip_profit
                        / max(1.0, trip_time)
                    )

                    position_bonus = (
                        self.get_position_value(
                            destination,
                            world
                        )
                        * POSITION_VALUE_WEIGHT
                    )

                    route_score = (
                        profit_per_day
                        + position_bonus
                    )

                    if (
                        destination_fuel_price
                        > average_fuel_price * 1.25
                    ):
                        route_score -= (
                            destination_fuel_price
                            - average_fuel_price
                        ) * 20

                    if arrival_fuel < reserve_fuel:
                        route_score -= (
                            STRANDED_RISK_PENALTY
                            * (
                                (reserve_fuel - arrival_fuel)
                                / reserve_fuel
                            )
                        )

                    emergency_budget = max(
                        (
                            reserve_fuel
                            * average_fuel_price
                        ),
                        (
                            ship.credits
                            * WORKING_CAPITAL_RATIO
                        )
                    )

                    if (
                        ship.credits
                        - purchase_cost
                    ) < emergency_budget:
                        continue

                    if route_score > best_score:
                        best_score = route_score
                        best_buy = source
                        best_sell = destination
                        best_commodity = commodity
                        ship.current_route_score = route_score
                        ship.current_profit_per_day = profit_per_day

        if best_buy:
            ship.route = {
                "buy": best_buy,
                "sell": best_sell,
                "commodity": best_commodity
            }

            ship.target = best_buy
            ship.state = "buy"

    def trade(
        self,
        ship,
        world
    ):
        route = ship.route
        if route is None:
            return
        commodity = route["commodity"]
        if ship.state == "buy":
            price = route["buy"].get_price(
                commodity
            )
            quantity = min(
                ship.cargo_capacity,
                route["buy"].inventory[
                    commodity
                ]
            )
            cost = quantity * price
            if (
                quantity > 0
                and ship.credits >= cost
            ):
                route["buy"].inventory[
                    commodity
                ] -= quantity
                ship.inventory[
                    commodity
                ] += quantity
                ship.credits -= cost
            ship.target = route["sell"]
            ship.state = "sell"
        elif ship.state == "sell":
            quantity = ship.inventory[
                commodity
            ]
            if quantity > 0:
                price = route["sell"].get_price(
                    commodity
                )
                revenue = quantity * price
                route["sell"].inventory[
                    commodity
                ] += quantity
                ship.inventory[
                    commodity
                ] = 0
                ship.credits += revenue
            local_route = self.find_best_local_trade(
                ship,
                route["sell"],
                world
            )

            if local_route:
                ship.route = local_route
                ship.target = route["sell"]
                ship.state = "buy"
            else:
                ship.target = None
                ship.state = "idle"

    def move_to_target(
        self,
        ship,
        dt
    ):
        if not ship.target:
            return
        dx = (ship.target.x - ship.x)
        dy = (ship.target.y - ship.y)
        distance = math.hypot(dx, dy)
        speed = math.hypot(
            ship.velocity_x,
            ship.velocity_y
        )
        if (
            distance < TRADE_RANGE
            and speed < 1.0
        ):
            ship.velocity_x = 0.0
            ship.velocity_y = 0.0
            return
        if distance < 0.001:
            return
        direction_x = dx / distance
        direction_y = dy / distance
        acceleration = (
            ship.engine_thrust
            / ship.mass
        ) * 20
        stopping_distance = (
            speed * speed
        ) / max(
            0.001,
            2 * acceleration
        )
        if distance <= stopping_distance:
            brake_x = -ship.velocity_x
            brake_y = -ship.velocity_y
            magnitude = math.hypot(
                brake_x,
                brake_y
            )
            if magnitude > 0:
                brake_x /= magnitude
                brake_y /= magnitude
                ship.apply_thrust(
                    brake_x * acceleration,
                    brake_y * acceleration,
                    dt
                )
        else:
            ship.apply_thrust(
                direction_x * acceleration,
                direction_y * acceleration,
                dt
            )
        ship.update_motion(dt)

    def find_best_local_trade(
        self,
        ship,
        current_location,
        world
    ):
        best_score = 0
        best_route = None

        entities = (
            world["planets"]
            + world["stations"]
        )

        for commodity in [
            "food",
            "minerals",
            "fuel"
        ]:
            available = (
                current_location.inventory.get(
                    commodity,
                    0
                )
            )

            if available <= 0:
                continue

            quantity = min(
                available,
                ship.cargo_capacity
            )

            buy_price = (
                current_location.get_price(
                    commodity
                )
            )

            for destination in entities:
                if destination is current_location:
                    continue

                sell_price = (
                    destination.get_price(
                        commodity
                    )
                )

                profit = (
                    quantity
                    * (sell_price - buy_price)
                )

                if profit > best_score:
                    best_score = profit

                    best_route = {
                        "buy": current_location,
                        "sell": destination,
                        "commodity": commodity
                    }

        return best_route

