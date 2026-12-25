import asyncio

import discord

from core.deals import CLOSED
from core.errors import dealError
from functions.functions import is_staff
from functions.tickets import save_transcript
from views.dealView.dealButton import UID, dealButton


class closeButton(dealButton, template=rf"mm:close:{UID}"):
    action = "close"
    label = "Close the ticket"
    emoji = "🗑️"
    style = discord.ButtonStyle.gray

    async def click(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.get(self.uid)
        if interaction.user.id not in (deal.sender, deal.receiver) and not is_staff(interaction):
            raise dealError("Only the two people of this deal can do that.")
        if deal.state not in CLOSED:
            raise dealError("This deal is not finished.")
        await interaction.response.send_message("Ticket will be deleted in 5 seconds")
        await save_transcript(interaction.client, deal, interaction.channel)
        await asyncio.sleep(5)
        await interaction.channel.delete(reason=f"Deal {self.uid} closed by {interaction.user}")
