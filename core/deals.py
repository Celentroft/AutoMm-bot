"""
The rules of a deal. No Discord here: only who can do what, and when.

    ROLES > AWAITING > DETECTED > FUNDED > RELEASING > SENDING > COMPLETED     the receiver is paid
                                    |  \\-> REFUNDING > SENDING > REFUNDED      the sender gets it back
                                    \\----> DISPUTED > RELEASING or REFUNDING   the staff decides

- Only the sender can release the money to the receiver.
- Only the receiver can send it back to the sender. Nobody can pay themselves.
- The person who gets paid types their own address, never the other one.
"""
import asyncio
import json
import re
import time
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional

from core.apirone import Journal, apirone, payoutPlan
from core.coins import amount, coinInfo
from core.database import Deal, database
from core.errors import chainError, dealError, payoutFailed
from core.prices import FIAT, priceBook
from functions.functions import gen_uid

ROLES, AWAITING, DETECTED, FUNDED = "roles", "awaiting", "detected", "funded"
DISPUTED, RELEASING, REFUNDING, SENDING = "disputed", "releasing", "refunding", "sending"
COMPLETED, REFUNDED, CANCELLED = "completed", "refunded", "cancelled"

OPEN = (ROLES, AWAITING, DETECTED, FUNDED, DISPUTED, RELEASING, REFUNDING, SENDING)
CLOSED = (COMPLETED, REFUNDED, CANCELLED)
HOLDING = (DETECTED, FUNDED, DISPUTED, RELEASING, REFUNDING, SENDING)       # the bot has money of somebody

MAX_OPEN_DEALS = 3                  # per member and per server
MIN_FEES = 3                        # the price must be at least 3 times the network fee
LATE_PAYMENT_DAYS = 7
SYMBOLS = {
    "€": "EUR", "EURO": "EUR", "EUROS": "EUR", "$": "USD", "DOLLAR": "USD", "DOLLARS": "USD", "£": "GBP", "POUNDS": "GBP",
    "BITCOIN": "BTC", "LITECOIN": "LTC", "ETHEREUM": "ETH", "SOLANA": "SOL", "TETHER": "USDT", "TON": "GRAM", "TONCOIN": "GRAM"
}


def parse_price(text: str, default: str, coins: Iterable[str]) -> tuple[str, str]:
    """Reads "25", "25€", "$10.50", "10,50 eur" or "0.5 LTC"."""
    unreadable = dealError("I can't read this price. Write it like `25€`, `$30` or `0.5 LTC`.")
    match = re.fullmatch(r"([^\d\s.,]*)\s*(\d[\d.,]*)\s*([^\d\s.,]*)", text.strip().upper(), re.ASCII)
    if not match or (match[1] and match[3]):
        raise unreadable
    unit, number = match[1] or match[3], match[2]
    currency = SYMBOLS.get(unit, unit) if unit else default
    if currency not in (*FIAT, *coins):
        raise dealError(f"I don't know this currency. Use {', '.join(FIAT)} or the name of a coin, like `25€` or `0.5 LTC`.")
    # "1,000" means 1 in some countries and 1000 in others: never guess with money
    if re.fullmatch(r"[1-9]\d*[.,]\d{3}" if currency in FIAT else r"[1-9]\d*,\d{3}", number) or len(re.findall("[.,]", number)) > 1:
        raise dealError("Write the price without a thousands separator, like `1000` or `10.50`.")
    try:
        price = Decimal(number.replace(",", "."))
    except InvalidOperation:
        raise unreadable from None
    if price <= 0:
        raise dealError("The price must be more than zero.")
    return f"{price.normalize():f}", currency


