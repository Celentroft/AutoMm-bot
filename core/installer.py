import asyncio
import os
import sys
from getpass import getpass
from typing import List, Tuple

from dotenv import dotenv_values, set_key

from core._colors import Colors
from core.apirone import apirone
from core.errors import chainError

ENV_PATH = os.getenv("ENV_FILE", ".env")


def needed(mode: str) -> List[str]:
    """The keys that .env must have. The demo holds no money, so it only wants the bot."""
    return ["DISCORD_TOKEN"] if mode == "demo" else ["DISCORD_TOKEN", "APIRONE_ACCOUNT", "APIRONE_KEY"]


async def _create_account() -> Tuple[str, str]:
    api = apirone()
    try:
        return await api.create_account()
    finally:
        await api.close()


def install(mode: str) -> bool:
    """Asks for the token, opens the Apirone account and writes .env. Never replaces an existing account."""
    C = Colors()
    if not sys.stdin.isatty():
        print(f"{C.RED}[ERROR] {C.WHITE}{', '.join(needed(mode))}: missing in .env. Run: python main.py setup")
        return False
    current = dotenv_values(ENV_PATH) if os.path.exists(ENV_PATH) else {}
    print(f"{C.GREEN}\n  AutoMm-bot setup{C.WHITE}\n")

    values = {"DISCORD_TOKEN": getpass("  Bot token (hidden, Enter to keep the current one): ").strip() or current.get("DISCORD_TOKEN")}
    if not values["DISCORD_TOKEN"]:
        print(f"{C.RED}[ERROR] {C.WHITE}A token is needed: https://discord.com/developers/applications")
        return False

    if mode == "demo":
        print(f"{C.CYAN}[DEMO] {C.WHITE}No wallet needed.")
    elif current.get("APIRONE_ACCOUNT") and current.get("APIRONE_KEY"):
        print(f"{C.YELLOW}[WALLET] {C.WHITE}Your current Apirone account is kept.")
    else:
        account = input("  Apirone account (Enter to create one, there is nothing to sign up for): ").strip()
        if account:
            key = getpass("  Its transfer key (hidden): ").strip()
        else:
            try:
                account, key = asyncio.run(_create_account())
            except chainError as e:
                print(f"{C.RED}[ERROR] {C.WHITE}{e}. Nothing was saved, start again.")
                return False
            print(f"\n{C.YELLOW}  Write these two lines on paper. They are the only way to get the money back")
            print("  if this computer dies. Anyone who reads them can take everything.")
            print(f"\n{C.GREEN}    Account: {account}\n    Key:     {key}{C.WHITE}\n")
            if input("  Type the last 4 characters of the key to continue: ").strip() != key[-4:]:
                print(f"{C.RED}[ERROR] {C.WHITE}Not the right ones. Nothing was saved, start again.")
                return False
        values.update(APIRONE_ACCOUNT=account, APIRONE_KEY=key)

    site = input("  Address of your website, like https://example.com (Enter to go without one or keep the current one): ").strip().rstrip("/")
    if site:
        site = site if "://" in site else f"https://{site}"
        print(f"{C.CYAN}[SITE] {C.WHITE}On the OAuth2 page of your bot, add this redirect: {site}/callback")
        secret = getpass("  The client secret, on the same page (hidden, Enter to keep the current one): ").strip()
        secret = secret or current.get("DISCORD_CLIENT_SECRET", "")
        # The last one is for Docker: it also starts the part that makes the https:// certificate
        values.update(SITE_URL=site, DISCORD_CLIENT_SECRET=secret, COMPOSE_PROFILES="site")

    if not os.path.exists(ENV_PATH):
        os.close(os.open(ENV_PATH, os.O_CREAT | os.O_WRONLY, 0o600))      # only this user can read it
    for name, value in values.items():
        set_key(ENV_PATH, name, value)
    print(f"{C.GREEN}[SUCCESS] {C.WHITE}Saved in .env. Never share this file.\n")
    return True
