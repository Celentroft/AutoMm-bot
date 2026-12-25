"""Whole deals through the real cards, buttons and forms, on a fake Discord."""
import asyncio
import time
from types import SimpleNamespace

import discord
import pytest

import functions.tickets as tickets
import views.dealView.closeButton as closeButton
from core.deals import AWAITING, CANCELLED, COMPLETED, DISPUTED, FUNDED, REFUNDED, REFUNDING, RELEASING, ROLES, SENDING
from core.demo import demoApirone
from events.payments import practicePartner as practice
from events.payments.paymentWatcher import paymentWatcher
from events.servers.serverEvents import serverEvents
from functions.functions import alert_owners, load_json
from tests.fakes import (
    CATEGORY,
    GUILD,
    LOGS,
    RECEIVER,
    SENDER,
    STAFF,
    STAFF_ROLE,
    STRANGER,
    VOUCHES,
    fakeBot,
    fakeInteraction,
    fakeMember,
    make_deals,
    press,
    submit,
    walk,
)
from views.dealView.dealCard import panel_card
from views.dealView.startModal import startModal
from views.setupView.setupCard import setupCard


@pytest.fixture
def bot(monkeypatch):
    # The pictures are tested in test_cards.py
    monkeypatch.setattr("views.dealView.dealCard.pay_image", lambda uri: "assets/step-roles.png")
    monkeypatch.setattr("views.dealView.dealCard.discord.File", lambda source, filename: SimpleNamespace(filename=filename, uri=f"attachment://{filename}"))
    monkeypatch.setattr("core.cardBuilder.MediaGallery", lambda *_: discord.ui.TextDisplay("[image]"))
    monkeypatch.setattr("core.cardBuilder.discord.MediaGalleryItem", lambda *_, **__: None)
    monkeypatch.setattr(closeButton.asyncio, "sleep", lambda _: no_wait())
    return fakeBot(make_deals())


async def no_wait() -> None:
    pass


class ticket:
    """The ticket of a deal, seen by the people who are in it."""

    def __init__(self, bot: fakeBot, uid: str) -> None:
        self.bot, self.uid = bot, uid

    deal = property(lambda self: self.bot.deals.get(self.uid))
    channel = property(lambda self: self.bot.channels[self.deal.channel])
    card = property(lambda self: next(m for m in self.channel.messages if m.id == self.deal.message))
    api = property(lambda self: self.bot.deals.api)

    async def press(self, name, userId, values=None):
        return await press(self.bot, self.card, name, userId, values)

    async def form(self, name, userId, **answers):
        """Clicks on a button that opens a form, then sends it."""
        opened = await self.press(name, userId)
        assert opened.modal, opened.said()
        return await submit(self.bot, opened.modal, userId, self.card, **answers)

    async def watch(self, times: int = 1):
        watcher = paymentWatcher(self.bot)
        for _ in range(times):
            await watcher.look_at([self.deal])


async def open_deal(bot, partner: int = RECEIVER, role: str = "sender", price: str = "20€", **answers) -> ticket:
    answers = {"item": "Logo for a server", "details": "PNG and SVG, 2 revisions", **answers}
    done = await submit(bot, startModal(), SENDER, partner=fakeMember(partner), role=role, price=price, **answers)
    assert "Your ticket is opened" in done.said(), done.said()
    return ticket(bot, bot.db.deals([ROLES])[-1].uid)


async def funded_deal(bot, coin: str = "USDT", network: str | None = "usdt@trx") -> ticket:
    t = await open_deal(bot)
    await t.press("Pick the coin", SENDER, [coin])
    if network:
        await t.press("Pick the network", RECEIVER, [network])
    await t.press("Confirm", SENDER)
    await t.press("Confirm", RECEIVER)
    t.api.ready[t.deal.address] = t.deal.due
    await t.watch()
    assert t.deal.state == FUNDED
    return t


