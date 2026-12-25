"""
The only file that talks to Apirone, the service that holds the addresses: https://apirone.com/docs

One account for the bot, one address for each deal. A payout takes the money of its own address and nothing else:
a deal can't be paid twice, and can't take the money of another one.
"""
import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Dict, Iterable, Optional, Tuple
from urllib.parse import quote, urlencode

import aiohttp

from core.coins import coinInfo
from core.errors import chainError, dealError, payoutFailed, refusedError

URL = "https://apirone.com/api/v2"
PACE = 0.25                 # seconds between two requests
TIMEOUT = 20
Journal = Dict[str, Any]    # what a payout needs to go on after a crash


@dataclass(frozen=True)
class payoutPlan:
    """What a payout will do, shown to the user before anything leaves."""
    address: str
    amount: int             # what the user gets, in units of the coin
    fee: int                # what the network and Apirone keep, in the same units
    journal: Journal = field(default_factory=dict)


class apirone:
    def __init__(self, account: str = "", key: str = "") -> None:
        self.path = f"/accounts/{account}"
        self.key = key
        self.pace = PACE
        self._session: Optional[aiohttp.ClientSession] = None
        self._turn = 0.0

    async def close(self) -> None:
        if self._session:
            await self._session.close()

    async def _send(self, method: str, path: str, body: Any) -> Tuple[int, str]:
        """One request. The tests replace this method, nothing else touches the network."""
        if self._session is None:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT))
        async with self._session.request(method, URL + path, json=body) as response:
            return response.status, await response.text()

    async def _call(self, method: str, path: str, body: Any = None) -> Any:
        problem = ""
        # Only the reading is tried again: a payout without an answer may have left
        for wait in (0, self.pace * 8) if method == "GET" else (0,):
            now = time.monotonic()
            self._turn = max(now + wait, self._turn + self.pace)
            await asyncio.sleep(self._turn - now)
            try:
                status, answer = await self._send(method, path, body)
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                problem = f"no answer ({type(e).__name__})"
                continue
            try:
                data = json.loads(answer, parse_float=Decimal)
            except ValueError:
                problem = "too many requests" if status == 429 else f"HTTP {status}"        # a page, not an answer
                continue
            if status < 300:
                return data
            problem = str(data.get("message", "refused") if isinstance(data, dict) else "refused").rstrip(".")
            if 400 <= status < 500 and status != 429:
                raise refusedError(problem, status)
        raise chainError(f"Apirone: {problem}")

    # -------------------------------------------------------------------- account
    async def create_account(self) -> Tuple[str, str]:
        """A new account and its key. There is nothing to sign up for."""
        answer = await self._call("POST", "/accounts", {})
        return answer["account"], answer["transfer-key"]

    async def check_account(self, coins: Iterable[coinInfo]) -> None:
        """
        A new account pays a fixed price for each payout, 50 USDT for example! With the other plan it is 1%,
        and nothing for the small ones. Also tells at once if the account or its key is wrong.
        """
        used = {name for c in coins for name in (c.key, c.network.icon)}        # the tokens follow the plan of their network
        for turn in range(3):
            try:
                info = [i for i in (await self._call("GET", self.path))["info"] if i["currency"] in used]
                wrong = [i["currency"] for i in info if i["processing-fee-policy"] != "percentage"]
                if turn and not wrong:
                    return
                # One is always sent the first time, to test the key
                for currency in [c for c in wrong if "@" not in c] or wrong or [info[0]["currency"]]:
                    await self._call("PATCH", self.path, {
                        "transfer-key": self.key, "currency": currency, "processing-fee-policy": "percentage"
                    })
            except (refusedError, LookupError) as e:
                raise ValueError(f"Apirone refuses APIRONE_ACCOUNT or APIRONE_KEY: {e}") from None
        raise ValueError(f"Apirone keeps its fixed price for {', '.join(wrong)}: remove these coins from core/coins.py")

    async def balances(self) -> Dict[str, int]:
        """Everything the account holds, by coin."""
        return {b["currency"]: int(b["total"]) for b in (await self._call("GET", f"{self.path}/balance"))["balance"]}

    async def rates(self, coins: Iterable[coinInfo]) -> Tuple[Dict[str, Decimal], Dict[str, Decimal]]:
        """
        The price of each coin in USD, and the one of Bitcoin in every currency. The prices have their own limit
        of requests, a low one, so they are never asked coin by coin.
        """
        keys = {"btc", "ltc", *(c.key for c in coins)}          # with only one coin the answer has another shape
        usd = await self._call("GET", f"/ticker?{urlencode({'currency': ','.join(sorted(keys)), 'fiat': 'usd'})}")
        return {key: price["usd"] for key, price in usd.items()}, await self._call("GET", "/ticker?currency=btc")

    # ------------------------------------------------------------------ addresses
    async def new_address(self, coin: coinInfo) -> str:
        return (await self._call("POST", f"{self.path}/addresses", {"currency": coin.key}))["address"]

    async def balance(self, coin: coinInfo, address: str) -> Tuple[int, int]:
        """What arrived, and how much of it is confirmed."""
        answer = await self._call("GET", f"{self.path}/addresses/{quote(address)}/balance?currency={quote(coin.key)}")
        return int(answer["total"]), int(answer["available"])

    # --------------------------------------------------------------------- payout
    def _transfer(self, coin: coinInfo, source: str, target: str, units: int) -> Dict[str, Any]:
        # Always an exact amount, never "100%": whatever happens, no more than the money of this deal can leave
        return {
            "currency": coin.key, "addresses": [source], "destinations": [{"address": target, "amount": str(units)}],
            "fee": "normal", "subtract-fee-from-amount": True
        }

    @staticmethod
    def _received(answer: Dict[str, Any]) -> int:
        """What the payee gets: Apirone adds its own address to the list when it takes its 1%."""
        commission = (answer["fee"].get("processing") or {}).get("address")
        return sum(int(d["amount"]) for d in answer["destinations"] if d["address"] != commission)

    @staticmethod
    def _txid(payment: Dict[str, Any]) -> Optional[str]:
        """On Tron the first transaction pays Apirone, the last one pays the user."""
        return (payment.get("txs") or [None])[-1]

    @staticmethod
    def _pays(payment: Dict[str, Any], target: str) -> bool:
        """The same address has several forms: with "bitcoincash:", in capitals, or on TON with other first and last letters."""
        def core(address: str) -> str:
            return address.rpartition(":")[2].lower()[2:45]
        return any(core(d["address"]) == core(target) for d in payment["destinations"])

    async def plan(self, coin: coinInfo, source: str, target: str, units: int) -> payoutPlan:
        """What a payout would do, sends nothing. ValueError when it can't be done."""
        # Many wallets copy "bitcoin:bc1q...?amount=1". Only for Bitcoin Cash the word is a part of the address
        found = re.fullmatch(rf"(?:(?!bitcoincash)[a-z]+:)?({coin.network.pattern})(?:\?.*)?", target.strip())
        if not found:
            raise ValueError(f"This is not an address of {coin.network.name}. It looks like `{coin.network.example}`")
        target = found[1]
        order = self._transfer(coin, source, target, units)
        query = urlencode({**order, "addresses": source, "destinations": f"{target}:{units}", "subtract-fee-from-amount": "true"})
        try:
            amount = self._received(await self._call("GET", f"{self.path}/transfer?{query}"))
        except refusedError as e:
            if "not valid" in str(e) or "destinations" in str(e):
                raise ValueError(f"This is not an address of {coin.network.name}. Copy it again from your wallet.") from None
            raise ValueError(f"This payout can't be done right now: {e}.") from None
        if amount <= 0:
            raise ValueError(f"There is not enough {coin.symbol} on this deal to pay the fees.")
        return payoutPlan(target, amount, units - amount)

    async def push(self, coin: coinInfo, source: str, target: str, units: int, journal: Journal, save: Callable[[Journal], None]) -> bool:
        """
        Moves a payout forward, True once it is confirmed. It is called again and again until then, even after a crash.
        """
        if "id" not in journal:
            journal.update(await self._leave(coin, source, target, units, journal, save))
            save(journal)
            return False
        payment = await self._call("GET", f"{self.path}/history/{journal['id']}")
        txid = self._txid(payment) or journal.get("txid")
        if payment["is_confirmed"]:
            amount = self._received(payment)
            journal.update(txid=txid, amount=amount, fee=units - amount)
            return True
        if payment.get("status") not in (None, "success") and (await self.balance(coin, source))[1] >= units:
            raise payoutFailed("The network refused this payout, the money did not move. Try again, or use another address.")
        if txid != journal.get("txid"):
            journal["txid"] = txid
            save(journal)
        return False

    async def _leave(
        self, coin: coinInfo, source: str, target: str, units: int, journal: Journal, save: Callable[[Journal], None]
    ) -> Journal:
        """Sends the money. After a crash or a lost answer it may have left already, so it looks for it first."""
        sent = None
        if journal:
            query = f"currency={quote(coin.key)}&q=address:{quote(source)},item-type:payment"
            for found in (await self._call("GET", f"{self.path}/history?{query}"))["items"]:
                if found.get("status") in (None, "success"):
                    payment = await self._call("GET", f"{self.path}/history/{found['id']}")
                    if int(payment["total"]) == units and self._pays(payment, target):
                        sent = payment
                        break
            if sent is None and (await self.balance(coin, source))[1] < units:
                raise chainError("the money left its address, but the payout is not in the history yet")
        if sent is None:
            save({"asked": True})
            try:
                sent = await self._call("POST", f"{self.path}/transfer", {
                    **self._transfer(coin, source, target, units), "transfer-key": self.key
                })
            except refusedError as e:
                if e.status == 401:
                    raise dealError("Apirone refuses the key of the bot. The money is safe, the staff has to check `APIRONE_KEY`.") from None
                raise payoutFailed(f"Apirone refused this payout: {e}. The money did not move, try again.") from None
        return {"id": sent["id"], "txid": self._txid(sent)}
