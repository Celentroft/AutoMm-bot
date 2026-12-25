import discord
from discord.ext import commands

from core.deals import HOLDING
from functions.amounts import show
from functions.functions import alert_owners


class serverEvents(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_guild_join(self, guild: discord.Guild) -> None:
        print(f"{self.bot.C.GREEN}[SERVER] {self.bot.C.WHITE}Added on {guild.name} ({guild.id}), {len(self.bot.guilds)} servers now")

    @commands.Cog.listener()
    async def on_guild_remove(self, guild: discord.Guild) -> None:
        """Somebody removed the bot. The money of the open deals is safe, but nobody can click on a card anymore."""
        print(f"{self.bot.C.YELLOW}[SERVER] {self.bot.C.WHITE}Removed from {guild.name} ({guild.id})")
        held = self.bot.db.deals(HOLDING, guild.id)
        if not held:
            return
        lines = [f"**I was removed from {discord.utils.escape_markdown(guild.name)}** (`{guild.id}`) with money in {len(held)} open deals:"]
        lines += [
            f"> `{d.uid}` {d.state}, `{show(d.received, self.bot.deals.coin(d))}`, sender <@{d.sender}>, receiver <@{d.receiver}>"
            for d in held[:10] if self.bot.deals.coin(d)
        ]
        await alert_owners(self.bot, "\n".join(lines) + (
            "\nThe money is still there. If I am added again, the deals go on where they were."
        ))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(serverEvents(bot))
