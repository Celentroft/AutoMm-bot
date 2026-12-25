"""The rules of a deal: who can do what, and one payout at most, whatever happens."""
import asyncio
import random

import pytest

from core.deals import (
    AWAITING,
    CANCELLED,
    COMPLETED,
    DETECTED,
    DISPUTED,
    FUNDED,
    REFUNDED,
    REFUNDING,
    RELEASING,
    ROLES,
    SENDING,
    parse_price,
)
from core.errors import chainError, dealError
from tests.fakes import GUILD, RECEIVER, SENDER, STAFF, STRANGER, make_deals

SYMBOLS = ("BTC", "LTC", "ETH", "USDT", "DOGE")


@pytest.fixture
def deals():
    return make_deals()


async def awaiting(deals, coin: str = "ltc", price: str = "20€"):
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "Logo", price, "")
    deal = await deals.choose(deal.uid, SENDER, coin)
    await deals.confirm(deal.uid, SENDER, deal.terms)
    return await deals.confirm(deal.uid, RECEIVER, deal.terms)


async def funded(deals, coin: str = "ltc", price: str = "20€"):
    deal = await awaiting(deals, coin, price)
    deals.api.ready[deal.address] = deal.due
    return await deals.check(deal)


async def paid(deals, deal, userId: int, address: str = "wallet"):
    plan = await deals.prepare(deal.uid, userId, address)
    deal = await deals.pay(deal.uid, userId, plan)
    while deal.state == SENDING:
        deal = await deals.check(deal) or deals.get(deal.uid)
    return deal


# ------------------------------------------------------------------------------ price
@pytest.mark.parametrize("text, expected", [
    ("25", ("25", "EUR")), ("25€", ("25", "EUR")), (" $10.50 ", ("10.5", "USD")), ("10,50 eur", ("10.5", "EUR")), ("30 dollars", ("30", "USD")),
    ("£7", ("7", "GBP")), ("0.5 LTC", ("0.5", "LTC")), ("0,125 btc", ("0.125", "BTC")), ("1.500 ETH", ("1.5", "ETH")), ("100 usdt", ("100", "USDT")),
    ("1000", ("1000", "EUR"))
])
def test_price_is_read(text, expected):
    assert parse_price(text, "EUR", SYMBOLS) == expected


@pytest.mark.parametrize("text", [
    "", "free", "-5", "0", "0.00 €", "1,000€", "1.000", "1,000 DOGE", "1.000,50", "5 or 6", "€5€", "25 XYZ", "1e5", "٣", "25€ + 5€"
])
def test_unclear_price_is_refused(text):
    with pytest.raises(dealError):
        parse_price(text, "EUR", SYMBOLS)


# ------------------------------------------------------------------------------ terms
async def test_open_limits(deals):
    with pytest.raises(dealError, match="yourself"):
        deals.open(GUILD, SENDER, SENDER, True, "x", "5€", "")
    for _ in range(3):
        deals.open(GUILD, SENDER, RECEIVER, True, "x", "5€", "")
    with pytest.raises(dealError, match="already have 3"):
        deals.open(GUILD, SENDER, RECEIVER, True, "x", "5€", "")
    assert deals.open(GUILD, RECEIVER, SENDER, False, "x", "5€", "").sender == SENDER


async def test_roles_follow_the_opener(deals):
    deal = deals.open(GUILD, SENDER, RECEIVER, False, "x", "5€", "")
    assert (deal.sender, deal.receiver) == (RECEIVER, SENDER)


async def test_any_change_asks_for_a_new_confirmation(deals):
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "20€", "")
    with pytest.raises(dealError, match="Pick the coin"):
        await deals.confirm(deal.uid, SENDER, deal.terms)
    deal = await deals.choose(deal.uid, SENDER, "ltc")
    assert (await deals.confirm(deal.uid, SENDER, deal.terms)).senderOk == 1
    swapped = deals.swap(deal.uid, RECEIVER)
    assert (swapped.sender, swapped.senderOk, swapped.receiverOk) == (RECEIVER, 0, 0)
    with pytest.raises(dealError, match="just changed"):
        await deals.confirm(deal.uid, RECEIVER, deal.terms)         # the button of the old card
    confirmed = await deals.confirm(deal.uid, RECEIVER, swapped.terms)
    changed = await deals.choose(deal.uid, SENDER, "btc")
    assert confirmed.senderOk == 1 and changed.senderOk == 0


async def test_coin_with_several_networks_needs_both_choices(deals):
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "20€", "")
    deal = await deals.choose(deal.uid, SENDER, "USDT")
    assert deal.coin == "USDT" and deals.coin(deal) is None
    with pytest.raises(dealError, match="Pick the coin"):
        await deals.confirm(deal.uid, SENDER, deal.terms)
    deal = await deals.choose(deal.uid, RECEIVER, "usdt@trx")
    assert deals.coin(deal).key == "usdt@trx" and deal.due == 22_230_000        # 20 / 0.9, rounded up to the cent
    assert (await deals.choose(deal.uid, SENDER, "BTC")).coin == "btc"          # only one network: nothing else to pick


