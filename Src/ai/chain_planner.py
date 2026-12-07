import math

from ..constants import SECONDS_PER_GAME_DAY
from ..economy.commodities import get_mass

#
# Multi-port trade chains, found by beam search.
#
# A chain is a sequence of legs. On every loaded leg the ship buys cargo at the
# port it is in and sells it on arrival at the next, then buys again there:
#
#     A --(food)--> B --(minerals)--> C --(fuel)--> D
#
# The first leg may instead be an empty deadhead to a port with a better trade.
# Each search node is: port, cash, fuel, elapsed time, accumulated profit, the
# route taken so far, and the stock changes the chain itself causes (so a
# chain that sells food at B sees B's price fall).
#
# The planner returns the whole best chain. The AI executes ONLY its first
# leg, then replans on arrival with real prices.
#
# How well a captain plans is set by their personality (see Profile).
#

GOODS = ("food", "minerals", "fuel", "dark_matter")

# Planning depth (legs) and beam width, from least to most intelligent.
MIN_DEPTH = 2          # two legs = a single trade with an optional deadhead
MAX_DEPTH = 5
MIN_WIDTH = 4
MAX_WIDTH = 12

EMPTY_LEG_CANDIDATES = 3         # deadhead destinations considered at the first leg
MANIFEST_FRACTIONS = (1.0, 0.6, 0.3)   # cargo sizes tried (as a share of what's possible)

MAX_PERCEPTION_ERROR = 0.35      # how badly the dimmest captain misjudges a price
PERSONALITY_STRENGTH = 0.05      # size of a captain's stable quirks (commodity preferences)
GREED_REFERENCE_TIME = 120.0     # seconds: the "typical trip" greed is measured against

POSITION_BONUS_WEIGHT = 1.0      # credits/second per neighbouring port at the chain's end
WORKING_CAPITAL_RATIO = 0.25     # share of cash never committed to a plan
LOADING_TIME_PER_UNIT = 0.05
UNLOADING_TIME_PER_UNIT = 0.05


class Profile:
    """Everything the captain's personality changes about planning."""

    def __init__(self, ship):
        captain = ship.captain

        i = captain.intelligence

        # Intelligence
        self.depth = MIN_DEPTH + round(i * (MAX_DEPTH - MIN_DEPTH))
        self.width = MIN_WIDTH + round(i * (MAX_WIDTH - MIN_WIDTH))
        self.manifests = 1 + int(i * 2.999)         # 1..3 cargo sizes tried
        self.perception_error = MAX_PERCEPTION_ERROR * (1.0 - i)
        self.foresight = i                          # how much of the stock drift they forecast
        self.position_weight = POSITION_BONUS_WEIGHT * (0.5 + i)

        # Greed: 0 = profit per second, 1 = absolute profit per trip.
        self.greed = captain.greed

        # Patience and risk tolerance: how much each LATER leg counts. Impatient
        # or risk-averse captains discount the future heavily, so they prefer
        # the sure thing in front of them and won't deadhead for a payoff.
        patience_factor = 0.6 + 0.4 * captain.patience
        risk_factor = 1.0 - 0.15 * (1.0 - captain.risk_tolerance)
        self.leg_weight = patience_factor * risk_factor


class Leg:
    __slots__ = (
        "source", "destination", "commodity", "quantity",
        "fuel_buy", "revenue", "cost", "burn", "time"
    )

    def __init__(self, source, destination, commodity, quantity,
                 fuel_buy, revenue, cost, burn, time):
        self.source = source
        self.destination = destination
        self.commodity = commodity          # None = empty deadhead
        self.quantity = quantity
        self.fuel_buy = fuel_buy
        self.revenue = revenue
        self.cost = cost
        self.burn = burn
        self.time = time


class Node:
    __slots__ = (
        "port", "cash", "fuel", "elapsed", "raw", "weighted", "gross",
        "burn", "parent", "leg", "depth", "deltas", "score"
    )

    def __init__(self, port, cash, fuel, elapsed, raw, weighted, gross,
                 burn, parent, leg, depth, deltas):
        self.port = port
        self.cash = cash
        self.fuel = fuel
        self.elapsed = elapsed
        self.raw = raw                  # expected profit, undiscounted, true prices
        self.weighted = weighted        # as the captain perceives and discounts it
        self.gross = gross              # goods margin before fuel
        self.burn = burn                # fuel cost
        self.parent = parent
        self.leg = leg
        self.depth = depth
        self.deltas = deltas
        self.score = 0.0


