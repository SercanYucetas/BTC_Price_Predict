from datetime import timedelta

import numpy as np
import psycopg
import pytest

from candleset.source import connect, load_series
from conftest import T0, insert_candles

H = 3_600_000
T0_MS = int(T0.timestamp() * 1000)


def test_reads_series_in_order_with_types(db_dsn):
    insert_candles(db_dsn, "BTCUSDT", "1h", T0, [100.0, 110.0, 105.0])
    with connect(db_dsn) as conn:
        s = load_series(conn, "BTCUSDT", "1h", T0_MS, T0_MS + 10 * H)
    np.testing.assert_array_equal(s.open_time, [T0_MS, T0_MS + H, T0_MS + 2 * H])
    assert s.open_time.dtype == np.int64
    assert s.values.dtype == np.float32
    assert s.values.shape == (3, 6)
    # open, high, low, close, volume, taker_buy_base_volume of the 2nd candle
    np.testing.assert_allclose(s.values[1], [100, 111, 99, 110, 10, 5])


def test_range_start_inclusive_and_only_candles_closed_by_end(db_dsn):
    insert_candles(db_dsn, "BTCUSDT", "1h", T0, [1.0, 2.0, 3.0, 4.0, 5.0])
    with connect(db_dsn) as conn:
        s = load_series(conn, "BTCUSDT", "1h", T0_MS + H, T0_MS + 4 * H - 1)
    # 01:00 and 02:00 closed by 04:00-1ms; 03:00 closes at 04:00 → excluded
    np.testing.assert_array_equal(s.open_time, [T0_MS + H, T0_MS + 2 * H])


def test_filters_symbol_and_interval(db_dsn):
    insert_candles(db_dsn, "BTCUSDT", "1h", T0, [1.0, 2.0])
    insert_candles(db_dsn, "ETHUSDT", "1h", T0, [3.0, 4.0, 5.0])
    insert_candles(db_dsn, "BTCUSDT", "4h", T0, [6.0])
    with connect(db_dsn) as conn:
        s = load_series(conn, "ETHUSDT", "1h", T0_MS, T0_MS + 10 * H)
    np.testing.assert_allclose(s.values[:, 3], [3, 4, 5])


def test_reads_in_chunks(db_dsn):
    closes = [float(i + 1) for i in range(25)]
    insert_candles(db_dsn, "BTCUSDT", "1m", T0, closes)
    with connect(db_dsn) as conn:
        s = load_series(conn, "BTCUSDT", "1m", T0_MS, T0_MS + 100 * H, fetch_size=4)
    np.testing.assert_allclose(s.values[:, 3], closes)


def test_empty_series(db_dsn):
    with connect(db_dsn) as conn:
        s = load_series(conn, "BTCUSDT", "1h", T0_MS, T0_MS + H)
    assert s.open_time.shape == (0,)
    assert s.values.shape == (0, 6)


def test_connection_is_read_only(db_dsn):
    with connect(db_dsn) as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("DELETE FROM candles")
