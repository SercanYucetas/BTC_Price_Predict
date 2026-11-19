"""Typed settings loaded from .env and config/markets.toml."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values

from cryptodata.binance import INTERVAL_MS

REPO_ROOT = Path(__file__).resolve().parents[2]
ALLOWED_INTERVALS: frozenset[str] = frozenset(INTERVAL_MS)
DEFAULT_BASE_URL = "https://api.binance.com"


class ConfigError(Exception):
    """Invalid or missing configuration."""


def _quote(value: str) -> str:
    if value and all(c.isalnum() or c in "._-" for c in value):
        return value
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    binance_base_url: str
    log_level: str
    symbols: tuple[str, ...]
    intervals: tuple[str, ...]
    start: datetime | None = None

    def dsn(self, dbname: str | None = None) -> str:
        parts = {
            "host": self.db_host,
            "port": str(self.db_port),
            "dbname": dbname or self.db_name,
            "user": self.db_user,
            "password": self.db_password,
        }
        return " ".join(f"{k}={_quote(v)}" for k, v in parts.items())


def load_settings(
    env_file: Path | None = None, markets_file: Path | None = None
) -> Settings:
    env_file = env_file or REPO_ROOT / ".env"
    markets_file = markets_file or REPO_ROOT / "config" / "markets.toml"

    values = {k: v for k, v in dotenv_values(env_file).items() if v is not None}
    values.update(os.environ)  # real environment wins

    def required(key: str) -> str:
        val = values.get(key)
        if not val:
            raise ConfigError(f"missing required setting {key}")
        return val

    try:
        port = int(values.get("DB_PORT") or 5432)
    except ValueError as e:
        raise ConfigError(f"DB_PORT must be an integer: {e}") from e

    try:
        with open(markets_file, "rb") as f:
            markets = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"cannot read {markets_file}: {e}") from e

    symbols = tuple(markets.get("symbols") or ())
    intervals = tuple(markets.get("intervals") or ())
    if not symbols:
        raise ConfigError("markets.toml: symbols must not be empty")
    if not intervals:
        raise ConfigError("markets.toml: intervals must not be empty")
    bad = [i for i in intervals if i not in ALLOWED_INTERVALS]
    if bad:
        raise ConfigError(
            f"unknown intervals {bad}; allowed: {sorted(ALLOWED_INTERVALS)}"
        )

    start = markets.get("start")
    if start is not None and not (
        isinstance(start, datetime) and start.tzinfo is not None
    ):
        raise ConfigError(
            "markets.toml: start must be a datetime with a timezone, "
            "e.g. start = 2021-09-29T09:00:00Z"
        )

    return Settings(
        db_host=values.get("DB_HOST") or "localhost",
        db_port=port,
        db_name=required("DB_NAME"),
        db_user=required("DB_USER"),
        db_password=required("DB_PASSWORD"),
        binance_base_url=values.get("BINANCE_BASE_URL") or DEFAULT_BASE_URL,
        log_level=values.get("LOG_LEVEL") or "INFO",
        symbols=symbols,
        intervals=intervals,
        start=start,
    )
