"""PostgreSQL connection, migrations and candle storage."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

from cryptodata.binance import INTERVAL_MS, Candle

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"

_UPSERT_SQL = """
INSERT INTO candles (
    symbol, interval, open_time, close_time, open, high, low, close,
    volume, quote_volume, trade_count, taker_buy_base_volume,
    taker_buy_quote_volume
) VALUES (
    %(symbol)s, %(interval)s, %(open_time)s, %(close_time)s, %(open)s,
    %(high)s, %(low)s, %(close)s, %(volume)s, %(quote_volume)s,
    %(trade_count)s, %(taker_buy_base_volume)s, %(taker_buy_quote_volume)s
)
ON CONFLICT (symbol, interval, open_time) DO UPDATE SET
    close_time = EXCLUDED.close_time,
    open = EXCLUDED.open,
    high = EXCLUDED.high,
    low = EXCLUDED.low,
    close = EXCLUDED.close,
    volume = EXCLUDED.volume,
    quote_volume = EXCLUDED.quote_volume,
    trade_count = EXCLUDED.trade_count,
    taker_buy_base_volume = EXCLUDED.taker_buy_base_volume,
    taker_buy_quote_volume = EXCLUDED.taker_buy_quote_volume,
    ingested_at = now()
"""


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, autocommit=False)


def migrate(conn: psycopg.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply unapplied NNN_*.sql files in name order; return versions applied."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version TEXT PRIMARY KEY, "
        "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    conn.commit()
    done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    conn.commit()
    applied: list[str] = []
    for path in sorted(migrations_dir.glob("[0-9][0-9][0-9]_*.sql")):
        if path.stem in done:
            continue
        try:
            conn.execute(path.read_text())
            conn.execute(
                "INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,)
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        applied.append(path.stem)
    return applied


def upsert_candles(conn: psycopg.Connection, candles: Sequence[Candle]) -> int:
    rows = [
        {
            "symbol": c.symbol, "interval": c.interval,
            "open_time": c.open_time, "close_time": c.close_time,
            "open": c.open, "high": c.high, "low": c.low, "close": c.close,
            "volume": c.volume, "quote_volume": c.quote_volume,
            "trade_count": c.trade_count,
            "taker_buy_base_volume": c.taker_buy_base_volume,
            "taker_buy_quote_volume": c.taker_buy_quote_volume,
        }
        for c in candles
    ]
    if not rows:
        return 0
    with conn.cursor() as cur:
        cur.executemany(_UPSERT_SQL, rows)
    return len(rows)


def last_open_time(conn: psycopg.Connection, symbol: str, interval: str) -> datetime | None:
    row = conn.execute(
        "SELECT max(open_time) FROM candles WHERE symbol = %s AND interval = %s",
        (symbol, interval),
    ).fetchone()
    return row[0] if row else None


@dataclass(frozen=True)
class SeriesStatus:
    symbol: str
    interval: str
    first_open: datetime
    last_open: datetime
    rows: int
    expected_rows: int

    @property
    def missing(self) -> int:
        return self.expected_rows - self.rows


def series_status(conn: psycopg.Connection) -> list[SeriesStatus]:
    cur = conn.execute(
        "SELECT symbol, interval, min(open_time), max(open_time), count(*) "
        "FROM candles GROUP BY symbol, interval ORDER BY symbol, interval"
    )
    out = []
    for symbol, interval, first, last, rows in cur.fetchall():
        step_ms = INTERVAL_MS[interval]
        expected = int((last - first).total_seconds() * 1000) // step_ms + 1
        out.append(SeriesStatus(symbol, interval, first, last, rows, expected))
    return out
