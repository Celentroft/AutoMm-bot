import discord
from discord.ui import Button, DynamicItem

from core.deals import AWAITING
from functions.functions import guarded
from functions.tickets import announce, refresh
from views.dealView.dealButton import UID


class confirmRoles(DynamicItem[Button], template=rf"mm:confirm:{UID}:(?P<terms>\d+)"):
    """Holds the version of the deal that was on the card: nobody can confirm terms they did not see."""

    def __init__(self, uid: str, terms: int, disabled: bool = False) -> None:
        self.uid = uid
        self.terms = terms
        super().__init__(Button(
            style=discord.ButtonStyle.green,
            label="Confirm",
            emoji="✅",
            custom_id=f"mm:confirm:{uid}:{terms}",
            disabled=disabled
        ))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: Button, match) -> "confirmRoles":
        return cls(match["uid"], int(match["terms"]))

    @guarded
    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        deal = await interaction.client.deals.confirm(self.uid, interaction.user.id, self.terms)
        await refresh(interaction.client, deal)
        if deal.state == AWAITING:
            await announce(interaction.client, deal, "awaiting")
