"""The demo is the real engine, only the payments are not real."""
import pytest

from core import demo
from core.coins import COINS
from core.database import database
from core.deals import AWAITING, CANCELLED, COMPLETED, DETECTED, FUNDED, SENDING, dealManager
from core.demo import demoApirone
from core.errors import dealError
from core.prices import priceBook
from tests.fakes import CONFIG, GUILD, RECEIVER, SENDER, fakeApirone


@pytest.fixture
def now(monkeypatch):
    clock = [1_800_000_000.0]
    monkeypatch.setattr(demo.time, "time", lambda: clock[0])
    return clock


@pytest.fixture
def deals(now):
    db = database(":memory:")
    api = demoApirone(db)
    api.pace = 0
    server = fakeApirone()

    async def only_prices(method, path, body):
        assert path.startswith("/ticker"), "the demo asks for something else than a price"
        return await server._send(method, path, body)
    api._send = only_prices
    return dealManager(db, api, COINS["demo"], priceBook(api, COINS["demo"]), CONFIG)


async def awaiting(deals, coin: str):
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "Logo", "25€", "")
    deal = await deals.choose(deal.uid, SENDER, coin)
    await deals.confirm(deal.uid, SENDER, deal.terms)
    return await deals.confirm(deal.uid, RECEIVER, deal.terms)


@pytest.mark.parametrize("coin", [c.key for c in COINS["demo"]])
async def test_whole_deal(deals, now, coin):
    deal = await awaiting(deals, coin)
    assert deal.state == AWAITING and deal.address.startswith("demo-") and await deals.check(deal) is None
    now[0] += demo.SEEN
    deal = await deals.check(deal)
    assert deal.state == DETECTED
    now[0] += demo.CONFIRMED
    deal = await deals.check(deal)
    assert deal.state == FUNDED and deal.received == deal.due
    deals.release(deal.uid, SENDER)
    with pytest.raises(dealError, match="any text is an address"):
        await deals.prepare(deal.uid, RECEIVER, "  ")
    plan = await deals.prepare(deal.uid, RECEIVER, "my `wallet`")
    assert plan.address == "my 'wallet'" and plan.amount + plan.fee == deal.due
    deal = await deals.pay(deal.uid, RECEIVER, plan)
    assert deal.state == SENDING and deal.txid
    assert (await deals.check(deal)).state == COMPLETED


async def test_nothing_arrives_after_a_cancellation(deals, now):
    deal = await deals.cancel((await awaiting(deals, "ltc")).uid, SENDER)
    now[0] += 1000
    assert await deals.check(deal) is None and deals.get(deal.uid).state == CANCELLED
    await deals.api.check_account(deals.coins.values())
    assert await deals.api.balances() == {}
