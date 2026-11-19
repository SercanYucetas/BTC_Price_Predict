from pathlib import Path

import pytest

from cryptodata.config import ConfigError, load_settings

ENV_KEYS = ["DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD",
            "BINANCE_BASE_URL", "LOG_LEVEL"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)


def write_env(tmp_path: Path, password: bool = True) -> Path:
    lines = ["DB_NAME=cryptodata", "DB_USER=cryptodata"]
    if password:
        lines.append("DB_PASSWORD=secret")
    p = tmp_path / ".env"
    p.write_text("\n".join(lines) + "\n")
    return p


def write_markets(tmp_path: Path, intervals: str, symbols: str) -> Path:
    p = tmp_path / "markets.toml"
    p.write_text(f"intervals = {intervals}\nsymbols = {symbols}\n")
    return p


def test_loads_env_and_markets(tmp_path):
    m = write_markets(tmp_path, '["1h", "4h", "1d"]', '["BTCUSDT", "ETHUSDT"]')
    s = load_settings(write_env(tmp_path), m)
    assert s.db_port == 5432
    assert s.db_host == "localhost"
    assert s.symbols[0] == "BTCUSDT"
    assert s.intervals == ("1h", "4h", "1d")


def test_dsn_override(tmp_path):
    m = write_markets(tmp_path, '["1h"]', '["BTCUSDT"]')
    s = load_settings(write_env(tmp_path), m)
    assert "dbname=cryptodata_test" in s.dsn("cryptodata_test")
    assert "dbname=cryptodata " in s.dsn()


def test_real_env_wins_over_file(tmp_path, monkeypatch):
    m = write_markets(tmp_path, '["1h"]', '["BTCUSDT"]')
    monkeypatch.setenv("DB_PASSWORD", "fromenv")
    s = load_settings(write_env(tmp_path), m)
    assert s.db_password == "fromenv"


def test_missing_password_raises(tmp_path):
    m = write_markets(tmp_path, '["1h"]', '["BTCUSDT"]')
    with pytest.raises(ConfigError):
        load_settings(write_env(tmp_path, password=False), m)


def test_unknown_interval_raises(tmp_path):
    m = write_markets(tmp_path, '["1M"]', '["BTCUSDT"]')
    with pytest.raises(ConfigError):
        load_settings(write_env(tmp_path), m)


def test_empty_symbols_raises(tmp_path):
    m = write_markets(tmp_path, '["1h"]', "[]")
    with pytest.raises(ConfigError):
        load_settings(write_env(tmp_path), m)


def test_repo_markets_file_is_valid(tmp_path):
    s = load_settings(env_file=write_env(tmp_path))
    assert len(s.symbols) == 12


def test_dsn_quotes_special_characters(tmp_path):
    m = write_markets(tmp_path, '["1h"]', '["BTCUSDT"]')
    env = tmp_path / ".env"
    env.write_text("DB_NAME=x\nDB_USER=u\nDB_PASSWORD=\"it's a pw\"\n")
    s = load_settings(env, m)
    assert "password='it\\'s a pw'" in s.dsn()


ALL_INTERVALS = ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w"]


def test_accepts_all_minute_to_week_intervals(tmp_path):
    env = write_env(tmp_path)
    m = write_markets(tmp_path, str(ALL_INTERVALS).replace("'", '"'), '["BTCUSDT"]')
    s = load_settings(env_file=env, markets_file=m)
    assert s.intervals == tuple(ALL_INTERVALS)


def test_repo_markets_file_lists_all_intervals(tmp_path):
    s = load_settings(env_file=write_env(tmp_path))
    assert s.intervals == tuple(ALL_INTERVALS)
