"""Configuration: config/dataset.toml → DatasetConfig, .env → database DSN.

All times are converted to UTC epoch milliseconds here, so the rest of the
package works with plain integers and never with time zones.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from psycopg.conninfo import make_conninfo

from candleset.normalize import NORMALIZERS

try:
    # Single source of interval lengths (see CLAUDE.md).
    from cryptodata.binance import INTERVAL_MS
except ImportError as e:  # pragma: no cover - installation problem
    raise ImportError(
        "candleset needs the cryptodata package for interval lengths: "
        "run `.venv/bin/pip install -e ../data_collector` in dataset/"
    ) from e

COMPONENT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = COMPONENT_DIR / "config" / "dataset.toml"
DEFAULT_ENV = COMPONENT_DIR / ".env"

HOUR_MS = 3_600_000


class ConfigError(Exception):
    """The configuration is missing, unreadable or invalid."""


@dataclass(frozen=True)
class WindowSpec:
    k: int      # candles per window
    patch: int  # candles per patch (used by the "patch" method)


@dataclass(frozen=True)
class SplitSpec:
    train_end_ms: int
    val_end_ms: int
    embargo_ms: int


@dataclass(frozen=True)
class DatasetConfig:
    symbols: tuple[str, ...]
    decision_interval: str
    start_ms: int
    end_ms: int
    method: str
    windows: dict[str, WindowSpec]          # ordered from shortest to longest interval
    exclude: tuple[tuple[int, int], ...]    # [from_ms, to_ms) ranges of open_time
    split: SplitSpec


def _utc_ms(value: Any, name: str) -> int:
    if not isinstance(value, datetime):
        raise ConfigError(f"{name} must be a date-time such as 2024-01-01T00:00:00Z")
    if value.utcoffset() != timedelta(0):
        raise ConfigError(f"{name} must be in UTC (end it with Z): {value}")
    return int(value.timestamp() * 1000)


def _get(data: dict, key: str, where: str = "config") -> Any:
    if key not in data:
        raise ConfigError(f"{where}: missing required key {key!r}")
    return data[key]


def _parse_windows(data: dict) -> dict[str, WindowSpec]:
    if not data:
        raise ConfigError("windows: at least one interval is required")
    unknown = [i for i in data if i not in INTERVAL_MS]
    if unknown:
        raise ConfigError(f"windows: unknown intervals {unknown}; allowed: {list(INTERVAL_MS)}")
    windows = {}
    for interval in sorted(data, key=INTERVAL_MS.__getitem__):
        spec = data[interval]
        k, patch = _get(spec, "k", f"windows.{interval}"), _get(spec, "patch", f"windows.{interval}")
        if not (isinstance(k, int) and isinstance(patch, int) and k > 0 and patch > 0):
            raise ConfigError(f"windows.{interval}: k and patch must be positive integers")
        if k % patch:
            raise ConfigError(f"windows.{interval}: k={k} must be a multiple of patch={patch}")
        windows[interval] = WindowSpec(k=k, patch=patch)
    return windows


def _parse_split(data: dict) -> SplitSpec:
    train_end = _utc_ms(_get(data, "train_end", "split"), "split.train_end")
    val_end = _utc_ms(_get(data, "val_end", "split"), "split.val_end")
    embargo_hours = _get(data, "embargo_hours", "split")
    if train_end >= val_end:
        raise ConfigError("split: train_end must be before val_end")
    if not isinstance(embargo_hours, int) or embargo_hours < 0:
        raise ConfigError("split.embargo_hours must be a non-negative integer")
    return SplitSpec(train_end, val_end, embargo_hours * HOUR_MS)


def _parse_exclude(items: list) -> tuple[tuple[int, int], ...]:
    out = []
    for n, item in enumerate(items):
        lo = _utc_ms(_get(item, "from", f"exclude[{n}]"), f"exclude[{n}].from")
        hi = _utc_ms(_get(item, "to", f"exclude[{n}]"), f"exclude[{n}].to")
        if lo >= hi:
            raise ConfigError(f"exclude[{n}]: from must be before to")
        out.append((lo, hi))
    return tuple(out)


def parse_config(data: dict, method: str | None = None) -> DatasetConfig:
    """Validate a parsed TOML document. `method` overrides normalization.method."""
    symbols = tuple(_get(data, "symbols"))
    if not symbols:
        raise ConfigError("symbols must not be empty")

    decision_interval = _get(data, "decision_interval")
    if decision_interval not in INTERVAL_MS:
        raise ConfigError(
            f"decision_interval {decision_interval!r} unknown; allowed: {list(INTERVAL_MS)}"
        )

    start_ms = _utc_ms(_get(data, "start"), "start")
    end_ms = _utc_ms(_get(data, "end"), "end")
    if start_ms >= end_ms:
        raise ConfigError("start must be before end")

    method = method or _get(_get(data, "normalization"), "method", "normalization")
    if method not in NORMALIZERS:
        raise ConfigError(f"normalization method {method!r} unknown; allowed: {list(NORMALIZERS)}")

    return DatasetConfig(
        symbols=symbols,
        decision_interval=decision_interval,
        start_ms=start_ms,
        end_ms=end_ms,
        method=method,
        windows=_parse_windows(_get(data, "windows")),
        exclude=_parse_exclude(data.get("exclude", [])),
        split=_parse_split(_get(data, "split")),
    )


def load_config(path: Path = DEFAULT_CONFIG, method: str | None = None) -> DatasetConfig:
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"cannot read {path}: {e}") from e
    return parse_config(data, method=method)


def load_dsn(env_file: Path = DEFAULT_ENV, dbname: str | None = None) -> str:
    """Database connection string from .env (real environment variables win)."""
    values = {k: v for k, v in dotenv_values(env_file).items() if v is not None}
    values.update({k: v for k, v in os.environ.items() if k.startswith("DB_")})

    def required(key: str) -> str:
        if not values.get(key):
            raise ConfigError(f"missing required setting {key} (in {env_file} or environment)")
        return values[key]

    return make_conninfo(
        host=required("DB_HOST"),
        port=values.get("DB_PORT") or "5432",
        dbname=dbname or required("DB_NAME"),
        user=required("DB_USER"),
        password=required("DB_PASSWORD"),
    )
