import json
import os
import sqlite3
import time
from dataclasses import dataclass, fields
from typing import Any, Dict, Iterable, List, Optional

GUILD_DEFAULTS: Dict[str, Any] = {"category": None, "logs": None, "vouches": None, "staff": None, "currency": "EUR", "refused": ""}
AMOUNTS = ("due", "received", "paid", "fee")


@dataclass
class Deal:
    uid: str
    guild: int
    opener: int
    sender: int
    receiver: int
    item: str
    details: str
    price: str
    currency: str
    state: str
    created: int
    updated: int
    channel: int = 0
    message: int = 0
    terms: int = 0                          # goes up when the roles or the coin change: what was confirmed is not valid anymore
    senderOk: int = 0
    receiverOk: int = 0
    coin: Optional[str] = None              # "usdt@trx", or only "USDT" until the network is picked
    address: Optional[str] = None
    due: int = 0                            # amounts are always in units of the coin
    received: int = 0
    usd: float = 0
    expires: int = 0
    reason: Optional[str] = None
    disputed: int = 0
    payoutTo: Optional[str] = None
    payoutAddress: Optional[str] = None
    paid: int = 0
    fee: int = 0
    txid: Optional[str] = None
    journal: str = "{}"                     # what is needed to finish the payout after a crash
    reminded: int = 0

    def __post_init__(self) -> None:
        for name in AMOUNTS:
            setattr(self, name, int(getattr(self, name)))


# Amounts are texts: 10 ETH in units is already too big for an INTEGER of SQLite
SCHEMA = """
CREATE TABLE IF NOT EXISTS guilds (
    guild INTEGER PRIMARY KEY, category INTEGER, logs INTEGER, vouches INTEGER, staff INTEGER,
    currency TEXT NOT NULL DEFAULT 'EUR', refused TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS whitelist (guild INTEGER, user INTEGER, PRIMARY KEY (guild, user));
CREATE TABLE IF NOT EXISTS deals (
    uid TEXT PRIMARY KEY, guild INTEGER NOT NULL, opener INTEGER NOT NULL, sender INTEGER NOT NULL, receiver INTEGER NOT NULL,
    item TEXT NOT NULL, details TEXT NOT NULL, price TEXT NOT NULL, currency TEXT NOT NULL, state TEXT NOT NULL,
    created INTEGER NOT NULL, updated INTEGER NOT NULL, channel INTEGER NOT NULL, message INTEGER NOT NULL,
    terms INTEGER NOT NULL, senderOk INTEGER NOT NULL, receiverOk INTEGER NOT NULL, coin TEXT, address TEXT UNIQUE,
    due TEXT NOT NULL, received TEXT NOT NULL, usd REAL NOT NULL, expires INTEGER NOT NULL, reason TEXT, disputed INTEGER NOT NULL,
    payoutTo TEXT, payoutAddress TEXT, paid TEXT NOT NULL, fee TEXT NOT NULL, txid TEXT, journal TEXT NOT NULL, reminded INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS dealsByState ON deals (state);
CREATE INDEX IF NOT EXISTS dealsByChannel ON deals (channel);
CREATE TABLE IF NOT EXISTS vouches (
    deal TEXT, author INTEGER, target INTEGER NOT NULL, guild INTEGER NOT NULL, stars INTEGER NOT NULL, text TEXT NOT NULL,
    created INTEGER NOT NULL, PRIMARY KEY (deal, author)
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, expires INTEGER NOT NULL, user INTEGER NOT NULL, name TEXT NOT NULL, avatar TEXT, servers TEXT NOT NULL
);
"""
COLUMNS = {f.name for f in fields(Deal)}


def _store(name: str, value: Any) -> Any:
    return str(value) if name in AMOUNTS else value


