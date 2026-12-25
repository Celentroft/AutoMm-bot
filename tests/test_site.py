"""The website, in front of a fake Discord: who can open which page, and what a form can change."""
import re
import time
from types import SimpleNamespace

import aiohttp
import discord
import pytest
from aiohttp.test_utils import TestClient, TestServer

from core.coins import COINS
from core.deals import AWAITING, FUNDED, dealManager
from functions import functions as helpers
from tests.fakes import (
    ADMIN,
    CATEGORY,
    CONFIG,
    GUILD,
    LOGS,
    RECEIVER,
    SENDER,
    STAFF_ROLE,
    STRANGER,
    VOUCHES,
    fakeBot,
    fakeLogin,
    make_deals,
)
from views.dealView.dealCard import LOOKS
from web import website as module
from web.discordLogin import discordLogin, loginError
from web.playDeal import ADDRESS, playDeal
from web.website import website

URL = "http://localhost"
SETTINGS = f"/servers/{GUILD}"
FORM = {"category": CATEGORY, "staff": STAFF_ROLE, "logs": LOGS, "vouches": VOUCHES, "currency": "EUR", "coins": ["BTC", "USDT"]}


@pytest.fixture
async def site():
    site = website(fakeBot(make_deals()), URL, 1, "secret")
    site.login = fakeLogin()
    client = TestClient(TestServer(site.app()))
    await client.start_server()
    site.client = client

    async def enter(userId: int = ADMIN, back: str = "/servers"):
        client.session.cookie_jar.clear()
        await client.get("/login", allow_redirects=False)
        state = client.session.cookie_jar.filter_cookies(client.make_url("/callback"))["state"].value
        answer = await client.get(f"/callback?code={userId}&state={state}", allow_redirects=False)
        assert answer.headers["Location"] == back
        return answer

    async def post(path: str, data: dict, origin: str = URL):
        return await client.post(path, data=data, headers={"Origin": origin} if origin else {}, allow_redirects=False)
    site.enter, site.post = enter, post
    yield site
    await client.close()


# ------------------------------------------------------------------------ pages
@pytest.mark.parametrize("mode", ["main", "test", "demo"])
async def test_every_public_page(site, mode, monkeypatch):
    monkeypatch.setattr(module, "load_json", lambda: {**helpers.CONFIG_DEFAULTS, "mode": mode})
    site.bot.deals = dealManager(site.bot.db, site.bot.deals.api, COINS[mode], site.bot.deals.prices, CONFIG)
    site.game = playDeal(site.bot.deals)
    for path in ("/", "/terms", "/privacy"):
        answer = await site.client.get(path)
        page = await answer.text()
        assert answer.status == 200 and ("Add to Discord" in page)
        assert ('class="notice"' in page) == (mode != "main")        # nobody can believe that the demo is real
        assert "default-src 'none'" in answer.headers["Content-Security-Policy"] and answer.headers["Cache-Control"] == "no-store"
        assert "style=" not in page and "<script>" not in page, "the policy blocks them"
        for file in re.findall(r"(?:src|href)=\"(/(?:static|assets)/[^\"]+)\"", page):
            loaded = await site.client.get(file)
            assert loaded.status == 200 and ("?v=" in file or file.endswith(".woff2")), file


async def test_small_pages(site):
    assert await (await site.client.get("/health")).text() == "ok"
    assert "Disallow: /servers" in await (await site.client.get("/robots.txt")).text()
    for path in ("/nothing", "/static/../website.py", "/static/%2e%2e/website.py", "/servers/abc", "/assets/"):
        assert (await site.client.get(path)).status in (403, 404), path


# ------------------------------------------------------------------------ login
async def test_login_and_logout(site):
    assert (await site.client.get("/servers", allow_redirects=False)).headers["Location"] == "/login"
    answer = await site.enter()
    cookie = answer.cookies["session"]
    assert cookie["httponly"] and cookie["samesite"] == "Lax" and int(cookie["max-age"]) == module.SESSION
    saved = site.bot.db.sql.execute("SELECT token FROM sessions").fetchall()
    assert len(saved) == 1 and saved[0]["token"] != cookie.value          # the database alone opens nothing
    page = await (await site.client.get("/servers")).text()
    assert "Pixel Market" in page and f"/servers/{GUILD}" in page and "/invite?server=1001" in page
    assert (await site.post("/logout", {})).status == 303
    assert site.bot.db.sql.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    site.client.session.cookie_jar.update_cookies({"session": cookie.value})
    assert (await site.client.get("/servers", allow_redirects=False)).headers["Location"] == "/login"


