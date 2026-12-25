import discord
import pytest

from functions import emojis


class fakeApplication:
    def __init__(self) -> None:
        self.online, self.sent = {}, 0
        self.broken = False

    async def fetch_application_emojis(self) -> list:
        return list(self.online.values())

    async def create_application_emoji(self, *, name: str, image: bytes):
        if self.broken:
            raise discord.HTTPException(type("answer", (), {"status": 500, "reason": "down"}), "down")
        assert 2 <= len(name) <= 32 and name.replace("_", "").isalnum() and len(image) <= 256 * 1024
        self.sent += 1
        self.online[name] = fakeEmoji(self, name)
        return self.online[name]


class fakeEmoji:
    def __init__(self, app: fakeApplication, name: str) -> None:
        self.app, self.name = app, name

    async def delete(self) -> None:
        del self.app.online[self.name]


@pytest.fixture
def app(monkeypatch, tmp_path) -> fakeApplication:
    monkeypatch.setattr(emojis, "EMOJIS", {})
    monkeypatch.setattr(emojis, "ICONS", [tmp_path / "btc.png", tmp_path / "usdt.png"])
    for file in emojis.ICONS:
        file.write_bytes(file.name.encode())
    return fakeApplication()


async def test_icons_are_sent_once(app):
    await emojis.load_emojis(app)
    await emojis.load_emojis(app)
    assert app.sent == 2 and set(emojis.EMOJIS) == {"btc", "usdt"}
    assert emojis.coin_emoji("BTC") is not None and emojis.coin_emoji("DOGE") is None and emojis.icon("DOGE") == ""


async def test_a_new_picture_replaces_the_old_one(app):
    await emojis.load_emojis(app)
    before = set(app.online)
    emojis.ICONS[0].write_bytes(b"new picture")
    await emojis.load_emojis(app)
    assert len(app.online) == 2 and len(before - set(app.online)) == 1
    assert emojis.EMOJIS["btc"].name in app.online


async def test_the_bot_starts_without_its_icons(app, capsys):
    app.broken = True
    await emojis.load_emojis(app)
    assert emojis.EMOJIS == {} and "[EMOJI] btc" in capsys.readouterr().out


async def test_emojis_of_the_owner_are_left_alone(app):
    app.online["btc"] = app.online["my_btc"] = fakeEmoji(app, "btc")
    await emojis.load_emojis(app)
    assert {"btc", "my_btc"} <= set(app.online)
