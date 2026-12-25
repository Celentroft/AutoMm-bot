import pytest
from dotenv import dotenv_values

from core import installer
from tests.fakes import fakeApirone

WALLET = {"APIRONE_ACCOUNT": "apr-mine", "APIRONE_KEY": "my key"}


@pytest.fixture
def ask(monkeypatch, tmp_path):
    """Runs the setup with these answers, and gives the .env it wrote."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr(installer, "apirone", fakeApirone)

    def run(*answers: str, mode: str = "main") -> dict:
        waiting = list(answers)
        monkeypatch.setattr(installer, "getpass", lambda _: waiting.pop(0))
        monkeypatch.setattr("builtins.input", lambda _: waiting.pop(0))
        run.ok = installer.install(mode)
        assert not waiting
        return dict(dotenv_values(".env")) if (tmp_path / ".env").exists() else {}
    return run


def test_new_account(ask, capsys):
    assert ask("token-1", "", "1234", "") == {"DISCORD_TOKEN": "token-1", "APIRONE_ACCOUNT": "apr-new", "APIRONE_KEY": "new key 1234"}
    shown = capsys.readouterr().out
    assert ask.ok and "apr-new" in shown and "new key 1234" in shown and "token-1" not in shown


def test_account_of_the_user(ask, capsys):
    assert ask("token", " apr-mine ", " my key ", "") == {"DISCORD_TOKEN": "token", **WALLET}
    assert "my key" not in capsys.readouterr().out


def test_an_existing_account_is_never_replaced(ask, tmp_path):
    (tmp_path / ".env").write_text("OTHER=1\nAPIRONE_ACCOUNT='apr-mine'\nAPIRONE_KEY='my key'\nDISCORD_TOKEN='old'\n")
    assert ask("", "") == {"OTHER": "1", "DISCORD_TOKEN": "old", **WALLET}
    assert ask("new", "") == {"OTHER": "1", "DISCORD_TOKEN": "new", **WALLET}


def test_demo_needs_no_account(ask):
    assert ask("token", "", mode="demo") == {"DISCORD_TOKEN": "token"} and installer.needed("demo") == ["DISCORD_TOKEN"]


def test_website(ask, capsys):
    wanted = {"SITE_URL": "https://example.com", "DISCORD_CLIENT_SECRET": "my secret", "COMPOSE_PROFILES": "site"}
    assert ask("token", "https://example.com/", " my secret ", mode="demo") == {"DISCORD_TOKEN": "token", **wanted}
    shown = capsys.readouterr().out
    assert "https://example.com/callback" in shown and "my secret" not in shown
    assert ask("", "", mode="demo") == {"DISCORD_TOKEN": "token", **wanted}         # Enter keeps the website
    assert ask("", "new.example.com", "", mode="demo") == {"DISCORD_TOKEN": "token", **wanted, "SITE_URL": "https://new.example.com"}


def test_nothing_is_saved_when_something_is_wrong(ask, monkeypatch):
    assert ask("token", "", "nope") == {} and not ask.ok        # the key was not written on paper
    assert ask("") == {} and not ask.ok

    def down():
        api = fakeApirone()
        api.down = True
        return api
    monkeypatch.setattr(installer, "apirone", down)
    assert ask("token", "") == {} and not ask.ok
