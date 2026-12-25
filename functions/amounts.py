"""How amounts are written for people. The exact ones are in core/coins.py."""
from decimal import ROUND_DOWN, ROUND_UP, Decimal

from core.coins import coinInfo


def show(units: int, coin: coinInfo) -> str:
    """What was received or paid, cut after 8 decimals: 0.01598765 ETH"""
    value = Decimal(units).scaleb(-coin.decimals).quantize(Decimal(1).scaleb(-min(8, coin.decimals)), ROUND_DOWN)
    return f"{value.normalize():f} {coin.symbol}"


def about(units: int, coin: coinInfo) -> str:
    """An estimate, with two digits that mean something: 4.7 USDT"""
    value = Decimal(units).scaleb(-coin.decimals)
    if value:
        value = value.quantize(Decimal(1).scaleb(value.adjusted() - 1), ROUND_UP)
    return f"{value:f} {coin.symbol}"


def ask(units: int, coin: coinInfo) -> str:
    """What is left to send, rounded up to something that can be typed: only the number"""
    value = Decimal(max(0, units)).scaleb(-coin.decimals)
    return f"{value.quantize(Decimal(1).scaleb(-coin.digits), ROUND_UP).normalize():f}"
