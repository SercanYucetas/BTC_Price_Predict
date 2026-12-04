import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from cryptodata.binance import INTERVAL_MS, Candle
from cryptodata.db import migrate, upsert_candles

from candleset.config import load_dsn

TEST_DB = "cryptodata_test"


def test_dsn() -> str:
    dsn = os.environ.get("TEST_DB_DSN") or load_dsn(dbname=TEST_DB)
    name = conninfo_to_dict(dsn).get("dbname") or ""
    if not name.endswith("_test"):
        pytest.exit(f"refusing to run: test database {name!r} must end with '_test'", returncode=3)
    return dsn


@pytest.fixture
def db_dsn():
    """Empty candles table in the test database; emptied again afterwards."""
    dsn = test_dsn()
    with psycopg.connect(dsn) as conn:
        migrate(conn)
        conn.execute("TRUNCATE candles")
        conn.commit()
    yield dsn
    with psycopg.connect(dsn) as conn:
        conn.execute("TRUNCATE candles")
        conn.commit()


def insert_candles(dsn: str, symbol: str, interval: str, start: datetime, closes: list[float],
                   volume: float = 10.0) -> None:
    """Insert consecutive candles; open = previous close, high/low around them."""
    step = timedelta(milliseconds=INTERVAL_MS[interval])
    candles, prev = [], closes[0]
    for i, close in enumerate(closes):
        open_time = start + i * step
        o, c = Decimal(str(prev)), Decimal(str(close))
        candles.append(Candle(
            symbol=symbol, interval=interval, open_time=open_time,
            close_time=open_time + step - timedelta(milliseconds=1),
            open=o, high=max(o, c) + 1, low=min(o, c) - 1, close=c,
            volume=Decimal(str(volume)), quote_volume=Decimal(str(volume)) * c,
            trade_count=5, taker_buy_base_volume=Decimal(str(volume / 2)),
            taker_buy_quote_volume=Decimal(str(volume / 2)) * c,
        ))
        prev = close
    with psycopg.connect(dsn) as conn:
        upsert_candles(conn, candles)
        conn.commit()


T0 = datetime(2024, 1, 1, tzinfo=timezone.utc)
