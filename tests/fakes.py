"""A small Apirone and a small Discord, both in memory."""
import asyncio
import itertools
import json
from collections import defaultdict
from dataclasses import replace
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, unquote, urlsplit

import aiohttp
import discord
from discord.components import _component_factory
from discord.ui import LayoutView

from core._colors import Colors
from core.apirone import apirone
from core.coins import COINS
from core.database import database
from core.deals import dealManager
from core.persistent import PERSISTENT_ITEMS
from core.prices import priceBook
from web.discordLogin import discordLogin

SENDER, RECEIVER, STAFF, STRANGER, ADMIN = 111, 222, 333, 444, 555
GUILD, CATEGORY, LOGS, VOUCHES, STAFF_ROLE = 1000, 2000, 3000, 4000, 5000
CONFIG = {"payment_timeout": 60, "max_deal": 1000}
USD = {
    "btc": 50000, "ltc": 40, "eth": 1500, "sol": 60, "usdt": 1, "usdc": 1, "bnb": 460, "trx": 0.28, "gram": 0.74, "doge": 0.05, "bch": 185
}


class fakeApirone(apirone):
    """The real client. Only the server is fake: a few dicts, and its bad moods."""

    def __init__(self) -> None:
        super().__init__("apr-test", "good key")
        self.pace = 0
        self.arriving: Dict[str, int] = {}      # address: units that are not confirmed
        self.ready: Dict[str, int] = {}         # address: units that can be spent
        self.payments: List[Dict[str, Any]] = []
        self.plans = {c.key: "fixed" for c in COINS["main"]}
        self.asked: List[str] = []
        self.down = False                       # does not answer
        self.lost = False                       # does the next payout, but its answer is lost
        self.stuck = False                      # the network does not confirm
        self.refuse = False                     # the network cancels the payout, the money comes back

    @property
    def paid(self) -> List[tuple]:
        return [(p["source"], p["destinations"][0]["address"], p["destinations"][0]["amount"]) for p in self.payments if p["is_confirmed"]]

    async def _send(self, method: str, path: str, body: Any) -> tuple:
        self.asked.append(f"{method} {path}")
        if self.down:
            raise aiohttp.ClientConnectionError("down")
        url = urlsplit(path)
        status, answer = self._answer(method, url.path, dict(parse_qsl(url.query)), json.loads(json.dumps(body)))
        if self.lost and path.endswith("/transfer"):
            self.lost = False
            raise asyncio.TimeoutError
        return status, json.dumps(answer)

    def _answer(self, method: str, path: str, query: Dict[str, str], body: Any) -> tuple:
        account = "/accounts/apr-test"
        match method, path.removeprefix(account).strip("/").split("/"):
            case "GET", ["ticker"]:
                keys = query["currency"].split(",")
                if len(keys) > 1:
                    if query.get("fiat") not in ("usd", "eur", "gbp"):
                        return 400, {"message": "Invalid fiat."}
                    return 200, {key: {"usd": USD[key.partition("@")[0]]} for key in keys}
                usd = USD[query["currency"].partition("@")[0]]
                return 200, {fiat: round(usd * rate, 9) for fiat, rate in {"usd": 1, "eur": 0.9, "gbp": 0.8, "jpy": 150}.items()}
            case "POST", ["accounts"]:
                return 200, {"account": "apr-new", "transfer-key": "new key 1234"}
            case "GET", [""]:
                return 200, {"account": "apr-test", "info": [{"currency": c, "processing-fee-policy": p} for c, p in self.plans.items()]}
            case "PATCH", [""]:
                if body["transfer-key"] != "good key":
                    return 401, {"message": "Wrong transfer key."}
                network = {"gram": "ton"}.get(body["currency"], body["currency"])
                for coin in self.plans:
                    if coin == body["currency"] or coin.endswith(f"@{network}"):
                        self.plans[coin] = body["processing-fee-policy"]
                return 200, {}
            case "GET", ["balance"]:
                held = {c: 0 for c in self.plans}
                for address, units in self.ready.items():
                    held[address.partition("-")[0]] += units
                return 200, {"balance": [{"currency": c, "available": u, "total": u} for c, u in held.items()]}
            case "POST", ["addresses"]:
                address = f"{body['currency']}-{len(self.ready) + 1}"
                self.ready[address] = 0
                return 200, {"address": address}
            case "GET", ["addresses", address, "balance"]:
                address = unquote(address)
                assert address.startswith(query["currency"] + "-"), "the balance of another coin"
                ready = self.ready[address]
                return 200, {"available": ready, "total": ready + self.arriving.get(address, 0)}
            case "GET", ["transfer"]:
                target, _, units = query["destinations"].rpartition(":")
                return self._leaves(query["currency"], query["addresses"], target, int(units), query["subtract-fee-from-amount"] == "true")
            case "POST", ["transfer"]:
                if body["transfer-key"] != "good key":
                    return 401, {"message": "Wrong transfer key."}
                (source,), (target,) = body["addresses"], body["destinations"]
                status, answer = self._leaves(
                    body["currency"], source, target["address"], int(target["amount"]), body["subtract-fee-from-amount"]
                )
                if status == 200:
                    self.ready[source] -= int(target["amount"])
                    answer.update(id=f"id{len(self.payments)}", txs=[f"tx{len(self.payments)}"], is_confirmed=False, status=None, source=source)
                    self.payments.append(answer)
                return status, answer
            case "GET", ["history"]:
                address = query["q"].removeprefix("address:").removesuffix(",item-type:payment")
                return 200, {"items": [p for p in reversed(self.payments) if p["source"] == address]}
            case "GET", ["history", payment]:
                payment = next(p for p in self.payments if p["id"] == payment)
                if self.refuse and not payment["is_confirmed"] and payment["status"] is None:
                    payment["status"] = "failed"
                    self.ready[payment["source"]] += payment["total"]
                elif payment["status"] is None and not self.stuck:
                    payment.update(is_confirmed=True, status="success")
                return 200, payment
        raise AssertionError(f"this route does not exist: {method} {path}")

    def _leaves(self, currency: str, source: str, target: str, units: int, fromAmount: bool) -> tuple:
        assert source.startswith(currency + "-") and fromAmount
        if units > self.ready[source]:
            return 400, {"message": "Not enough funds."}
        if not target.startswith("wallet") and target not in self.ready:
            return 400, {"message": f"Destination address '{target}' is not valid."}
        network, commission = 25, units // 100
        return 200, {
            "destinations": [{"address": target, "amount": units - commission - network}, {"address": "theirs", "amount": commission}],
            "total": units, "fee": {"processing": {"address": "theirs", "amount": commission}, "network": {"amount": network}}
        }


