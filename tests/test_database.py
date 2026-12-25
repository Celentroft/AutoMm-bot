import os
import sqlite3
import time

import pytest

from core.database import Deal, database
from core.deals import AWAITING, CANCELLED, COMPLETED, FUNDED, ROLES


def new_deal(uid: str = "a", **values) -> Deal:
    values = {"guild": 1, "opener": 10, "sender": 10, "receiver": 20, "price": "25", "currency": "EUR", "state": ROLES, **values}
    return Deal(uid=uid, item="logo", details="", created=5, updated=5, **values)


@pytest.fixture
def db() -> database:
    return database(":memory:")


def test_a_deal_comes_back_as_it_was(db):
    # 10 ** 30 units would not fit in an INTEGER of SQLite
    deal = new_deal(due=10 ** 30 + 1, received=10 ** 30, coin="eth", address="0xabc", journal='{"id": "1"}')
    db.add_deal(deal)
    assert db.deal("a") == deal
    assert db.deal("b") is None


def test_everything_survives_a_restart(tmp_path):
    path = str(tmp_path / "data" / "main.db")
    db = database(path)
    db.add_deal(new_deal())
    db.move("a", [ROLES], state=AWAITING, due=5)
    db.set_guild(1, "staff", 77)
    db.whitelist_add(1, 8)
    db.sql.close()
    db = database(path)
    assert db.deal("a").state == AWAITING and db.deal("a").due == 5
    assert db.guild(1)["staff"] == 77 and db.guild(1)["currency"] == "EUR" and db.whitelist(1) == [8]


def test_only_one_of_two_moves_wins(db):
    db.add_deal(new_deal(state=FUNDED))
    assert db.move("a", [FUNDED], state=COMPLETED)
    assert not db.move("a", [FUNDED], state=CANCELLED)
    assert db.deal("a").state == COMPLETED


def test_move_checks_the_other_columns_too(db):
    db.add_deal(new_deal(terms=3, due=50))
    assert not db.move("a", [ROLES], {"terms": 2}, state=AWAITING)
    assert not db.move("a", [ROLES], {"terms": 3, "due": 49}, state=AWAITING)
    assert not db.move("a", [ROLES], {"coin": "btc"}, state=AWAITING)
    assert db.move("a", [ROLES], {"terms": 3, "due": 50, "coin": None}, state=AWAITING)


@pytest.mark.parametrize("values, where", [({"state = 'x' --": 1}, {}), ({"state": "x"}, {"1=1 OR uid": 1})])
def test_a_wrong_column_is_never_sent_to_sql(db, values, where):
    with pytest.raises(KeyError):
        db.move("a", [ROLES], where, **values)
    with pytest.raises(KeyError):
        db.set_guild(1, "guild", 2)


def test_two_deals_can_never_share_an_address(db):
    db.add_deal(new_deal("a", address="0xAbC"))
    with pytest.raises(sqlite3.IntegrityError):
        db.add_deal(new_deal("b", address="0xAbC"))
    db.add_deal(new_deal("c"))
    db.add_deal(new_deal("d"))          # deals without an address yet are fine
    assert db.deal_of_address("0xabc").uid == "a" and db.deal_of_address("0xabd") is None


def test_profile(db):
    for uid, values in {
        "a": {"state": COMPLETED, "usd": 25.5}, "b": {"state": COMPLETED, "usd": 10}, "c": {"state": COMPLETED, "receiver": 30, "usd": 1},
        "d": {"state": CANCELLED, "usd": 900}, "e": {"state": COMPLETED, "guild": 2, "usd": 900}, "f": {"state": FUNDED, "disputed": 1, "usd": 900}
    }.items():
        db.add_deal(new_deal(uid, **values))
    assert db.add_vouch(db.deal("a"), 20, 5, "great") and db.add_vouch(db.deal("b"), 20, 2, "")
    assert not db.add_vouch(db.deal("a"), 20, 1, "changed my mind")
    profile = db.profile(1, 10)
    assert (profile["deals"], profile["partners"], profile["usd"], profile["disputes"]) == (3, 2, 36.5, 1)
    assert (profile["vouches"], profile["stars"]) == (2, 3.5)
    assert {v["text"] for v in db.vouches(1, 10)} == {"great", ""} and db.vouches(2, 10) == []
    empty = db.profile(1, 99)
    assert (empty["deals"], empty["partners"], empty["usd"], empty["vouches"], empty["stars"]) == (0, 0, 0, 0, None)


def test_one_copy_per_day(tmp_path, monkeypatch):
    db = database(str(tmp_path / "main.db"))
    db.add_deal(new_deal())
    folder = tmp_path / "backup"
    for day in range(1, 11):
        monkeypatch.setattr(time, "strftime", lambda _, day=day: f"2026-01-{day:02}")
        db.save_copy(str(folder), keep=3)
        db.save_copy(str(folder), keep=3)       # the bot started two times this day
    (folder / "test-2026-01-01.db").touch()     # the copies of another mode are not touched
    db.save_copy(str(folder), keep=3)
    assert sorted(os.listdir(folder)) == ["main-2026-01-08.db", "main-2026-01-09.db", "main-2026-01-10.db", "test-2026-01-01.db"]
    assert database(str(folder / "main-2026-01-10.db")).deal("a") == new_deal()
    database(":memory:").save_copy(str(folder))


def test_sessions_of_the_website(db, monkeypatch):
    servers = [{"id": "7", "name": "Mine", "icon": None}]
    db.add_session("hash", int(time.time()) + 60, 5, "leo", None, servers)
    assert db.session("hash")["servers"] == servers and db.session("hash")["user"] == 5 and db.session("other") is None
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 61)
    assert db.session("hash") is None
    db.add_session("next", int(time.time()) + 60, 5, "leo", None, servers)      # a new login cleans the old ones
    assert [r["token"] for r in db.sql.execute("SELECT token FROM sessions")] == ["next"]
    db.delete_session("next")
    assert db.session("next") is None


def test_deals_of_a_server_are_counted(db):
    for uid, values in {"a": {}, "b": {"state": COMPLETED}, "c": {"state": COMPLETED}, "d": {"state": COMPLETED, "guild": 2}}.items():
        db.add_deal(new_deal(uid, **values))
    assert db.counts(1) == {ROLES: 1, COMPLETED: 2} and db.counts(3) == {}
