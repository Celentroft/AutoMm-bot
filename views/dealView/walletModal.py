import discord
from discord.ui import Button, Label, Modal, TextInput

from core.apirone import payoutPlan
from core.cardBuilder import cardBuilder
from core.coins import coinInfo
from core.errors import dealError
from functions.amounts import show
from functions.functions import footer, guarded
from functions.tickets import payout_news, refresh
from views.dealView.dealButton import UID, dealButton


class sendButton(Button):
    """Not persistent on purpose: after a restart the user types the address again."""

    def __init__(self, uid: str, plan: payoutPlan) -> None:
        self.uid = uid
        self.plan = plan
        super().__init__(style=discord.ButtonStyle.green, label="Send it", emoji="✅")

    @guarded
    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        bot = interaction.client
        deal = await bot.deals.pay(self.uid, interaction.user.id, self.plan)
        await interaction.edit_original_response(view=cardBuilder(
            title="`✅`・Address saved",
            description="*Your money is on its way. Follow it in the ticket.*"
        ))
        await refresh(bot, deal)
        await payout_news(bot, deal)


class walletModal(Modal):
    def __init__(self, uid: str, coin: coinInfo) -> None:
        net = coin.network
        super().__init__(title=f"Your {coin.symbol} address")
        self.uid = uid
        self.wallet = TextInput(placeholder=net.example, max_length=150)
        self.add_item(Label(
            text=f"{coin.symbol} address, on {net.name} only",
            description=net.warning or "Copy it from your wallet, don't type it.",
            component=self.wallet
        ))

    @guarded
    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        deals = interaction.client.deals
        coin = deals.coin(deals.get(self.uid))
        plan = await deals.prepare(self.uid, interaction.user.id, self.wallet.value)
        await interaction.followup.send(ephemeral=True, view=cardBuilder(
            title="`🧾`・Check before sending",
            description=(
                f"> **Address:** `{plan.address}`\n"
                f"> **You receive:** `{show(plan.amount, coin)}` on {coin.network.name}\n"
                f"> **Fees:** `{show(plan.fee, coin)}`\n\n"
                "*Is it really your address? A payment on the blockchain can't be undone.*"
                + (f"\n**{coin.network.warning}**" if coin.network.warning else "")
            ),
            rows=[[sendButton(self.uid, plan)]],
            footer=footer(self.uid),
            timeout=600
        ))


class walletButton(dealButton, template=rf"mm:wallet:{UID}"):
    action = "wallet"
    label = "Enter my address"
    emoji = "🧾"
    style = discord.ButtonStyle.green

    async def click(self, interaction: discord.Interaction) -> None:
        deals = interaction.client.deals
        deal = deals.get(self.uid)
        if interaction.user.id != deals.payee(deal):
            raise dealError("Only the person who gets the money can type the address.")
        await interaction.response.send_modal(walletModal(self.uid, deals.coin(deal)))
