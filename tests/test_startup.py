"""The real bot, started without Discord: files, commands and rights."""
import re
from types import SimpleNamespace

import discord
import pytest
from discord import app_commands

import main
from core.deals import CANCELLED, FUNDED
from core.errors import chainError
from functions import functions as helpers
from tests.fakes import ADMIN, GUILD, RECEIVER, SENDER, STAFF, STRANGER, fakeApirone, fakeBot, fakeInteraction, fakeMember
from views.dealView.startModal import startModal

BUYER = 1


@pytest.fixture
async def bot(monkeypatch, tmp_path):
    config = {**helpers.CONFIG_DEFAULTS, "buyer": [BUYER]}
    monkeypatch.setattr(main, "load_json", lambda: config)
    monkeypatch.setenv("APIRONE_ACCOUNT", "apr-test")
    monkeypatch.setenv("APIRONE_KEY", "good key")
    monkeypatch.setattr(main, "apirone", lambda account, key: fakeApirone())
    monkeypatch.setattr(main, "database", lambda path: main_database(tmp_path / path))
    bot = main.MyBot()

    async def application_info():
        return SimpleNamespace(team=None, owner=SimpleNamespace(id=77))

    async def nothing(*_, **__):
        return []
    bot.application_info = application_info
    bot.tree.sync = nothing
    monkeypatch.setattr(main, "load_emojis", nothing)
    monkeypatch.setattr("discord.ext.tasks.Loop.start", lambda *_: None)       # the loops wait for a real connection
    await bot.setup_hook()
    # The deals and the commands are the real ones, the server around them is a fake one
    world = fakeBot(bot.deals)
    bot.get_channel, bot.get_guild, bot.guild = world.get_channel, world.get_guild, world.guild
    world.guild.bot = bot
    bot.channels, bot.admins = world.channels, world.admins
    yield bot
    await bot.close()


def main_database(path):
    from core.database import database
    return database(str(path))


async def run(bot, name: str, userId: int, **options) -> fakeInteraction:
    group, _, child = name.partition(" ")
    command = bot.tree.get_command(group)
    command = command.get_command(child) if child else command
    interaction = fakeInteraction(bot, userId)
    await command.callback(command.binding, interaction, **options)
    return interaction


async def test_everything_is_loaded(bot):
    names = {c.qualified_name for c in bot.tree.walk_commands() if isinstance(c, app_commands.Command)}
    assert names == {
        "coins", "deal info", "deal list", "deal new", "help", "ping", "profile", "setup", "wallet",
        "whitelist add", "whitelist list", "whitelist remove"
    }
    assert bot.tree.get_command("Start a deal", type=discord.AppCommandType.user)
    assert bot.buyers == {BUYER, 77}
    assert not (bot.intents.members or bot.intents.message_content or bot.intents.presences)
    for command in bot.tree.get_commands():
        command.to_dict(bot.tree)
    text = (await run(bot, "help", STRANGER)).said()
    assert all(f"/{name}" in text for name in names)


@pytest.mark.parametrize("name, options, allowed", [
    ("setup", {}, {BUYER, ADMIN}), ("wallet", {}, {BUYER}),         # the wallet is the one of every server together
    ("deal list", {}, {BUYER, ADMIN, STAFF}), ("deal info", {"uid": "abcd-1234-efgh"}, {BUYER, ADMIN, STAFF}),
    ("whitelist list", {}, {BUYER, ADMIN}), ("whitelist add", {"member": fakeMember(RECEIVER)}, {BUYER, ADMIN}),
    ("whitelist remove", {"user": fakeMember(RECEIVER)}, {BUYER, ADMIN})
])
async def test_who_can_use_what(bot, name, options, allowed):
    for userId in (BUYER, ADMIN, STAFF, SENDER, STRANGER):
        said = (await run(bot, name, userId, **options)).said()
        assert ("Unauthorized" in said) != (userId in allowed), f"{name} for {userId}: {said}"


