"""The icons of the coins. They are uploaded once as emojis of the application, so no server is needed for them."""
import hashlib
from pathlib import Path
from typing import Dict, Optional

import discord

EMOJIS: Dict[str, discord.Emoji] = {}
ICONS = sorted(Path("assets/coins").glob("*.png"))


async def load_emojis(bot: discord.Client) -> None:
    online = {e.name: e for e in await bot.fetch_application_emojis()}
    for file in ICONS:
        image = file.read_bytes()
        # The name changes with the picture, so a new icon replaces the old one
        name = f"{file.stem}_{hashlib.sha256(image).hexdigest()[:6]}"
        try:
            EMOJIS[file.stem] = online.get(name) or await bot.create_application_emoji(name=name, image=image)
            for old in [e for n, e in online.items() if n != name and n.rpartition("_")[0] == file.stem]:
                await old.delete()
        except discord.HTTPException as e:
            print(f"[EMOJI] {file.stem}: {e}")      # the bot works without its icons


def coin_emoji(symbol: str) -> Optional[discord.Emoji]:
    return EMOJIS.get(symbol.lower())


def icon(symbol: str) -> str:
    """The icon in front of a text, nothing when it was not uploaded."""
    emoji = coin_emoji(symbol)
    return f"{emoji} " if emoji else ""
