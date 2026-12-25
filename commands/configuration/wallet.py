import discord
from discord import app_commands
from discord.ext import commands

from core.cardBuilder import cardBuilder
from core.deals import OPEN
from core.errors import chainError
from functions.amounts import show
from functions.emojis import icon
from functions.functions import check_perms, footer


class wallet(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="wallet", description="Show the money held by the bot")
    @app_commands.guild_only()
    async def walletShow(self, interaction: discord.Interaction) -> None:
        if not await check_perms(interaction, 4):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        deals = self.bot.deals
        try:
            held = await deals.api.balances()
        except chainError as e:
            return await interaction.followup.send(f"*{e}. Try again in a minute.*", ephemeral=True)
        locked = {key: 0 for key in deals.coins}
        for d in self.bot.db.deals(OPEN):
            if d.coin in locked:
                locked[d.coin] += d.received
        lines = [
            f"> {icon(c.symbol)}`{show(held.get(c.key, 0), c)}` on {c.network.name} ・ *{show(locked[c.key], c)} in open deals*"
            for c in deals.coins.values() if held.get(c.key) or locked[c.key]
        ]
        await interaction.followup.send(ephemeral=True, view=cardBuilder(
            title="`👛`・Wallet",
            description=(
                "*What the account of the bot holds, all servers together. More than the open deals? Somebody paid too much, too late "
                "or with the wrong coin. Move it by hand on the* "
                "[Apirone dashboard](https://apirone.com/dashboard/) *with the account and the key of `.env`.*"
            ),
            blocks=["\n".join(lines) or "*Nothing right now.*"],
            footer=footer()
        ))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(wallet(bot))