class dealManager:
    def __init__(self, db: database, api: apirone, coins: Iterable[coinInfo], prices: priceBook, config: Dict[str, Any]) -> None:
        self.db = db
        self.api = api
        self.coins = {c.key: c for c in coins}
        self.prices = prices
        self.timeout = max(10, int(config["payment_timeout"])) * 60
        self.limit = float(config["max_deal"])
        self._locks: Dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def get(self, uid: str) -> Deal:
        deal = self.db.deal(uid)
        if deal is None:
            raise dealError("This deal does not exist anymore.")
        return deal

    def coin(self, deal: Deal) -> Optional[coinInfo]:
        return self.coins.get(deal.coin or "")

    def symbols(self, guildId: int, currency: str = "EUR") -> List[str]:
        """The coins a server accepts. A price in LTC can only be paid in LTC."""
        refused = self.db.guild(guildId)["refused"].split()
        symbols = dict.fromkeys(c.symbol for c in self.coins.values() if c.symbol not in refused)
        return [s for s in symbols if currency in (*FIAT, s)]

    def of_symbol(self, symbol: str) -> List[coinInfo]:
        """The same coin on each of its networks, the cheapest first."""
        return sorted((c for c in self.coins.values() if c.symbol == symbol), key=lambda c: c.cost)

    # ------------------------------------------------------------------- opening
    def open(self, guild: int, opener: int, partner: int, opensAsSender: bool, item: str, price: str, details: str) -> Deal:
        if opener == partner:
            raise dealError("You can't make a deal with yourself.")
        if not item.strip():
            raise dealError("Write what the deal is about.")
        value, currency = parse_price(price, self.db.guild(guild)["currency"], self.symbols(guild))
        if sum(1 for d in self.db.deals(OPEN, guild) if d.opener == opener) >= MAX_OPEN_DEALS:
            raise dealError(f"You already have {MAX_OPEN_DEALS} open deals. Finish or cancel one first.")
        now = int(time.time())
        deal = Deal(
            uid=gen_uid(), guild=guild, opener=opener,
            sender=opener if opensAsSender else partner, receiver=partner if opensAsSender else opener,
            item=item.strip(), details=details.strip(), price=value, currency=currency,
            state=ROLES, created=now, updated=now
        )
        self.db.add_deal(deal)
        return deal

    def _party(self, deal: Deal, userId: int) -> None:
        if userId not in (deal.sender, deal.receiver):
            raise dealError("Only the two people of this deal can do that.")

    def _new_terms(self, deal: Deal, **values: Any) -> Deal:
        """Both have to confirm again: they agreed to something else."""
        if not self.db.move(deal.uid, [ROLES], {"terms": deal.terms}, terms=deal.terms + 1, senderOk=0, receiverOk=0, **values):
            raise dealError("This deal just changed. Look at the card again.")
        return self.get(deal.uid)

    def swap(self, uid: str, userId: int) -> Deal:
        deal = self.get(uid)
        self._party(deal, userId)
        return self._new_terms(deal, sender=deal.receiver, receiver=deal.sender)

    async def choose(self, uid: str, userId: int, choice: str) -> Deal:
        """Picks a coin: its key, or its symbol when the network is still to be picked."""
        deal = self.get(uid)
        self._party(deal, userId)
        if deal.state != ROLES:
            raise dealError("The coin can't change anymore.")
        networks = self.of_symbol(choice)
        coin = self.coins.get(choice) or (networks[0] if len(networks) == 1 else None)
        if (coin.symbol if coin else choice) not in self.symbols(deal.guild, deal.currency):
            raise dealError("This coin is not accepted for this deal. Pick another one.")
        if coin is None:
            return self._new_terms(deal, coin=choice, due=0, fee=0)
        due, fee, usd = await self.quote(deal, coin)
        return self._new_terms(deal, coin=coin.key, due=due, fee=fee, usd=usd)

    async def quote(self, deal: Deal, coin: coinInfo) -> tuple[int, int, float]:
        """What the sender has to pay, about what the payout will cost, and the value in USD."""
        due = await self.prices.units(Decimal(deal.price), deal.currency, coin)
        network = await self.prices.units(Decimal(str(coin.cost)), "USD", coin)
        if due < network * MIN_FEES:
            raise dealError(
                f"This price is too small for {coin.symbol} on {coin.network.name}: the minimum is "
                f"`{amount(network * MIN_FEES, coin)} {coin.symbol}`, because of the network fee. Pick another coin or another network."
            )
        usd = float(Decimal(due).scaleb(-coin.decimals) * await self.prices.get(coin, "USD"))
        if self.limit and usd > self.limit:
            raise dealError(f"This bot does not hold more than ${self.limit:g} per deal.")
        return due, network + due // 100, usd       # Apirone takes 1% of a payout

    async def confirm(self, uid: str, userId: int, terms: int) -> Deal:
        """When both have confirmed the same terms, the payment address is made."""
        deal = self.get(uid)
        self._party(deal, userId)
        flag = "senderOk" if userId == deal.sender else "receiverOk"
        coin = self.coin(deal)
        if deal.state != ROLES:
            raise dealError("This deal is already confirmed.")
        if terms != deal.terms:
            raise dealError("The deal just changed. Read it again, then confirm.")
        if coin is None:
            raise dealError("Pick the coin first.")
        if not self.db.move(uid, [ROLES], {flag: 0, "terms": terms}, **{flag: 1}):
            raise dealError("You already confirmed. Please wait for the other person.")
        deal = self.get(uid)
        if not (deal.senderOk and deal.receiverOk):
            return deal
        try:
            due, fee, usd = await self.quote(deal, coin)       # the price moved since the coin was picked
            address = await self.api.new_address(coin)
        except (chainError, dealError):
            self.db.move(uid, [ROLES], {"terms": terms}, **{flag: 0})
            raise
        if not self.db.move(
            uid, [ROLES], {"senderOk": 1, "receiverOk": 1, "terms": terms}, state=AWAITING,
            due=due, fee=fee, usd=usd, address=address, expires=int(time.time()) + self.timeout
        ):
            raise dealError("This deal just changed. Look at the card again.")
        return self.get(uid)

    # ------------------------------------------------------------------- payment
    async def cancel(self, uid: str, userId: int, staff: bool = False, reason: Optional[str] = None) -> Deal:
        deal = self.get(uid)
        if not staff:
            self._party(deal, userId)
        if deal.state not in (ROLES, AWAITING):
            raise dealError("This deal can't be cancelled: the money was already sent.")
        if deal.address and (await self.api.balance(self.coin(deal), deal.address))[0]:
            raise dealError("A payment is arriving for this deal. It can't be cancelled anymore.")
        if not self.db.move(uid, [deal.state], {"terms": deal.terms}, state=CANCELLED, reason=reason):
            raise dealError("This deal just changed. Look at the card again.")
        return self.get(uid)

    async def check(self, deal: Deal) -> Optional[Deal]:
        """Looks at the address of the deal. Gives the deal back only if something changed."""
        if deal.state == SENDING:
            return await self._finish(deal)
        if deal.state not in (AWAITING, DETECTED, CANCELLED) or not deal.address:
            return None
        total, safe = await self.api.balance(self.coin(deal), deal.address)

        if deal.state == CANCELLED:
            # Paid after the cancellation: the money goes back to the sender. Less than the fees is not worth a ticket
            if safe <= deal.fee * 2:
                return None
            changed = self.db.move(deal.uid, [CANCELLED], state=REFUNDING, payoutTo="sender", received=total)
        elif safe >= deal.due:
            changed = self.db.move(deal.uid, [AWAITING, DETECTED], state=FUNDED, received=total)
        elif total != deal.received:
            changed = self.db.move(deal.uid, [AWAITING, DETECTED], state=DETECTED if total else AWAITING, received=total)
        elif deal.state == AWAITING and time.time() > deal.expires:
            changed = self.db.move(deal.uid, [AWAITING], state=CANCELLED, reason="Nobody paid in time.")
        else:
            return None
        return self.get(deal.uid) if changed else None

    def late(self) -> List[Deal]:
        """Cancelled deals whose address is still watched, for the people who pay too late."""
        return [d for d in self.db.deals([CANCELLED], since=int(time.time()) - LATE_PAYMENT_DAYS * 86400) if d.address]

    # ------------------------------------------------------------------ decision
    def release(self, uid: str, userId: int) -> Deal:
        if userId != self.get(uid).sender:
            raise dealError("Only the sender can release the money.")
        return self._decide(uid, [FUNDED], RELEASING)

    def refund(self, uid: str, userId: int) -> Deal:
        deal = self.get(uid)
        if userId != deal.receiver:
            raise dealError("Only the receiver can send the money back.")
        # A payment that is not complete can be given back too, the receiver delivered nothing yet
        return self._decide(uid, [FUNDED, DETECTED] if deal.received < deal.due else [FUNDED], REFUNDING)

    def dispute(self, uid: str, userId: int, reason: str) -> Deal:
        self._party(self.get(uid), userId)
        if not self.db.move(uid, [DETECTED, FUNDED], state=DISPUTED, reason=reason.strip(), disputed=1):
            raise dealError("There is nothing to dispute on this deal right now.")
        return self.get(uid)

    def resolve(self, uid: str, staffId: int, toReceiver: bool) -> Deal:
        deal = self.get(uid)
        if staffId in (deal.sender, deal.receiver):
            raise dealError("You are part of this deal. Someone else from the staff has to decide.")
        return self._decide(uid, [DISPUTED], RELEASING if toReceiver else REFUNDING)

    def _decide(self, uid: str, fromStates: List[str], state: str) -> Deal:
        payoutTo = "receiver" if state == RELEASING else "sender"
        if not self.db.move(uid, fromStates, state=state, payoutTo=payoutTo, reason=None):
            raise dealError("This deal just changed. Look at the card again.")
        return self.get(uid)

    # -------------------------------------------------------------------- payout
    def payee(self, deal: Deal) -> int:
        return deal.receiver if deal.payoutTo == "receiver" else deal.sender

    def _can_be_paid(self, uid: str, userId: int) -> Deal:
        deal = self.get(uid)
        if deal.state not in (RELEASING, REFUNDING):
            raise dealError("This payout is already on its way.")
        if userId != self.payee(deal):
            raise dealError("Only the person who gets the money can type the address.")
        return deal

    async def prepare(self, uid: str, userId: int, address: str) -> payoutPlan:
        """Shows what a payout would do before it leaves. Sends nothing."""
        deal = self._can_be_paid(uid, userId)
        _, held = await self.api.balance(self.coin(deal), deal.address)
        if not held:
            raise dealError("The money of this deal is not confirmed yet. Try again in a few minutes.")
        try:
            plan = await self.api.plan(self.coin(deal), deal.address, address, held)
        except ValueError as e:
            raise dealError(str(e)) from None
        if any(self.db.deal_of_address(form) for form in (plan.address, f"bitcoincash:{plan.address}")):
            raise dealError("This address belongs to the bot. Use the one of your own wallet.")
        return plan

    async def pay(self, uid: str, userId: int, plan: payoutPlan) -> Deal:
        """Everything is saved before it is sent. After a crash the watcher goes on with the same payout."""
        deal = self._can_be_paid(uid, userId)
        if not self.db.move(
            uid, [deal.state], {"payoutTo": deal.payoutTo}, state=SENDING, reason=None, payoutAddress=plan.address,
            paid=plan.amount, fee=plan.fee, txid=plan.journal.get("txid"), journal=json.dumps(plan.journal)
        ):
            raise dealError("This payout is already on its way.")
        deal = self.get(uid)
        try:
            return await self._finish(deal) or self.get(uid)
        except (chainError, dealError):
            return self.get(uid)        # the watcher tries again

    async def _finish(self, deal: Deal) -> Optional[Deal]:
        """Moves a payout forward. The lock is for the button and the watcher, they can come at the same time."""
        uid, before = deal.uid, deal.txid

        def save(journal: Journal) -> None:
            if not self.db.move(uid, [SENDING], journal=json.dumps(journal), txid=journal.get("txid")):
                raise chainError("the payout could not be saved, so it was not sent")

        async with self._locks[uid]:
            deal = self.get(uid)
            if deal.state != SENDING:
                return None
            journal = json.loads(deal.journal)
            try:
                if not await self.api.push(self.coin(deal), deal.address, deal.payoutAddress, deal.paid + deal.fee, journal, save):
                    deal = self.get(uid)
                    return deal if deal.txid != before else None
            except payoutFailed as e:
                back = RELEASING if deal.payoutTo == "receiver" else REFUNDING
                self.db.move(uid, [SENDING], state=back, reason=str(e), payoutAddress=None, txid=None, journal="{}")
                return self.get(uid)
            self.db.move(
                uid, [SENDING], state=COMPLETED if deal.payoutTo == "receiver" else REFUNDED, txid=journal["txid"],
                paid=journal.get("amount", deal.paid), fee=journal.get("fee", deal.fee), journal=json.dumps(journal)
            )
            return self.get(uid)