async def test_cookies_on_https():
    site = website(fakeBot(make_deals()), "https://Example.com/", 1, "secret")
    assert site.url == "https://example.com" and site.login.back == "https://example.com/callback"
    site.login = fakeLogin()
    async with TestClient(TestServer(site.app())) as client:
        first = await client.get("/login", allow_redirects=False)
        state = first.cookies["state"]
        assert state["secure"] and "max-age" in first.headers["Strict-Transport-Security"]
        answer = await client.get(f"/callback?code={ADMIN}&state={state.value}", headers={"Cookie": f"state={state.value}"}, allow_redirects=False)
        cookie = answer.cookies["__Host-session"]
        assert cookie["secure"] and cookie["path"] == "/" and not cookie["domain"]


async def test_a_login_that_did_not_start_here(site):
    """Without the check, a link could log somebody in with the account of another person."""
    await site.client.get("/login", allow_redirects=False)
    for query in (f"code={ADMIN}", f"code={ADMIN}&state=", f"code={ADMIN}&state=wrong", f"code={ADMIN}&state=%C3%A9", "state=wrong"):
        assert (await site.client.get(f"/callback?{query}", allow_redirects=False)).status == 502, query
    site.client.session.cookie_jar.clear()
    assert (await site.client.get(f"/callback?code={ADMIN}&state=", allow_redirects=False)).status == 502
    assert not site.bot.db.sql.execute("SELECT * FROM sessions").fetchall()
    said_no = await site.client.get("/callback?error=access_denied&state=x", allow_redirects=False)
    assert said_no.headers["Location"] == "/"


async def test_the_bot_was_just_added(site):
    site.login.added = GUILD
    await site.enter(back=f"/servers/{GUILD}?done=added")
    assert "The bot is on your server" in await (await site.client.get(f"{SETTINGS}?done=added")).text()
    site.login.added = 987654           # not in the list of this person
    await site.enter()


async def test_expired_session(site, monkeypatch):
    await site.enter()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + module.SESSION + 1)
    assert (await site.client.get("/servers", allow_redirects=False)).headers["Location"] == "/login"


async def test_too_many_logins(site):
    site.logins.times = 2
    await site.enter()
    await site.enter()
    with pytest.raises(KeyError):
        await site.enter()
    page = await site.client.get("/login")
    assert page.status == 429 and "Slow down" in await page.text()


# ---------------------------------------------------------------------- servers
async def test_save(site):
    await site.enter()
    answer = await site.post(SETTINGS, {**FORM, "logs": "", "currency": "GBP"})
    assert answer.status == 303 and answer.headers["Location"] == f"{SETTINGS}?done=saved"
    saved = site.bot.db.guild(GUILD)
    assert (saved["category"], saved["staff"], saved["logs"], saved["vouches"], saved["currency"]) == (CATEGORY, STAFF_ROLE, None, VOUCHES, "GBP")
    assert site.bot.deals.symbols(GUILD) == ["BTC", "USDT"]
    page = await (await site.client.get(f"{SETTINGS}?done=saved")).text()
    assert "Saved." in page and 'value="GBP" checked' in page and 'value="DOGE" checked' not in page
    assert "Another bot" not in page and "@everyone" not in page           # roles that can't be the staff


@pytest.mark.parametrize("wrong, message", [
    ({"category": LOGS}, "not on this server"), ({"category": 987654}, "not on this server"), ({"logs": CATEGORY}, "not on this server"),
    ({"staff": GUILD}, "Not @everyone"), ({"staff": 987654}, "not on this server"), ({"category": "abc"}, "Pick something"),
    ({"currency": "XYZ"}, "The currency is one of"), ({"currency": ""}, "The currency is one of"),
    ({"coins": []}, "at least one coin"), ({"coins": ["NOPE"]}, "at least one coin")
])
async def test_wrong_settings_change_nothing(site, wrong, message):
    await site.enter()
    before = site.bot.db.guild(GUILD)
    answer = await site.post(SETTINGS, {**FORM, "vouches": "", **wrong})
    assert answer.status == 400 and message in await answer.text()
    assert site.bot.db.guild(GUILD) == before


