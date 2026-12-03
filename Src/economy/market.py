from .commodities import COMMODITIES


def get_price(commodity, stock):

    base_price = COMMODITIES[commodity]["base_price"]

    target_stock = COMMODITIES[commodity]["target_stock"]

    stock = max(stock, 1)

    modifier = target_stock / stock

    modifier = max(
        0.5,
        min(modifier, 3.0)
    )

    return int(base_price * modifier)