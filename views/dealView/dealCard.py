from typing import IO, Callable, List, Tuple

import discord
from discord.ui import Item

from core.cardBuilder import cardBuilder
from core.coins import amount
from core.database import Deal
from core.deals import (
    AWAITING,
    CANCELLED,
    COMPLETED,
    DETECTED,
    DISPUTED,
    FUNDED,
    REFUNDED,
    REFUNDING,
    RELEASING,
    ROLES,
    SENDING,
    dealManager,
)
from core.payImage import pay_image
from functions.amounts import about, ask, show
from functions.emojis import icon
from functions.functions import clean, embed_color, footer, load_json, money, plural, visible
from views.dealView.cancelButton import cancelButton
from views.dealView.closeButton import closeButton
from views.dealView.coinSelects import coinSelect, networkSelect
from views.dealView.confirmRoles import confirmRoles
from views.dealView.copyButtons import copyAddress, copyAmount
from views.dealView.decisionButtons import disputeButton, payReceiver, paySender, refundButton, releaseButton
from views.dealView.startButton import startButton
from views.dealView.swapRoles import swapRoles
from views.dealView.vouchModal import vouchButton
from views.dealView.walletModal import walletButton

AMBER, RED, GRAY = 0xFFB020, 0xFF5C5C, 0x6B7280

LOOKS = {
    # state: (image, alt text, color or None for the color of config.json)
    ROLES: ("step-roles.png", "Step 1: confirm the roles", None),
    AWAITING: ("step-pay.png", "Step 2: scan the QR code to pay", AMBER),
    DETECTED: ("step-detected.png", "Step 2: payment detected", AMBER),
    FUNDED: ("step-funded.png", "Step 3: the money is locked", None),
    DISPUTED: ("step-dispute.png", "Dispute: the money stays locked", RED),
    RELEASING: ("step-payout.png", "Step 4: payout to the receiver", None),
    REFUNDING: ("step-refund.png", "Refund to the sender", AMBER),
    COMPLETED: ("step-done.png", "Deal completed", None),
    REFUNDED: ("step-refund.png", "The sender got the money back", GRAY),
    CANCELLED: ("step-cancelled.png", "Deal cancelled", GRAY)
}


def deal_title(deal: Deal) -> str:
    return f"> **Deal Item:** *{clean(deal.item)}*\n> **Price:** *{money(deal.price, deal.currency)}*"


def deal_people(deal: Deal) -> str:
    return f"> `✨` **Sender:** <@{deal.sender}>\n> `⭐` **Receiver:** <@{deal.receiver}>"


def reputation(deals: dealManager, guildId: int, userId: int) -> str:
    """The first thing to read before a deal with a stranger."""
    profile = deals.db.profile(guildId, userId)
    if not profile["deals"]:
        return "no deal yet on this server"
    text = f"{plural(profile['deals'], 'deal')} with {plural(profile['partners'], 'person', 'different people')}"
    if profile["vouches"]:
        text += f", {profile['stars']:.1f}★"
    if profile["disputes"]:
        text += f", {plural(profile['disputes'], 'dispute')}"
    return text


def _goodbye() -> str:
    hours = load_json()['close_after']
    return f"\n-# This ticket closes after {plural(hours, 'hour')} without a message." if hours else ""


def _roles(deal: Deal, deals: dealManager) -> Tuple[str, List[List[Item]], str]:
    check = {0: "`❌`", 1: "`✅`"}
    coin = deals.coin(deal)
    text = (
        "**Who is who?** *Read the deal, pick the coin, check your role, then confirm.*\n"
        f"> `✨` **Sender**, pays: <@{deal.sender}> {check[deal.senderOk]}\n> -# {reputation(deals, deal.guild, deal.sender)}\n"
        f"> `⭐` **Receiver**, delivers the item: <@{deal.receiver}> {check[deal.receiverOk]}\n> -# {reputation(deals, deal.guild, deal.receiver)}\n"
    )
    if coin:
        net = coin.network
        text += (
            f"\n**Payment:** {icon(coin.symbol)}`{amount(deal.due, coin)} {coin.symbol}` on **{net.name}**\n"
            f"> *The exact amount is set when you have both confirmed.*\n"
            f"> *Fees: about {about(deal.fee, coin)}, taken from what the receiver gets.*"
        )
    text += "\n-# If there is a problem, the staff of this server decides who gets the money, not the bot."
    rows: List[List[Item]] = [[coinSelect(deal, deals)]]
    networks = deals.of_symbol(coin.symbol if coin else deal.coin or "")
    if len(networks) > 1:
        rows.append([networkSelect(deal, networks)])
    rows.append([confirmRoles(deal.uid, deal.terms, disabled=coin is None), swapRoles(deal.uid), cancelButton(deal.uid)])
    return text, rows, f"[{deal.senderOk + deal.receiverOk}/2] Confirmed"