async def test_whole_deal(bot):
    t = await open_deal(bot)
    assert {o.id for o in t.channel.overwrites if isinstance(o, discord.Object)} == {SENDER, RECEIVER}
    everyone = next(v for k, v in t.channel.overwrites.items() if k is bot.guild.default_role)
    assert everyone.view_channel is False
    assert t.card.find("Confirm")["disabled"] and "no deal yet" in t.card.text()

    await t.press("Pick the coin", SENDER, ["USDT"])
    assert t.card.find("Confirm")["disabled"]
    await t.press("Pick the network", RECEIVER, ["usdt@trx"])
    assert "22.23 USDT" in t.card.text()
    await t.press("Confirm", SENDER)
    assert "[1/2]" in t.card.text()
    assert "already confirmed" in (await t.press("Confirm", SENDER)).said()
    await t.press("Confirm", RECEIVER)

    assert t.deal.state == AWAITING and "# 22.23 USDT" in t.card.text() and t.deal.address in t.card.text()
    assert (await t.press("Copy Address", SENDER)).said() == t.deal.address
    assert (await t.press("Copy Amount", SENDER)).said() == "22.23"
    assert "Only the sender" in (await t.press("Copy Address", RECEIVER)).said()

    t.api.arriving[t.deal.address] = 10_000_000
    await t.watch()
    assert "# 12.23 USDT" in t.card.text() and (await t.press("Copy Amount", SENDER)).said() == "12.23"
    t.api.arriving[t.deal.address] = t.deal.due
    await t.watch()
    assert "don't deliver yet" in t.card.text() and not t.card.labels()
    t.api.ready[t.deal.address] = t.api.arriving.pop(t.deal.address)
    await t.watch()
    assert t.deal.state == FUNDED and "you can deliver now" in t.card.text()

    assert "Only the sender" in (await t.press("I got my item", RECEIVER)).said()
    assert "did not type" in (await t.form("I got my item", SENDER, answer="yes")).said()
    assert t.deal.state == FUNDED
    await t.form("I got my item", SENDER, answer="Release")
    assert t.deal.state == RELEASING

    assert "Only the person" in (await t.press("Enter my address", SENDER)).said()
    assert "not an address" in (await t.form("Enter my address", RECEIVER, wallet="nope")).said()
    preview = (await t.form("Enter my address", RECEIVER, wallet="wallet-receiver")).seen[-1]
    assert "wallet-receiver" in preview.text() and not t.api.paid
    send = next(i for i in preview.view.walk_children() if getattr(i, "label", None) == "Send it")
    click = fakeInteraction(bot, RECEIVER, preview)
    await send.callback(click)
    assert t.deal.state == SENDING
    again = fakeInteraction(bot, RECEIVER, preview)
    await send.callback(again)
    assert "already on its way" in again.said()
    await t.watch(2)
    assert t.deal.state == COMPLETED and [p[1] for p in t.api.paid] == ["wallet-receiver"]

    await t.form("Rate the other person", SENDER, stars="5", text="fast @everyone")
    assert "already rated" in (await t.form("Rate the other person", SENDER, stars="1", text="")).said()
    vouch = bot.channels[VOUCHES].messages
    assert len(vouch) == 1 and "★★★★★" in vouch[0].text() and "@everyone" not in vouch[0].text()
    assert bot.db.profile(GUILD, RECEIVER)["stars"] == 5
    second = await open_deal(bot)
    assert "1 deal with 1 person, 5.0★" in second.card.text()

    channel = t.channel.id
    await t.press("Close the ticket", RECEIVER)
    assert channel not in bot.channels
    log = " ".join(m.text() for m in bot.channels[LOGS].messages)
    assert "Ticket opened" in log and "Payment confirmed" in log and "Deal completed" in log and t.deal.txid[:16] in log


async def test_everybody_with_something_to_do_gets_a_ping(bot):
    t = await funded_deal(bot)
    await t.form("Dispute", SENDER, reason="empty @everyone")
    pings = [m for m in t.channel.messages if m.content]
    assert [("detected" in m.content, "locked" in m.content, "dispute" in m.content) for m in pings][-1] == (False, False, True)
    last = pings[-1].pings
    assert {u.id for u in last.users} == {SENDER, RECEIVER} and [r.id for r in last.roles] == [STAFF_ROLE] and not last.everyone
    assert "@everyone" not in t.card.text().replace("@\u200beveryone", "")


