"""What is said to Apirone, and what is understood from its answers."""
import asyncio
import json
from decimal import Decimal

import pytest

from core.apirone import apirone
from core.coins import COINS, amount
from core.errors import chainError, dealError, payoutFailed, refusedError
from core.prices import priceBook
from tests import fakes
from tests.fakes import fakeApirone

MAIN = {c.key: c for c in COINS["main"]}
LTC, TRON = MAIN["ltc"], MAIN["usdt@trx"]
WALLET = "ltc1qw508d6qejxtdg4y5r3zarvary0c5xw7kgmn4n9"


class wallets(fakeApirone):
    """Accepts the real addresses, and keeps the last request of a payout."""
    order = None

    def _leaves(self, currency, source, target, units, fromAmount):
        self.order = (currency, source, target, units)
        status, answer = super()._leaves(currency, source, "wallet" + target, units, fromAmount)
        for destination in answer.get("destinations", []):
            destination["address"] = destination["address"].removeprefix("wallet")
        return status, answer


@pytest.fixture
def api():
    return wallets()


async def held(api, coin, units: int) -> str:
    address = await api.new_address(coin)
    api.ready[address] = units
    return address


# ---------------------------------------------------------------------------- account
async def test_no_coin_keeps_the_fixed_price(api):
    await api.check_account(MAIN.values())
    assert set(api.plans.values()) == {"percentage"}
    api.asked.clear()
    await api.check_account(MAIN.values())
    assert sum(a.startswith("PATCH") for a in api.asked) == 1       # only to test the key


async def test_the_bot_does_not_start_with_a_fixed_price(api):
    answer = api._answer
    api._answer = lambda method, *rest: (200, {}) if method == "PATCH" else answer(method, *rest)
    with pytest.raises(ValueError, match="fixed price for .*usdt@trx"):
        await api.check_account(MAIN.values())


async def test_the_bot_does_not_start_with_a_wrong_key(api):
    api.key = "secret of someone else"
    with pytest.raises(ValueError, match="APIRONE_KEY") as problem:
        await api.check_account(MAIN.values())
    assert api.key not in str(problem.value)


# --------------------------------------------------------------------------- requests
@pytest.mark.parametrize("answers, asked, result", [
    ([(500, "{}"), (200, '{"a": 1.10}')], 2, {"a": Decimal("1.10")}), ([(429, "{}"), (429, "{}")], 2, chainError),
    ([(200, "<html>"), (502, "<html>")], 2, chainError), ([(404, '{"message": "Address not found."}')], 1, refusedError),
    ([(400, "[]")], 1, refusedError)
])
async def test_answers(monkeypatch, answers, asked, result):
    monkeypatch.setattr("core.apirone.asyncio.sleep", no_wait)
    seen, api = [], apirone("a", "k")

    async def send(method, path, body):
        seen.append(path)
        return answers[len(seen) - 1]
    api._send = send
    if isinstance(result, dict):
        assert await api._call("GET", "/x") == result
    else:
        with pytest.raises(result):
            await api._call("GET", "/x")
    assert len(seen) == asked


async def no_wait(_: float) -> None:
    pass


async def test_a_payout_is_never_asked_twice_in_a_row(api):
    source = await held(api, LTC, 1000)
    api.asked.clear()
    api.down = True
    with pytest.raises(chainError):
        await api.push(LTC, source, WALLET, 1000, {}, lambda _: None)
    assert api.asked == ["POST /accounts/apr-test/transfer"]


# ---------------------------------------------------------------------------- payouts
GOOD = {
    "btc": ["bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq", "1BvBMSEYstWetqTFn5Au4m4GFg7xJaNVN2", "3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy",
            "bc1p5cyxnuxmeuwuvkwfem96lqzszd02n6xdcjrs20cac6yqjjwudpxqkedrcr"],
    "ltc": [WALLET], "doge": ["DH5yaieqoZN36fDVciNyRueRGvGLR3mr7L"],
    "bch": ["bitcoincash:qpm2qsznhks23z7629mms6s7cwef74vcwvy22gdx6a", "qpm2qsznhks23z7629mms6s7cwef74vcwvy22gdx6a"],
    "eth": ["0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"], "usdc@bnb": ["0xd8da6bf26964af9d7eed9e03e53415d37aa96045"],
    "usdt@trx": ["TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"],
    "sol": ["11111111111111111111111111111111", "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"],
    "usdt@ton": ["UQBvW8Z5huBkMJYdnfAEM5JqTNkuWX3diqYENkWsIL0XggGG", "EQBvW8Z5huBkMJYdnfAEM5JqTNkuWX3diqYENkWsIL0XgnpD"]
}
ALL = [(key, address) for key, addresses in GOOD.items() for address in addresses]