def make_deals(path: str = ":memory:") -> dealManager:
    """The real engine on the fake server. Its addresses are short words: the real ones are in test_apirone.py."""
    api = fakeApirone()
    coins = [replace(c, network=replace(c.network, pattern="[a-z0-9@-]+")) for c in COINS["main"]]
    return dealManager(database(path), api, coins, priceBook(api, coins), CONFIG)


# --------------------------------------------------------------------------- Discord
def walk(components: List[Dict[str, Any]]):
    for component in components:
        yield component
        yield from walk(component.get("components", []))
        yield from walk([component["component"]] if "component" in component else [])


class fakeMessage:
    ids = itertools.count(9000)

    def __init__(self, channel, content: Optional[str], view, files) -> None:
        self.id = next(self.ids)
        self.channel, self.content, self.deleted = channel, content, False
        self.author, self.created_at, self.attachments = SimpleNamespace(id=999, name="MiddleMan"), datetime(2026, 12, 25, 14, 30), []
        self.flags = SimpleNamespace(components_v2=view is not None)
        self.show(view, files)

    def show(self, view, files) -> None:
        self.payload = view.to_components() if view else []
        self.files = [f.filename for f in files or []]

    @property
    def components(self):
        return [_component_factory(c) for c in self.payload]

    clean_content = property(lambda self: self.content)

    def text(self) -> str:
        return "\n".join(c["content"] for c in walk(self.payload) if c["type"] == 10) if self.payload else self.content or ""

    def labels(self) -> List[str]:
        return [c.get("label") or c.get("placeholder") for c in walk(self.payload) if c["type"] in (2, 3)]

    def find(self, name: str) -> Dict[str, Any]:
        """A button by its label or a menu by its placeholder, like somebody who looks at the screen."""
        found = [c for c in walk(self.payload) if c["type"] in (2, 3) and name in (c.get("label") or c.get("placeholder") or "")]
        assert len(found) == 1, f"{name!r} is there {len(found)} times in {self.labels()}"
        return found[0]


