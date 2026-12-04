import dataclasses

import pytest
from conftest import FakeClient, make_candles

from cryptodata import cli
from cryptodata.binance import BinanceError, IPBannedError
from cryptodata.config import ConfigError, load_settings


@pytest.fixture
def run(db_conn, monkeypatch):
    """Run cli.main against cryptodata_test with a FakeClient."""
    settings = dataclasses.replace(
        load_settings(),
        db_name="cryptodata_test",
        symbols=("BTCUSDT", "ETHUSDT"),
        intervals=("1h",),
    )
    holder = {"client": FakeClient(make_candles("BTCUSDT", "1h", 5))}
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "BinanceClient", lambda *a, **k: holder["client"])

    def _run(*argv, client=None):
        if client is not None:
            holder["client"] = client
        return cli.main(list(argv))

    return _run


def test_migrate_command(run, capsys):
    assert run("migrate") == 0
    assert "up to date" in capsys.readouterr().out


def test_update_exit_code_on_failure(run):
    client = FakeClient(
        make_candles("BTCUSDT", "1h", 3), errors={"ETHUSDT": BinanceError("boom")}
    )
    assert run("update", client=client) == 1


def test_update_exit_code_on_ban(run):
    client = FakeClient(errors={"BTCUSDT": IPBannedError("banned")})
    assert run("update", client=client) == 2


def test_update_rejects_unknown_symbol_filter(run, capsys):
    assert run("update", "--symbol", "FOOUSDT") == 2
    assert "FOOUSDT" in capsys.readouterr().err


def test_status_prints_rows(run, capsys):
    assert run("update", "--symbol", "BTCUSDT") == 0
    capsys.readouterr()
    assert run("status") == 0
    out = capsys.readouterr().out
    assert "BTCUSDT" in out and "1h" in out


def test_config_error_exits_2(monkeypatch, capsys):
    def bad():
        raise ConfigError("missing required setting DB_NAME")

    monkeypatch.setattr(cli, "load_settings", bad)
    assert cli.main(["status"]) == 2
    assert "DB_NAME" in capsys.readouterr().err


def test_update_uses_start_from_settings(db_conn, monkeypatch):
    from datetime import timedelta
    from conftest import T0
    settings = dataclasses.replace(
        load_settings(), db_name="cryptodata_test",
        symbols=("BTCUSDT",), intervals=("1h",), start=T0 + timedelta(hours=3),
    )
    client = FakeClient(make_candles("BTCUSDT", "1h", 5))
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "BinanceClient", lambda *a, **k: client)
    assert cli.main(["update"]) == 0
    first = db_conn.execute("SELECT min(open_time), count(*) FROM candles").fetchone()
    assert first == (T0 + timedelta(hours=3), 2)
