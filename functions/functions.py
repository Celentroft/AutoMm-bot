import functools
import json
import re
import secrets
import string
import sys
import traceback
import unicodedata
from typing import Any, Dict

import discord

from core.errors import chainError, dealError

CONFIG_PATH = "config.json"
CONFIG_DEFAULTS: Dict[str, Any] = {
    "buyer": [],
    "color": "3DDC97",
    "footer": "MiddleMan bot by scarlxrd",
    "mode": "main",
    "max_deal": 1000,
    "payment_timeout": 60,
    "close_after": 24,
    "transcripts": False,
    "support": "https://github.com/Celentroft/AutoMm-bot/issues"
}


@functools.lru_cache(maxsize=1)
def load_json() -> Dict[str, Any]:
    try:
        with open(CONFIG_PATH, encoding='utf-8') as f:
            config = {**CONFIG_DEFAULTS, **json.load(f)}
    except FileNotFoundError:
        config = dict(CONFIG_DEFAULTS)
    if "demo" in sys.argv[1:]:          # python main.py demo: to try it without touching config.json
        config['mode'] = "demo"
    return check_config(config)


def _link(url: Any) -> str:
    if not re.fullmatch(r"https://[^\s\"'<>]+", str(url)):
        raise ValueError(url)
    return str(url)


def check_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Says at the start what is wrong in config.json, not in the middle of a deal."""
    if config['mode'] not in ("main", "test", "demo"):
        raise ValueError(f"\"mode\" is \"main\", \"test\" or \"demo\", not \"{config['mode']}\"")
    for key, check in {
        "buyer": lambda ids: [int(i) for i in (ids if isinstance(ids, list) else [ids]) if i],
        "color": lambda color: f"{int(str(color).lstrip('#'), 16) & 0xFFFFFF:06X}",
        "footer": lambda text: str(text)[:100], "max_deal": float, "payment_timeout": int,
        "close_after": lambda hours: max(0, int(hours)), "transcripts": bool, "support": _link
    }.items():
        try:
            config[key] = check(config[key])
        except (TypeError, ValueError):
            raise ValueError(f"\"{key}\" can't be \"{config[key]}\"") from None
    return config


def embed_color() -> int:
    return int(load_json()['color'].lstrip("#"), 16)


def footer(uid: str | None = None) -> str:
    config = load_json()
    text = config['footer'] + {"main": "", "test": " | TEST COINS, WORTH NOTHING", "demo": " | DEMO, NOTHING IS REAL"}[config['mode']]
    return f"{text} | uid: {uid}" if uid else text


def gen_uid(lenght: int = 3, long: int = 4) -> str:
    letters = string.ascii_lowercase + string.digits
    return "-".join("".join(secrets.choice(letters) for _ in range(long)) for _ in range(lenght))


def money(price: str, currency: str) -> str:
    symbol = {"EUR": "€", "USD": "$", "GBP": "£"}.get(currency)
    return f"{price}{symbol}" if symbol else f"{price} {currency}"


def plural(number: int, one: str, many: str = "") -> str:
    return f"{number} {one}" if number == 1 else f"{number} {many or one + 's'}"


def visible(text: str) -> str:
    """Without the hidden characters, that can write a text backwards or hide a part of it."""
    return "".join(c for c in text if c in "\n\u200d" or not unicodedata.category(c).startswith("C"))


def clean(text: str) -> str:
    """Text typed by a member: no ping, no link, no formatting, no fake card."""
    # discord.utils.escape_markdown() only stops the first [link](url) of a text
    text = re.sub(r"([\\`*_~|\[\]()<>#:/-])", r"\\\1", " ".join(visible(text).split()))
    return discord.utils.escape_mentions(text)


async def notice(interaction: discord.Interaction, title: str, description: str) -> None:
    """A small private card. Works before and after the interaction was answered."""
    from core.cardBuilder import cardBuilder
    card = cardBuilder(title=title, description=f"*{description}*")
    if interaction.response.is_done():
        await interaction.followup.send(view=card, ephemeral=True)
    else:
        await interaction.response.send_message(view=card, ephemeral=True)


async def unauthorized(interaction: discord.Interaction) -> None:
    await notice(interaction, "`❌`・Unauthorized Command", "You cannot use this interaction.")


def is_buyer(interaction: discord.Interaction) -> bool:
    return interaction.user.id in interaction.client.buyers


def is_admin(interaction: discord.Interaction) -> bool:
    """The people who manage this server on Discord. The bot can be on many servers, each one has its own admins."""
    return is_buyer(interaction) or interaction.permissions.manage_guild


def is_whitelisted(interaction: discord.Interaction) -> bool:
    return is_admin(interaction) or interaction.user.id in interaction.client.db.whitelist(interaction.guild_id)


def is_staff(interaction: discord.Interaction) -> bool:
    staffRole = interaction.client.db.guild(interaction.guild_id)['staff']
    return is_whitelisted(interaction) or any(r.id == staffRole for r in getattr(interaction.user, 'roles', []))


async def check_perms(interaction: discord.Interaction, number: int) -> bool:
    """1: staff / 2: whitelist / 3: admins of the server / 4: owner of the bot. Each one also includes the next ones"""
    allowed = interaction.guild is not None and {1: is_staff, 2: is_whitelisted, 3: is_admin, 4: is_buyer}[number](interaction)
    if not allowed:
        await unauthorized(interaction)
    return allowed


def guarded(function):
    """Turns the expected problems of a button, a modal or a command into a message for the user."""
    @functools.wraps(function)
    async def wrapper(self, interaction: discord.Interaction, *args, **kwargs):
        try:
            return await function(self, interaction, *args, **kwargs)
        except dealError as e:
            await notice(interaction, "`🔎`・MiddleMan", str(e))
        except chainError as e:
            print(f"[CHAIN] {e}")
            await notice(interaction, "`📡`・Network", "The network does not answer. Nothing was changed, try again in a minute.")
        except Exception:
            traceback.print_exc()
            await notice(interaction, "`❌`・Error", "Something went wrong on my side. Look at the card before you try again.")
    return wrapper


async def alert_owners(bot, text: str) -> None:
    """A private message to the owners of the bot, for the problems that the staff of a server can't fix."""
    print(f"{bot.C.YELLOW}[ALERT] {bot.C.WHITE}{text}")
    for userId in bot.buyers:
        try:
            await (bot.get_user(userId) or await bot.fetch_user(userId)).send(text[:2000])
        except discord.HTTPException as e:
            print(f"[ALERT] I can't write to {userId}: {e}")
