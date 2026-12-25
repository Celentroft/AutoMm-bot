import discord
from discord import app_commands
from discord.ext import commands

from core.cardBuilder import cardBuilder
from functions.functions import check_perms, footer


class whitelist(commands.GroupCog, name="whitelist", description="Who else can set up the bot on this server"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def answer(self, interaction: discord.Interaction, title: str, text: str) -> None:
        await interaction.response.send_message(ephemeral=True, view=cardBuilder(title=title, description=text, footer=footer()))

    @app_commands.command(name="add", description="Add a user into the whitelist")
    async def whitelistAdd(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if not await check_perms(interaction, 3):
            return
        if not self.bot.db.whitelist_add(interaction.guild_id, member.id):
            return await self.answer(interaction, "`🔎`・Whitelist", f"*Member {member.mention}`{member.id}` is already in the whitelist.*")
        await self.answer(interaction, "`✅`・Whitelist", f"*Member {member.mention}`{member.id}` successfully added to the whitelist.*")

    @app_commands.command(name="remove", description="Remove a user from the whitelist")
    async def whitelistRemove(self, interaction: discord.Interaction, user: discord.User) -> None:
        if not await check_perms(interaction, 3):
            return
        if not self.bot.db.whitelist_remove(interaction.guild_id, user.id):
            return await self.answer(interaction, "`🔎`・Whitelist", f"*Member {user.mention}`{user.id}` is not in the whitelist.*")
        await self.answer(interaction, "`✅`・Whitelist", f"*Member {user.mention}`{user.id}` successfully removed from the whitelist.*")

    @app_commands.command(name="list", description="Show all members in the whitelist")
    async def whitelistList(self, interaction: discord.Interaction) -> None:
        if not await check_perms(interaction, 3):
            return
        members = self.bot.db.whitelist(interaction.guild_id)
        joined = "\n".join(f"> <@{memberId}>`{memberId}`" for memberId in members[:60])
        await self.answer(interaction, "`✨`・Whitelist", joined or "*Nobody is in the whitelist.*")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(whitelist(bot))
