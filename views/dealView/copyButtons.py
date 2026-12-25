import discord

from core.errors import dealError
from functions.amounts import ask
from views.dealView.dealButton import UID, dealButton


class copyAddress(dealButton, template=rf"mm:address:{UID}"):
    action = "address"
    label = "Copy Address"
    emoji = "🧾"

    async def click(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.get(self.uid)
        if interaction.user.id != deal.sender:
            raise dealError("Only the sender can copy this address.")
        # Alone in its message: one long press copies it on a phone
        await interaction.response.send_message(deal.address, ephemeral=True)


class copyAmount(dealButton, template=rf"mm:amount:{UID}"):
    action = "amount"
    label = "Copy Amount"
    emoji = "🪙"
    style = discord.ButtonStyle.gray

    async def click(self, interaction: discord.Interaction) -> None:
        deals = interaction.client.deals
        deal = deals.get(self.uid)
        if interaction.user.id != deal.sender:
            raise dealError("Only the sender can copy this amount.")
        await interaction.response.send_message(ask(deal.due - deal.received, deals.coin(deal)), ephemeral=True)