async def test_refused_coins_and_crypto_prices(deals):
    deals.db.set_guild(GUILD, "refused", "BTC DOGE")
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "20€", "")
    for choice in ("btc", "BTC", "nothing", "USDT@TRX"):
        with pytest.raises(dealError, match="not accepted"):
            await deals.choose(deal.uid, SENDER, choice)
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "0.5 LTC", "")
    with pytest.raises(dealError, match="not accepted"):
        await deals.choose(deal.uid, SENDER, "eth")
    assert (await deals.choose(deal.uid, SENDER, "LTC")).due == 50_000_000


async def test_price_limits(deals):
    small = deals.open(GUILD, SENDER, RECEIVER, True, "x", "0.001€", "")
    with pytest.raises(dealError, match="too small"):
        await deals.choose(small.uid, SENDER, "ltc")
    big = deals.open(GUILD, SENDER, RECEIVER, True, "x", "2000€", "")
    with pytest.raises(dealError, match="does not hold more than"):
        await deals.choose(big.uid, SENDER, "ltc")


async def test_strangers_can_do_nothing(deals):
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "20€", "")
    with pytest.raises(dealError):
        deals.swap(deal.uid, STRANGER)
    with pytest.raises(dealError):
        await deals.choose(deal.uid, STRANGER, "ltc")
    deal = await deals.choose(deal.uid, SENDER, "ltc")
    with pytest.raises(dealError):
        await deals.confirm(deal.uid, STRANGER, deal.terms)
    with pytest.raises(dealError):
        await deals.cancel(deal.uid, STRANGER)
    deal = await funded(deals)
    for action in (
        lambda: deals.release(deal.uid, STRANGER), lambda: deals.refund(deal.uid, STRANGER), lambda: deals.dispute(deal.uid, STRANGER, "x")
    ):
        with pytest.raises(dealError):
            action()


async def test_network_down_during_the_last_confirmation(deals):
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "20€", "")
    deal = await deals.choose(deal.uid, SENDER, "ltc")
    await deals.confirm(deal.uid, SENDER, deal.terms)
    deals.api.down = True
    with pytest.raises(chainError):
        await deals.confirm(deal.uid, RECEIVER, deal.terms)
    assert deals.get(deal.uid).receiverOk == 0
    deals.api.down = False
    assert (await deals.confirm(deal.uid, RECEIVER, deal.terms)).state == AWAITING


async def test_swap_during_the_last_confirmation_wins(deals):
    """The roles change while the bot asks for the price and the address: the deal must not start with the old ones."""
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", "20€", "")
    deal = await deals.choose(deal.uid, SENDER, "ltc")
    await deals.confirm(deal.uid, SENDER, deal.terms)
    last = asyncio.create_task(deals.confirm(deal.uid, RECEIVER, deal.terms))
    await asyncio.sleep(0)
    deals.swap(deal.uid, SENDER)
    with pytest.raises(dealError, match="just changed"):
        await last
    assert deals.get(deal.uid).state == ROLES


# ---------------------------------------------------------------------------- payment
async def test_payment_step_by_step(deals):
    deal = await awaiting(deals)
    api = deals.api
    assert await deals.check(deal) is None
    api.arriving[deal.address] = deal.due // 2
    deal = await deals.check(deal)
    assert deal.state == DETECTED and deal.received == deal.due // 2
    api.ready[deal.address] = api.arriving.pop(deal.address)
    assert await deals.check(deal) is None                          # half is confirmed: still not enough
    api.arriving[deal.address] = deal.due
    deal = await deals.check(deal)
    assert deal.state == DETECTED and deal.received > deal.due      # enough, but not confirmed
    api.ready[deal.address] += api.arriving.pop(deal.address)
    assert (await deals.check(deal)).state == FUNDED


async def test_payment_that_disappears(deals):
    deal = await awaiting(deals)
    api = deals.api
    api.arriving[deal.address] = deal.due
    assert (await deals.check(deal)).state == DETECTED
    api.arriving.clear()
    deal = await deals.check(deals.get(deal.uid))
    assert deal.state == AWAITING and deal.received == 0


async def test_nobody_pays(deals):
    deal = await awaiting(deals)
    deals.db.move(deal.uid, [AWAITING], expires=1)
    deals.api.down = True
    with pytest.raises(chainError):
        await deals.check(deals.get(deal.uid))                      # nobody knows if it was paid: nothing is cancelled
    deals.api.down = False
    assert (await deals.check(deals.get(deal.uid))).state == CANCELLED


