"""
The deal that the visitors of the website play. The cards, the prices and the limits are the real ones, the money is not.

Nothing is saved: the page says at which step it is, and this file draws the card of this step.
"""
import time
from dataclasses import replace
from typing import Mapping, Tuple

from core.cardBuilder import cardBuilder
from core.database import Deal, database
from core.deals import AWAITING, CANCELLED, COMPLETED, REFUNDED, REFUNDING, ROLES, dealManager, parse_price
from core.errors import dealError
from functions.functions import load_json
from functions.tickets import ANNOUNCES
from views.dealView.dealCard import LOOKS, deal_card, panel_card

SERVER, YOU, MINA = 1, 1, 2
NAMES = {YOU: "you", MINA: "mina"}
ADDRESS = "EXAMPLE-nothing-to-pay-here"         # can't be paid, on purpose: somebody would try


class playDeal:
    def __init__(self, deals: dealManager) -> None:
        # The same coins and prices as the bot, on an empty database: nobody reads or writes the deals of real people here
        self.deals = dealManager(database(":memory:"), deals.api, deals.coins.values(), deals.prices, load_json())
        for partner, stars in ((11, 5), (12, 5), (13, 4)):
            done = Deal(
                uid=str(partner), guild=SERVER, opener=partner, sender=partner, receiver=MINA, item="x", details="", price="1", currency="EUR",
                state=COMPLETED, created=1, updated=1
            )
            self.deals.db.add_deal(done)
            self.deals.db.add_vouch(done, partner, stars, "")

    async def card(self, asked: Mapping[str, str]) -> Tuple[cardBuilder, str]:
        """The card of a step, and the message that the bot sends under it."""
        step = asked.get("step") or "panel"
        if step == "panel":
            return panel_card(self.deals, SERVER), ""
        if step not in LOOKS:
            raise dealError("This step does not exist.")
        deal = await self._deal(asked, step)
        # The only message about a cancelled deal is for a payment that never came, and here somebody clicked the button
        who, text = ([], "") if step == CANCELLED else ANNOUNCES.get(step, ([], ""))
        people = " ".join("<@&0>" if w == "staff" else f"<@{getattr(deal, w)}>" for w in who)
        return deal_card(deal, self.deals, qr=lambda _: "assets/step-pay.png"), f"{people} {text}".strip()

    async def _deal(self, asked: Mapping[str, str], step: str) -> Deal:
        item, now = asked.get("item", "").strip()[:100], int(time.time())
        if not item:
            raise dealError("Write what the deal is about.")
        price, currency = parse_price(asked.get("price", "")[:20], "EUR", self.deals.symbols(SERVER))
        youPay = asked.get("role") != "receiver"
        confirmed = asked.get("ok") == "1"
        deal = Deal(
            uid="7kq2-m4xd-p9ta", guild=SERVER, opener=YOU, sender=YOU if youPay else MINA, receiver=MINA if youPay else YOU,
            item=item, details="", price=price, currency=currency, state=step, created=now, updated=now, expires=now + 3500,
            senderOk=int(confirmed and youPay), receiverOk=int(confirmed and not youPay), reason=asked.get("reason", "").strip()[:300] or None
        )
        choice = asked.get("coin", "")
        networks = self.deals.of_symbol(choice)
        coin = self.deals.coins.get(choice) or (networks[0] if len(networks) == 1 else None)
        if (coin.symbol if coin else choice) not in self.deals.symbols(SERVER, currency):
            coin, choice = None, ""         # nothing picked yet, or the price is now in another coin
        if coin is None:
            if step not in (ROLES, CANCELLED):
                raise dealError("Pick the coin first.")
            return replace(deal, coin=choice or None)
        due, fee, usd = await self.deals.quote(deal, coin)
        back = step in (REFUNDING, REFUNDED)
        paid = step in (COMPLETED, REFUNDED)
        return replace(
            deal, coin=coin.key, due=due, fee=fee, usd=usd, address=None if step in (ROLES, CANCELLED) else ADDRESS,
            received=0 if step == AWAITING else due, payoutTo="sender" if back else "receiver", paid=due - fee if paid else 0,
            payoutAddress="EXAMPLE-address-of-the-wallet" if paid else None, txid="4f1c9e07a2b85d63" * 4 if paid else None
        )
