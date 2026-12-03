import math

TRADE_RANGE = 50

class TraderAI:
    def update(self, ship, world, dt):
        if ship.target is None:
            self.select_trade_route(ship, world)
        self.move_to_target(ship, dt)
        if (
            ship.target and
            ship.distance_to(ship.target) < TRADE_RANGE
        ):
            self.trade(ship)

    def select_trade_route(self, ship, world):
        best_profit = -999999
        best_buy = None
        best_sell = None
        best_commodity = None
        entities = (
            world["planets"] +
            world["stations"]
        )

        for commodity in [
            "food",
            "minerals",
            "fuel"
        ]:
            for source in entities:
                buy_price = source.get_price(
                    commodity
                )
                for destination in entities:
                    if source == destination:
                        continue
                    sell_price = destination.get_price(
                        commodity
                    )
                    profit = (
                        sell_price -
                        buy_price
                    )
                    if profit > best_profit:
                        best_profit = profit
                        best_buy = source
                        best_sell = destination
                        best_commodity = commodity
        if best_buy:
            ship.route = {
                "buy": best_buy,
                "sell": best_sell,
                "commodity": best_commodity
            }
            ship.target = best_buy
            ship.state = "buy"

    def move_to_target(
        self,
        ship,
        dt
    ):
        if not ship.target:
            return
        dx = (
            ship.target.x - ship.x
        )
        dy = (
            ship.target.y - ship.y
        )
        distance = math.hypot(
            dx,
            dy
        )
        if distance < 1:
            return

        dx /= distance
        dy /= distance
        acceleration = (
            ship.engine_thrust / ship.mass
        )
        ship.apply_thrust(
            dx * acceleration,
            dy * acceleration,
            dt
        )
        ship.update_motion(dt)

    def trade(self, ship):
        route = ship.route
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
                quantity > 0 and
                ship.credits >= cost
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

            ship.target = None
            ship.state = "idle"