async def test_no_cancel_once_paid(deals):
    deal = await awaiting(deals)
    deals.api.arriving[deal.address] = 1
    with pytest.raises(dealError, match="arriving"):
        await deals.cancel(deal.uid, SENDER)
    deal = await funded(deals)
    for userId, staff in ((SENDER, False), (RECEIVER, False), (STAFF, True)):
        with pytest.raises(dealError, match="already sent"):
            await deals.cancel(deal.uid, userId, staff)


async def test_paid_after_the_cancellation(deals):
    deal = await deals.cancel((await awaiting(deals)).uid, SENDER)
    assert [d.uid for d in deals.late()] == [deal.uid]
    deals.api.ready[deal.address] = 5                     # dust is not worth a ticket
    assert await deals.check(deal) is None
    deals.api.ready[deal.address] = deal.due
    deal = await deals.check(deal)
    assert deal.state == REFUNDING
    assert (await paid(deals, deal, SENDER)).state == REFUNDED


# --------------------------------------------------------------------------- decision
async def test_who_decides(deals):
    deal = await funded(deals)
    with pytest.raises(dealError):
        deals.release(deal.uid, RECEIVER)                           # can't pay himself
    with pytest.raises(dealError):
        deals.refund(deal.uid, SENDER)                              # can't take the money back after the delivery
    with pytest.raises(dealError):
        deals.resolve(deal.uid, STAFF, True)                        # no dispute, no staff
    assert deals.release(deal.uid, SENDER).state == RELEASING
    with pytest.raises(dealError):
        deals.refund(deal.uid, RECEIVER)


async def test_dispute(deals):
    deal = await funded(deals)
    deal = deals.dispute(deal.uid, SENDER, "empty box")
    assert deal.state == DISPUTED and deal.disputed
    with pytest.raises(dealError):
        deals.release(deal.uid, SENDER)
    for party in (SENDER, RECEIVER):
        with pytest.raises(dealError, match="part of this deal"):
            deals.resolve(deal.uid, party, True)
    deal = deals.resolve(deal.uid, STAFF, False)
    with pytest.raises(dealError):
        await deals.prepare(deal.uid, STAFF, "wallet")              # the staff decides, it never touches the money
    assert (await paid(deals, deal, SENDER)).state == REFUNDED


async def test_incomplete_payment_can_be_given_back_by_the_receiver_only(deals):
    deal = await awaiting(deals)
    deals.api.ready[deal.address] = deal.due // 2
    deal = await deals.check(deal)
    with pytest.raises(dealError):
        deals.refund(deal.uid, SENDER)
    assert deals.refund(deal.uid, RECEIVER).payoutTo == "sender"


async def test_complete_payment_not_confirmed_can_not_be_refunded(deals):
    deal = await awaiting(deals)
    deals.api.arriving[deal.address] = deal.due
    deal = await deals.check(deal)
    with pytest.raises(dealError):
        deals.refund(deal.uid, RECEIVER)


# ----------------------------------------------------------------------------- payout
async def test_payout(deals):
    deal = deals.release((await funded(deals, "eth", "500€")).uid, SENDER)
    assert deal.received > 2 ** 58
    with pytest.raises(dealError, match="not an address"):
        await deals.prepare(deal.uid, RECEIVER, "nope")
    with pytest.raises(dealError, match="Only the person"):
        await deals.prepare(deal.uid, SENDER, "wallet")
    deal = await paid(deals, deal, RECEIVER)
    assert deal.state == COMPLETED and deal.paid + deal.fee == deal.received and deal.txid
    assert deals.api.paid == [(deal.address, "wallet", deal.paid)]


async def test_address_of_the_bot_is_refused(deals):
    other = await awaiting(deals)
    deal = deals.release((await funded(deals)).uid, SENDER)
    for own in (deal.address, other.address):
        with pytest.raises(dealError, match="belongs to the bot"):
            await deals.prepare(deal.uid, RECEIVER, own)


async def test_two_clicks_pay_once(deals):
    deal = deals.release((await funded(deals)).uid, SENDER)
    plans = [await deals.prepare(deal.uid, RECEIVER, f"wallet{i}") for i in range(4)]
    results = await asyncio.gather(*(deals.pay(deal.uid, RECEIVER, p) for p in plans), return_exceptions=True)
    assert sum(isinstance(r, dealError) for r in results) == 3
    await asyncio.gather(*(deals.check(deals.get(deal.uid)) for _ in range(4)))
    assert len(deals.api.paid) == 1 and deals.get(deal.uid).state == COMPLETED


