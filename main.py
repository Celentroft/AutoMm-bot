# Developed by Celentroft
# Github: https://github.com/Celentroft
# Telegram: https://t.me/scarlxrd_1337

import asyncio
import logging
import os
import sys
from collections import defaultdict
from typing import Optional

import discord
from discord.ext import commands
from dotenv import load_dotenv

from core._colors import Colors
from core.apirone import apirone
from core.coins import COINS
from core.database import database
from core.deals import dealManager
from core.demo import demoApirone
from core.errors import chainError
from core.installer import ENV_PATH, install, needed
from core.persistent import PERSISTENT_ITEMS
from core.prices import priceBook
from functions.emojis import load_emojis
from functions.functions import load_json
from functions.settings import NEEDED
from loaders.commandsLoader import commandsLoader
from loaders.eventsLoader import eventsLoader
from web.website import website


class MyBot(commands.Bot):
    def __init__(self) -> None:
        config = load_json()
        coins = COINS[config['mode']]
        self.C = Colors()
        self.buyers = set(config['buyer'])
        self.stale: set[str] = set()        # deals whose card has to be drawn again
        self.opening = defaultdict(asyncio.Lock)        # one ticket at a time on each server
        self.db = database(f"data/{config['mode']}.db")
        demo = config['mode'] == "demo"
        self.api = demoApirone(self.db) if demo else apirone(os.environ['APIRONE_ACCOUNT'], os.environ['APIRONE_KEY'])
        self.site: Optional[website] = None
        self.deals = dealManager(self.db, self.api, coins, priceBook(self.api, coins), config)
        super().__init__(
            command_prefix=commands.when_mentioned,
            # Nothing to enable in the developer portal, except for the transcripts
            intents=discord.Intents(guilds=True, guild_messages=True, message_content=config['transcripts']),
            allowed_mentions=discord.AllowedMentions.none(),
            help_command=None
        )

    async def setup_hook(self) -> None:
        # Runs once, unlike on_ready which comes back after each reconnection
        await self.api.check_account(self.deals.coins.values())
        app = await self.application_info()
        self.buyers |= {m.id for m in app.team.members} if app.team else {app.owner.id}
        self.add_dynamic_items(*PERSISTENT_ITEMS)
        await load_emojis(self)
        commandsCount = await commandsLoader(self).load_commands()
        eventsCount = await eventsLoader(self).load_events()
        synced = await self.tree.sync()
        if os.getenv("SITE_URL"):
            self.site = website(self, os.environ['SITE_URL'], self.application_id, os.getenv("DISCORD_CLIENT_SECRET", ""))
            await self.site.start(os.getenv("SITE_HOST", "127.0.0.1"), int(os.getenv("SITE_PORT", "8080")))
            print(f"{self.C.GREEN}[SITE] {self.C.WHITE}{self.site.url}")
        print(f"{self.C.GREEN}[SUCCESS] {self.C.WHITE}{len(synced)} commands synced, {commandsCount + eventsCount} files loaded")

    async def on_ready(self) -> None:
        coins = " ".join(dict.fromkeys(c.symbol for c in self.deals.coins.values()))
        print(f"{self.C.GREEN}[SUCCESS] {self.C.WHITE}Logged as {self.user.name} on {len(self.guilds)} servers")
        print(f"{self.C.CYAN}[COINS] {self.C.WHITE}{coins}")
        if not self.guilds:
            invite = discord.utils.oauth_url(self.application_id, permissions=discord.Permissions(**dict.fromkeys(NEEDED, True)))
            print(f"{self.C.YELLOW}[INVITE] {self.C.WHITE}{invite}")

    async def close(self) -> None:
        if self.site:
            await self.site.stop()
        await super().close()
        await self.api.close()


def main() -> None:
    C = Colors()
    load_dotenv(ENV_PATH)
    try:
        mode = load_json()['mode']
        if "setup" in sys.argv[1:]:      # only changes the settings, the bot may already run
            sys.exit(0 if install(mode) else 1)
        if not all(os.getenv(name) for name in needed(mode)):
            if not install(mode):
                sys.exit(1)
            load_dotenv(ENV_PATH, override=True)
        print({
            "main": f"{C.YELLOW}[WARNING] {C.WHITE}Real money, held by apirone.com. Anyone who reads .env can take it.",
            "test": f"{C.CYAN}[TEST] {C.WHITE}Bitcoin testnet: the coins are free and worth nothing.",
            "demo": f"{C.CYAN}[DEMO] {C.WHITE}Each payment arrives alone after 30 seconds. Nothing is real.\n"
                    f"{C.CYAN}[DEMO] {C.WHITE}Alone ? Start a deal with the bot itself, it plays the other person."
        }[mode])
        MyBot().run(os.environ["DISCORD_TOKEN"], log_level=logging.WARNING)
    except chainError as e:
        sys.exit(f"{C.RED}[ERROR] {C.WHITE}{e}. Nothing is lost, try again in a minute{C.RESET}")
    except ValueError as e:
        sys.exit(f"{C.RED}[ERROR] {C.WHITE}{e}. Check .env and config.json{C.RESET}")
    except discord.PrivilegedIntentsRequired:
        sys.exit(f"{C.RED}[ERROR] {C.WHITE}\"transcripts\" needs the Message Content Intent: enable it on the page of your bot, "
                 f"https://discord.com/developers/applications{C.RESET}")
    except discord.LoginFailure:
        sys.exit(f"{C.RED}[ERROR] {C.WHITE}Discord refused the token. Run: python main.py setup{C.RESET}")


if __name__ == "__main__":
    main()