async def test_whitelist(bot):
    member = fakeMember(RECEIVER)
    assert "successfully added" in (await run(bot, "whitelist add", BUYER, member=member)).said()
    assert "already in" in (await run(bot, "whitelist add", BUYER, member=member)).said()
    assert str(RECEIVER) in (await run(bot, "whitelist list", BUYER)).said()
    assert "Setup" in (await run(bot, "setup", RECEIVER)).said()
    assert "successfully removed" in (await run(bot, "whitelist remove", BUYER, user=member)).said()
    assert "Unauthorized" in (await run(bot, "setup", RECEIVER)).said()


async def test_website_starts_only_with_an_address(bot, monkeypatch):
    assert bot.site is None
    started = []

    async def start(self, host, port):
        started.append((self.url, host, port))
    monkeypatch.setattr(main.website, "start", start)
    monkeypatch.setattr(main, "commandsLoader", lambda _: SimpleNamespace(load_commands=lambda: count()))
    monkeypatch.setattr(main, "eventsLoader", lambda _: SimpleNamespace(load_events=lambda: count()))

    async def count():
        return 0
    monkeypatch.setenv("SITE_URL", "https://example.com")
    with pytest.raises(ValueError, match="DISCORD_CLIENT_SECRET"):
        await bot.setup_hook()
    monkeypatch.setenv("DISCORD_CLIENT_SECRET", "secret")
    monkeypatch.setenv("SITE_HOST", "0.0.0.0")
    await bot.setup_hook()
    assert started == [("https://example.com", "0.0.0.0", 8080)]


async def test_deal_commands(bot):
    interaction = await run(bot, "deal new", SENDER, member=fakeMember(RECEIVER))
    assert isinstance(interaction.modal, startModal) and interaction.modal.partner.default_values[0].id == RECEIVER
    assert "No open deal" in (await run(bot, "deal list", STAFF)).said()
    deal = bot.deals.open(GUILD, SENDER, RECEIVER, True, "Logo", "20€", "")
    bot.db.move(deal.uid, ["roles"], state=FUNDED, coin="usdt@trx", address="usdt@trx-9", due=22_230_000, received=22_230_000, usd=22.2)
    listed = (await run(bot, "deal list", STAFF)).said()
    assert deal.uid in listed and "22.23 USDT" in listed
    info = (await run(bot, "deal info", STAFF, uid=deal.uid.upper())).said()
    assert "usdt@trx-9" in info and "Tron" in info
    assert "can't find" in (await run(bot, "deal info", STAFF, uid="nope")).said()
    bot.api.ready["usdt@trx-9"] = 30_000_000        # somebody sent too much
    held = (await run(bot, "wallet", BUYER)).said()
    assert "`30 USDT` on Tron" in held and "22.23 USDT in open deals" in held and "BTC" not in held
    bot.db.move(deal.uid, [FUNDED], state=CANCELLED)


async def test_public_commands(bot):
    assert "nobody" not in (await run(bot, "profile", STRANGER)).said()
    coins = (await run(bot, "coins", STRANGER)).said()
    assert "**USDT**" in coins and "Tron" in coins
    bot._connection._get_websocket = lambda *_: None
    assert "pong" in (await run_ping(bot)).said()


async def run_ping(bot) -> fakeInteraction:
    bot.ws = SimpleNamespace(latency=0.042)
    try:
        return await run(bot, "ping", STRANGER)
    finally:
        bot.ws = None


@pytest.mark.parametrize("values, problem", [
    ({"mode": "mainnet"}, "mode"), ({"color": "green"}, "color"), ({"max_deal": "a lot"}, "max_deal"),
    ({"payment_timeout": None}, "payment_timeout"), ({"close_after": "one day"}, "close_after"),
    ({"buyer": ["scarlxrd"]}, "buyer"), ({"support": "javascript:alert(1)"}, "support"), ({"support": "discord.gg/x"}, "support")
])
def test_mistakes_in_the_config_are_explained(values, problem):
    with pytest.raises(ValueError, match=problem):
        helpers.check_config({**helpers.CONFIG_DEFAULTS, **values})


