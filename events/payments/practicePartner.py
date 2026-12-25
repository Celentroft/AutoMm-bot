import time

import discord
from discord.ext import commands, tasks

from core.database import Deal
from core.deals import AWAITING, DISPUTED, FUNDED, OPEN, REFUNDING, RELEASING, ROLES
from core.errors import chainError, dealError
from functions.functions import load_json
from functions.tickets import announce, log_deal, payout_news, refresh

TICK = 3                    # seconds
PAUSE = 5                   # seconds before it plays, so there is something to see at each step
DECIDE = 20                 # a dispute needs a staff member who is not in the deal: alone, nobody is


class practicePartner(commands.Cog):
    """Only in the demo mode: pick the bot as the other person, and it plays its role. One account is enough to try a whole deal."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        if load_json()['mode'] == "demo":
            self.practice.start()

    async def cog_unload(self) -> None:
        self.practice.cancel()

    @tasks.loop(seconds=TICK)
    async def practice(self) -> None:
        for deal in self.bot.db.deals(OPEN):
            if self.bot.user.id not in (deal.sender, deal.receiver) or time.time() - deal.updated < PAUSE:
                continue
            try:
                await self.play(deal)
            except (chainError, dealError, discord.HTTPException) as e:
                print(f"{self.bot.C.YELLOW}[DEMO] {self.bot.C.WHITE}{deal.uid}: {e}")

    async def play(self, deal: Deal) -> None:
        me, deals = self.bot.user.id, self.bot.deals
        if deal.state == ROLES and (deal.receiverOk if me == deal.sender else deal.senderOk):
            deal = await deals.confirm(deal.uid, me, deal.terms)
            await refresh(self.bot, deal)
            if deal.state == AWAITING:
                await announce(self.bot, deal, "awaiting")
        elif deal.state == FUNDED and me == deal.sender:
            deal = deals.release(deal.uid, me)
            await refresh(self.bot, deal)
            await announce(self.bot, deal, "releasing")
        elif deal.state in (RELEASING, REFUNDING) and me == deals.payee(deal):
            plan = await deals.prepare(deal.uid, me, "the wallet of the bot")
            deal = await deals.pay(deal.uid, me, plan)
            await refresh(self.bot, deal)
            await payout_news(self.bot, deal)
        elif deal.state == DISPUTED and time.time() - deal.updated >= DECIDE:
            deal = deals.resolve(deal.uid, 0, toReceiver=me != deal.receiver)
            await refresh(self.bot, deal)
            await announce(self.bot, deal, deal.state)
            await log_deal(self.bot, deal, "Dispute closed by the demo")

    @practice.before_loop
    async def before_practice(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(practicePartner(bot))
