import discord
from discord import SelectOption
from discord.ui import DynamicItem, Select

from core.coins import coinInfo
from core.database import Deal
from core.deals import dealManager
from functions.emojis import coin_emoji
from functions.functions import guarded
from functions.tickets import refresh
from views.dealView.dealButton import UID


class dealSelect(DynamicItem[Select], template=r"mm:never"):
    """Base of the two menus. Like the buttons, they still work after a restart."""

    def __init__(self, uid: str, item: Select) -> None:
        self.uid = uid
        super().__init__(item)

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: Select, match) -> "dealSelect":
        select = cls.__new__(cls)
        dealSelect.__init__(select, match["uid"], item)
        return select

    @guarded
    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        deal = await interaction.client.deals.choose(self.uid, interaction.user.id, self.item.values[0])
        await refresh(interaction.client, deal)


class coinSelect(dealSelect, template=rf"mm:coin:{UID}"):
    def __init__(self, deal: Deal, deals: dealManager) -> None:
        coin = deals.coin(deal)
        chosen = coin.symbol if coin else deal.coin
        options = []
        for symbol in deals.symbols(deal.guild, deal.currency):
            coins = deals.of_symbol(symbol)
            where = f"{len(coins)} networks" if len(coins) > 1 else coins[0].network.name
            options.append(SelectOption(
                label=symbol, value=symbol, description=f"{coins[0].name} ・ {where}", emoji=coin_emoji(symbol), default=symbol == chosen
            ))
        super().__init__(deal.uid, Select(custom_id=f"mm:coin:{deal.uid}", placeholder="🪙 Pick the coin", options=options))


class networkSelect(dealSelect, template=rf"mm:network:{UID}"):
    """Only for the coins that live on several networks, the cheapest first."""

    def __init__(self, deal: Deal, coins: list[coinInfo]) -> None:
        options = []
        for coin in coins:
            net = coin.network
            options.append(SelectOption(
                label=net.name, value=coin.key, description=f"network fee about ${coin.cost:.2f} ・ {net.wait}",
                emoji=coin_emoji(net.icon), default=coin.key == deal.coin
            ))
        super().__init__(deal.uid, Select(custom_id=f"mm:network:{deal.uid}", placeholder="📡 Pick the network", options=options))