def test_demo_without_touching_the_config(monkeypatch):
    helpers.load_json.cache_clear()
    monkeypatch.setattr("sys.argv", ["main.py", "demo"])
    try:
        assert helpers.load_json()["mode"] == "demo"
    finally:
        helpers.load_json.cache_clear()


def test_config_of_the_first_version_is_understood():
    """It had one buyer, as a text or null, and a color with or without the #."""
    config = helpers.check_config({**helpers.CONFIG_DEFAULTS, "buyer": "123456789012345678", "color": "#ff0000"})
    assert config["buyer"] == [123456789012345678] and config["color"] == "FF0000"
    assert helpers.check_config({**helpers.CONFIG_DEFAULTS, "buyer": None})["buyer"] == []


@pytest.mark.parametrize("text", [
    "[a](b) [Pay here](https://evil.test)", "https://evil.test **bold** `code`", "<@123456789012345678> @everyone <#1> </pay:1>",
    "a\n# Payment received",
    "||secret|| ~~no~~ __x__", "Logo \u202egnihton rof\u2066", "\\[x](https://evil.test)", "```\nx```", "<t:1:R> <https://evil.test>"
])
def test_text_of_a_member_stays_text(text):
    cleaned = helpers.clean(text)
    # What is left when the escaped characters are taken away: nothing that Discord reads as a style, a link or a ping
    alive = re.sub(r"\\[^A-Za-z0-9\s]", "", cleaned)
    assert not re.search(r"[*_~`|<>\[\]()#\\\u202e\u2066]|://|@(everyone|here|\d)", alive), cleaned
    assert "\n" not in cleaned


def test_readable_text_is_not_damaged():
    assert helpers.clean("  5x logo 25€, livré en 2 jours ! ✨  ") == "5x logo 25€, livré en 2 jours ! ✨"
    assert helpers.visible("a\nb 👨‍👩‍👧") == "a\nb 👨‍👩‍👧"


def test_start_without_a_token_and_without_a_terminal(monkeypatch, tmp_path, capsys):
    """In Docker for example: it says what to do and stops with an error."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["main.py"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    monkeypatch.setattr(main, "load_dotenv", lambda *_, **__: None)
    for name in ("DISCORD_TOKEN", "APIRONE_ACCOUNT", "APIRONE_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as stop:
        main.main()
    assert stop.value.code == 1 and "python main.py setup" in capsys.readouterr().out


@pytest.mark.parametrize("worked, code", [(True, 0), (False, 1)])
def test_setup_does_not_start_the_bot(monkeypatch, worked, code):
    """The bot may already run: two of them with the same token would answer twice."""
    monkeypatch.setattr("sys.argv", ["main.py", "setup"])
    monkeypatch.setattr(main, "load_dotenv", lambda *_, **__: None)
    monkeypatch.setattr(main, "install", lambda mode: worked)
    monkeypatch.setattr(main, "MyBot", lambda: pytest.fail("started"))
    with pytest.raises(SystemExit) as stop:
        main.main()
    assert stop.value.code == code


@pytest.mark.parametrize("problem, message", [
    (discord.LoginFailure("no"), "refused the token"), (discord.PrivilegedIntentsRequired(None), "Message Content Intent"),
    (chainError("Apirone: no answer"), "try again in a minute"), (ValueError("Apirone refuses APIRONE_KEY"), "Check .env")
])
def test_problems_at_the_start_are_explained(monkeypatch, problem, message):
    def run(*_, **__):
        raise problem
    monkeypatch.setattr(main, "load_dotenv", lambda *_, **__: None)
    monkeypatch.setattr(main, "load_json", lambda: {**helpers.CONFIG_DEFAULTS, "mode": "test"})
    monkeypatch.setattr(main, "MyBot", lambda: SimpleNamespace(run=run))
    monkeypatch.setattr("sys.argv", ["main.py"])
    for name in ("DISCORD_TOKEN", "APIRONE_ACCOUNT", "APIRONE_KEY"):
        monkeypatch.setenv(name, "secret-value")
    with pytest.raises(SystemExit, match=message) as stop:
        main.main()
    assert "secret-value" not in str(stop.value)
