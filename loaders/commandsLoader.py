from pathlib import Path
from typing import List

from discord.ext import commands


def files_of(folder: str) -> List[str]:
    """commands/deals/deal.py -> commands.deals.deal"""
    return [".".join(file.with_suffix("").parts) for file in sorted(Path(folder).rglob("*.py"))]


async def load_folder(bot: commands.Bot, folder: str) -> int:
    # No try here: a bot that holds money must not run with a piece missing
    files = files_of(folder)
    for file in files:
        await bot.load_extension(file)
    return len(files)


class commandsLoader:
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def load_commands(self) -> int:
        return await load_folder(self.bot, "commands")