@pytest.mark.parametrize("lost", (False, True))
async def test_payout_goes_on_after_a_crash(tmp_path, lost):
    """The bot stops during a payout, before or after it knows the answer of Apirone."""
    path = str(tmp_path / "deals.db")
    deals = make_deals(path)
    deal = deals.release((await funded(deals)).uid, SENDER)
    plan = await deals.prepare(deal.uid, RECEIVER, "wallet")
    deals.api.lost = lost
    deal = await deals.pay(deal.uid, RECEIVER, plan)
    assert deal.state == SENDING and bool(deal.txid) != lost and len(deals.api.payments) == 1
    deals.db.sql.close()

    restarted = make_deals(path)
    restarted.api = deals.api
    for _ in range(2):
        await restarted.check(restarted.get(deal.uid))
    deal = restarted.get(deal.uid)
    assert deal.state == COMPLETED and deal.txid and deals.api.paid == [(deal.address, "wallet", deal.paid)]
    assert len(deals.api.payments) == 1


async def test_refused_payout_asks_for_another_address(deals):
    deal = deals.release((await funded(deals, "usdt@trx")).uid, SENDER)
    deals.api.refuse = True
    deal = await paid(deals, deal, RECEIVER, "wallet-blocked")
    assert deal.state == RELEASING and "did not move" in deal.reason and deal.payoutAddress is None and not deals.api.paid
    deals.api.refuse = False
    assert (await paid(deals, deal, RECEIVER, "wallet-good")).state == COMPLETED
    assert [p[1] for p in deals.api.paid] == ["wallet-good"]


async def test_money_that_arrives_during_a_payout_stays_there(deals):
    deal = deals.release((await funded(deals)).uid, SENDER)
    plan = await deals.prepare(deal.uid, RECEIVER, "wallet")
    deals.api.ready[deal.address] += 777
    deal = await deals.pay(deal.uid, RECEIVER, plan)
    deal = await deals.check(deal)
    assert deal.state == COMPLETED and deals.api.ready[deal.address] == 777


# ------------------------------------------------------------------------------ chaos
@pytest.mark.parametrize("round_", range(60))
async def test_random_clicks_never_break_the_rules(round_):
    """Everybody clicks on everything in any order, Apirone comes and goes, some answers are lost."""
    luck = random.Random(round_)
    deals = make_deals()
    api = deals.api
    users = (SENDER, RECEIVER, STAFF, STRANGER)
    deal = deals.open(GUILD, SENDER, RECEIVER, True, "x", f"{luck.randint(5, 300)}€", "")
    uid, plans, sent = deal.uid, [], 0
    for _ in range(250):
        deal, user = deals.get(uid), luck.choice(users)
        api.down, api.lost, api.refuse, api.stuck = (luck.random() < 0.1 for _ in range(4))
        if deal.address and deal.state not in (COMPLETED, REFUNDED) and luck.random() < 0.15:
            value = luck.choice((deal.due, deal.due // 2, deal.due * 2))
            api.arriving[deal.address] = api.arriving.get(deal.address, 0) + value
            sent += value
        if deal.address and luck.random() < 0.3:
            api.ready[deal.address] += api.arriving.pop(deal.address, 0)
        before = (deal.state, deal.sender, deal.receiver, deal.payoutTo)
        try:
            match luck.randrange(11):
                case 0:
                    deals.swap(uid, user)
                case 1:
                    await deals.choose(uid, user, luck.choice(("ltc", "USDT", "usdt@trx", "eth", "doge")))
                case 2 | 3:
                    await deals.confirm(uid, user, luck.choice((deal.terms, deal.terms, deal.terms - 1)))
                case 4 if luck.random() < 0.03:
                    await deals.cancel(uid, user, staff=user == STAFF)
                case 5:
                    deals.release(uid, user)
                    assert user == before[1]
                case 6:
                    deals.refund(uid, user)
                    assert user == before[2]
                case 7 if luck.random() < 0.2:
                    deals.dispute(uid, user, "problem")
                    assert user in (SENDER, RECEIVER)
                case 8:
                    if user == STAFF:
                        deals.resolve(uid, user, luck.random() < 0.5)
                case 9:
                    plans.append((user, await deals.prepare(uid, user, f"wallet-{user}")))
                    assert user == deals.payee(deal)
                case 10 if plans:
                    owner, plan = luck.choice(plans)
                    await deals.pay(uid, owner, plan)
                    assert owner == deals.payee(deal)
            await deals.check(deals.get(uid))
        except (dealError, chainError):
            pass

    deal = deals.get(uid)
    assert len(api.paid) == (deal.state in (COMPLETED, REFUNDED))
    assert sum(p["status"] != "failed" for p in api.payments) <= 1      # never two payouts, even without an answer
    if api.paid:
        payee = deal.receiver if deal.state == COMPLETED else deal.sender
        assert api.paid == [(deal.address, f"wallet-{payee}", deal.paid)] and deal.paid + deal.fee <= sent