class database:
    def __init__(self, path: str = "data/automm.db") -> None:
        if path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.sql = sqlite3.connect(path, isolation_level=None)
        self.sql.row_factory = sqlite3.Row
        self.sql.execute("PRAGMA journal_mode=WAL")
        # FULL: a payout that is about to be broadcast must survive a power cut
        self.sql.execute("PRAGMA synchronous=FULL")
        self.sql.executescript(SCHEMA)

    # ------------------------------------------------------------------ servers
    def guild(self, guildId: int) -> Dict[str, Any]:
        row = self.sql.execute("SELECT * FROM guilds WHERE guild = ?", (guildId,)).fetchone()
        return {k: row[k] for k in GUILD_DEFAULTS} if row else dict(GUILD_DEFAULTS)

    def set_guild(self, guildId: int, key: str, value: Any) -> None:
        if key not in GUILD_DEFAULTS:
            raise KeyError(key)
        self.sql.execute(
            f"INSERT INTO guilds (guild, {key}) VALUES (?, ?) ON CONFLICT (guild) DO UPDATE SET {key} = excluded.{key}",
            (guildId, value)
        )

    def whitelist(self, guildId: int) -> List[int]:
        return [r["user"] for r in self.sql.execute("SELECT user FROM whitelist WHERE guild = ?", (guildId,))]

    def whitelist_add(self, guildId: int, userId: int) -> bool:
        return self.sql.execute("INSERT OR IGNORE INTO whitelist VALUES (?, ?)", (guildId, userId)).rowcount == 1

    def whitelist_remove(self, guildId: int, userId: int) -> bool:
        return self.sql.execute("DELETE FROM whitelist WHERE guild = ? AND user = ?", (guildId, userId)).rowcount == 1

    # -------------------------------------------------------------------- deals
    def add_deal(self, deal: Deal) -> None:
        names = [f.name for f in fields(Deal)]
        self.sql.execute(
            f"INSERT INTO deals ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
            [_store(n, getattr(deal, n)) for n in names]
        )

    def _one(self, where: str, value: Any) -> Optional[Deal]:
        row = self.sql.execute(f"SELECT * FROM deals WHERE {where} ORDER BY created DESC", (value,)).fetchone()
        return Deal(**dict(row)) if row else None

    def deal(self, uid: str) -> Optional[Deal]:
        return self._one("uid = ?", uid)

    def deal_of_channel(self, channelId: int) -> Optional[Deal]:
        return self._one("channel = ?", channelId)

    def deal_of_address(self, address: str) -> Optional[Deal]:
        return self._one("address = ? COLLATE NOCASE", address)

    def deals(self, states: Iterable[str], guild: int | None = None, since: int = 0) -> List[Deal]:
        states = list(states)
        query = f"SELECT * FROM deals WHERE state IN ({', '.join('?' * len(states))}) AND updated >= ?"
        values: List[Any] = [*states, since]
        if guild is not None:
            query += " AND guild = ?"
            values.append(guild)
        return [Deal(**dict(r)) for r in self.sql.execute(query + " ORDER BY created", values)]

    def move(self, uid: str, fromStates: Iterable[str], where: Dict[str, Any] | None = None, **values: Any) -> bool:
        """
        Changes a deal only if it is still in one of `fromStates`. Two clicks at the same time
        can never both win: the second one gets False.
        """
        fromStates, where = list(fromStates), where or {}
        if not (set(values) | set(where)) <= COLUMNS:
            raise KeyError("unknown column")
        values["updated"] = int(time.time())
        query = (
            f"UPDATE deals SET {', '.join(f'{k} = ?' for k in values)} "
            f"WHERE uid = ? AND state IN ({', '.join('?' * len(fromStates))})"
            + "".join(f" AND {k} IS ?" for k in where)
        )
        stored = [_store(k, v) for k, v in values.items()]
        return self.sql.execute(query, [*stored, uid, *fromStates, *(_store(k, v) for k, v in where.items())]).rowcount == 1

    def link_message(self, uid: str, channel: int, message: int) -> None:
        self.sql.execute("UPDATE deals SET channel = ?, message = ? WHERE uid = ?", (channel, message, uid))

    def tickets(self, states: Iterable[str]) -> List[Deal]:
        """The deals in these states that still have a channel."""
        states = list(states)
        query = f"SELECT * FROM deals WHERE state IN ({', '.join('?' * len(states))}) AND channel != 0 ORDER BY updated"
        return [Deal(**dict(r)) for r in self.sql.execute(query, states)]

    def forget_ticket(self, uid: str, channel: int) -> None:
        """Its channel is gone. If the deal got another one in the meantime, nothing changes."""
        self.sql.execute("UPDATE deals SET channel = 0 WHERE uid = ? AND channel = ?", (uid, channel))

    def set_reminded(self, uid: str) -> None:
        self.sql.execute("UPDATE deals SET reminded = ? WHERE uid = ?", (int(time.time()), uid))

    def counts(self, guildId: int) -> Dict[str, int]:
        """How many deals of this server are in each state."""
        return {r["state"]: r["n"] for r in self.sql.execute("SELECT state, COUNT(*) AS n FROM deals WHERE guild = ? GROUP BY state", (guildId,))}

    def save_copy(self, folder: str, keep: int = 7) -> None:
        """One complete copy of the database per day. The files of `data/` alone can't be copied while the bot writes in them."""
        path = self.sql.execute("PRAGMA database_list").fetchone()["file"]
        if not path:
            return
        os.makedirs(folder, exist_ok=True)
        name = os.path.splitext(os.path.basename(path))[0]
        copy = os.path.join(folder, f"{name}-{time.strftime('%Y-%m-%d')}.db")
        if os.path.exists(copy + ".tmp"):
            os.remove(copy + ".tmp")
        self.sql.execute("VACUUM INTO ?", (copy + ".tmp",))
        os.replace(copy + ".tmp", copy)
        for old in sorted(f for f in os.listdir(folder) if f.startswith(f"{name}-") and f.endswith(".db"))[:-keep]:
            os.remove(os.path.join(folder, old))

    # ----------------------------------------------------------- website sessions
    def add_session(self, token: str, expires: int, user: int, name: str, avatar: Optional[str], servers: List[Dict[str, Any]]) -> None:
        self.sql.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
        self.sql.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)", (token, expires, user, name, avatar, json.dumps(servers)))

    def session(self, token: str) -> Optional[Dict[str, Any]]:
        row = self.sql.execute("SELECT * FROM sessions WHERE token = ? AND expires > ?", (token, int(time.time()))).fetchone()
        return {**dict(row), "servers": json.loads(row["servers"])} if row else None

    def delete_session(self, token: str) -> None:
        self.sql.execute("DELETE FROM sessions WHERE token = ?", (token,))

    # --------------------------------------------------------------- reputation
    def add_vouch(self, deal: Deal, author: int, stars: int, text: str) -> bool:
        target = deal.receiver if author == deal.sender else deal.sender
        return self.sql.execute(
            "INSERT OR IGNORE INTO vouches VALUES (?, ?, ?, ?, ?, ?, ?)", (deal.uid, author, target, deal.guild, stars, text, int(time.time()))
        ).rowcount == 1

    def vouches(self, guildId: int, userId: int, limit: int = 5) -> List[Dict[str, Any]]:
        rows = self.sql.execute("SELECT * FROM vouches WHERE guild = ? AND target = ? ORDER BY created DESC LIMIT ?", (guildId, userId, limit))
        return [dict(r) for r in rows]

    def profile(self, guildId: int, userId: int) -> Dict[str, Any]:
        """What this member did on this server. `partners`: ten deals with the same friend prove nothing."""
        deals = self.sql.execute(
            "SELECT COUNT(*) AS deals, COUNT(DISTINCT CASE WHEN sender = :user THEN receiver ELSE sender END) AS partners, "
            "COALESCE(SUM(usd), 0) AS usd, MIN(created) AS since FROM deals "
            "WHERE guild = :guild AND state = 'completed' AND :user IN (sender, receiver)", {"user": userId, "guild": guildId}
        ).fetchone()
        disputes = self.sql.execute(
            "SELECT COUNT(*) FROM deals WHERE guild = ? AND disputed = 1 AND ? IN (sender, receiver)", (guildId, userId)
        ).fetchone()[0]
        stars = self.sql.execute(
            "SELECT COUNT(*) AS vouches, AVG(stars) AS stars FROM vouches WHERE guild = ? AND target = ?", (guildId, userId)
        ).fetchone()
        return {**dict(deals), **dict(stars), "disputes": disputes}
