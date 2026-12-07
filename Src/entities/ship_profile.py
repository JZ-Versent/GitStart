#
# What kind of ship is this? Judged from how it is fitted and how it behaves,
# not from a label, so a ship's profile changes as it buys upgrades or turns
# to piracy.
#
#   pirate   armed, and aggressive or already attacking ships
#   courier  fast: engine level 3+
#   hauler   big hold: 120+ cargo slots
#   armed    carries guns (weapon level 2+) but has not turned pirate
#   trader   a stock ship
#   dead     a derelict
#

PROFILES = ("trader", "hauler", "courier", "armed", "pirate")

COURIER_MIN_ENGINE = 3
HAULER_MIN_CARGO = 120
PIRATE_AGGRESSION = 0.6


def profile_scores(ship):
    weapon = ship.weapon_level
    attacks = getattr(ship, "attacks_made", 0)
    aggression = ship.captain.aggression

    scores = {name: 0.0 for name in PROFILES}

    if weapon >= 2:
        scores["armed"] = (weapon - 1) * 0.9
        if attacks >= 1 or aggression >= PIRATE_AGGRESSION:
            scores["pirate"] = (weapon - 1) + 0.35 * min(attacks, 6)

    if ship.engine_level >= COURIER_MIN_ENGINE:
        scores["courier"] = float(ship.engine_level - 1)

    if ship.cargo_capacity >= HAULER_MIN_CARGO:
        scores["hauler"] = (ship.cargo_capacity - 100) / 10.0

    return scores


def profile_of(ship):
    if getattr(ship, "dead", False):
        return "dead"

    scores = profile_scores(ship)

    # Ties go in the order below.
    best, best_score = "trader", 0.0
    for name in ("pirate", "courier", "hauler", "armed"):
        if scores[name] > best_score:
            best, best_score = name, scores[name]

    return best
