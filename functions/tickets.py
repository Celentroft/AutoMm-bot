import io
import time
from contextlib import suppress
from typing import Dict, List, Optional

import discord

from core.cardBuilder import cardBuilder
from core.database import Deal
from core.deals import AWAITING, CANCELLED, CLOSED, COMPLETED, OPEN, REFUNDED, REFUNDING, RELEASING, ROLES
from core.errors import dealError
from functions.amounts import show
from functions.functions import clean, footer

MAX_PROOFS = 20         # files saved with a transcript
CATEGORY_SIZE = 50      # channels, a limit of Discord
SERVER_IS_FULL = 30013  # 500 channels, the code of the error of Discord
ANNOUNCES = {
    # event: (who gets a ping, what they read)
    "awaiting": (["sender"], "the deal is confirmed. Scan the QR code or copy the address to pay."),
    "detected": (["sender", "receiver"], "a payment was detected."),
    "funded": (["receiver", "sender"], "the payment is confirmed and locked. The receiver can deliver now."),
    "disputed": (["sender", "receiver", "staff"], "a dispute is open. Nobody gets the money until the staff decides."),
    "releasing": (["receiver"], "you can get your money. Click `Enter my address` on the card."),
    "refunding": (["sender"], "you can get your money back. Click `Enter my address` on the card."),
    "refused": (["payee"], "the network refused this payout. Your money is still here: read the card and try another address."),
    "completed": (["receiver", "sender"], "the receiver was paid. Thanks for using the MiddleMan!"),
    "refunded": (["sender", "receiver"], "the sender got the money back."),
    "cancelled": (["sender", "receiver"], "nobody paid in time, the deal is cancelled."),
    "expired": (["sender", "receiver"], "nobody confirmed this deal in time, it is cancelled."),
    "reopened": (["sender", "receiver"], "the ticket was deleted, but this deal is not finished. Here it is again.")
}
REMINDERS = {
    "funded": (["sender", "receiver"], "this deal is still waiting. Did the item arrive? If there is a problem, open a dispute."),
    "disputed": (["staff"], "this dispute is still waiting for a decision."),
    "releasing": (["receiver"], "your money is still waiting. Click `Enter my address` on the card."),
    "refunding": (["sender"], "your money is still waiting. Click `Enter my address` on the card.")
}


def _pings(users: List[int], role: Optional[int] = None) -> discord.AllowedMentions:
    """Only these people. Whatever a member wrote in a card, nobody else is disturbed."""
    return discord.AllowedMentions(everyone=False, users=[discord.Object(u) for u in users], roles=[discord.Object(role)] if role else False)


def _build(bot, deal: Deal) -> cardBuilder:
    from views.dealView.dealCard import deal_card
    return deal_card(deal, bot.deals)


async def _category_with_room(guild: discord.Guild, first: discord.CategoryChannel, overwrites: Dict) -> discord.CategoryChannel:
    """When "Tickets" is full, the next ones go in "Tickets 2", then in "Tickets 3"."""
    category, number = first, 1
    while len(category.channels) >= CATEGORY_SIZE:
        number += 1
        name = f"{first.name[:90].rstrip()} {number}"
        category = discord.utils.get(guild.categories, name=name) or await guild.create_category(
            name, overwrites=overwrites, position=first.position, reason="The category of the tickets is full"
        )
    return category


