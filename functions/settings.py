"""The settings of a server. The /setup screen and the website both go through here."""
from typing import Any, Dict, List, Tuple

import discord
from discord import ChannelType

from core.errors import dealError
from core.prices import FIAT

NEEDED = ("view_channel", "send_messages", "read_message_history", "manage_channels", "attach_files", "embed_links")
CHANNELS: Dict[str, ChannelType] = {"category": ChannelType.category, "logs": ChannelType.text, "vouches": ChannelType.text}


def find_channel(guild: discord.Guild, channelId: int, kind: ChannelType):
    """A channel of this server and of no other one."""
    channel = guild.get_channel(channelId)
    if channel is None or channel.type != kind:
        raise dealError("This channel is not on this server anymore.")
    return channel


def _check(bot, guild: discord.Guild, key: str, value: Any) -> Tuple[str, Any]:
    if key == "coins":
        symbols = list(dict.fromkeys(c.symbol for c in bot.deals.coins.values()))
        if not set(symbols) & set(value):
            raise dealError("Accept at least one coin.")
        # The refused ones are saved, so a coin added by an update is accepted by default
        return "refused", " ".join(s for s in symbols if s not in value)
    if key == "currency":
        if value not in FIAT:
            raise dealError(f"The currency is one of {', '.join(FIAT)}.")
    elif value is not None and key == "staff":
        if value == guild.default_role.id:
            raise dealError("Not @everyone: the staff sees every ticket and decides the disputes.")
        if guild.get_role(value) is None:
            raise dealError("This role is not on this server anymore.")
    elif value is not None:
        find_channel(guild, value, CHANNELS[key])
    return key, value


def change(bot, guild: discord.Guild, **values: Any) -> None:
    """Checks all the settings, then saves them. `None` removes a channel or the staff role. One is wrong? Nothing changes."""
    for key, value in [_check(bot, guild, key, value) for key, value in values.items()]:
        bot.db.set_guild(guild.id, key, value)


def server_checks(bot, guild: discord.Guild) -> Tuple[List[Tuple[str, bool, str]], bool]:
    """What is right and what is missing on this server: (name, ok, what to do). Then: can the panel be sent?"""
    config = bot.db.guild(guild.id)
    category = guild.get_channel(config['category'] or 0)
    staff = guild.get_role(config['staff'] or 0)
    # The rights that count are the ones the bot has inside the category
    rights = category.permissions_for(guild.me) if category else guild.me.guild_permissions
    missing = [name.replace("_", " ").title() for name in NEEDED if not getattr(rights, name)]
    checks = [
        ("Category", bool(category), "pick one below"),
        ("Staff role", bool(staff), "without it, only the people who manage the server can close a dispute"),
        ("Bot permissions", not missing, "missing: " + ", ".join(missing))
    ]
    if staff and not (staff.mentionable or rights.mention_everyone):
        checks.append(("Staff ping", False, "allow everyone to mention this role, or a dispute will not ring"))
    if category and not missing and not guild.me.guild_permissions.manage_channels:
        checks.append(("Second category", False, "after 50 tickets I need `Manage Channels` on the whole server, not only in this category"))
    return checks, bool(category) and not missing


async def send_panel(bot, guild: discord.Guild, channel: discord.abc.Messageable) -> None:
    from views.dealView.dealCard import panel_card
    card = panel_card(bot.deals, guild.id)
    try:
        await channel.send(view=card, files=card.files)
    except discord.HTTPException as e:
        print(f"[SETUP] {e}")
        raise dealError("I can't write in this channel. Check my permissions.") from None
