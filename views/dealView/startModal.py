from typing import Optional

import discord
from discord import SelectDefaultValue, SelectDefaultValueType, TextStyle
from discord.ui import Label, Modal, RadioGroup, TextInput, UserSelect

from core.errors import dealError
from functions.functions import guarded, load_json
from functions.tickets import open_ticket


class startModal(Modal):
    def __init__(self, partner: Optional[discord.Member] = None) -> None:
        super().__init__(title="New deal")
        chosen = [SelectDefaultValue(id=partner.id, type=SelectDefaultValueType.user)] if partner else []
        self.partner = UserSelect(placeholder="Pick a member", required=True, default_values=chosen)
        self.role = RadioGroup(required=True)
        self.role.add_option(label="Sender", value="sender", description="I pay")
        self.role.add_option(label="Receiver", value="receiver", description="I deliver the item and I get paid")
        self.item = TextInput(placeholder="Example: logo for my server", max_length=100)
        self.price = TextInput(placeholder="Example: 25€, $30 or 0.5 LTC", max_length=20)
        self.details = TextInput(style=TextStyle.long, placeholder="Terms, delivery time, warranty...", max_length=600, required=False)

        alone = "Alone? Pick me, I play the other person." if load_json()['mode'] == "demo" else None
        self.add_item(Label(text="Who are you dealing with?", description=alone, component=self.partner))
        self.add_item(Label(text="What is your role?", component=self.role))
        self.add_item(Label(text="Which item are you dealing?", component=self.item))
        self.add_item(Label(text="How much does the sender pay for all?", description="You pick the crypto in the ticket.", component=self.price))
        self.add_item(Label(text="Describe the deal", component=self.details))

    @guarded
    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        partner = self.partner.values[0]
        if not isinstance(partner, discord.Member):
            raise dealError("This user is not on this server.")
        if partner.bot and not (partner.id == interaction.client.user.id and load_json()['mode'] == "demo"):
            raise dealError("You can't make a deal with a bot.")
        channel = await open_ticket(interaction, partner, self.role.value == "sender", self.item.value, self.price.value, self.details.value)
        await interaction.followup.send(f"Your ticket is opened in {channel.mention}", ephemeral=True)
