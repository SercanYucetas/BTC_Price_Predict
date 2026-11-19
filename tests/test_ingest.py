from datetime import timedelta

import pytest

from conftest import T0, FakeClient, make_candles
from cryptodata.binance import BinanceError, IPBannedError
from cryptodata.db import series_status
from cryptodata.ingest import Budget, update_all, update_series


def count(conn):
    return conn.execute("SELECT count(*) FROM candles").fetchone()[0]


def test_full_backfill_paginates(db_conn):
    client = FakeClient(make_candles("BTCUSDT", "1h", 2500))
    res = update_series(db_conn, client, "BTCUSDT", "1h", Budget(None))
    assert res.inserted == 2500
    assert res.requests == 3
    assert count(db_conn) == 2500


def test_update_when_current_is_noop(db_conn):
    client = FakeClient(make_candles("BTCUSDT", "1h", 50))
    update_series(db_conn, client, "BTCUSDT", "1h", Budget(None))
    res = update_series(db_conn, client, "BTCUSDT", "1h", Budget(None))
    assert res.inserted == 0
    assert res.requests == 1
    assert count(db_conn) == 50


def test_resume_after_budget_exhausted(db_conn):
    client = FakeClient(make_candles("BTCUSDT", "1h", 2500))
    results = update_all(db_conn, client, ["BTCUSDT"], ["1h"], max_requests=1)
    assert results[0].inserted == 1000
    results = update_all(db_conn, client, ["BTCUSDT"], ["1h"])
    assert results[0].inserted == 1500
    assert all(s.missing == 0 for s in series_status(db_conn))
    assert count(db_conn) == 2500


def test_unclosed_then_closed_on_next_run(db_conn):
    candles = make_candles("BTCUSDT", "1h", 10)
    client = FakeClient(candles, now=candles[-1].close_time)  # last unclosed
    assert update_series(db_conn, client, "BTCUSDT", "1h", Budget(None)).inserted == 9
    client.now = candles[-1].close_time + timedelta(seconds=1)
    assert update_series(db_conn, client, "BTCUSDT", "1h", Budget(None)).inserted == 1
    assert count(db_conn) == 10


def test_bad_symbol_does_not_stop_others(db_conn):
    client = FakeClient(
        make_candles("BTCUSDT", "1h", 20),
        errors={"BADUSDT": BinanceError("Invalid symbol.")},
    )
    results = update_all(db_conn, client, ["BADUSDT", "BTCUSDT"], ["1h"])
    assert results[0].error and "Invalid symbol" in results[0].error
    assert results[1].error is None and results[1].inserted == 20
    assert count(db_conn) == 20


def test_ip_ban_propagates(db_conn):
    client = FakeClient(errors={"BTCUSDT": IPBannedError("banned")})
    with pytest.raises(IPBannedError):
        update_all(db_conn, client, ["BTCUSDT"], ["1h"])


def test_malformed_response_does_not_stop_others(db_conn):
    client = FakeClient(
        make_candles("BTCUSDT", "1h", 20),
        errors={"BADUSDT": BinanceError("malformed klines response")},
    )
    results = update_all(db_conn, client, ["BADUSDT", "BTCUSDT"], ["1h"])
    assert results[0].error and "malformed" in results[0].error
    assert results[1].error is None and results[1].inserted == 20
    assert count(db_conn) == 20


def test_mid_series_error_keeps_committed_pages(db_conn):
    class FailOnSecondPage(FakeClient):
        def fetch_page(self, symbol, interval, start_ms, limit=1000):
            if len(self.calls) == 1:
                self.calls.append((symbol, interval, start_ms, limit))
                raise BinanceError("malformed klines response")
            return super().fetch_page(symbol, interval, start_ms, limit)

    client = FailOnSecondPage(make_candles("BTCUSDT", "1h", 2500))
    results = update_all(db_conn, client, ["BTCUSDT"], ["1h"])
    assert results[0].error and "malformed" in results[0].error
    assert count(db_conn) == 1000