async def test_only_the_people_who_manage_the_server(site):
    assert (await site.client.get(SETTINGS, allow_redirects=False)).headers["Location"] == "/login"
    assert (await site.post(SETTINGS, FORM)).headers["Location"] == "/login"
    for userId in (SENDER, STRANGER):       # on the server without the right, and not on the server
        await site.enter(userId)
        assert (await site.client.get(SETTINGS)).status == 404
        assert (await site.post(SETTINGS, FORM)).status == 404 and (await site.post(f"{SETTINGS}/panel", {"channel": LOGS})).status == 404
    await site.enter()
    assert (await site.client.get("/servers/1001")).status == 404           # the bot is not there
    assert (await site.client.get("/servers/424242")).status == 404         # not in their list
    assert (await site.client.get(SETTINGS)).status == 200


async def test_rights_lost_after_the_login(site):
    await site.enter()
    assert (await site.client.get(SETTINGS)).status == 200
    site.bot.admins.clear()
    site.managers.clear()       # what happens after 30 seconds
    assert (await site.client.get(SETTINGS)).status == 404 and (await site.post(SETTINGS, FORM)).status == 404


async def test_a_form_of_another_site(site):
    await site.enter()
    before = site.bot.db.guild(GUILD)
    for origin in ("https://evil.test", "null", "", f"{URL}.evil.test"):
        for path in (SETTINGS, f"{SETTINGS}/panel", "/logout"):
            assert (await site.post(path, {**FORM, "logs": ""}, origin)).status == 403
    assert site.bot.db.guild(GUILD) == before and (await site.client.get(SETTINGS)).status == 200


async def test_too_many_changes(site):
    await site.enter()
    assert [(await site.post(SETTINGS, FORM)).status for _ in range(21)] == [303] * 20 + [429]


async def test_panel(site):
    await site.enter()
    logs = site.bot.channels[LOGS]
    answer = await site.post(f"{SETTINGS}/panel", {"channel": LOGS})
    assert answer.headers["Location"] == f"{SETTINGS}?done=panel" and "Start MiddleMan" in logs.messages[-1].labels()
    for channel in ("", CATEGORY, 987654, "abc"):
        assert (await site.post(f"{SETTINGS}/panel", {"channel": channel})).status == 400
    site.bot.db.set_guild(GUILD, "category", None)
    answer = await site.post(f"{SETTINGS}/panel", {"channel": LOGS})
    assert answer.status == 400 and "Finish the settings first" in await answer.text() and len(logs.messages) == 1

    async def refused(*_, **__):
        raise discord.Forbidden(SimpleNamespace(status=403, reason="no"), "no")
    site.bot.db.set_guild(GUILD, "category", CATEGORY)
    logs.send = refused
    answer = await site.post(f"{SETTINGS}/panel", {"channel": LOGS})
    assert answer.status == 400 and "can&#39;t write in this channel" in await answer.text()


async def test_names_are_text(site):
    evil = "<script>alert(1)</script>\"'>"
    site.bot.guild.name = site.bot.role.name = site.bot.channels[LOGS].name = evil
    login = site.login.who

    async def who(code):
        person, added = await login(code)
        return {**person, "name": evil, "servers": [{**s, "name": evil} for s in person["servers"]]}, added
    site.login.who = who
    await site.enter()
    for path in ("/servers", SETTINGS):
        page = await (await site.client.get(path)).text()
        assert "&lt;script&gt;" in page and "<script>" not in page


async def test_the_page_counts_the_deals(site):
    deal = site.bot.deals.open(GUILD, SENDER, RECEIVER, True, "Logo", "20€", "")
    site.bot.db.move(deal.uid, ["roles"], state=FUNDED)
    await site.enter()
    assert re.search(r"<dt>Open</dt><dd>1</dd>", await (await site.client.get(SETTINGS)).text())


async def test_a_bug_shows_nothing(site, monkeypatch, capsys):
    def broken(*_):
        raise RuntimeError("secret detail")
    await site.enter()
    monkeypatch.setattr(module, "server_checks", broken)
    answer = await site.client.get(SETTINGS)
    assert answer.status == 500 and "secret detail" not in await answer.text() and "secret detail" in capsys.readouterr().err


@pytest.mark.parametrize("url, secret", [("example.com", "x"), ("ftp://example.com", "x"), ("https://example.com/bot", "x"),
                                         ("https://example.com", "")])
def test_wrong_address(url, secret):
    with pytest.raises(ValueError):
        website(None, url, 1, secret)


# --------------------------------------------------------------------- discord
def test_links_to_discord():
    login = discordLogin(42, "secret", "https://example.com/callback")
    simple = login.link("abc")
    assert simple.endswith("scope=identify+guilds") and "permissions" not in simple and "secret" not in simple
    invite = login.link("abc", True, GUILD)
    assert "bot+applications.commands" in invite and f"guild_id={GUILD}" in invite and "state=abc" in invite
    asked = discord.Permissions(int(re.search(r"permissions=(\d+)", invite)[1]))
    assert asked.manage_channels and not asked.administrator


