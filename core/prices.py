import asyncio
import time
from decimal import ROUND_UP, Decimal
from typing import Dict, Iterable

from core.apirone import apirone
from core.coins import coinInfo
from core.errors import chainError

FIAT = ("EUR", "USD", "GBP")
FRESH = 60              # seconds
USABLE = 600            # when Apirone does not answer, a price this old is still fine


class priceBook:
    """What the coins are worth, from the ticker of Apirone. All of them at once, one time per minute at most."""

    def __init__(self, api: apirone, coins: Iterable[coinInfo]) -> None:
        self.api = api
        self.coins = list(coins)
        self._usd: Dict[str, Decimal] = {}          # coin key: price in USD
        self._fiat: Dict[str, Decimal] = {}         # EUR: how many for 1 USD
        self._at = 0.0
        self._lock = asyncio.Lock()

    async def _refresh(self) -> None:
        async with self._lock:
            age = time.monotonic() - self._at
            if self._usd and age <= FRESH:
                return
            try:
                usd, bitcoin = await self.api.rates(self.coins)
                self._usd = {key: Decimal(price) for key, price in usd.items()}
                self._fiat = {f: Decimal(bitcoin[f.lower()]) / Decimal(bitcoin["usd"]) for f in FIAT}
                self._at = time.monotonic()
            except (chainError, KeyError, TypeError, ArithmeticError) as e:
                if not self._usd or age > USABLE:
                    raise chainError(f"no price right now: {e}") from None

    async def get(self, coin: coinInfo, currency: str) -> Decimal:
        """The price of 1 coin."""
        await self._refresh()
        usd = self._usd.get(coin.key, Decimal(0))
        if usd <= 0:
            raise chainError(f"no price for {coin.symbol} right now")
        if coin.stable and abs(usd - 1) < Decimal("0.01"):
            usd = Decimal(1)            # everybody expects 30 USDT for $30, not 30.01
        return usd * self._fiat[currency]

    async def units(self, price: Decimal, currency: str, coin: coinInfo) -> int:
        """A price in units of a coin, rounded up to something that can be typed by hand."""
        if currency != coin.symbol:
            price = (price / await self.get(coin, currency)).quantize(Decimal(1).scaleb(-coin.digits), ROUND_UP)
        return int((price * 10 ** coin.decimals).to_integral_value(ROUND_UP))