async def create_channel(bot, guild: discord.Guild, deal: Deal, name: str) -> discord.TextChannel:
    """The channel is private from its first second."""
    config = bot.db.guild(guild.id)
    category = guild.get_channel(config['category'] or 0)
    if not isinstance(category, discord.CategoryChannel):
        raise dealError("The category of the tickets was not found. Please contact a staff member.")
    member = discord.PermissionOverwrite(
        view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True
    )
    private = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True, manage_channels=True
        )
    }
    people = {deal.sender, deal.receiver} - {bot.user.id}       # in the demo the bot can be one of them, and it has its own rights
    overwrites = {**private, **{discord.Object(userId, type=discord.Member): member for userId in people}}
    staff = guild.get_role(config['staff'] or 0)
    if staff:
        overwrites[staff] = member
    channel = None
    try:
        async with bot.opening[guild.id]:
            category = await _category_with_room(guild, category, private)
            channel = await category.create_text_channel(name=name, overwrites=overwrites, reason=f"MiddleMan deal {deal.uid}")
        card = _build(bot, deal)
        message = await channel.send(view=card, files=card.files, allowed_mentions=_pings([deal.sender, deal.receiver]))
    except discord.HTTPException as e:
        print(f"[TICKET] {e}")
        if channel:
            with suppress(discord.HTTPException):
                await channel.delete(reason="The card could not be sent")
        if isinstance(e, discord.Forbidden):
            raise dealError("I'm missing permissions to open a ticket. A staff member can check them with `/setup`.") from None
        if e.code == SERVER_IS_FULL:
            raise dealError("This server has 500 channels, the maximum of Discord. A staff member has to delete some of them.") from None
        raise dealError("Discord refused to open the ticket. Try again in a minute.") from None
    bot.db.link_message(deal.uid, channel.id, message.id)
    return channel


async def open_ticket(
        interaction: discord.Interaction, partner: discord.Member, opensAsSender: bool, item: str, price: str, details: str
    ) -> discord.TextChannel:
    bot = interaction.client
    deal = bot.deals.open(interaction.guild_id, interaction.user.id, partner.id, opensAsSender, item, price, details)
    try:
        channel = await create_channel(bot, interaction.guild, deal, f"{interaction.user.name}-mm")
    except dealError:
        bot.db.move(deal.uid, [ROLES], state=CANCELLED, reason="The ticket could not be opened.")
        raise
    await log_deal(bot, deal, f"Ticket opened by {interaction.user.mention} in {channel.mention}")
    return channel


async def reopen_ticket(bot, deal: Deal) -> None:
    """The ticket of a deal that is not finished was deleted. Without it, nobody could get the money."""
    guild = bot.get_guild(deal.guild)
    if guild is None or deal.state not in OPEN:
        return
    if deal.state in (ROLES, AWAITING):
        try:
            await bot.deals.cancel(deal.uid, bot.user.id, staff=True, reason="The ticket was deleted.")
            return
        except dealError:
            deal = bot.deals.get(deal.uid)      # a payment is arriving
    channel = await create_channel(bot, guild, deal, f"deal-{deal.uid[:4]}")
    deal = bot.deals.get(deal.uid)
    await announce(bot, deal, "reopened")
    await log_deal(bot, deal, f"The ticket was deleted before the end of the deal, it is open again in {channel.mention}")


def quiet_for(deal: Deal, channel: discord.TextChannel) -> float:
    """Seconds since the last click or the last message in this ticket."""
    wrote = discord.utils.snowflake_time(channel.last_message_id).timestamp() if channel.last_message_id else 0
    return time.time() - max(deal.updated, wrote)


async def close_ticket(bot, deal: Deal, channel: discord.TextChannel) -> None:
    """Deletes the ticket of a finished deal that nobody closed. It stays if its transcript could not be saved."""
    if not await save_transcript(bot, deal, channel):
        return
    if bot.deals.get(deal.uid).state not in CLOSED:
        return              # a late payment arrived during the transcript
    with suppress(discord.NotFound):
        await channel.delete(reason=f"Deal {deal.uid} is finished")
    bot.db.forget_ticket(deal.uid, channel.id)


async def refresh(bot, deal: Deal) -> None:
    """Draws the card of the deal again. An old card has the wrong buttons, so a failure is tried again by the watcher."""
    channel = bot.get_channel(deal.channel)
    if channel is None:
        return
    card = _build(bot, deal)
    try:
        await channel.get_partial_message(deal.message).edit(view=card, attachments=card.files)
    except discord.NotFound:
        card = _build(bot, deal)
        message = await channel.send(view=card, files=card.files)
        bot.db.link_message(deal.uid, channel.id, message.id)
    except discord.HTTPException as e:
        print(f"[CARD] {deal.uid}: {e}")
        bot.stale.add(deal.uid)


