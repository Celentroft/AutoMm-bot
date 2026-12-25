from typing import Any, List

import discord
from discord import ChannelType, SelectOption
from discord.ui import Button, ChannelSelect, RoleSelect, Select

from core.cardBuilder import cardBuilder
from core.errors import dealError
from core.prices import FIAT
from functions.emojis import coin_emoji
from functions.functions import footer, guarded, notice
from functions.settings import change, send_panel, server_checks


class channelSetting(ChannelSelect):
    def __init__(self, bot, key: str, current: int | None, kind: ChannelType, placeholder: str) -> None:
        self.bot = bot
        self.key = key
        super().__init__(
            channel_types=[kind],
            placeholder=placeholder,
            min_values=0,
            default_values=[discord.Object(current)] if current else []
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await save(self.bot, interaction, self.key, self.values[0].id if self.values else None)


class staffSelect(RoleSelect):
    def __init__(self, bot, current: int | None) -> None:
        self.bot = bot
        super().__init__(
            placeholder="🚨 Staff role, for the disputes",
            min_values=0,
            default_values=[discord.Object(current)] if current else []
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await save(self.bot, interaction, "staff", self.values[0].id if self.values else None)


class currencySelect(Select):
    def __init__(self, bot, current: str) -> None:
        self.bot = bot
        super().__init__(
            placeholder="💶 Default currency",
            options=[SelectOption(label=f"Prices in {c}", value=c, description=f"\"25\" means 25 {c}", default=c == current) for c in FIAT]
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await save(self.bot, interaction, "currency", self.values[0])


class coinsSelect(Select):
    def __init__(self, bot, accepted: List[str]) -> None:
        self.bot = bot
        self.symbols = list(dict.fromkeys(c.symbol for c in bot.deals.coins.values()))
        super().__init__(
            placeholder="🪙 Accepted coins",
            min_values=1,
            max_values=len(self.symbols),
            options=[
                SelectOption(label=s, value=s, description=bot.deals.of_symbol(s)[0].name, emoji=coin_emoji(s), default=s in accepted)
                for s in self.symbols
            ]
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await save(self.bot, interaction, "coins", self.values)


class sendPanelButton(Button):
    def __init__(self, bot, ready: bool) -> None:
        self.bot = bot
        super().__init__(style=discord.ButtonStyle.green, label="Send the panel here", emoji="🏆", disabled=not ready)

    @guarded
    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        await send_panel(self.bot, interaction.guild, interaction.channel)
        await interaction.followup.send("*Panel sent !*", ephemeral=True)


async def save(bot, interaction: discord.Interaction, key: str, value: Any) -> None:
    try:
        change(bot, interaction.guild, **{key: value})
    except dealError as e:
        return await notice(interaction, "`🔎`・Setup", str(e))
    await interaction.response.edit_message(view=setupCard(bot, interaction))


class setupCard(cardBuilder):
    """Every setting on one screen. Each choice is saved at once."""

    def __init__(self, bot, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        config = bot.db.guild(guild.id)
        checks, ready = server_checks(bot, guild)
        links = [Button(label="Open on the website", emoji="🌐", url=f"{bot.site.url}/servers/{guild.id}")] if bot.site else []
        super().__init__(
            title="`🔧`・Setup",
            description="*Each choice is saved right away.*",
            blocks=["\n".join(f"> `{'✅' if ok else '❌'}` **{name}**" + ("" if ok else f" ・ *{hint}*") for name, ok, hint in checks)],
            rows=[
                [channelSetting(bot, "category", config['category'], ChannelType.category, "📁 Category of the tickets")],
                [staffSelect(bot, config['staff'])],
                [channelSetting(bot, "logs", config['logs'], ChannelType.text, "📜 Logs channel (optional)")],
                [channelSetting(bot, "vouches", config['vouches'], ChannelType.text, "⭐ Ratings channel (optional)")],
                [coinsSelect(bot, bot.deals.symbols(guild.id))],
                [currencySelect(bot, config['currency'])],
                [sendPanelButton(bot, ready), *links]
            ],
            footer=footer(),
            timeout=900
        )
