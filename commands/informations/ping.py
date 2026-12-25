import discord
from discord import app_commands
from discord.ext import commands


class ping(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ping", description="Show bot latency")
    async def ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(f"pong ! `{self.bot.latency * 1000:.0f} ms`", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ping(bot))