async def announce(bot, deal: Deal, event: str, texts: dict = ANNOUNCES) -> None:
    """An edited card rings no bell, so the people who have something to do get a ping."""
    channel = bot.get_channel(deal.channel)
    if channel is None:
        return
    who, text = texts[event]
    staff: Optional[int] = bot.db.guild(deal.guild)['staff'] if "staff" in who else None
    users: List[int] = [bot.deals.payee(deal) if w == "payee" else getattr(deal, w) for w in who if w != "staff"]
    mentions = " ".join([f"<@{u}>" for u in users] + ([f"<@&{staff}>"] if staff else []))
    await channel.send(f"{mentions} {text}".strip(), allowed_mentions=_pings(users, staff))


async def payout_news(bot, deal: Deal) -> None:
    """Tells how a payout ended. Nothing to say while it is still on its way."""
    if deal.state in (RELEASING, REFUNDING):
        await announce(bot, deal, "refused")
        await log_deal(bot, deal, f"Payout refused: *{clean(deal.reason or '')}*")
    elif deal.state in (COMPLETED, REFUNDED):
        await announce(bot, deal, deal.state)
        await log_deal(bot, deal, "Deal completed" if deal.state == COMPLETED else "Sender refunded")


async def log_deal(bot, deal: Deal, text: str) -> None:
    from views.dealView.dealCard import deal_people, deal_title
    lines = f"{deal_title(deal)}\n{deal_people(deal)}"
    coin = bot.deals.coin(deal)
    if deal.address:
        lines += f"\n> **Received:** `{show(deal.received, coin)}` of `{show(deal.due, coin)}` on {coin.network.name}"
    if deal.txid:
        lines += f"\n> **Transaction:** [`{deal.txid[:16]}...`](<{coin.network.txUrl.format(txid=deal.txid)}>)"
    await _post(bot, deal.guild, "logs", cardBuilder(title="`👑`・MiddleMan Logs", description=text, blocks=[lines], footer=footer(deal.uid)))


async def save_transcript(bot, deal: Deal, channel: discord.TextChannel) -> bool:
    """
    Keeps what was said in a ticket, and the proofs, before it is deleted. Only with `transcripts` in config.json.
    False if the messages had to be saved and are not.
    """
    logs = bot.get_channel(bot.db.guild(deal.guild)['logs'] or 0)
    if logs is None or not bot.intents.message_content:
        return True
    saved = False
    lines, proofs = [f"Deal {deal.uid}: {deal.item}", f"Sender: {deal.sender}", f"Receiver: {deal.receiver}", ""], []
    try:
        async for message in channel.history(limit=None, oldest_first=True):
            if message.content or message.attachments:
                names = "".join(f" [{a.filename}]" for a in message.attachments)
                lines.append(f"[{message.created_at:%Y-%m-%d %H:%M}] {message.author.name}: {message.clean_content}{names}")
                proofs += [a for a in message.attachments if a.size <= channel.guild.filesize_limit]
        text = io.BytesIO("\n".join(lines).encode())
        await logs.send(f"`📄` Transcript of the deal `{deal.uid}`", file=discord.File(text, filename=f"{deal.uid}.txt"))
        saved = True
        for proof in proofs[-MAX_PROOFS:]:
            await logs.send(f"-# {deal.uid}", file=await proof.to_file())
    except discord.HTTPException as e:
        print(f"[TRANSCRIPT] {deal.uid}: {e}")
    return saved


async def send_vouch(bot, deal: Deal, author: int, stars: int, text: str) -> None:
    target = deal.receiver if author == deal.sender else deal.sender
    await _post(bot, deal.guild, "vouches", cardBuilder(
        title=f"`⭐`・{'★' * stars}{'☆' * (5 - stars)}",
        description=f"> <@{target}> *rated by* <@{author}>\n" + (f"> *\"{clean(text)}\"*" if text.strip() else ""),
        footer=footer(deal.uid)
    ))


async def _post(bot, guildId: int, where: str, card: cardBuilder) -> None:
    channel = bot.get_channel(bot.db.guild(guildId)[where] or 0)
    if channel is None:
        return
    try:
        await channel.send(view=card)
    except discord.HTTPException as e:
        print(f"[{where.upper()}] {e}")     # a broken logs channel must never stop a deal
