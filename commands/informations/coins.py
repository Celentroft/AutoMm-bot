import discord
from discord import app_commands
from discord.ext import commands

from core.cardBuilder import cardBuilder
from functions.emojis import icon
from functions.functions import footer


class coins(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="coins", description="Show the accepted coins and their fees")
    @app_commands.guild_only()
    async def coinsList(self, interaction: discord.Interaction) -> None:
        deals = self.bot.deals
        lines = [
            f"{icon(symbol)}**{symbol}** ・ " + ", ".join(f"{c.network.name} `${c.cost:.2f}`" for c in deals.of_symbol(symbol))
            for symbol in deals.symbols(interaction.guild_id)
        ]
        await interaction.response.send_message(ephemeral=True, view=cardBuilder(
            title="`🪙`・Accepted coins",
            description="*What the network takes from a payout, about and in USD. Apirone, the service that holds the money, "
                "also takes 1%. The bot takes nothing.*",
            blocks=["\n".join(lines)],
            footer=footer()
        ))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(coins(bot))
