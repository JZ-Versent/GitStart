import math

class Entity:
    """Anything that has a name and a position in the world."""

    def __init__(self, name, x, y):
        self.name = name
        self.x = x
        self.y = y

    def distance_to(self, other):
        """Distance to anything with x and y attributes."""
        return math.hypot(
            other.x - self.x,
            other.y - self.y
        )
