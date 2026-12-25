import discord

from functions.tickets import refresh
from views.dealView.dealButton import UID, dealButton


class swapRoles(dealButton, template=rf"mm:swap:{UID}"):
    action = "swap"
    label = "Swap roles"
    emoji = "🔁"
    style = discord.ButtonStyle.gray

    async def click(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.swap(self.uid, interaction.user.id)
        await interaction.response.defer()
        await refresh(interaction.client, deal)
