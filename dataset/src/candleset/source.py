"""Read candles from the cryptodata database into compact numpy arrays.

The only module that talks to the database. It only reads: connections are
opened read-only.

Memory: rows are fetched with a server-side cursor in chunks of `fetch_size`,
so the full result set is never held as Python objects. Each candle takes 32
bytes in the result (int64 time + 6 × float32).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import psycopg

from candleset.columns import RAW_COLUMNS
from candleset.config import INTERVAL_MS

log = logging.getLogger(__name__)

FETCH_SIZE = 100_000

# NUMERIC → float8 in the database is faster than building Decimals in Python.
_SQL = f"""
SELECT (extract(epoch FROM open_time) * 1000)::int8,
       {", ".join(f"{c}::float8" for c in RAW_COLUMNS)}
FROM candles
WHERE symbol = %(symbol)s AND interval = %(interval)s
  AND open_time >= %(first_open)s AND open_time <= %(last_open)s
ORDER BY open_time
"""


@dataclass(frozen=True)
class Series:
    """One (symbol, interval) series. Row i is one candle."""
    open_time: np.ndarray  # (n,) int64, epoch ms UTC, sorted, unique
    values: np.ndarray     # (n, 6) float32 in RAW_COLUMNS order

    def __len__(self) -> int:
        return len(self.open_time)


def connect(dsn: str) -> psycopg.Connection:
    conn = psycopg.connect(dsn)
    conn.read_only = True
    return conn


def _utc(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def load_series(
    conn: psycopg.Connection,
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int,
    fetch_size: int = FETCH_SIZE,
) -> Series:
    """Candles with open_time >= start_ms that have closed by end_ms."""
    params = {
        "symbol": symbol,
        "interval": interval,
        "first_open": _utc(start_ms),
        "last_open": _utc(end_ms - INTERVAL_MS[interval]),
    }
    started = time.monotonic()
    times, values = [], []
    with conn.transaction(), conn.cursor(name="candleset_series") as cur:
        cur.execute(_SQL, params)
        while rows := cur.fetchmany(fetch_size):
            chunk = np.array(rows, dtype=np.float64)
            times.append(chunk[:, 0].astype(np.int64))
            values.append(chunk[:, 1:].astype(np.float32))
    series = Series(
        open_time=np.concatenate(times) if times else np.empty(0, np.int64),
        values=np.concatenate(values) if values else np.empty((0, len(RAW_COLUMNS)), np.float32),
    )
    log.info("%s %s: %d candles read in %.1fs", symbol, interval, len(series),
             time.monotonic() - started)
    return series