class fakeChannel(discord.abc.Messageable):
    ids = itertools.count(7000)

    def __init__(self, guild, name: str, overwrites=None, channelId: Optional[int] = None) -> None:
        self.id = channelId or next(self.ids)
        self.guild, self.name, self.overwrites, self.type = guild, name, overwrites or {}, discord.ChannelType.text
        self.messages: List[fakeMessage] = []
        self.last_message_id: Optional[int] = None
        self.category: Any = None
        self.mention = f"<#{self.id}>"

    async def send(self, content=None, *, view=None, files=None, file=None, allowed_mentions=None) -> fakeMessage:
        message = fakeMessage(self, content, view, [file] if file else files)
        message.pings, message.file = allowed_mentions, file
        self.messages.append(message)
        return message

    def say(self, userId: int, content: str, *files: str, size: int = 1000) -> None:
        """A message of a member, with these files."""
        message = fakeMessage(self, content, None, None)
        message.author = fakeMember(userId)
        message.attachments = [SimpleNamespace(filename=name, size=size, to_file=lambda name=name: self._file(name)) for name in files]
        self.messages.append(message)

    async def _file(self, name: str) -> SimpleNamespace:
        return SimpleNamespace(filename=name)

    async def history(self, *, limit, oldest_first: bool):
        assert limit is None and oldest_first
        for message in self.messages:
            yield message

    def get_partial_message(self, messageId: int):
        message = next((m for m in self.messages if m.id == messageId and not m.deleted), None)

        async def edit(*, view, attachments) -> None:
            if message is None:
                raise discord.NotFound(SimpleNamespace(status=404, reason="gone"), "gone")
            message.show(view, attachments)
        return SimpleNamespace(edit=edit)

    async def delete(self, reason: Optional[str] = None) -> None:
        self.guild.bot.channels.pop(self.id)


def discord_error(status: int, code: int) -> discord.HTTPException:
    kind = discord.Forbidden if status == 403 else discord.HTTPException
    return kind(SimpleNamespace(status=status, reason="refused"), {"code": code, "message": "refused"})


class fakeCategory(discord.CategoryChannel):
    ids = itertools.count(6000)

    def __init__(self, guild, name: str = "tickets", channelId: Optional[int] = None, overwrites=None) -> None:
        self.id, self.name, self.guild, self.position = channelId or next(self.ids), name, guild, 3
        self.rules = overwrites

    channels = property(lambda self: [c for c in self.guild.bot.channels.values() if getattr(c, "category", None) is self])

    async def create_text_channel(self, name: str, *, overwrites=None, reason=None) -> fakeChannel:
        await asyncio.sleep(0)
        if len(self.channels) >= 50:
            raise discord_error(400, 50035)
        self.guild.check_room()
        channel = fakeChannel(self.guild, name, overwrites)
        channel.category = self
        self.guild.bot.channels[channel.id] = channel
        return channel

    def permissions_for(self, who) -> discord.Permissions:
        return self.guild.rights


class fakeRole:
    def __init__(self, roleId: int, permissions: Optional[discord.Permissions] = None, name: str = "role", managed: bool = False) -> None:
        self.id, self.guild_permissions, self.mentionable, self.name, self.managed = roleId, permissions, False, name, managed


