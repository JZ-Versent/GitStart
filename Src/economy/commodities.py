COMMODITIES = {
    "food": {
        "base_price": 10,
        "mass": 1,
        "volume": 1,
        "target_stock": 500
    },

    "minerals": {
        "base_price": 20,
        "mass": 2,
        "volume": 1,
        "target_stock": 500
    },

    "fuel": {
        "base_price": 15,
        "mass": 1,
        "volume": 1,
        "target_stock": 500
    },

    # Harvested by stations; planets use it to build ships.
    "dark_matter": {
        "base_price": 50,
        "mass": 10,
        "volume": 1,
        "target_stock": 100
    },

    "cargo_upgrade": {
        "base_price": 150,
        "mass": 5,
        "volume": 5,
        "target_stock": 10
    },

    "weapon_upgrade": {
        "base_price": 200,
        "mass": 5,
        "volume": 5,
        "target_stock": 10
    },

    "engine_upgrade": {
        "base_price": 250,
        "mass": 5,
        "volume": 5,
        "target_stock": 10
    }
}

## Helper Functions
def get_mass(commodity):
    return COMMODITIES[commodity]["mass"]

def get_volume(commodity):
    return COMMODITIES[commodity]["volume"]

def get_target_stock(commodity):
    return COMMODITIES[commodity]["target_stock"]
