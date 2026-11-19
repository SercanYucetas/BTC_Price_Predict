from datetime import datetime, timedelta, timezone
from decimal import Decimal

from cryptodata.binance import Candle
from cryptodata.db import last_open_time, migrate, series_status, upsert_candles

T0 = datetime(2024, 1, 1, tzinfo=timezone.utc)


def candle(hour=0, symbol="BTCUSDT", close="100", open_="0.00000123"):
    ot = T0 + timedelta(hours=hour)
    d = Decimal
    return Candle(
        symbol=symbol, interval="1h", open_time=ot,
        close_time=ot + timedelta(hours=1) - timedelta(milliseconds=1),
        open=d(open_), high=d("101"), low=d("99"), close=d(close),
        volume=d("5"), quote_volume=d("500"), trade_count=7,
        taker_buy_base_volume=d("2"), taker_buy_quote_volume=d("200"),
    )


def test_migrate_is_idempotent(db_conn):
    assert migrate(db_conn) == []
    row = db_conn.execute("SELECT to_regclass('candles')").fetchone()
    assert row[0] is not None


def test_upsert_and_last_open_time(db_conn):
    cs = [candle(h) for h in range(3)]
    assert upsert_candles(db_conn, cs) == 3
    assert last_open_time(db_conn, "BTCUSDT", "1h") == cs[2].open_time
    assert last_open_time(db_conn, "NOPE", "1h") is None


def test_upsert_overwrites_on_conflict(db_conn):
    upsert_candles(db_conn, [candle(0, close="100")])
    upsert_candles(db_conn, [candle(0, close="150")])
    rows = db_conn.execute("SELECT close FROM candles").fetchall()
    assert rows == [(Decimal("150"),)]


def test_decimal_roundtrip(db_conn):
    upsert_candles(db_conn, [candle(0)])
    (val,) = db_conn.execute("SELECT open FROM candles").fetchone()
    assert val == Decimal("0.00000123")


def test_series_status_counts_gap(db_conn):
    upsert_candles(db_conn, [candle(h) for h in (0, 1, 3)])
    (s,) = series_status(db_conn)
    assert (s.rows, s.expected_rows, s.missing) == (3, 4, 1)