class fakeMember(discord.Member):
    def __init__(self, userId: int, roles: tuple = (), bot: bool = False) -> None:
        self._user = SimpleNamespace(id=userId, name=f"user{userId}", bot=bot)
        self.fakeRoles = [fakeRole(r) for r in roles]

    id = property(lambda self: self._user.id)
    name = property(lambda self: self._user.name)
    bot = property(lambda self: self._user.bot)
    mention = property(lambda self: f"<@{self._user.id}>")
    roles = property(lambda self: self.fakeRoles)
    __hash__ = object.__hash__


class fakeBot:
    def __init__(self, deals: dealManager) -> None:
        self.deals, self.db, self.C, self.buyers, self.stale = deals, deals.db, Colors(), {1}, set()
        self.site, self.admins, self.private = None, {ADMIN}, []
        self.user = SimpleNamespace(id=999, name="MiddleMan")
        self.intents = SimpleNamespace(message_content=False)
        self.channels: Dict[int, Any] = {}
        self.role = fakeRole(STAFF_ROLE, name="Staff")
        self.guild = SimpleNamespace(
            id=GUILD, name="Pixel Market", icon=None, bot=self, default_role=fakeRole(GUILD, name="@everyone"),
            fetch_member=self._member, me=fakeRole(999, discord.Permissions.all()), unavailable=False,
            filesize_limit=10 * 1024 * 1024,
            rights=discord.Permissions.all(), get_channel=self.channels.get, get_role=lambda i: self.role if i == STAFF_ROLE else None
        )
        self.guild.create_category, self.guild.check_room, self.guild.limit = self._create_category, self._check_room, 500
        self.opening: Dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.channels[CATEGORY] = fakeCategory(self.guild, channelId=CATEGORY)
        self.guild.categories = [self.channels[CATEGORY]]
        for channelId, name in ((LOGS, "logs"), (VOUCHES, "vouches")):
            self.channels[channelId] = fakeChannel(self.guild, name, channelId=channelId)
        self.guild.channels = self.channels.values()
        self.guild.roles = [self.guild.default_role, fakeRole(5001, name="Member"), self.role, fakeRole(5002, name="Another bot", managed=True)]
        for key, value in {"category": CATEGORY, "logs": LOGS, "vouches": VOUCHES, "staff": STAFF_ROLE}.items():
            self.db.set_guild(GUILD, key, value)

    async def _member(self, userId: int) -> SimpleNamespace:
        if userId == STRANGER:
            raise discord.NotFound(SimpleNamespace(status=404, reason="gone"), "gone")
        return SimpleNamespace(guild_permissions=discord.Permissions(manage_guild=userId in self.admins))

    async def fetch_user(self, userId: int) -> SimpleNamespace:
        async def send(text: str) -> None:
            self.private.append((userId, text))
        return SimpleNamespace(send=send)

    def get_user(self, userId: int) -> None:
        return None

    def is_ready(self) -> bool:
        return True

    def _check_room(self) -> None:
        if len(self.channels) >= self.guild.limit:
            raise discord_error(400, 30013)

    async def _create_category(self, name: str, *, overwrites, position: int, reason: str) -> fakeCategory:
        await asyncio.sleep(0)
        self._check_room()
        if not self.guild.me.guild_permissions.manage_channels:
            raise discord_error(403, 50013)
        category = fakeCategory(self.guild, name, overwrites=overwrites)
        self.channels[category.id] = category
        self.guild.categories.append(category)
        return category

    def get_channel(self, channelId: int):
        return self.channels.get(channelId)

    def get_guild(self, guildId: int):
        return self.guild if guildId == GUILD else None

    def is_closed(self) -> bool:
        return False


