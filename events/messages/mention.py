import discord
from discord.ext import commands


class mention(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.reference or self.bot.user not in message.mentions:
            return
        await message.reply("Hey, you can use me using slash commands, try /help !", mention_author=False)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(mention(bot))
