import asyncio
import time
from typing import Dict, List

import discord
from discord.ext import commands, tasks

from core.database import Deal
from core.deals import AWAITING, CANCELLED, CLOSED, DETECTED, HOLDING, OPEN, REFUNDING, ROLES, SENDING
from core.errors import chainError, dealError
from functions.functions import alert_owners, load_json
from functions.tickets import (
    REMINDERS,
    announce,
    close_ticket,
    create_channel,
    log_deal,
    payout_news,
    quiet_for,
    refresh,
    reopen_ticket,
)

TICK = 10                   # seconds. A payout is followed at each tick, the rest less often
PAYMENTS = 3                # ticks: every 30 seconds
SLOW = 60                   # ticks: every 10 minutes
DAY = 8640                  # ticks
REMIND = 24 * 3600         # seconds
FORGET = 7 * REMIND         # after a week of reminders, more of them change nothing
STUCK = 3 * 3600            # a payout takes some minutes, one hour on a bad day
LOGS = {
    "funded": "Payment confirmed, the money is locked",
    "cancelled": "Cancelled: nobody paid in time",
    "refunding": "**Late payment** on a cancelled deal, a refund ticket is open"
}


class paymentWatcher(commands.Cog):
    """One loop for all the deals. It reads them from the database, so a restart loses nothing."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.turn = 0
        self.running: Dict[str, asyncio.Task] = {}
        self.warned: Dict[str, float] = {}

    async def cog_load(self) -> None:
        # The bot may have stopped between a change and the drawing of its card
        self.bot.stale.update(d.uid for d in self.bot.db.deals(OPEN))
        self.watch.start()

    async def cog_unload(self) -> None:
        self.watch.cancel()
        for task in self.running.values():
            task.cancel()

    @tasks.loop(seconds=TICK)
    async def watch(self) -> None:
        self.start("payouts", self.look_at(self.bot.db.deals([SENDING])))
        if self.turn % PAYMENTS == 0:
            self.start("payments", self.look_at(self.bot.db.deals([AWAITING, DETECTED])))
            self.start("cards", self.draw_again())
        if self.turn % SLOW == 0:
            self.start("late payments", self.look_at(self.bot.deals.late()))
            self.start("tickets", self.look_after_tickets())
            self.start("old tickets", self.close_old_tickets())
        if self.turn % DAY == 0:
            self.start("backup", self.save_copy())
        self.turn += 1

    def start(self, name: str, job) -> None:
        task = self.running.get(name)
        if task and not task.done():
            job.close()
            return
        self.running[name] = asyncio.create_task(self.safely(name, job))

    async def safely(self, name: str, job) -> None:
        try:
            await job
        except Exception as e:
            print(f"{self.bot.C.RED}[ERROR] {self.bot.C.WHITE}{name}: {type(e).__name__}: {e}")

    async def look_at(self, deals: List[Deal]) -> None:
        for deal in deals:
            if self.bot.deals.coin(deal) is None:
                continue            # this coin is not in core/coins.py anymore
            try:
                await self.look(deal)
            except (chainError, discord.HTTPException) as e:
                # The next turn tries again. One broken deal never blocks the others.
                print(f"{self.bot.C.YELLOW}[WATCHER] {self.bot.C.WHITE}{deal.uid}: {e}")
            except dealError as e:
                await self.warn(deal, str(e))
            except Exception as e:
                print(f"{self.bot.C.RED}[ERROR] {self.bot.C.WHITE}{deal.uid}: {type(e).__name__}: {e}")

    async def look(self, before: Deal) -> None:
        deal = await self.bot.deals.check(before)
        if deal is None:
            return
        if deal.state == REFUNDING and before.state == CANCELLED and self.bot.get_channel(deal.channel) is None:
            guild = self.bot.get_guild(deal.guild)
            if guild:
                await create_channel(self.bot, guild, deal, f"refund-{deal.uid[:4]}")
                deal = self.bot.deals.get(deal.uid)
        await refresh(self.bot, deal)
        if before.state == SENDING:
            await payout_news(self.bot, deal)
            return
        if deal.state != AWAITING and deal.state != before.state:
            await announce(self.bot, deal, deal.state)
        if deal.state in LOGS:
            await log_deal(self.bot, deal, LOGS[deal.state])

    async def warn(self, deal: Deal, problem: str) -> None:
        """A payout that can't leave needs a human, for example when the key of Apirone is wrong. Once every 6 hours is enough."""
        print(f"{self.bot.C.YELLOW}[WATCHER] {self.bot.C.WHITE}{deal.uid}: {problem}")
        if time.time() - self.warned.get(deal.uid, 0) > 6 * 3600:
            self.warned[deal.uid] = time.time()
            await log_deal(self.bot, deal, f"**This payout is waiting:** {problem}")
            await alert_owners(self.bot, f"**A payout is waiting,** deal `{deal.uid}` on the server `{deal.guild}`: {problem}")

    async def save_copy(self) -> None:
        self.bot.db.save_copy("data/backup")

    async def draw_again(self) -> None:
        stale, self.bot.stale = self.bot.stale, set()
        for uid in stale:
            await refresh(self.bot, self.bot.deals.get(uid))

    async def look_after_tickets(self) -> None:
        for deal in self.bot.db.deals(OPEN):
            guild = self.bot.get_guild(deal.guild)
            if guild is None or guild.unavailable:
                continue
            try:
                if self.bot.get_channel(deal.channel) is None and (deal.state in HOLDING or deal.state in (ROLES, AWAITING)):
                    await reopen_ticket(self.bot, deal)
                elif deal.state in REMINDERS and REMIND < time.time() - max(deal.updated, deal.reminded) and time.time() - deal.updated < FORGET:
                    self.bot.db.set_reminded(deal.uid)
                    await announce(self.bot, deal, deal.state, REMINDERS)
                elif deal.state == SENDING and time.time() - deal.updated > STUCK:
                    await self.warn(deal, "it is still not confirmed after 3 hours. Look for it on the [dashboard](https://apirone.com/dashboard/).")
            except (dealError, discord.HTTPException) as e:
                print(f"{self.bot.C.YELLOW}[TICKET] {self.bot.C.WHITE}{deal.uid}: {e}")

    async def close_old_tickets(self) -> None:
        """A server holds 500 channels at most, so the tickets that nobody uses anymore have to leave."""
        limit = load_json()['close_after'] * 3600
        for deal in self.bot.db.tickets([ROLES, *CLOSED]):
            guild = self.bot.get_guild(deal.guild)
            if guild is None or guild.unavailable:
                continue
            channel = self.bot.get_channel(deal.channel)
            try:
                if channel is None:
                    if deal.state != ROLES:         # the other case is for look_after_tickets
                        self.bot.db.forget_ticket(deal.uid, deal.channel)
                elif not limit or quiet_for(deal, channel) < limit:
                    continue
                elif deal.state != ROLES:
                    await close_ticket(self.bot, deal, channel)
                elif self.bot.db.move(deal.uid, [ROLES], state=CANCELLED, reason="Nobody confirmed in time."):
                    deal = self.bot.deals.get(deal.uid)
                    await refresh(self.bot, deal)
                    await announce(self.bot, deal, "expired")
                    await log_deal(self.bot, deal, "Cancelled: nobody confirmed in time")
            except discord.HTTPException as e:
                print(f"{self.bot.C.YELLOW}[TICKET] {self.bot.C.WHITE}{deal.uid}: {e}")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        deal = self.bot.db.deal_of_channel(channel.id)
        if deal and deal.state in OPEN:
            self.start(f"ticket {deal.uid}", reopen_ticket(self.bot, deal))

    @watch.before_loop
    async def before_watch(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(paymentWatcher(bot))