async def test_dispute_is_closed_by_the_staff(bot):
    t = await funded_deal(bot, "LTC", None)
    await t.form("Dispute", RECEIVER, reason="he does not answer")
    assert t.deal.state == DISPUTED
    assert "Unauthorized" in (await t.press("Refund the sender", STRANGER)).said()
    assert "Unauthorized" in (await t.press("Pay the receiver", RECEIVER)).said()
    await t.form("Refund the sender", STAFF, answer="decide")
    assert t.deal.state == REFUNDING
    preview = (await t.form("Enter my address", SENDER, wallet="wallet-sender")).seen[-1]
    await next(i for i in preview.view.walk_children() if getattr(i, "label", None) == "Send it").callback(fakeInteraction(bot, SENDER, preview))
    await t.watch(2)
    assert t.deal.state == REFUNDED and "The sender got the money back" in t.card.text()


async def test_a_network_that_needs_a_memo_warns(bot):
    t = await funded_deal(bot, "GRAM", None)
    await t.form("I got my item", SENDER, answer="release")
    form = (await t.press("Enter my address", RECEIVER)).modal.to_dict()
    assert "not an exchange" in form["components"][0]["description"]
    assert "not an exchange" in (await t.form("Enter my address", RECEIVER, wallet="wallet1")).said()


async def test_swap_then_old_button(bot):
    t = await open_deal(bot)
    await t.press("Pick the coin", SENDER, ["LTC"])
    old = t.card.find("Confirm")["custom_id"]
    await t.press("Swap roles", RECEIVER)
    assert t.deal.sender == RECEIVER
    t.card.find("Confirm")["custom_id"] = old
    assert "just changed" in (await t.press("Confirm", RECEIVER)).said()


async def test_cancel_and_rights(bot):
    t = await open_deal(bot)
    assert "Only the two people" in (await t.press("Cancel", STRANGER)).said()
    await t.press("Cancel", STAFF)
    assert t.deal.state == CANCELLED and "Nothing was paid" in t.card.text()
    assert "Only the two people" in (await t.press("Close the ticket", STRANGER)).said()


async def test_wrong_start(bot):
    for answers, message in (
        ({"partner": SENDER}, "yourself"), ({"price": "a lot"}, "can't read"), ({"item": "   "}, "what the deal is about")
    ):
        answers = {"partner": RECEIVER, "price": "5€", "item": "x", **answers}
        with pytest.raises(AssertionError, match=message):
            await open_deal(bot, **answers)
    robot = await submit(bot, startModal(), SENDER, partner=fakeMember(5, bot=True), role="sender", item="x", price="5€", details="")
    assert "with a bot" in robot.said()
    bot.db.set_guild(GUILD, "category", None)
    with pytest.raises(AssertionError, match="category of the tickets"):
        await open_deal(bot)
    assert not bot.db.deals([ROLES])            # a deal without ticket does not stay open


async def test_deleted_ticket_comes_back_when_there_is_money(bot):
    t = await funded_deal(bot)
    old = t.deal.channel
    await bot.channels[old].delete()
    await tickets.reopen_ticket(bot, bot.db.deal_of_channel(old))
    assert t.deal.channel != old and "you can deliver now" in t.card.text()
    waiting = await open_deal(bot)
    await bot.channels[waiting.deal.channel].delete()
    await paymentWatcher(bot).look_after_tickets()
    assert waiting.deal.state == CANCELLED


async def test_late_payment_opens_a_refund_ticket(bot):
    t = await open_deal(bot)
    await t.press("Pick the coin", SENDER, ["LTC"])
    for userId in (SENDER, RECEIVER):
        await t.press("Confirm", userId)
    await t.press("Cancel", SENDER)
    await t.press("Close the ticket", SENDER)
    t.api.ready[t.deal.address] = t.deal.due
    await t.watch()
    assert t.deal.state == REFUNDING and t.channel.name.startswith("refund-")
    assert "refund ticket is open" in bot.channels[LOGS].messages[-1].text()


