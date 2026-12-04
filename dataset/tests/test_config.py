from datetime import datetime, timezone
from pathlib import Path

import pytest

from candleset.config import ConfigError, load_config, load_dsn, parse_config

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config" / "dataset.toml"

HOUR_MS = 3_600_000


def ms(*args: int) -> int:
    return int(datetime(*args, tzinfo=timezone.utc).timestamp() * 1000)


def raw(**overrides) -> dict:
    data = {
        "symbols": ["BTCUSDT"],
        "decision_interval": "1h",
        "start": datetime(2022, 1, 1, tzinfo=timezone.utc),
        "end": datetime(2023, 1, 1, tzinfo=timezone.utc),
        "normalization": {"method": "last_close"},
        "windows": {"1d": {"k": 28, "patch": 7}, "1h": {"k": 32, "patch": 8}},
        "exclude": [
            {"from": datetime(2022, 6, 1, 10, tzinfo=timezone.utc),
             "to": datetime(2022, 6, 1, 12, tzinfo=timezone.utc)},
        ],
        "split": {
            "train_end": datetime(2022, 8, 1, tzinfo=timezone.utc),
            "val_end": datetime(2022, 10, 1, tzinfo=timezone.utc),
            "embargo_hours": 24,
        },
    }
    data.update(overrides)
    return data


def test_parse_valid_config():
    cfg = parse_config(raw())
    assert cfg.symbols == ("BTCUSDT",)
    assert cfg.decision_interval == "1h"
    assert cfg.start_ms == ms(2022, 1, 1)
    assert cfg.end_ms == ms(2023, 1, 1)
    assert cfg.method == "last_close"
    assert cfg.exclude == ((ms(2022, 6, 1, 10), ms(2022, 6, 1, 12)),)
    assert cfg.split.train_end_ms == ms(2022, 8, 1)
    assert cfg.split.val_end_ms == ms(2022, 10, 1)
    assert cfg.split.embargo_ms == 24 * HOUR_MS


def test_windows_are_ordered_from_short_to_long_interval():
    cfg = parse_config(raw())
    assert list(cfg.windows) == ["1h", "1d"]
    assert cfg.windows["1d"].k == 28
    assert cfg.windows["1d"].patch == 7


def test_method_override():
    assert parse_config(raw(), method="patch").method == "patch"


def test_repo_config_loads():
    cfg = load_config(REPO_CONFIG)
    assert len(cfg.windows) == 14
    assert cfg.method in ("last_close", "patch")


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"symbols": []}, "symbols"),
        ({"decision_interval": "7m"}, "decision_interval"),
        ({"normalization": {"method": "zscore"}}, "method"),
        ({"windows": {"2m": {"k": 4, "patch": 2}}}, "2m"),
        ({"windows": {}}, "windows"),
        ({"windows": {"1h": {"k": 30, "patch": 8}}}, "multiple"),
        ({"windows": {"1h": {"k": 0, "patch": 1}}}, "positive"),
        ({"start": datetime(2023, 1, 1, tzinfo=timezone.utc)}, "start"),
        ({"start": datetime(2022, 1, 1)}, "UTC"),
        ({"split": {"train_end": datetime(2022, 11, 1, tzinfo=timezone.utc),
                    "val_end": datetime(2022, 10, 1, tzinfo=timezone.utc),
                    "embargo_hours": 0}}, "train_end"),
        ({"split": {"train_end": datetime(2022, 8, 1, tzinfo=timezone.utc),
                    "val_end": datetime(2022, 10, 1, tzinfo=timezone.utc),
                    "embargo_hours": -1}}, "embargo"),
        ({"exclude": [{"from": datetime(2022, 6, 2, tzinfo=timezone.utc),
                       "to": datetime(2022, 6, 1, tzinfo=timezone.utc)}]}, "exclude"),
    ],
)
def test_invalid_config_raises_meaningful_error(overrides, message):
    with pytest.raises(ConfigError, match=message):
        parse_config(raw(**overrides))


def test_missing_key_raises_config_error():
    data = raw()
    del data["split"]
    with pytest.raises(ConfigError, match="split"):
        parse_config(data)


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "nope.toml")


def test_load_dsn(tmp_path):
    env = tmp_path / ".env"
    env.write_text("DB_HOST=h\nDB_PORT=5433\nDB_NAME=cryptodata\nDB_USER=u\nDB_PASSWORD=p w\n")
    dsn = load_dsn(env)
    assert "host=h" in dsn and "port=5433" in dsn and "dbname=cryptodata" in dsn
    assert "cryptodata_test" in load_dsn(env, dbname="cryptodata_test")


def test_load_dsn_missing_password(tmp_path, monkeypatch):
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    env = tmp_path / ".env"
    env.write_text("DB_HOST=h\nDB_NAME=x\nDB_USER=u\n")
    with pytest.raises(ConfigError, match="DB_PASSWORD"):
        load_dsn(env)
