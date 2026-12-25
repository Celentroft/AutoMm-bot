"""
Draws the cards of the bot like Discord does, without Discord: python tools/preview.py

The cards are the real ones, made by the code of the bot with fake deals. Used to check the design,
and for the pictures of the README.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import discord

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.database import Deal  # noqa: E402
from core.deals import AWAITING, COMPLETED, DETECTED, DISPUTED, FUNDED, RELEASING, ROLES  # noqa: E402
from core.payImage import pay_image  # noqa: E402
from functions import emojis  # noqa: E402
from tests.fakes import (  # noqa: E402
    CATEGORY,
    GUILD,
    LOGS,
    RECEIVER,
    SENDER,
    STAFF_ROLE,
    VOUCHES,
    fakeBot,
    fakeInteraction,
    make_deals,
)
from views.dealView import dealCard  # noqa: E402
from views.setupView.setupCard import setupCard  # noqa: E402
from web.cardHtml import cardHtml  # noqa: E402

NAMES = {SENDER: "leo", RECEIVER: "mina", CATEGORY: "📁 middleman", LOGS: "# mm-logs", VOUCHES: "# vouches", STAFF_ROLE: "@staff"}
CSS = Path("web/static/card.css").read_text(encoding="utf-8") + "* { box-sizing: border-box; margin: 0 } body { padding: 24px; width: 640px }"


def find_browser() -> str:
    """Chrome, Chromium or Edge: they can take a picture of a page without a window."""
    names = ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge")
    paths = [shutil.which(name) for name in names] + ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    for folder in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        for path in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
            paths.append(str(Path(os.environ.get(folder, "."), path)))
    for path in paths:
        if path and Path(path).is_file():
            return path
    sys.exit("Chrome, Chromium or Edge is needed to draw the cards")


def cards() -> dict:
    deals = make_deals()
    emojis.EMOJIS.update({f.stem: discord.PartialEmoji(name=f.stem, id=1) for f in emojis.ICONS})
    for uid, partner, stars in (("a", 501, 5), ("b", 502, 5), ("c", 503, 4)):
        done = Deal(uid=uid, guild=GUILD, opener=partner, sender=partner, receiver=RECEIVER, item="x", details="", price="1", currency="EUR",
                    state=COMPLETED, created=1, updated=1, usd=20)
        deals.db.add_deal(done)
        deals.db.add_vouch(done, partner, stars, "")

    def deal(state: str, **values) -> Deal:
        values = {"address": "TEXAMPLEexampleEXAMPLEexampleEXAMP", "due": 28_580_000, "received": 28_580_000, "fee": 1_790_000, **values}
        return Deal(
            uid="7kq2-m4xd-p9ta", guild=GUILD, opener=SENDER, sender=SENDER, receiver=RECEIVER, item="Logo for a server",
            details="3 ideas, PNG and SVG files, delivered in 2 days", price="25", currency="EUR", state=state, created=1, updated=1,
            coin="usdt@trx", expires=int(time.time()) + 3500, **values
        )
    show = {
        "roles": deal(ROLES, address=None, senderOk=1),
        "pay": deal(AWAITING, received=0),
        "detected": deal(DETECTED),
        "funded": deal(FUNDED),
        "dispute": deal(DISPUTED, reason="The SVG files are missing"),
        "payout": deal(RELEASING, payoutTo="receiver"),
        "done": deal(COMPLETED, payoutTo="receiver", payoutAddress="TEXAMPLEwalletOFminaEXAMPLEwallet", paid=26_790_000, txid="4f1c9e07a2b85d63" * 4)
    }

    def qr(_: str):
        return pay_image("This is only an example, nothing to pay here")
    result = {name: dealCard.deal_card(d, deals, qr) for name, d in show.items()}
    bot = fakeBot(deals)
    return {"panel": dealCard.panel_card(deals, GUILD), **result, "setup": setupCard(bot, fakeInteraction(bot, 1))}


def main() -> None:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "preview")
    target.mkdir(parents=True, exist_ok=True)
    browser, jobs = find_browser(), []
    with tempfile.TemporaryDirectory() as folder:
        for name, card in cards().items():
            files = {}
            for file in card.files:
                path = Path(folder, f"{name}-{file.filename}")
                path.write_bytes(file.fp.read())
                files[file.filename] = path.as_uri()
            page = Path(folder, f"{name}.html")
            drawer = cardHtml(NAMES, files.get, lambda name: (ROOT / "assets" / "coins" / f"{name}.png").as_uri())
            body = "".join(map(drawer.draw, card.to_components()))
            page.write_text(f"<meta charset='utf-8'><style>{CSS}</style><body class='discord'>{body}", encoding="utf-8")
            jobs.append(subprocess.Popen([
                browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2", "--window-size=640,1300",
                f"--user-data-dir={Path(folder, name)}", "--allow-file-access-from-files",
                f"--screenshot={(target / f'{name}.png').resolve()}", page.as_uri()
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for job in jobs:
            job.wait(60)
    from PIL import Image, ImageChops
    for file in target.glob("*.png"):
        with Image.open(file) as image:
            image = image.convert("RGB")
        # Cuts the empty space under the card
        box = ImageChops.difference(image, Image.new("RGB", image.size, image.getpixel((0, 0)))).getbbox()
        image.crop((0, 0, image.width, min(image.height, box[3] + 48))).save(file, optimize=True)
    print(f"{len(jobs)} cards in {target}")


if __name__ == "__main__":
    main()