async def test_reminder_after_a_day(bot):
    t = await funded_deal(bot)
    watcher = paymentWatcher(bot)
    await watcher.look_after_tickets()
    before = len(t.channel.messages)
    bot.db.sql.execute("UPDATE deals SET updated = ?", (int(time.time()) - 90_000,))
    await watcher.look_after_tickets()
    await watcher.look_after_tickets()
    assert len(t.channel.messages) == before + 1 and "still waiting" in t.channel.messages[-1].content


async def test_wrong_key_warns_the_staff_once(bot):
    t = await funded_deal(bot)
    await t.form("I got my item", SENDER, answer="release")
    preview = (await t.form("Enter my address", RECEIVER, wallet="wallet")).seen[-1]
    t.api.key = "wrong key"
    await next(i for i in preview.view.walk_children() if getattr(i, "label", None) == "Send it").callback(fakeInteraction(bot, RECEIVER, preview))
    watcher = paymentWatcher(bot)
    before = len(bot.channels[LOGS].messages)
    for _ in range(3):
        await watcher.look_at([t.deal])
    assert len(bot.channels[LOGS].messages) == before + 1 and "APIRONE_KEY" in bot.channels[LOGS].messages[-1].text()
    assert len(bot.private) == 1 and "APIRONE_KEY" in bot.private[0][1]        # the staff can't fix the key, the owner can


async def test_payout_never_confirmed_warns_the_staff(bot):
    t = await funded_deal(bot)
    await t.form("I got my item", SENDER, answer="release")
    preview = (await t.form("Enter my address", RECEIVER, wallet="wallet")).seen[-1]
    t.api.stuck = True
    await next(i for i in preview.view.walk_children() if getattr(i, "label", None) == "Send it").callback(fakeInteraction(bot, RECEIVER, preview))
    await t.watch(3)
    watcher = paymentWatcher(bot)
    before = len(bot.channels[LOGS].messages)
    await watcher.look_after_tickets()
    assert t.deal.state == SENDING and len(bot.channels[LOGS].messages) == before
    bot.db.sql.execute("UPDATE deals SET updated = ?", (int(time.time()) - 11_000,))
    await watcher.look_after_tickets()
    await watcher.look_after_tickets()
    assert len(bot.channels[LOGS].messages) == before + 1 and "not confirmed after 3 hours" in bot.channels[LOGS].messages[-1].text()


async def test_network_down_says_that_nothing_changed(bot):
    t = await open_deal(bot)
    bot.deals.api.down = True
    assert "does not answer" in (await t.press("Pick the coin", SENDER, ["LTC"])).said()


async def test_transcript_of_a_closed_ticket(bot, monkeypatch):
    monkeypatch.setattr(discord, "File", lambda source, filename: SimpleNamespace(filename=filename, source=source))
    for wanted in (False, True):
        bot.intents.message_content = wanted
        before = len(bot.channels[LOGS].messages)
        t = await open_deal(bot)
        t.channel.say(SENDER, "is it the last version?", "proof.png")
        t.channel.say(RECEIVER, "yes", "movie.mp4", size=10 ** 9)       # too big to be sent again
        channel = t.channel
        await t.press("Cancel", SENDER)
        await t.press("Close the ticket", SENDER)
        assert channel.id not in bot.channels
        saved = [m for m in bot.channels[LOGS].messages[before:] if m.files]
        assert [m.files for m in saved] == ([[f"{t.uid}.txt"], ["proof.png"]] if wanted else [])
    text = saved[0].file.source.read().decode()
    assert "[2026-12-25 14:30] user111: is it the last version? [proof.png]" in text
    assert "user222: yes [movie.mp4]" in text and f"Deal {t.uid}: Logo for a server" in text


