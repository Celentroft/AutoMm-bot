"""Every card fits in what Discord accepts, with the longest texts, for every coin and every state."""
import re
from pathlib import Path

import pytest

from core.database import Deal
from core.deals import AWAITING, CANCELLED, COMPLETED, DETECTED, DISPUTED, FUNDED, REFUNDED, REFUNDING, RELEASING, ROLES, SENDING
from tests.fakes import GUILD, RECEIVER, SENDER, make_deals, walk
from views.dealView.dealCard import LOOKS, deal_card, panel_card
from views.dealView.startModal import startModal
from views.dealView.walletModal import walletModal

STATES = (ROLES, AWAITING, DETECTED, FUNDED, DISPUTED, RELEASING, REFUNDING, SENDING, COMPLETED, REFUNDED, CANCELLED)
LONG = "**@everyone** [x](https://evil.test) `code` " * 20


def check(components: list) -> None:
    """https://discord.com/developers/docs/components/reference"""
    everything = list(walk(components))
    assert len(everything) <= 40
    assert sum(len(c["content"]) for c in everything if c["type"] == 10) <= 4000
    ids = [c["custom_id"] for c in everything if "custom_id" in c]
    assert len(ids) == len(set(ids)) and all(1 <= len(i) <= 100 for i in ids)
    for c in everything:
        if c["type"] == 1:
            inside = [i["type"] for i in c["components"]]
            assert inside and (len(inside) <= 5 if set(inside) == {2} else len(inside) == 1)
        elif c["type"] == 2:
            assert 0 < len(c["label"]) <= 80
        elif c["type"] == 10:
            assert c["content"].strip()
        elif c["type"] == 18:
            assert 0 < len(c["label"]) <= 45 and len(c.get("description") or "") <= 100
        elif c["type"] == 4:
            assert len(c.get("placeholder") or "") <= 100
        if c["type"] == 3:
            assert 1 <= len(c["options"]) <= 25 and len(c.get("placeholder") or "") <= 150
            assert sum(o["default"] for o in c["options"]) <= c["max_values"]
        if c["type"] == 5:
            assert len(c.get("default_values", [])) <= c["max_values"]
        for option in c.get("options", []):
            assert 0 < len(option["label"]) <= 100 and len(option["value"]) <= 100 and len(option.get("description") or "") <= 100


@pytest.fixture
def deals():
    return make_deals()


def make_deal(deals, key: str, state: str, received: float = 1) -> Deal:
    coin = deals.coins[key]
    due = 1234 * 10 ** coin.decimals + 1
    paid = state in (SENDING, COMPLETED, REFUNDED)
    address = "a" * 90
    return Deal(
        uid="abcd-1234-efgh", guild=GUILD, opener=SENDER, sender=SENDER, receiver=RECEIVER, item=LONG[:100], details=LONG[:600], price="1234.56",
        currency="EUR", state=state, created=1, updated=1, terms=123456, coin=key, address=None if state == ROLES else address, due=due,
        received=int(due * received), expires=2_000_000_000, reason=LONG[:300], payoutTo="sender" if state in (REFUNDING, REFUNDED) else "receiver",
        payoutAddress=address if paid else None, paid=due - 12345, fee=12345,
        txid="f" * 88 if paid else None
    )


@pytest.mark.parametrize("state", STATES)
def test_every_card_is_accepted_by_discord(deals, state):
    for key in deals.coins:
        for received in (0.5, 1, 2) if state in (DETECTED, FUNDED) else (1,):
            card = deal_card(make_deal(deals, key, state, received), deals)
            check(card.to_components())
            text = " ".join(c["content"] for c in walk(card.to_components()) if c["type"] == 10)
            # Nothing that a member wrote is a ping, a link or a style, except inside the code block of the details
            alive = re.sub(r"```.*?```", "", text, flags=re.S)
            assert "@everyone" not in alive and "](https://evil" not in alive and "**@" not in alive
            if state != ROLES:
                assert deals.coins[key].network.name in text or state in (FUNDED, DISPUTED, DETECTED, CANCELLED)


def test_roles_card_before_the_coin(deals):
    for coin in (None, "USDT", "USDC", "ETH", "BTC"):
        deal = make_deal(deals, "ltc", ROLES)
        deal.coin = coin
        check(deal_card(deal, deals).to_components())


def test_other_screens(deals):
    check(panel_card(deals, GUILD).to_components())
    check([c for c in startModal().to_dict()["components"]])
    for key, coin in deals.coins.items():
        modal = walletModal("abcd-1234-efgh", coin)
        assert len(modal.title) <= 45, key
        check(modal.to_dict()["components"])


def test_pictures_are_there():
    for name, _, _ in LOOKS.values():
        assert Path("assets", name).is_file(), name
