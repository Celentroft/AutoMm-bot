from typing import Dict

import discord
from discord import app_commands
from discord.ext import commands

from core.cardBuilder import cardBuilder
from core.deals import OPEN
from functions.amounts import show
from functions.emojis import icon
from functions.functions import check_perms, clean, footer, money
from views.dealView.dealCard import deal_people, deal_title
from views.dealView.startModal import startModal


class deal(commands.GroupCog, name="deal", description="Open and follow the deals"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        # Right click on a member > Apps > Start a deal
        self.menu = app_commands.ContextMenu(name="Start a deal", callback=self.start_with)
        self.menu.guild_only = True

    async def cog_load(self) -> None:
        self.bot.tree.add_command(self.menu)

    async def cog_unload(self) -> None:
        self.bot.tree.remove_command(self.menu.name, type=self.menu.type)

    async def start_with(self, interaction: discord.Interaction, member: discord.Member) -> None:
        await interaction.response.send_modal(startModal(member))

    @app_commands.command(name="new", description="Start a deal with someone")
    @app_commands.guild_only()
    async def dealNew(self, interaction: discord.Interaction, member: discord.Member) -> None:
        await interaction.response.send_modal(startModal(member))

    @app_commands.command(name="list", description="Show the open deals")
    @app_commands.guild_only()
    async def dealList(self, interaction: discord.Interaction) -> None:
        if not await check_perms(interaction, 1):
            return
        deals = self.bot.db.deals(OPEN, interaction.guild_id)
        lines = [
            f"> `{d.uid}` **{d.state}** ・ *{clean(d.item[:40])}* ・ {money(d.price, d.currency)} ・ <#{d.channel}>"
            for d in deals[:20]
        ]
        if len(deals) > 20:
            lines.append(f"> *and {len(deals) - 20} more*")
        held: Dict[str, int] = {}
        for d in deals:
            if d.received and self.bot.deals.coin(d):
                held[d.coin] = held.get(d.coin, 0) + d.received
        money_held = [f"> {icon(c.symbol)}`{show(held[c.key], c)}`" for c in self.bot.deals.coins.values() if c.key in held]
        await interaction.response.send_message(ephemeral=True, view=cardBuilder(
            title="`🔎`・Open deals",
            description="\n".join(lines) or "*No open deal.*",
            blocks=["**Money held by the bot here**\n" + "\n".join(money_held)] if money_held else [],
            footer=footer()
        ))

    @app_commands.command(name="info", description="Show everything about a deal")
    @app_commands.guild_only()
    @app_commands.describe(uid="Written at the bottom of the card: abcd-1234-efgh")
    async def dealInfo(self, interaction: discord.Interaction, uid: str) -> None:
        if not await check_perms(interaction, 1):
            return
        d = self.bot.db.deal(uid.strip().lower())
        if d is None or d.guild != interaction.guild_id:
            return await interaction.response.send_message("*I can't find this deal on this server.*", ephemeral=True)
        ticket = f"<#{d.channel}>" if d.channel else "closed"
        lines = [f"> **State:** `{d.state}`", f"> **Opened:** <t:{d.created}:f>", f"> **Ticket:** {ticket}"]
        coin = self.bot.deals.coin(d)
        if coin and d.address:
            net = coin.network
            lines += [
                f"> **Coin:** {icon(coin.symbol)}{coin.symbol} on {net.name}",
                f"> **Address:** `{d.address}`",
                f"> **Received:** `{show(d.received, coin)}` of `{show(d.due, coin)}`"
            ]
            if d.payoutAddress:
                lines.append(f"> **Paid to:** `{d.payoutAddress}`")
            if d.txid:
                lines.append(f"> **Transaction:** <{net.txUrl.format(txid=d.txid)}>")
        await interaction.response.send_message(ephemeral=True, view=cardBuilder(
            title="`🔎`・Deal", description=f"{deal_title(d)}\n{deal_people(d)}", blocks=["\n".join(lines)], footer=footer(d.uid)
        ))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(deal(bot))