async def test_card_is_drawn_again_after_a_discord_problem(bot):
    t = await open_deal(bot)
    normal, t.channel.__class__.get_partial_message = t.channel.__class__.get_partial_message, broken
    try:
        await t.press("Pick the coin", SENDER, ["LTC"])
    finally:
        t.channel.__class__.get_partial_message = normal
    assert t.card.find("Confirm")["disabled"] and t.deal.coin == "ltc"
    await paymentWatcher(bot).draw_again()
    assert "LTC" in t.card.text() and not t.card.find("Confirm").get("disabled") and not bot.stale


def broken(self, messageId: int):
    async def edit(**_) -> None:
        raise discord.HTTPException(SimpleNamespace(status=500, reason="down"), "down")
    return SimpleNamespace(edit=edit)


async def test_unexpected_error_is_told(bot, capsys):
    t = await open_deal(bot)
    bot.deals.choose = None
    assert "Something went wrong" in (await t.press("Pick the coin", SENDER, ["LTC"])).said()
    assert "TypeError" in capsys.readouterr().err


async def test_setup_screen(bot):
    interaction = fakeInteraction(bot, 1, (await open_deal(bot)).card)
    bot.db.set_guild(GUILD, "category", None)
    card = setupCard(bot, interaction)
    interaction.message.show(card, None)
    assert interaction.message.find("Send the panel here")["disabled"]
    choices = {i.placeholder: i for i in card.walk_children() if hasattr(i, "placeholder")}
    choices["📁 Category of the tickets"]._values = [SimpleNamespace(id=CATEGORY)]
    await choices["📁 Category of the tickets"].callback(interaction)
    assert not interaction.message.find("Send the panel here")["disabled"]
    bot.guild.rights = discord.Permissions(view_channel=True)
    card = setupCard(bot, interaction).to_components()
    text = " ".join(c["content"] for c in walk(card) if c["type"] == 10)
    assert "missing: Send Messages" in text and "will not ring" in text
    choices["🪙 Accepted coins"]._values = ["BTC", "USDT"]
    await choices["🪙 Accepted coins"].callback(fakeInteraction(bot, 1, interaction.message))
    assert bot.deals.symbols(GUILD) == ["BTC", "USDT"]
    assert "BTC USDT" in " ".join(i.content for i in panel_card(bot.deals, GUILD).walk_children() if hasattr(i, "content")).replace("  ", " ")


async def fill(bot, category, wanted: int = 50) -> None:
    while len(category.channels) < wanted:
        await category.create_text_channel("busy")


def later(bot, hours: float, *deals: ticket) -> None:
    """The last click in these tickets was some hours ago."""
    for t in deals:
        bot.db.sql.execute("UPDATE deals SET updated = ? WHERE uid = ?", (int(time.time() - hours * 3600), t.uid))


async def test_full_category_opens_the_next_one(bot):
    first = bot.guild.categories[0]
    await fill(bot, first, 48)
    opened = [bot.deals.open(GUILD, 1000 + n, 2000 + n, True, "x", "5€", "") for n in range(5)]
    await asyncio.gather(*(tickets.create_channel(bot, bot.guild, d, "mm") for d in opened))       # five people at the same second
    assert [(c.name, len(c.channels)) for c in bot.guild.categories] == [("tickets", 50), ("tickets 2", 3)]
    second = bot.guild.categories[1]
    assert second.rules[bot.guild.default_role].view_channel is False
    await fill(bot, second)
    t = await open_deal(bot)
    assert t.channel.category.name == "tickets 3"
    await first.channels[0].delete()
    assert (await open_deal(bot)).channel.category is first           # the room is used again


async def test_server_without_room(bot, monkeypatch):
    first = bot.guild.categories[0]
    await fill(bot, first)
    bot.guild.limit = len(bot.channels)
    with pytest.raises(AssertionError, match="500 channels"):
        await open_deal(bot)
    bot.guild.limit = 500
    bot.guild.me.guild_permissions = discord.Permissions(send_messages=True)
    with pytest.raises(AssertionError, match="missing permissions"):
        await open_deal(bot)
    setup = " ".join(c["content"] for c in walk(setupCard(bot, fakeInteraction(bot, 1)).to_components()) if c["type"] == 10)
    assert "Second category" in setup and "whole server" in setup
    await first.channels[0].delete()
    before = set(bot.channels)
    monkeypatch.setattr("tests.fakes.fakeChannel.send", refused)
    with pytest.raises(AssertionError, match="Try again"):
        await open_deal(bot)
    assert set(bot.channels) == before and not bot.db.deals([ROLES])           # no empty channel stays behind