async def test_who_logged_in():
    login = discordLogin(42, "secret", "https://example.com/callback")
    asked = []

    async def ask(method, path, **options):
        asked.append((path, options.get("headers")))
        return {
            "/oauth2/token": {"access_token": "tok", "guild": {"id": "7"}},
            "/users/@me": {"id": "5", "username": "leo", "global_name": None, "avatar": None, "email": "not kept"},
            "/users/@me/guilds": [
                {"id": "7", "name": "Mine", "icon": None, "owner": True, "permissions": "0"},
                {"id": "8", "name": "I manage", "icon": "a", "owner": False, "permissions": str(1 << 5)},
                {"id": "9", "name": "Admin", "icon": None, "owner": False, "permissions": str(1 << 3)},
                {"id": "10", "name": "Member", "icon": None, "owner": False, "permissions": "1024"}
            ]
        }[path]
    login._ask = ask
    person, added = await login.who("code")
    assert person["user"] == 5 and person["name"] == "leo" and [s["id"] for s in person["servers"]] == ["7", "8", "9"] and added == 7
    assert "email" not in person and "tok" not in str(person) and asked[1][1] == {"Authorization": "Bearer tok"}

    async def down(*_, **__):
        raise aiohttp.ClientConnectionError("no")
    login._ask = down
    with pytest.raises(loginError, match="does not answer"):
        await login.who("code")


# ------------------------------------------------------------- the deal to play
GAME = {"step": "roles", "role": "sender", "item": "Logo", "price": "25€", "coin": "usdt@trx"}


@pytest.mark.parametrize("role", ["sender", "receiver"])
@pytest.mark.parametrize("step", list(LOOKS))
async def test_every_step_of_the_game(site, step, role):
    answer = await site.client.get("/try", params={**GAME, "step": step, "role": role, "reason": "Late"})
    card = await answer.text()
    assert answer.status == 200 and 'class="card"' in card and "@you" in card and "@mina" in card
    assert "style=" not in card and "<script" not in card and "attachment:" not in card
    for file in re.findall(r"src=\"([^\"]+)\"", card):
        assert (await site.client.get(file)).status == 200, file


async def test_a_card_alone_is_not_a_page(site):
    answer = await site.client.get("/try", headers={"Sec-Fetch-Mode": "navigate"}, allow_redirects=False)
    assert answer.status == 303 and answer.headers["Location"] == "/#try"


async def test_the_game_is_only_a_game(site):
    """Nobody can pay the example, and playing changes nothing in the real bot."""
    before = site.bot.db.sql.total_changes
    page = await (await site.client.get("/try", params={**GAME, "step": AWAITING})).text()
    assert ADDRESS in page and "/try/pay.png" in page
    assert site.bot.db.sql.total_changes == before and site.game.deals.db is not site.bot.db


@pytest.mark.parametrize("wrong, text", [
    ({"price": "banana"}, "read this price"), ({"price": "0.01€"}, "too small"), ({"price": "5000€"}, "does not hold more"),
    ({"item": " "}, "Write what"), ({"step": "awaiting", "coin": ""}, "Pick the coin"), ({"step": "hacked"}, "does not exist"),
    ({"step": "awaiting", "coin": "nothing"}, "Pick the coin"),
])
async def test_the_game_refuses_like_the_bot(site, wrong, text):
    answer = await site.client.get("/try", params={**GAME, **wrong})
    assert answer.status == 400 and text in await answer.text()


async def test_what_a_visitor_types_is_only_text(site):
    for item in ("<img src=x onerror=alert(1)>", "**a** `b` <@2>", "\\", "`<b>`", "\0" + "0\0", "[x](<http://a.b>)", "<:btc:1>", "```<i>```"):
        card = await (await site.client.get("/try", params={**GAME, "item": item})).text()
        line = card.split("Deal Item:")[1].split("</div>")[0]
        assert not re.search(r"<(?!/?(?:b|i|code)>)", line) and "http" not in re.findall(r"href=\"([^\"]*)", line), line


async def test_a_coin_without_its_network(site):
    card = await (await site.client.get("/try", params={**GAME, "coin": "USDT"})).text()
    assert 'data-do="network"' in card and re.search(r'data-do="confirm" disabled', card)
