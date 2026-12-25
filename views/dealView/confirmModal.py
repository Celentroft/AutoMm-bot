from typing import Awaitable, Callable

import discord
from discord.ui import Label, Modal, TextDisplay, TextInput

from core.errors import dealError
from functions.functions import guarded


class confirmModal(Modal):
    """For the clicks that can't be undone: the user reads what happens and types one word."""

    def __init__(self, title: str, text: str, word: str, action: Callable[[discord.Interaction], Awaitable[None]]) -> None:
        super().__init__(title=title)
        self.word = word
        self.action = action
        self.answer = TextInput(placeholder=word, max_length=20)
        self.add_item(TextDisplay(text))
        self.add_item(Label(text=f"Type \"{word}\" to confirm", component=self.answer))

    @guarded
    async def on_submit(self, interaction: discord.Interaction) -> None:
        if self.answer.value.strip().lower() != self.word:
            raise dealError(f"You did not type `{self.word}`. Nothing was changed.")
        await self.action(interaction)
