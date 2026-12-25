import discord
from discord.ui import Label, Modal, RadioGroup, TextInput

from core.deals import COMPLETED, REFUNDED
from core.errors import dealError
from functions.functions import guarded
from functions.tickets import send_vouch
from views.dealView.dealButton import UID, dealButton


class vouchModal(Modal):
    def __init__(self, uid: str) -> None:
        super().__init__(title="Rate the other person")
        self.uid = uid
        self.stars = RadioGroup(required=True)
        for number, text in ((5, "Perfect"), (4, "Good"), (3, "Fine"), (2, "Not great"), (1, "Bad")):
            self.stars.add_option(label="★" * number, value=str(number), description=text)
        self.text = TextInput(placeholder="Fast and honest, thanks!", max_length=200, required=False)
        self.add_item(Label(text="How was it?", component=self.stars))
        self.add_item(Label(text="One word about the deal", component=self.text))

    @guarded
    async def on_submit(self, interaction: discord.Interaction) -> None:
        bot = interaction.client
        deal = bot.deals.get(self.uid)
        if not bot.db.add_vouch(deal, interaction.user.id, int(self.stars.value), self.text.value.strip()):
            raise dealError("You already rated this deal.")
        await interaction.response.send_message("*Thanks, your rating is saved !*", ephemeral=True)
        await send_vouch(bot, deal, interaction.user.id, int(self.stars.value), self.text.value)


class vouchButton(dealButton, template=rf"mm:vouch:{UID}"):
    action = "vouch"
    label = "Rate the other person"
    emoji = "⭐"

    async def click(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.get(self.uid)
        if interaction.user.id not in (deal.sender, deal.receiver) or deal.state not in (COMPLETED, REFUNDED):
            raise dealError("Only the two people of this deal can rate it.")
        await interaction.response.send_modal(vouchModal(self.uid))
