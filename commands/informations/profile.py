from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.cardBuilder import cardBuilder
from functions.functions import clean, footer, plural


class profile(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="profile", description="Show the deals and the ratings of a member")
    @app_commands.guild_only()
    async def profileShow(self, interaction: discord.Interaction, member: Optional[discord.Member] = None) -> None:
        member = member or interaction.user
        stats = self.bot.db.profile(interaction.guild_id, member.id)
        vouches = self.bot.db.vouches(interaction.guild_id, member.id)
        lines = [
            f"> **Finished deals:** `{stats['deals']}` *with {plural(stats['partners'], 'person', 'different people')}*",
            f"> **Volume:** `${stats['usd']:,.0f}`",
            "> **Rating:** " + (f"`{stats['stars']:.1f}★` *({plural(stats['vouches'], 'rating')})*" if stats["vouches"] else "*not rated yet*"),
            f"> **Disputes:** `{stats['disputes']}`"
        ]
        if stats["since"]:
            lines.append(f"> **First deal:** <t:{stats['since']}:D>")
        said = [f"> `{'★' * v['stars']}{'☆' * (5 - v['stars'])}` <@{v['author']}>" + (f" *{clean(v['text'])}*" if v["text"] else "") for v in vouches]
        await interaction.response.send_message(ephemeral=True, view=cardBuilder(
            title="`👤`・Profile",
            description=member.mention,
            blocks=["\n".join(lines)] + (["**Last ratings**\n" + "\n".join(said)] if said else []),
            footer=footer()
        ))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(profile(bot))
