import discord
from discord.ui import Button, DynamicItem

from functions.functions import guarded

UID = r"(?P<uid>[a-z0-9]{4}(?:-[a-z0-9]{4}){2})"


class dealButton(DynamicItem[Button], template=r"mm:never"):
    """
    Base of every deal button. The custom_id holds the uid of the deal, so the buttons still
    work after a restart. Each child sets its look and writes `click`.
    """
    action: str
    label: str
    emoji: str
    style: discord.ButtonStyle = discord.ButtonStyle.blurple

    def __init__(self, uid: str) -> None:
        self.uid = uid
        super().__init__(Button(style=self.style, label=self.label, emoji=self.emoji, custom_id=f"mm:{self.action}:{uid}"))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: Button, match) -> "dealButton":
        return cls(match["uid"])

    @guarded
    async def callback(self, interaction: discord.Interaction) -> None:
        await self.click(interaction)

    async def click(self, interaction: discord.Interaction) -> None:
        raise NotImplementedError
