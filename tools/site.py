"""
Shows the website without Discord and without a token: python tools/site.py, then http://localhost:8080

The pages are the real ones. The servers are made up, and "Log in" opens a session right away.
"""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import discord  # noqa: E402

from functions.emojis import EMOJIS, ICONS  # noqa: E402
from tests.fakes import fakeBot, fakeLogin, make_deals  # noqa: E402
from web.website import website  # noqa: E402


async def main() -> None:
    EMOJIS.update({f.stem: discord.PartialEmoji(name=f.stem, id=1) for f in ICONS})
    port = int(os.getenv("PORT", "8080"))
    site = website(fakeBot(make_deals()), f"http://localhost:{port}", 1, "nothing")
    site.login = fakeLogin()
    await site.start("127.0.0.1", port)
    print(f"http://localhost:{port}")
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
