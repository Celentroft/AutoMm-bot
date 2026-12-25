import discord
from discord import app_commands
from discord.ext import commands

from core.cardBuilder import cardBuilder
from functions.functions import footer


class helpCommand(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="help", description="Show help command")
    async def helpcommand(self, interaction: discord.Interaction) -> None:
        # Read from the bot itself, so this list is never out of date
        lines = [
            f"`/{command.qualified_name}`\n> *{command.description}*"
            for command in sorted(self.bot.tree.walk_commands(), key=lambda c: c.qualified_name)
            if isinstance(command, app_commands.Command)
        ]
        await interaction.response.send_message(ephemeral=True, view=cardBuilder(
            title="`📜`・Help command",
            description="\n".join(lines),
            footer=footer()
        ))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(helpCommand(bot))