async def refused(*_, **__) -> None:
    raise discord.HTTPException(SimpleNamespace(status=500, reason="down"), "down")


async def test_finished_tickets_close_alone(bot, monkeypatch):
    watcher = paymentWatcher(bot)
    cancelled, held, byHand = await open_deal(bot), await funded_deal(bot), await open_deal(bot)
    await cancelled.press("Cancel", SENDER)
    await byHand.press("Cancel", SENDER)
    assert "closes after 24 hours without a message" in cancelled.card.text()
    channel, kept = cancelled.channel, held.channel
    later(bot, 23, cancelled, held, byHand)
    await watcher.close_old_tickets()
    assert channel.id in bot.channels
    await byHand.channel.delete()
    later(bot, 25, cancelled, held)
    channel.last_message_id = discord.utils.time_snowflake(discord.utils.utcnow())
    await watcher.close_old_tickets()
    assert channel.id in bot.channels           # they still talk
    assert byHand.deal.channel == 0
    channel.last_message_id = None
    monkeypatch.setitem(load_json(), "close_after", 0)
    await watcher.close_old_tickets()
    assert channel.id in bot.channels and "closes after" not in tickets._build(bot, cancelled.deal).to_components().__str__()
    monkeypatch.setitem(load_json(), "close_after", 24)
    await watcher.close_old_tickets()
    assert channel.id not in bot.channels and cancelled.deal.channel == 0
    assert kept.id in bot.channels and held.deal.state == FUNDED              # a ticket with money never closes alone
    assert not bot.db.tickets([CANCELLED])


async def test_deal_that_nobody_confirms_is_cancelled(bot):
    t = await open_deal(bot)
    await t.press("Pick the coin", SENDER, ["LTC"])
    later(bot, 25, t)
    await paymentWatcher(bot).close_old_tickets()
    assert t.deal.state == CANCELLED and "Nothing was paid" in t.card.text()
    assert "nobody confirmed" in t.channel.messages[-1].content and "nobody confirmed" in bot.channels[LOGS].messages[-1].text()
    later(bot, 25, t)
    await paymentWatcher(bot).close_old_tickets()
    assert t.deal.channel == 0


async def test_ticket_stays_when_its_transcript_is_not_saved(bot, monkeypatch):
    monkeypatch.setattr(discord, "File", lambda source, filename: SimpleNamespace(filename=filename, source=source))
    bot.intents.message_content = True
    t = await open_deal(bot)
    channel = t.channel
    await t.press("Cancel", SENDER)
    later(bot, 25, t)
    logs = bot.channels[LOGS]
    logs.send = refused
    await paymentWatcher(bot).close_old_tickets()
    assert channel.id in bot.channels
    del logs.send
    await paymentWatcher(bot).close_old_tickets()
    assert channel.id not in bot.channels and logs.messages[-1].files == [f"{t.uid}.txt"]


async def test_late_payment_during_the_transcript_keeps_the_ticket(bot, monkeypatch):
    t = await open_deal(bot)
    channel = t.channel
    await t.press("Cancel", SENDER)

    async def paid_meanwhile(*_) -> bool:
        return bot.db.move(t.uid, [CANCELLED], state=REFUNDING)
    monkeypatch.setattr(tickets, "save_transcript", paid_meanwhile)
    await tickets.close_ticket(bot, t.deal, channel)
    assert channel.id in bot.channels and t.deal.channel == channel.id