def _step(deal: Deal, deals: dealManager) -> Tuple[str, List[List[Item]], str]:
    """What this step says, its buttons, and the note at the bottom."""
    uid = deal.uid
    if deal.state == ROLES:
        return _roles(deal, deals)
    if not deal.address:
        return f"**This deal is cancelled.** *Nothing was paid.*{_goodbye()}", [[closeButton(uid)]], "Deal closed"

    coin = deals.coin(deal)
    net = coin.network
    received = show(deal.received, coin)
    match deal.state:
        case "awaiting":
            return (
                f"<@{deal.sender}> **send exactly**\n# {amount(deal.due, coin)} {coin.symbol}\n"
                f"> **Network:** {icon(coin.symbol)}{net.name}\n"
                f"> **Address:** `{deal.address}`\n"
                f"> **Please send only {coin.symbol}, only on {net.name}.** Anything else is not seen by the bot.\n"
                "> *From an exchange, add its withdrawal fee: the full amount has to arrive.*\n"
                f"> **Amount valid until** <t:{deal.expires}:t> (<t:{deal.expires}:R>)",
                [[copyAddress(uid), copyAmount(uid), cancelButton(uid)]],
                "Awaiting payment..."
            )
        case "detected" if deal.received < deal.due:
            return (
                f"**Part of the payment is here:** `{received}` of `{show(deal.due, coin)}`\n"
                f"<@{deal.sender}> **please send the rest**\n# {ask(deal.due - deal.received, coin)} {coin.symbol}\n"
                f"> **Network:** {icon(coin.symbol)}{net.name}\n"
                f"> **Address:** `{deal.address}`",
                [[copyAddress(uid), copyAmount(uid)], [refundButton(uid), disputeButton(uid)]],
                "Incomplete payment"
            )
        case "detected":
            return (
                f"**Payment detected:** `{received}`\n"
                f"> **Waiting for the network to confirm it, {net.wait}.**\n"
                f"> <@{deal.receiver}> **don't deliver yet.**",
                [],
                "Payment detected, not confirmed yet"
            )
        case "funded":
            extra = "\n> *More than the price was sent. The whole amount goes to the same person.*" if deal.received > deal.due else ""
            return (
                f"**`{received}` are locked by the bot.**\n"
                f"> `⭐` <@{deal.receiver}> **you can deliver now.**\n"
                f"> `✨` <@{deal.sender}> **click `I got my item` only after you checked it.**{extra}",
                [[releaseButton(uid), refundButton(uid), disputeButton(uid)]],
                "Money locked"
            )
        case "disputed":
            return (
                f"**The staff decides who gets the `{received}`.**\n"
                f"> **Problem:** *{clean(deal.reason or 'not explained')}*\n"
                "> **Post your proofs here: screenshots, videos, messages.**",
                [[payReceiver(uid), paySender(uid)]],
                "Money locked, waiting for the staff"
            )
        case "releasing" | "refunding":
            why = "you get paid" if deal.state == RELEASING else "you get your money back"
            problem = f"\n> `❌` *{clean(deal.reason)}*" if deal.reason else ""
            return (
                f"<@{deals.payee(deal)}> **{why}!**{problem}\n"
                f"> **Click the button and paste your {coin.symbol} address on {net.name}.**\n"
                "> *Nobody else can do it, not even the staff.*",
                [[walletButton(uid)]],
                "Waiting for an address"
            )

    if deal.state == CANCELLED:
        return (
            f"**This deal is cancelled.** *{clean(deal.reason or '')}*\n"
            "> **Don't send anything to its address anymore.** If you already did, the bot opens a refund ticket."
            + _goodbye(),
            [[closeButton(uid)]],
            "Deal closed"
        )
    facts = (
        f"> **Amount:** {icon(coin.symbol)}`{show(deal.paid, coin)}` on {net.name} *(fees: {show(deal.fee, coin)})*\n"
        f"> **Address:** `{deal.payoutAddress}`"
        + (f"\n> **Transaction:** [`{deal.txid[:16]}...`](<{net.txUrl.format(txid=deal.txid)}>)" if deal.txid else "")
    )
    if deal.state == SENDING:
        return f"**Sending the money...** *{net.wait}*\n{facts}", [], "Payout on its way"
    who = "The receiver was paid" if deal.state == COMPLETED else "The sender got the money back"
    return f"**{who}.**\n{facts}{_goodbye()}", [[vouchButton(uid), closeButton(uid)]], "Deal closed"


def deal_card(deal: Deal, deals: dealManager, qr: Callable[[str], str | IO[bytes]] = pay_image) -> cardBuilder:
    look = (RELEASING if deal.payoutTo == "receiver" else REFUNDING) if deal.state == SENDING else deal.state
    name, alt, color = LOOKS[look]
    source = f"assets/{name}"
    if deal.state == AWAITING:
        source = qr(deal.address)
    text, rows, note = _step(deal, deals)
    facts = deal_title(deal)
    if deal.state != ROLES:
        facts += f"\n{deal_people(deal)}"
    if deal.details:
        facts += f"\n> **Details**, *written by* <@{deal.opener}>\n```" + visible(deal.details).replace("`", "'") + "```"
    return cardBuilder(
        title="`👑`・MiddleMan Service",
        description=facts,
        color=embed_color() if color is None else color,
        image=discord.File(source, filename=name),
        imageText=alt,
        blocks=[text],
        rows=rows,
        footer=f"{note} | {footer(uid=deal.uid)}"
    )


def panel_card(deals: dealManager, guildId: int) -> cardBuilder:
    coins = " ".join(f"{icon(s)}{s} " for s in deals.symbols(guildId))
    return cardBuilder(
        title="`🏆`・MiddleMan Bot",
        description="*Trade with someone you don't know. The bot keeps the money until the item is delivered.*",
        image=discord.File("assets/panel.png", filename="panel.png"),
        imageText="Automatic MiddleMan",
        blocks=[
            "> `1` **Open a ticket** and pick the other person\n"
            "> `2` **The sender pays**, the bot locks the money\n"
            "> `3` **The receiver delivers** the item\n"
            "> `4` **The sender confirms**, the receiver gets paid",
            f"**We accept**\n{coins}"
        ],
        rows=[[startButton()]],
        footer=footer()
    )
