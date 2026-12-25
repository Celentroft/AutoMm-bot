from typing import List, Optional

import discord
from discord.ui import ActionRow, Container, Item, LayoutView, MediaGallery, Separator, TextDisplay

from functions.functions import embed_color


class cardBuilder(LayoutView):
    """
    The embed of Discord's Components V2: text, image and buttons in the same frame.
    Send it with `view=card, files=card.files`, edit it with `view=card, attachments=card.files`.
    """

    def __init__(
            self, *,
            title: str,
            description: str = "",
            color: Optional[int] = None,
            image: Optional[discord.File] = None,
            imageText: Optional[str] = None,
            blocks: Optional[List[str]] = None,
            rows: Optional[List[List[Item]]] = None,
            footer: Optional[str] = None,
            timeout: Optional[float] = None
        ) -> None:
        super().__init__(timeout=timeout)
        self.files: List[discord.File] = [image] if image else []
        container = Container(accent_colour=embed_color() if color is None else color)
        if image:
            container.add_item(MediaGallery(discord.MediaGalleryItem(image, description=imageText)))
        container.add_item(TextDisplay(f"### {title}\n{description}".strip()))
        for block in blocks or []:
            container.add_item(Separator())
            container.add_item(TextDisplay(block))
        if rows:
            container.add_item(Separator())
            for row in rows:
                container.add_item(ActionRow(*row))
        if footer:
            container.add_item(TextDisplay(f"-# {footer}"))
        self.add_item(container)