@pytest.mark.parametrize("key, address", ALL)
async def test_addresses(api, key, address):
    coin = MAIN[key]
    source = await held(api, coin, 10 ** coin.decimals)
    prefix = "" if key == "bch" else "wallet:"
    for text in (address, f"  {address}\n", f"{prefix}{address}?amount=1&label=x"):
        plan = await api.plan(coin, source, text, 10 ** coin.decimals)
        assert plan.address == address and api.order == (key, source, address, 10 ** coin.decimals)


async def test_address_of_another_network(api):
    """The ones of Bitcoin, Litecoin... look the same: Apirone knows the difference, and says it before the payout."""
    families = {"usdt@trx": "T", "eth": "0x", "usdc@bnb": "0x", "usdt@ton": "ton", "sol": "sol"}
    for key, family in families.items():
        source = await held(api, MAIN[key], 1000)
        others = [a for k, a in ALL if families.get(k) != family and not (family == "sol" and a[0] in "13DT9q")]
        for wrong in (*others, "", "nope", GOOD[key][0] + "1" * 20, GOOD[key][0] + ":5,wallet", GOOD[key][0] + "\n" + GOOD[key][0], "0x" + "g" * 40):
            with pytest.raises(ValueError, match="not an address"):
                await api.plan(MAIN[key], source, wrong, 1000)
    assert api.order is None
    source = await fakeApirone.new_address(api, LTC)
    api._leaves = lambda *_: (400, {"message": f"Destination address '{WALLET}' is not valid."})
    with pytest.raises(ValueError, match="not an address of Litecoin"):
        await api.plan(LTC, source, WALLET, 1000)


async def test_plan_shows_what_the_user_gets(api):
    source = await held(api, TRON, 50_000_000)
    plan = await api.plan(TRON, source, GOOD["usdt@trx"][0], 50_000_000)
    assert (plan.amount, plan.fee) == (49_499_975, 500_025)         # 1% for Apirone and 25 units for the network
    assert not api.payments
    with pytest.raises(ValueError, match="Not enough funds"):
        await api.plan(TRON, source, GOOD["usdt@trx"][0], 50_000_001)
    with pytest.raises(ValueError, match="pay the fees"):
        await api.plan(TRON, source, GOOD["usdt@trx"][0], 20)


def test_small_payout_without_commission():
    """A real answer of the testnet: under a limit Apirone takes nothing, and "processing" is not there."""
    answer = json.loads(
        '{"destinations":[{"address":"tb1q","amount":735}],"amount":735,"total":1000,"fee":{"network":{"strategy":"normal","amount":265,"rate":1.0}}}'
    )
    assert apirone._received(answer) == 735


async def pushed(api, source, units, journal=None):
    """Until it is confirmed. What is saved is all that is known at the next turn."""
    saved = [journal or {}]
    for turn in range(1, 6):
        state = dict(saved[-1])
        if await api.push(LTC, source, WALLET, units, state, lambda j: saved.append(json.loads(json.dumps(j)))):
            return turn, state
    raise AssertionError("never confirmed")


async def test_push(api):
    source = await held(api, LTC, 100_000)
    turns, journal = await pushed(api, source, 100_000)
    assert turns == 2 and journal["txid"] == "tx0" and (journal["amount"], journal["fee"]) == (98_975, 1_025)
    assert len(api.payments) == 1 and api.order == ("ltc", source, WALLET, 100_000)


async def test_push_without_a_transaction_id(api):
    """It is only a link on the card: a payout must finish without it."""
    source = await held(api, LTC, 100_000)
    answer = api._answer

    def without(*request):
        status, found = answer(*request)
        return status, {k: v for k, v in found.items() if k != "txs"}
    api._answer = without
    turns, journal = await pushed(api, source, 100_000)
    assert turns == 2 and journal["txid"] is None and journal["amount"] == 98_975


async def test_push_after_a_lost_answer(api):
    source = await held(api, LTC, 100_000)
    api.lost, saved = True, []
    with pytest.raises(chainError):
        await api.push(LTC, source, WALLET, 100_000, {}, saved.append)
    assert saved == [{"asked": True}] and len(api.payments) == 1
    api.ready[source] = 100_000             # and somebody pays the same amount again at that moment
    turns, journal = await pushed(api, source, 100_000, saved[0])
    assert turns == 2 and journal["txid"] == "tx0" and len(api.payments) == 1


