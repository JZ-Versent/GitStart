from .commodities import COMMODITIES


PRICE_FLOOR = 0.4
PRICE_CEILING = 4.0


def get_price(commodity, stock):

    base_price = COMMODITIES[commodity]["base_price"]

    target_stock = COMMODITIES[commodity]["target_stock"]

    stock = max(stock, 1)

    modifier = target_stock / stock

    modifier = max(
        PRICE_FLOOR,
        min(modifier, PRICE_CEILING)
    )

    return int(base_price * modifier)