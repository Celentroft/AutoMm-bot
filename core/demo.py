"""Nothing is real here: the payments arrive alone. To try the bot or to film it in two minutes, without any coin."""
import secrets
import time
from typing import Callable, Dict, Iterable, Tuple

from core.apirone import Journal, apirone, payoutPlan
from core.coins import coinInfo
from core.database import database
from core.deals import CANCELLED

SEEN, CONFIRMED = 10, 30        # seconds after the QR code was shown


class demoApirone(apirone):
    def __init__(self, db: database) -> None:
        super().__init__()
        self.db = db
        self.shown: Dict[str, float] = {}

    async def check_account(self, coins: Iterable[coinInfo]) -> None:
        pass

    async def balances(self) -> Dict[str, int]:
        return {}

    async def new_address(self, coin: coinInfo) -> str:
        # Not a real one on purpose: nobody can send real money to a demo
        address = f"demo-{secrets.token_hex(6)}"
        self.shown[address] = time.time()
        return address

    async def balance(self, coin: coinInfo, address: str) -> Tuple[int, int]:
        deal, age = self.db.deal_of_address(address), time.time() - self.shown.get(address, 0)
        due = deal.due if deal and deal.state != CANCELLED else 0
        return due if age >= SEEN else 0, due if age >= CONFIRMED else 0

    async def plan(self, coin: coinInfo, source: str, target: str, units: int) -> payoutPlan:
        target = " ".join(target.replace("`", "'").split())[:60]
        if not target:
            raise ValueError("Write something: any text is an address in the demo.")
        return payoutPlan(target, units - units // 100, units // 100)

    async def push(self, coin: coinInfo, source: str, target: str, units: int, journal: Journal, save: Callable[[Journal], None]) -> bool:
        if "txid" in journal:
            return True
        journal["txid"] = secrets.token_hex(32)
        save(journal)
        return False