async def test_a_payment_of_another_deal_is_never_taken(api):
    """Even if the filter of the history gives too much: the person and the amount must be the right ones."""
    mine, other = await held(api, LTC, 100_000), await held(api, LTC, 100_000)
    someone = "ltc1qar0srrr7xfkvy5l643lydnw9re59gtzz9p0k8c"
    assert not await api.push(LTC, other, someone, 100_000, {}, lambda _: None)
    api.payments[0]["source"] = mine
    turns, journal = await pushed(api, mine, 100_000, {"asked": True})
    assert journal["txid"] == "tx1" and [p["destinations"][0]["address"] for p in api.payments] == [someone, WALLET]


@pytest.mark.parametrize("one, two, same", [
    ("bitcoincash:qpm2qsznhks23z7629mms6s7cwef74vcwvy22gdx6a", "qpm2qsznhks23z7629mms6s7cwef74vcwvy22gdx6a", True),
    ("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "0xd8da6bf26964af9d7eed9e03e53415d37aa96045", True),
    ("UQBvW8Z5huBkMJYdnfAEM5JqTNkuWX3diqYENkWsIL0XggGG", "EQBvW8Z5huBkMJYdnfAEM5JqTNkuWX3diqYENkWsIL0XgnpD", True),
    ("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96046", False)
])
def test_same_address_in_another_form(one, two, same):
    assert apirone._pays({"destinations": [{"address": one}]}, two) == same


async def test_push_stopped_just_before_the_payout(api):
    source = await held(api, LTC, 100_000)
    await pushed(api, source, 100_000, {"asked": True})
    assert len(api.payments) == 1


async def test_push_waits_when_the_history_is_late(api):
    source = await held(api, LTC, 0)
    with pytest.raises(chainError, match="not in the history yet"):
        await api.push(LTC, source, WALLET, 100_000, {"asked": True}, lambda _: None)
    assert not api.payments


async def test_push_refused(api):
    source = await held(api, LTC, 5)
    with pytest.raises(payoutFailed, match="Not enough funds. The money did not move"):
        await api.push(LTC, source, WALLET, 100_000, {}, lambda _: None)
    api.key = "wrong"
    with pytest.raises(dealError, match="money is safe"):
        await api.push(LTC, source, WALLET, 5, {}, lambda _: None)


async def test_push_cancelled_by_the_network(api):
    source = await held(api, LTC, 100_000)
    api.refuse = True
    with pytest.raises(payoutFailed):
        await pushed(api, source, 100_000)
    api.refuse = False
    await pushed(api, source, 100_000, {"asked": True})             # the failed one is not taken for the new one
    assert [p["status"] for p in api.payments] == ["failed", "success"]


# ----------------------------------------------------------------------------- prices
async def test_prices(api, monkeypatch):
    prices, now = priceBook(api, MAIN.values()), [1000.0]
    monkeypatch.setattr("core.prices.time.monotonic", lambda: now[0])
    assert await prices.get(LTC, "EUR") == Decimal("36") and await prices.get(LTC, "USD") == 40
    assert await prices.get(MAIN["doge"], "GBP") == Decimal("0.04")
    api.down = True
    now[0] += 300
    assert await prices.get(LTC, "GBP") == 32
    now[0] += 400
    with pytest.raises(chainError, match="no price right now"):
        await prices.get(LTC, "EUR")


async def test_prices_are_asked_together(api):
    """Apirone refuses with a 429 when the prices are asked coin by coin."""
    prices = priceBook(api, MAIN.values())
    await asyncio.gather(*(prices.get(coin, fiat) for coin in MAIN.values() for fiat in ("EUR", "USD", "GBP")))
    assert len(api.asked) == 2 and all(a.startswith("GET /ticker") for a in api.asked)
    only = priceBook(api, COINS["main"][:1])
    assert await only.get(MAIN["btc"], "USD") == 50000


async def test_units_are_easy_to_type(api):
    prices = priceBook(api, MAIN.values())
    assert amount(await prices.units(Decimal(20), "EUR", LTC), LTC) == "0.5556"
    assert amount(await prices.units(Decimal(20), "EUR", TRON), TRON) == "22.23"
    assert amount(await prices.units(Decimal("0.123456789"), "LTC", LTC), LTC) == "0.12345679"


@pytest.mark.parametrize("usd, expected", [(0.9996, "30"), (0.97, "30.93")])
async def test_thirty_dollars_are_thirty_usdt(api, monkeypatch, usd, expected):
    monkeypatch.setitem(fakes.USD, "usdt", usd)
    assert amount(await priceBook(api, [TRON]).units(Decimal(30), "USD", TRON), TRON) == expected
