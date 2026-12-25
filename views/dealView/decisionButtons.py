import discord
from discord.ui import Label, Modal, TextInput

from core.errors import dealError
from functions.functions import clean, guarded, is_staff, unauthorized
from functions.tickets import announce, log_deal, refresh
from views.dealView.confirmModal import confirmModal
from views.dealView.dealButton import UID, dealButton


class releaseButton(dealButton, template=rf"mm:release:{UID}"):
    action = "release"
    label = "I got my item"
    emoji = "✅"
    style = discord.ButtonStyle.green

    async def click(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != interaction.client.deals.get(self.uid).sender:
            raise dealError("Only the sender can release the money.")
        await interaction.response.send_modal(confirmModal(
            title="Release the money",
            text="The receiver will get the money. **This can't be undone.** Check your item first.",
            word="release",
            action=self.release
        ))

    async def release(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.release(self.uid, interaction.user.id)
        await interaction.response.defer()
        await refresh(interaction.client, deal)
        await announce(interaction.client, deal, "releasing")


class refundButton(dealButton, template=rf"mm:refund:{UID}"):
    action = "refund"
    label = "Refund the sender"
    emoji = "⛔"
    style = discord.ButtonStyle.gray

    async def click(self, interaction: discord.Interaction) -> None:
        if interaction.user.id != interaction.client.deals.get(self.uid).receiver:
            raise dealError("Only the receiver can send the money back. Open a dispute if there is a problem.")
        await interaction.response.send_modal(confirmModal(
            title="Refund the sender",
            text="The sender will get the money back and you will not be paid. **This can't be undone.**",
            word="refund",
            action=self.refund
        ))

    async def refund(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.refund(self.uid, interaction.user.id)
        await interaction.response.defer()
        await refresh(interaction.client, deal)
        await announce(interaction.client, deal, "refunding")


class disputeModal(Modal):
    def __init__(self, uid: str) -> None:
        super().__init__(title="Open a dispute")
        self.uid = uid
        self.reason = TextInput(style=discord.TextStyle.long, placeholder="Example: the files are missing", max_length=300)
        self.add_item(Label(text="What is the problem?", description="The money stays locked until the staff decides.", component=self.reason))

    @guarded
    async def on_submit(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.dispute(self.uid, interaction.user.id, self.reason.value)
        await interaction.response.defer()
        await refresh(interaction.client, deal)
        await announce(interaction.client, deal, "disputed")
        await log_deal(interaction.client, deal, f"Dispute opened by {interaction.user.mention}: *{clean(deal.reason)}*")


class disputeButton(dealButton, template=rf"mm:dispute:{UID}"):
    action = "dispute"
    label = "Dispute"
    emoji = "🚨"
    style = discord.ButtonStyle.red

    async def click(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.get(self.uid)
        if interaction.user.id not in (deal.sender, deal.receiver):
            raise dealError("Only the two people of this deal can do that.")
        await interaction.response.send_modal(disputeModal(self.uid))


class resolveButton(dealButton, template=r"mm:never"):
    toReceiver: bool

    async def click(self, interaction: discord.Interaction) -> None:
        if not is_staff(interaction):
            return await unauthorized(interaction)
        await interaction.response.send_modal(confirmModal(
            title=self.label,
            text="Read the ticket before you decide. **This can't be undone.**",
            word="decide",
            action=self.resolve
        ))

    async def resolve(self, interaction: discord.Interaction) -> None:
        deal = interaction.client.deals.resolve(self.uid, interaction.user.id, self.toReceiver)
        await interaction.response.defer()
        await refresh(interaction.client, deal)
        await announce(interaction.client, deal, deal.state)
        winner = "receiver" if self.toReceiver else "sender"
        await log_deal(interaction.client, deal, f"Dispute closed by {interaction.user.mention} in favor of the **{winner}**")


class payReceiver(resolveButton, template=rf"mm:payreceiver:{UID}"):
    action = "payreceiver"
    label = "Pay the receiver"
    emoji = "⭐"
    toReceiver = True


class paySender(resolveButton, template=rf"mm:paysender:{UID}"):
    action = "paysender"
    label = "Refund the sender"
    emoji = "✨"
    style = discord.ButtonStyle.gray
    toReceiver = False
