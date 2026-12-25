"""
The public website: what the bot does, the login with Discord, and the settings of each server.

It runs inside the bot, so it reads the same database and knows the same channels. It starts only if SITE_URL is in .env.
Nothing here can move money: there is no payout, no address and no key on these pages.
"""
import asyncio
import hashlib
import re
import secrets
import time
import traceback
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional
from urllib.parse import urlsplit

import discord
import jinja2
from aiohttp import web
from discord import ChannelType
from markupsafe import Markup

from core.deals import COMPLETED, DISPUTED, OPEN
from core.errors import chainError, dealError
from core.payImage import pay_image
from core.prices import FIAT
from functions.functions import load_json
from functions.settings import change, find_channel, send_panel, server_checks
from web.cardHtml import cardHtml
from web.discordLogin import discordLogin, loginError
from web.playDeal import NAMES, playDeal

HERE = Path(__file__).parent
ASSETS = HERE.parent / "assets"
SESSION = 7 * 86400         # seconds
FRESH = 30                  # seconds. How long "this person manages this server" is believed before Discord is asked again
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self' https://cdn.discordapp.com; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; "
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}
ERRORS = {
    403: ("That did not come from this page.", "Go back, reload the page and try again."),
    404: ("This page does not exist.", "The link is wrong or the page moved."),
    429: ("Slow down a little.", "Too many requests. Wait a minute and try again."),
    500: ("Something broke on our side.", "Nothing was saved. Try again in a minute.")
}
DONE = {"saved": "Saved.", "panel": "The panel is in its channel.", "added": "The bot is on your server. Now pick where the tickets go."}


class limiter:
    """No more than some times per minute, for each key."""

    def __init__(self, times: int) -> None:
        self.times = times
        self.seen: Dict[Any, deque] = {}

    def check(self, key: Any = None) -> None:
        now = time.monotonic()
        for old in [k for k, calls in self.seen.items() if now - calls[-1] > 60]:
            del self.seen[old]
        calls = self.seen.setdefault(key, deque(maxlen=self.times))
        if len(calls) == self.times and now - calls[0] < 60:
            raise web.HTTPTooManyRequests()
        calls.append(now)


