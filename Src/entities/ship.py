import math


class Ship:

    def __init__(self, name, x, y):

        self.name = name

        self.x = x
        self.y = y

        self.credits = 1000

        self.cargo_capacity = 10

        self.inventory = {
            "food": 0,
            "minerals": 0,
            "fuel": 0,
            "cargo_upgrade": 0,
            "weapon_upgrade": 0,
            "engine_upgrade": 0
        }

        self.speed = 100

        self.target = None
        self.route = None
        
        self.state = "idle"

        self.trade_memory = {}

    def distance_to(self, entity):

        return math.hypot(
            entity.x - self.x,
            entity.y - self.y
        )