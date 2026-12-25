import discord
from discord import app_commands
from discord.ext import commands

from functions.functions import check_perms
from views.setupView.setupCard import setupCard


class setupCommand(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="setup", description="Set up the MiddleMan and send its panel")
    @app_commands.guild_only()
    async def setupPanel(self, interaction: discord.Interaction) -> None:
        if not await check_perms(interaction, 2):
            return
        await interaction.response.send_message(view=setupCard(self.bot, interaction), ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(setupCommand(bot))