class website:
    def __init__(self, bot, url: str, clientId: int, secret: str) -> None:
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path not in ("", "/"):
            raise ValueError(f"SITE_URL is like \"https://example.com\", not \"{url}\"")
        if not secret:
            raise ValueError("The website needs DISCORD_CLIENT_SECRET")
        self.bot = bot
        self.url = f"{parts.scheme}://{parts.netloc}".lower()
        self.secure = parts.scheme == "https"
        # With __Host- the browser itself refuses a cookie that comes from another subdomain
        self.cookie = "__Host-session" if self.secure else "session"
        self.login = discordLogin(clientId, secret, f"{self.url}/callback")
        self.logins, self.changes = limiter(60), limiter(20)
        self.managers: Dict[tuple, tuple] = {}
        self.runner: Optional[web.AppRunner] = None
        self.templates = jinja2.Environment(
            loader=jinja2.FileSystemLoader(HERE / "templates"), autoescape=True, undefined=jinja2.StrictUndefined,
            trim_blocks=True, lstrip_blocks=True
        )
        self.templates.globals.update(static=self._static, shapes=self._shapes(), url=self.url)
        self.versions: Dict[str, str] = {}
        self.game = playDeal(bot.deals)
        self.drawer = cardHtml(NAMES, self._picture, lambda name: self._static(f"assets/coins/{name}.png"))
        self.payPicture = pay_image("This is only an example, nothing to pay here").read()

    # --------------------------------------------------------------------- server
    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard], client_max_size=64 * 1024)
        app.add_routes([
            web.get("/", self.home), web.get("/terms", self.terms), web.get("/privacy", self.privacy),
            web.get("/login", self.start_login), web.get("/invite", self.start_login), web.get("/callback", self.callback),
            web.post("/logout", self.logout), web.get("/servers", self.servers),
            web.get(r"/servers/{id:\d{1,20}}", self.server), web.post(r"/servers/{id:\d{1,20}}", self.save),
            web.post(r"/servers/{id:\d{1,20}}/panel", self.panel),
            web.get("/try", self.play), web.get("/try/pay.png", self.pay_picture),
            web.get("/health", self.health), web.get("/robots.txt", self.robots),
            web.static("/static", HERE / "static"), web.static("/assets", ASSETS)
        ])
        return app

    async def start(self, host: str, port: int) -> None:
        self.runner = web.AppRunner(self.app(), access_log=None)        # who visits the site is nobody's business
        await self.runner.setup()
        await web.TCPSite(self.runner, host, port).start()

    async def stop(self) -> None:
        if self.runner:
            await self.runner.cleanup()

    @web.middleware
    async def _guard(self, request: web.Request, handler) -> web.StreamResponse:
        try:
            # A form can only be sent from this site: another one can't change the settings of somebody who is logged in
            if request.method not in ("GET", "HEAD") and request.headers.get("Origin", "").lower() != self.url:
                raise web.HTTPForbidden()
            response = await handler(request)
        except loginError as e:
            response = self._page("error.html", request, status=502, title="The login did not work.", text=str(e))
        except web.HTTPException as e:
            title, text = ERRORS.get(e.status, ERRORS[404 if e.status < 500 else 500])
            response = self._page("error.html", request, status=e.status, title=title, text=text)
        except (asyncio.CancelledError, ConnectionResetError):
            raise
        except Exception:
            traceback.print_exc()
            title, text = ERRORS[500]
            response = self._page("error.html", request, status=500, title=title, text=text)
        if not response.prepared:
            response.headers.update(HEADERS)
            if self.secure:
                response.headers["Strict-Transport-Security"] = "max-age=31536000"
            if request.path.startswith(("/static/", "/assets/")) and response.status < 400:
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if request.query.get("v") else "public, max-age=3600"
        return response

    # ---------------------------------------------------------------------- pages
    def _static(self, path: str) -> str:
        """The address of a file. It changes with the file, so nobody keeps an old one after an update."""
        if path not in self.versions:
            self.versions[path] = hashlib.sha256((HERE.parent / ("web" if path.startswith("static/") else ".") / path).read_bytes()).hexdigest()[:10]
        return f"/{path}?v={self.versions[path]}"

    def _shapes(self) -> Markup:
        """The shapes of assets/kit.svg, to use in the pages: <use href="#dial">"""
        kit = (ASSETS / "kit.svg").read_text(encoding="utf-8")
        kit = re.sub(r"^<svg [^>]*>|<title>.*?</title>|<rect width=\"1220\"[^>]*/>", "", kit)
        return Markup(f'<svg class="shapes" aria-hidden="true">{kit}')

    def _page(self, name: str, request: web.Request, status: int = 200, **values: Any) -> web.Response:
        text = self.templates.get_template(name).render(me=self._me(request), config=load_json(), path=request.path, **values)
        return web.Response(text=text, status=status, content_type="text/html", headers={"Cache-Control": "no-store"})

    @staticmethod
    def _go(url: str) -> web.Response:
        return web.Response(status=303, headers={"Location": url, "Cache-Control": "no-store"})

    async def home(self, request: web.Request) -> web.Response:
        symbols = list(dict.fromkeys(c.symbol for c in self.bot.deals.coins.values()))
        coins = [c for s in symbols for c in self.bot.deals.of_symbol(s)]
        card = Markup(await self._card({}))
        return self._page("home.html", request, coins=coins, symbols=symbols, networks=len({c.network.name for c in coins}), card=card)

    def _picture(self, name: str) -> str:
        return "/try/pay.png" if name == "step-pay.png" else self._static(f"assets/{name}")

    async def _card(self, asked: Mapping[str, str]) -> str:
        card, news = await self.game.card(asked)
        for file in card.files:
            file.close()            # the browser asks for the picture itself
        return "".join(map(self.drawer.draw, card.to_components())) + (f'<div class="news">{self.drawer.markdown(news)}</div>' if news else "")

    async def play(self, request: web.Request) -> web.Response:
        """The card of a deal that is only a game. What the bot would refuse comes back as a text."""
        if request.headers.get("Sec-Fetch-Mode") == "navigate":     # somebody opened the address: a card alone is not a page
            return self._go("/#try")
        try:
            text, status = await self._card(request.query), 200
        except (dealError, chainError) as e:
            text, status = self.drawer.markdown(str(e)), 400
        return web.Response(text=text, status=status, content_type="text/html", headers={"Cache-Control": "no-store"})

    async def pay_picture(self, request: web.Request) -> web.Response:
        return web.Response(body=self.payPicture, content_type="image/png", headers={"Cache-Control": "public, max-age=3600"})

    async def terms(self, request: web.Request) -> web.Response:
        return self._page("terms.html", request)

    async def privacy(self, request: web.Request) -> web.Response:
        return self._page("privacy.html", request, days=SESSION // 86400)

    async def health(self, request: web.Request) -> web.Response:
        return web.Response(text="ok" if self.bot.is_ready() else "starting", status=200 if self.bot.is_ready() else 503)

    async def robots(self, request: web.Request) -> web.Response:
        return web.Response(text="User-agent: *\nDisallow: /servers\nDisallow: /login\nDisallow: /invite\nDisallow: /callback\nDisallow: /try\n")

    # ---------------------------------------------------------------------- login
    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()       # somebody who reads the database can't log in with it

    def _me(self, request: web.Request) -> Optional[Dict[str, Any]]:
        token = request.cookies.get(self.cookie)
        return self.bot.db.session(self._hash(token)) if token else None

    async def start_login(self, request: web.Request) -> web.Response:
        state = secrets.token_urlsafe(24)
        guild = request.query.get("server", "")
        response = self._go(self.login.link(state, request.path == "/invite", int(guild) if re.fullmatch(r"\d{1,20}", guild, re.ASCII) else None))
        response.set_cookie("state", state, max_age=900, httponly=True, secure=self.secure, samesite="Lax", path="/callback")
        return response

    async def callback(self, request: web.Request) -> web.Response:
        state, code = request.query.get("state", ""), request.query.get("code", "")
        if request.query.get("error"):
            return self._go("/")            # they said no on the page of Discord
        if not code or not state or not secrets.compare_digest(state.encode(), request.cookies.get("state", "").encode()):
            raise loginError("This login link was already used or is too old. Start again.")
        self.logins.check()
        person, added = await self.login.who(code)
        token = secrets.token_urlsafe(32)
        self.bot.db.add_session(self._hash(token), int(time.time()) + SESSION, **person)
        response = self._go("/servers")
        if added and str(added) in {s["id"] for s in person["servers"]}:
            for _ in range(20):             # Discord tells the bot about its new server a moment later
                if self.bot.get_guild(added):
                    break
                await asyncio.sleep(0.25)
            response = self._go(f"/servers/{added}?done=added")
        response.set_cookie(self.cookie, token, max_age=SESSION, httponly=True, secure=self.secure, samesite="Lax", path="/")
        response.del_cookie("state", path="/callback")
        return response

    async def logout(self, request: web.Request) -> web.Response:
        self.bot.db.delete_session(self._hash(request.cookies.get(self.cookie, "")))
        response = self._go("/")
        response.del_cookie(self.cookie, path="/", secure=self.secure, httponly=True, samesite="Lax")
        return response

    # -------------------------------------------------------------------- servers
    async def _manages(self, guild: discord.Guild, userId: int) -> bool:
        """Asked to Discord, not to the login: somebody who lost their role this morning can't change anything."""
        now = time.monotonic()
        self.managers = {k: v for k, v in self.managers.items() if v[0] > now}
        if (guild.id, userId) not in self.managers:
            try:
                member = await guild.fetch_member(userId)
                answer = member.guild_permissions.manage_guild
            except discord.NotFound:
                answer = False
            self.managers[guild.id, userId] = (now + FRESH, answer)
        return self.managers[guild.id, userId][1]

    async def _server(self, request: web.Request) -> tuple:
        """The person and the server of this page, or an error. Every page of a server starts here."""
        me = self._me(request)
        if me is None:
            return None, None
        serverId = int(request.match_info["id"])
        guild = self.bot.get_guild(serverId) if serverId in {int(s["id"]) for s in me["servers"]} else None
        if guild is None or not await self._manages(guild, me["user"]):
            raise web.HTTPNotFound()
        return me, guild

    async def servers(self, request: web.Request) -> web.Response:
        me = self._me(request)
        if me is None:
            return self._go("/login")
        cards: List[Dict[str, Any]] = []
        for server in me["servers"]:
            guild = self.bot.get_guild(int(server["id"]))
            cards.append({**server, "here": guild is not None, "ready": guild is not None and server_checks(self.bot, guild)[1]})
        return self._page("servers.html", request, cards=sorted(cards, key=lambda c: (not c["here"], c["name"].lower())))

    async def server(self, request: web.Request) -> web.Response:
        me, guild = await self._server(request)
        if me is None:
            return self._go("/login")
        return self._settings(request, guild, DONE.get(request.query.get("done", ""), ""))

    def _settings(self, request: web.Request, guild: discord.Guild, done: str = "", problem: str = "", status: int = 200) -> web.Response:
        checks, ready = server_checks(self.bot, guild)
        counts = self.bot.db.counts(guild.id)
        deals = self.bot.deals
        return self._page(
            "server.html", request, status=status, guild=guild, saved=self.bot.db.guild(guild.id), checks=checks,
            ready=ready, done=done, problem=problem,
            categories=[c for c in guild.channels if c.type == ChannelType.category],
            channels=[c for c in guild.channels if c.type == ChannelType.text],
            roles=[r for r in reversed(guild.roles) if r != guild.default_role and not r.managed],
            symbols=list({c.symbol: c for c in deals.coins.values()}.values()), accepted=deals.symbols(guild.id), currencies=FIAT,
            activity={"open": sum(counts.get(s, 0) for s in OPEN), "completed": counts.get(COMPLETED, 0), "disputed": counts.get(DISPUTED, 0)}
        )

    async def save(self, request: web.Request) -> web.Response:
        me, guild = await self._server(request)
        if me is None:
            return self._go("/login")
        self.changes.check(me["user"])
        form = await request.post()
        try:
            places = {key: self._id(form.get(key)) for key in ("category", "staff", "logs", "vouches")}
            change(self.bot, guild, **places, currency=form.get("currency"), coins=form.getall("coins", []))
        except dealError as e:
            return self._settings(request, guild, problem=str(e), status=400)
        return self._go(f"/servers/{guild.id}?done=saved")

    async def panel(self, request: web.Request) -> web.Response:
        me, guild = await self._server(request)
        if me is None:
            return self._go("/login")
        self.changes.check(me["user"])
        form = await request.post()
        try:
            if not server_checks(self.bot, guild)[1]:
                raise dealError("Finish the settings first: the panel opens tickets.")
            await send_panel(self.bot, guild, find_channel(guild, self._id(form.get("channel")) or 0, ChannelType.text))
        except dealError as e:
            return self._settings(request, guild, problem=str(e), status=400)
        return self._go(f"/servers/{guild.id}?done=panel")

    @staticmethod
    def _id(value: Any) -> Optional[int]:
        if not value:
            return None
        if not re.fullmatch(r"\d{1,20}", str(value), re.ASCII):
            raise dealError("Pick something in the list.")
        return int(value)