class fakeInteraction:
    """What a click gives. `seen` is every private answer, `modal` the form that was opened."""

    def __init__(self, bot: fakeBot, userId: int, message: Optional[fakeMessage] = None) -> None:
        self.client, self.guild, self.guild_id, self.message = bot, bot.guild, GUILD, message
        self.user = fakeMember(userId, (STAFF_ROLE,) if userId == STAFF else ())
        self.permissions = discord.Permissions(manage_guild=userId in getattr(bot, "admins", ()))
        self.channel = message.channel if message else None
        self.seen: List[fakeMessage] = []
        self.modal = None
        self.done = False
        self.response = SimpleNamespace(
            is_done=lambda: self.done, defer=self._defer, send_message=self._answer, send_modal=self._modal, edit_message=self._edit
        )
        self.followup = SimpleNamespace(send=self._followup)

    def _use(self) -> None:
        assert not self.done, "an interaction can only be answered once"
        self.done = True

    async def _defer(self, *, ephemeral: bool = False, thinking: bool = False) -> None:
        self._use()

    async def _answer(self, content=None, *, view=None, ephemeral: bool = False) -> None:
        self._use()
        self.seen.append(fakeMessage(self.channel, content, view, None))

    async def _followup(self, content=None, *, view=None, ephemeral: bool = False) -> None:
        assert self.done, "a followup needs an answer first"
        message = fakeMessage(self.channel, content, view, None)
        message.view = view
        self.seen.append(message)

    async def _modal(self, modal) -> None:
        self._use()
        self.modal = modal

    async def _edit(self, *, view) -> None:
        self._use()
        self.message.show(view, None)

    async def edit_original_response(self, *, view) -> None:
        self.message.show(view, None)

    def said(self) -> str:
        return "\n".join(m.text() for m in self.seen)


async def press(bot: fakeBot, message: fakeMessage, name: str, userId: int, values: Optional[List[str]] = None) -> fakeInteraction:
    """A click on a button or a choice in a menu, sent through the persistent items like after a restart of the bot."""
    component = message.find(name)
    assert not component.get("disabled"), f"{name!r} can't be clicked"
    if values:
        assert set(values) <= {o["value"] for o in component["options"]}
    interaction = fakeInteraction(bot, userId, message)
    matches = [(c, m) for c in PERSISTENT_ITEMS if (m := c.__discord_ui_compiled_template__.fullmatch(component["custom_id"]))]
    assert len(matches) == 1, f"{component['custom_id']} is read by {matches}"
    factory, match = matches[0]
    view = LayoutView.from_message(message, timeout=None)
    base = next(i for i in view.walk_children() if getattr(i, "custom_id", None) == component["custom_id"])
    item = await factory.from_custom_id(interaction, base, match)
    item._refresh_state(interaction, {"values": values or [], "custom_id": component["custom_id"]})
    await item.callback(interaction)
    return interaction


async def submit(bot: fakeBot, modal, userId: int, message: Optional[fakeMessage] = None, **answers) -> fakeInteraction:
    """Fills a form. The answers are named like the attributes of the modal."""
    interaction = fakeInteraction(bot, userId, message)
    for name, answer in answers.items():
        item = getattr(modal, name)
        assert item in list(modal.walk_children()), f"{name} is not in the form"
        if isinstance(answer, discord.Member):
            item._values = [answer]
        else:
            item._handle_submit(interaction, {"value": answer, "values": [answer], "custom_id": item.custom_id}, {})
    await modal.on_submit(interaction)
    return interaction


class fakeLogin(discordLogin):
    """Discord says yes to everybody. The code is the id of the person."""

    def __init__(self) -> None:
        super().__init__(1, "secret", "http://localhost/callback")
        self.added: Optional[int] = None

    def link(self, state: str, invite: bool = False, guild: Optional[int] = None) -> str:
        self.asked = super().link(state, invite, guild)
        return f"/callback?code={ADMIN}&state={state}"

    async def who(self, code: str):
        servers = [{"id": str(GUILD), "name": "Pixel Market", "icon": None}, {"id": "1001", "name": "Night Traders", "icon": None}]
        return {"user": int(code), "name": f"user{code}", "avatar": None, "servers": servers}, self.added
