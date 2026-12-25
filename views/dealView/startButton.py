import discord
from discord.ui import Button, DynamicItem

from views.dealView.startModal import startModal


class startButton(DynamicItem[Button], template=r"mm:start"):
    def __init__(self) -> None:
        super().__init__(Button(
            style=discord.ButtonStyle.blurple,
            label="Start MiddleMan",
            emoji="⭐",
            custom_id="mm:start"
        ))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: Button, match) -> "startButton":
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(startModal())
