"""
Every coin the bot can hold. Apirone added one? A line in COINS is enough: https://apirone.com/docs/currencies
Only USDC on Tron is left out on purpose: the company that makes it does not support it anymore.

`key` is the name of the coin for Apirone and it is saved in the database: never change it.
"""
from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class networkInfo:
    icon: str               # the coin of this network: "trx" is assets/coins/trx.png
    name: str               # "Tron (TRC-20)"
    wait: str               # how long a payment takes to be confirmed
    example: str            # how an address looks, shown in the payout form
    txUrl: str
    pattern: str = "[a-zA-Z0-9]{25,90}"     # what an address is made of. Apirone checks the rest, before each payout
    warning: str = ""       # shown to the person who types an address


@dataclass(frozen=True)
class coinInfo:
    key: str                # "usdt@trx"
    symbol: str
    name: str
    network: networkInfo
    decimals: int           # 1 coin = 10 ** decimals units
    digits: int             # decimals asked to the sender: right to the cent, short enough to be typed by hand
    cost: float             # network fee of a payout in USD, on the high side. The real one is asked before each payout
    stable: bool = False    # worth 1 USD


EVM, BASE58 = "0x[0-9a-fA-F]{40}", "[1-9A-HJ-NP-Za-km-z]"

BTC = networkInfo("btc", "Bitcoin", "about 10 minutes", "bc1q...", "https://mempool.space/tx/{txid}")
LTC = networkInfo("ltc", "Litecoin", "about 3 minutes", "ltc1q...", "https://litecoinspace.org/tx/{txid}")
BCH = networkInfo(
    "bch", "Bitcoin Cash", "about 10 minutes", "bitcoincash:q...", "https://blockchair.com/bitcoin-cash/transaction/{txid}",
    "(?:bitcoincash:)?[a-zA-Z0-9]{25,90}"
)
DOGE = networkInfo("doge", "Dogecoin", "about 15 minutes", "D...", "https://dogechain.info/tx/{txid}")
ETH = networkInfo("eth", "Ethereum (ERC-20)", "about 13 minutes", "0x...", "https://etherscan.io/tx/{txid}", EVM)
BNB = networkInfo("bnb", "BNB Chain (BEP-20)", "a few seconds", "0x...", "https://bscscan.com/tx/{txid}", EVM)
TRX = networkInfo("trx", "Tron (TRC-20)", "about 1 minute", "T...", "https://tronscan.org/#/transaction/{txid}", f"T{BASE58}{{33}}")
SOL = networkInfo("sol", "Solana", "a few seconds", "43 or 44 letters and digits", "https://solscan.io/tx/{txid}", f"{BASE58}{{32,44}}")
TON = networkInfo(
    "gram", "TON", "a few seconds", "UQ...", "https://tonviewer.com/transaction/{txid}", "[UE]Q[a-zA-Z0-9_-]{46}",
    "Your own wallet only, not an exchange: it wants a memo, and the bot can't send one."
)
TESTNET = networkInfo("btc", "Bitcoin testnet", "about 10 minutes", "tb1q...", "https://mempool.space/testnet/tx/{txid}")

COINS: Dict[str, List[coinInfo]] = {
    "main": [
        coinInfo("btc", "BTC", "Bitcoin", BTC, 8, 7, 1),
        coinInfo("ltc", "LTC", "Litecoin", LTC, 8, 4, 0.02),
        coinInfo("eth", "ETH", "Ethereum", ETH, 18, 5, 0.5),
        coinInfo("sol", "SOL", "Solana", SOL, 9, 4, 0.01),
        coinInfo("usdt@trx", "USDT", "Tether", TRX, 6, 2, 1.5, True),
        coinInfo("usdt@bnb", "USDT", "Tether", BNB, 18, 2, 0.1, True),
        coinInfo("usdt@eth", "USDT", "Tether", ETH, 6, 2, 3, True),
        coinInfo("usdt@sol", "USDT", "Tether", SOL, 6, 2, 0.3, True),
        coinInfo("usdt@ton", "USDT", "Tether", TON, 6, 2, 0.2, True),
        coinInfo("usdc@sol", "USDC", "USD Coin", SOL, 6, 2, 0.3, True),
        coinInfo("usdc@bnb", "USDC", "USD Coin", BNB, 18, 2, 0.1, True),
        coinInfo("usdc@eth", "USDC", "USD Coin", ETH, 6, 2, 3, True),
        coinInfo("bnb", "BNB", "BNB", BNB, 18, 5, 0.05),
        coinInfo("trx", "TRX", "Tron", TRX, 6, 2, 0.5),
        coinInfo("gram", "GRAM", "Gram, ex Toncoin", TON, 9, 2, 0.05),
        coinInfo("doge", "DOGE", "Dogecoin", DOGE, 8, 1, 0.1),
        coinInfo("bch", "BCH", "Bitcoin Cash", BCH, 8, 5, 0.02)
    ],
    # Worth nothing: to try the whole bot with a real blockchain, for free
    "test": [coinInfo("tbtc", "BTC", "Bitcoin", TESTNET, 8, 7, 0.1)]
}
COINS["demo"] = COINS["main"]


def amount(units: int, coin: coinInfo) -> str:
    """62500000 -> 0.625"""
    whole, rest = divmod(abs(units), 10 ** coin.decimals)
    decimals = f"{rest:0{coin.decimals}d}".rstrip("0")
    return f"{'-' if units < 0 else ''}{whole}{'.' if decimals else ''}{decimals}"
