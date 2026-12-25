import discord

from functions.functions import is_staff
from functions.tickets import log_deal, refresh
from views.dealView.dealButton import UID, dealButton


class cancelButton(dealButton, template=rf"mm:cancel:{UID}"):
    action = "cancel"
    label = "Cancel"
    emoji = "❌"
    style = discord.ButtonStyle.red

    async def click(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        deal = await interaction.client.deals.cancel(self.uid, interaction.user.id, staff=is_staff(interaction))
        await refresh(interaction.client, deal)
        await log_deal(interaction.client, deal, f"Cancelled by {interaction.user.mention}")
