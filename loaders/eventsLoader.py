from discord.ext import commands

from loaders.commandsLoader import load_folder


class eventsLoader:
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def load_events(self) -> int:
        return await load_folder(self.bot, "events")