async def test_the_owner_hears_about_a_server_that_removed_the_bot(bot, capsys):
    deal = bot.deals.open(GUILD, SENDER, RECEIVER, True, "Logo", "20€", "")
    bot.guild.name = "**Pixel** Market"
    await serverEvents(bot).on_guild_remove(bot.guild)
    assert not bot.private          # nothing was paid, there is nothing to do
    bot.db.move(deal.uid, [ROLES], state=FUNDED, coin="usdt@trx", address="usdt@trx-9", received=22_230_000)
    await serverEvents(bot).on_guild_remove(bot.guild)
    [(userId, text)] = bot.private
    assert userId == 1 and deal.uid in text and "22.23 USDT" in text and str(SENDER) in text and "\\*\\*Pixel" in text


async def test_an_owner_who_refuses_private_messages(bot, monkeypatch, capsys):
    async def fetch_user(_):
        async def send(_):
            raise discord.Forbidden(SimpleNamespace(status=403, reason="closed"), "closed")
        return SimpleNamespace(send=send)
    monkeypatch.setattr(bot, "fetch_user", fetch_user)
    await alert_owners(bot, "A payout is waiting")
    assert "I can't write to 1" in capsys.readouterr().out


@pytest.fixture
def alone(bot, monkeypatch):
    """The demo mode, where the bot can be the other person. Each call of `alone` lets it play once."""
    demo = {**load_json(), "mode": "demo"}
    for module in ("views.dealView.startModal", "events.payments.practicePartner", "functions.functions"):
        monkeypatch.setattr(f"{module}.load_json", lambda: demo)
    monkeypatch.setattr(practice, "PAUSE", 0)
    monkeypatch.setattr(practice, "DECIDE", 0)
    monkeypatch.setattr("core.demo.SEEN", 0)
    monkeypatch.setattr("core.demo.CONFIRMED", 0)
    bot.deals.api = demoApirone(bot.db)
    partner = practice.practicePartner(bot)
    return partner.practice.coro.__get__(partner)


async def practice_deal(bot, alone, role: str) -> ticket:
    robot = fakeMember(bot.user.id, bot=True)
    opened = await submit(bot, startModal(), SENDER, partner=robot, role=role, item="Logo", price="20€", details="")
    assert "Your ticket is opened" in opened.said(), opened.said()
    t = ticket(bot, bot.db.deals([ROLES])[-1].uid)
    # One rule per person, or Discord would take away the rights of the bot in its own ticket
    assert sorted(getattr(who, "id", 0) for who in t.channel.overwrites) == sorted({GUILD, bot.guild.me.id, SENDER, STAFF_ROLE})
    await alone()
    assert t.deal.state == ROLES and not (t.deal.senderOk or t.deal.receiverOk), "it waits for the person"
    await t.press("Pick the coin", SENDER, ["LTC"])
    await t.press("Confirm", SENDER)
    await alone()
    assert t.deal.state == AWAITING
    await t.watch()
    return t


async def test_a_deal_with_the_bot_itself(bot, alone):
    t = await practice_deal(bot, alone, "sender")
    await alone()
    assert t.deal.state == FUNDED           # only the person can say that the item arrived
    await t.form("I got my item", SENDER, answer="release")
    await alone()
    await t.watch(3)
    assert t.deal.state == COMPLETED and t.deal.payoutTo == "receiver"


async def test_the_bot_can_also_be_the_sender(bot, alone):
    t = await practice_deal(bot, alone, "receiver")
    await alone()
    assert t.deal.state == RELEASING
    await alone()
    assert t.deal.state == RELEASING        # the address is for the person who gets paid


async def test_a_dispute_alone(bot, alone):
    t = await practice_deal(bot, alone, "sender")
    await t.form("Dispute", SENDER, reason="Nothing arrived")
    await alone()
    assert t.deal.state == REFUNDING and bot.deals.payee(t.deal) == SENDER


async def test_nobody_practices_with_real_money(bot, monkeypatch):
    robot = await submit(bot, startModal(), SENDER, partner=fakeMember(bot.user.id, bot=True), role="sender", item="x", price="5€", details="")
    assert "with a bot" in robot.said() and not bot.db.deals([ROLES])
    partner = practice.practicePartner(bot)
    await partner.cog_load()
    assert not partner.practice.is_running()