class Chain:
    def __init__(self, node):
        legs = []
        n = node
        while n.parent is not None:
            legs.append(n.leg)
            n = n.parent
        legs.reverse()

        self.legs = legs
        self.score = node.score
        self.raw_profit = node.raw
        self.gross = node.gross
        self.burn = node.burn
        self.elapsed = node.elapsed


class ChainPlanner:

    def __init__(self, ai):
        self.ai = ai

    def plan(self, ship, port, world):
        """Best chain starting at `port`, or None if nothing is worth doing."""
        return _Search(self.ai, ship, port, world).run()


class _Search:

    def __init__(self, ai, ship, port, world):
        self.ai = ai
        self.ship = ship
        self.world = world
        self.root_port = port

        self.prof = Profile(ship)
        captain = ship.captain
        self.entities = world["planets"] + world["stations"]

        _, reserve_ratio, _ = ai.captain(ship)

        self.empty_mass = ship.hull_mass + ship.upgrade_mass
        self.free = ship.cargo_capacity - ai.cargo_load(ship)
        self.floor = ship.credits * WORKING_CAPITAL_RATIO
        self.cruise = max(
            1.0,
            (5 + ship.engine_thrust / self.empty_mass * 20) * ship.speed_factor
        )

        cap = ship.fuel_capacity
        self.reserve_target = {
            e: ai.fuel_to_safety(ship, e.x, e.y, world, self.empty_mass)
            + cap * reserve_ratio
            for e in self.entities
        }
        self.fuel_price = {
            e: max(0.01, e.get_price("fuel")) for e in self.entities
        }

        # Other ships' declared cargo flows (public information).
        self.incoming, self.outgoing = ai.pending_flows(ship, world)

        # Stock drift per second: planets produce, stations burn operating costs.
        self.drift = {}
        for e in self.entities:
            production = getattr(e, "production_rates", {})
            costs = getattr(e, "operating_costs", {})
            for c in GOODS:
                self.drift[(e, c)] = (
                    production.get(c, 0.0) - costs.get(c, 0.0)
                ) / SECONDS_PER_GAME_DAY

        # What the captain BELIEVES a sale will fetch, relative to the truth:
        # a stable misjudgement (large for dim captains) plus a small personal
        # preference for certain commodities.
        self.belief = {}
        for e in self.entities:
            for c in GOODS:
                self.belief[(e, c)] = (
                    1.0
                    + self.prof.perception_error * captain.bias(f"{e.name}:{c}")
                    + PERSONALITY_STRENGTH * captain.bias(f"commodity:{c}")
                )

        self.position_bonus = {
            e: ai.get_position_value(e, world)
            * self.prof.position_weight
            * (1.0 + 0.5 * captain.bias(f"port:{e.name}"))
            for e in self.entities
        }

        self.dist = {
            (a, b): math.hypot(a.x - b.x, a.y - b.y)
            for a in self.entities for b in self.entities
        }

        self._potential = {}

    # ------------------------------------------------------------------
    # Market model (as of "now", as the chain unfolds)
    # ------------------------------------------------------------------
    def stock(self, port, commodity, t, deltas, side):
        s = port.inventory[commodity] + deltas.get((port, commodity), 0.0)
        s += self.drift[(port, commodity)] * t * self.prof.foresight

        if side == "sell":
            s += self.incoming.get((port, commodity), 0)
        else:
            s -= self.outgoing.get((port, commodity), 0)

        return s if s > 0 else 0.0

    def unit_price(self, port, commodity, stock, quantity, side):
        """Unit price for trading `quantity`, at the midpoint of the stock change."""
        stock += quantity / 2.0 if side == "sell" else -quantity / 2.0
        return max(0.01, port.price_at_stock(commodity, stock))

    def eff_time(self, elapsed):
        g = self.prof.greed
        return GREED_REFERENCE_TIME ** g * max(1.0, elapsed) ** (1.0 - g)

    def score(self, node):
        return (
            node.weighted / self.eff_time(node.elapsed)
            + self.position_bonus[node.port]
        )

    # ------------------------------------------------------------------
    # Expansion
    # ------------------------------------------------------------------
    def expand_loaded(self, node, out):
        """Every worthwhile way to buy here and sell somewhere else."""
        P = node.port
        spendable = node.cash - self.floor
        if spendable <= 0:
            return

        fuel_stock = max(0.0, P.inventory["fuel"] + node.deltas.get((P, "fuel"), 0.0))
        weight = self.prof.leg_weight ** node.depth

        for c in GOODS:
            stock_P = self.stock(P, c, node.elapsed, node.deltas, "buy")
            available = int(stock_P)
            if available <= 0:
                continue

            q_cap = min(self.free, available)
            buy_spot = self.unit_price(P, c, stock_P, 1, "buy")

            for D in self.entities:
                if D is P:
                    continue

                dist = self.dist[(P, D)]
                guess = node.elapsed + dist / self.cruise
                sell_spot = (
                    self.unit_price(D, c, self.stock(D, c, guess, node.deltas, "sell"), 1, "sell")
                    * self.belief[(D, c)]
                )
                if sell_spot <= buy_spot:
                    continue        # no margin even before fuel

                tried = set()
                for fraction in MANIFEST_FRACTIONS[:self.prof.manifests]:
                    q = int(q_cap * fraction)
                    if q <= 0 or q in tried:
                        continue
                    tried.add(q)

                    child = self.loaded_child(
                        node, P, D, c, q, dist, fuel_stock, spendable, weight
                    )
                    if child is not None:
                        out.append(child)

    def loaded_child(self, node, P, D, c, q, dist, fuel_stock, spendable, weight):
        ship, ai = self.ship, self.ai

        buy_price = self.unit_price(
            P, c, self.stock(P, c, node.elapsed, node.deltas, "buy"), q, "buy"
        )
        q = min(q, int(spendable / buy_price))
        if q <= 0:
            return None

        loaded_mass = self.empty_mass + q * get_mass(c)
        fuel_leg = ai.fuel_for_distance(ship, dist, loaded_mass)
        fp = ai.plan_fuel(
            ship, fuel_stock, node.fuel, fuel_leg, D, self.world,
            reserve_target=self.reserve_target[D],
        )
        if fp is None:
            return None

        fuel_price = self.fuel_price[P]
        fuel_cash = fp["buy"] * fuel_price
        if q * buy_price > spendable - fuel_cash:
            q = int((spendable - fuel_cash) / buy_price)
            if q <= 0:
                return None

        cost = q * buy_price
        travel = ai.travel_time_for_distance(ship, dist, loaded_mass)
        arrive = node.elapsed + q * LOADING_TIME_PER_UNIT + travel

        stock_D = self.stock(D, c, arrive, node.deltas, "sell")
        revenue = q * self.unit_price(D, c, stock_D, q, "sell")
        perceived = revenue * self.belief[(D, c)]

        burn = fuel_leg * fuel_price
        danger = ai.piracy.route_penalty(ship, P, D, cost)
        true_profit = revenue - cost - burn - fp["strand_cost"] - danger
        seen_profit = perceived - cost - burn - fp["strand_cost"] - danger

        deltas = dict(node.deltas)
        deltas[(P, c)] = deltas.get((P, c), 0.0) - q
        deltas[(D, c)] = deltas.get((D, c), 0.0) + q
        if fp["buy"] > 0:
            deltas[(P, "fuel")] = deltas.get((P, "fuel"), 0.0) - fp["buy"]

        leg = Leg(P, D, c, q, fp["buy"], revenue, cost, burn,
                  q * (LOADING_TIME_PER_UNIT + UNLOADING_TIME_PER_UNIT) + travel)

        return Node(
            port=D,
            cash=node.cash - fuel_cash - cost + revenue,
            fuel=node.fuel + fp["buy"] - fuel_leg,
            elapsed=arrive + q * UNLOADING_TIME_PER_UNIT,
            raw=node.raw + true_profit,
            weighted=node.weighted + weight * seen_profit,
            gross=node.gross + revenue - cost,
            burn=node.burn + burn,
            parent=node, leg=leg, depth=node.depth + 1, deltas=deltas,
        )

    def potential(self, S):
        """Best single-trade profit available starting from port S (spot prices,
        as the captain believes them). Used to pick deadhead destinations."""
        if S in self._potential:
            return self._potential[S]

        best = 0.0
        spendable = max(0.0, self.ship.credits - self.floor)

        for c in GOODS:
            stock_S = self.stock(S, c, 0.0, {}, "buy")
            q = min(self.free, int(stock_S))
            if q <= 0:
                continue
            buy = self.unit_price(S, c, stock_S, q, "buy")
            q = min(q, int(spendable / buy))
            if q <= 0:
                continue

            for D in self.entities:
                if D is S:
                    continue
                sell = self.unit_price(
                    D, c, self.stock(D, c, 0.0, {}, "sell"), q, "sell"
                ) * self.belief[(D, c)]
                fuel = self.ai.fuel_for_distance(
                    self.ship, self.dist[(S, D)], self.empty_mass + q * get_mass(c)
                ) * self.fuel_price[S]
                best = max(best, q * (sell - buy) - fuel)

        self._potential[S] = best
        return best

    def expand_empty(self, root):
        """Deadhead nodes: fly empty to a port where a good trade starts."""
        ship, ai = self.ship, self.ai
        P = root.port
        fuel_stock = max(0.0, P.inventory["fuel"])
        fuel_price = self.fuel_price[P]

        ranked = []
        for S in self.entities:
            if S is P:
                continue
            dist = self.dist[(P, S)]
            fuel_leg = ai.fuel_for_distance(ship, dist, self.empty_mass)
            fp = ai.plan_fuel(
                ship, fuel_stock, root.fuel, fuel_leg, S, self.world,
                reserve_target=self.reserve_target[S],
            )
            if fp is None:
                continue
            burn = fuel_leg * fuel_price
            travel = ai.travel_time_for_distance(ship, dist, self.empty_mass)
            danger = ai.piracy.route_penalty(ship, P, S, 0.0)
            value = self.potential(S) - burn - fp["strand_cost"] - danger
            ranked.append((value / (travel + 30.0), value, S, fp, fuel_leg, burn, travel))

        ranked.sort(key=lambda r: -r[0])

        nodes = []
        for _, value, S, fp, fuel_leg, burn, travel in ranked[:EMPTY_LEG_CANDIDATES]:
            if value <= 0:
                break
            cost = burn + fp["strand_cost"] + ai.piracy.route_penalty(ship, P, S, 0.0)
            leg = Leg(P, S, None, 0, fp["buy"], 0.0, 0.0, burn, travel)
            nodes.append(Node(
                port=S,
                cash=root.cash - fp["buy"] * fuel_price,
                fuel=root.fuel + fp["buy"] - fuel_leg,
                elapsed=travel,
                raw=-cost, weighted=-cost, gross=0.0, burn=burn,
                parent=root, leg=leg, depth=1,
                deltas={(P, "fuel"): -fp["buy"]} if fp["buy"] > 0 else {},
            ))
        return nodes

    # ------------------------------------------------------------------
    # Beam search
    # ------------------------------------------------------------------
    def run(self):
        if self.free <= 0:
            return None

        ship, prof = self.ship, self.prof
        root = Node(self.root_port, ship.credits, ship.current_fuel,
                    0.0, 0.0, 0.0, 0.0, 0.0, None, None, 0, {})

        beam = [root]
        best, best_score = None, -float("inf")

        for level in range(prof.depth):
            candidates = []
            for node in beam:
                self.expand_loaded(node, candidates)

            # Deadheads are only offered as the first leg, and kept alive
            # through pruning (their own profit is negative until they pay off).
            forced = self.expand_empty(root) if level == 0 else []

            if not candidates and not forced:
                break

            for node in candidates:
                node.score = self.score(node)
                # A chain only counts if it ends loaded and is worth doing.
                if node.weighted > 0 and node.score > best_score:
                    best, best_score = node, node.score

            candidates.sort(key=lambda n: -n.score)
            beam = candidates[:max(1, prof.width - len(forced))] + forced

        return Chain(best) if best is not None else None
