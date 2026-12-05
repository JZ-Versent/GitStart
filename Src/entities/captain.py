import random


def _clamp(value):
    return max(0.0, min(1.0, value))


class Captain:
    """The permanent personality of a ship's captain. Every trait is 0..1.

    intelligence     planning depth, beam width, cargo selection and forecasting
                     accuracy, how well they judge prices
    risk_tolerance   how much they discount uncertain later legs and how thin a
                     fuel reserve they will run
    greed            absolute profit per trip (1) versus profit per second (0)
    patience         weight given to later legs; willingness to reposition
    aggression       willingness to rob other ships, and to stand and fight
                     when attacked
    personality_seed fixes stable quirks (favourite commodities and ports) so
                     fleets with similar traits still behave differently
    """

    def __init__(
        self,
        intelligence=0.5,
        risk_tolerance=0.5,
        greed=0.5,
        patience=0.5,
        personality_seed=0,
        aggression=0.5
    ):
        self.intelligence = _clamp(intelligence)
        self.risk_tolerance = _clamp(risk_tolerance)
        self.greed = _clamp(greed)
        self.patience = _clamp(patience)
        self.aggression = _clamp(aggression)
        self.personality_seed = personality_seed

        self._bias_cache = {}

    @classmethod
    def random(cls, rng=None):
        rng = rng or random

        return cls(
            intelligence=rng.random(),
            risk_tolerance=rng.random(),
            greed=rng.random(),
            patience=rng.random(),
            aggression=rng.random(),
            personality_seed=rng.randrange(2 ** 31)
        )

    def bias(self, key):
        """A stable pseudo-random value in [-1, 1] for `key`. The same captain
        always gives the same answer for the same key; different captains
        disagree."""

        if key not in self._bias_cache:
            self._bias_cache[key] = random.Random(
                f"{self.personality_seed}:{key}"
            ).uniform(-1.0, 1.0)

        return self._bias_cache[key]

    def __repr__(self):
        return (
            f"Captain(int={self.intelligence:.2f}, "
            f"risk={self.risk_tolerance:.2f}, "
            f"greed={self.greed:.2f}, "
            f"patience={self.patience:.2f}, "
            f"aggr={self.aggression:.2f})"
        )
