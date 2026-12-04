import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from cryptodata.binance import INTERVAL_MS, PAGE_LIMIT, Candle, Page
from cryptodata.config import load_settings
from cryptodata.db import connect, migrate


def assert_test_dsn(dsn: str) -> None:
    """Refuse to run destructive fixtures against a non-test database."""
    name = conninfo_to_dict(dsn).get("dbname") or ""
    if not name.endswith("_test"):
        pytest.exit(
            f"refusing to run: test database name {name!r} must end with '_test'",
            returncode=3,
        )


@pytest.fixture
def db_conn():
    dsn = os.environ.get("TEST_DB_DSN") or load_settings().dsn("cryptodata_test")
    assert_test_dsn(dsn)
    conn = connect(dsn)
    try:
        migrate(conn)
        yield conn
    finally:
        try:
            conn.rollback()
            conn.execute("TRUNCATE candles")
            conn.commit()
        except psycopg.Error:
            pass  # e.g. candles missing because migrate failed
        finally:
            conn.close()


T0 = datetime(2024, 1, 1, tzinfo=timezone.utc)


def make_candles(symbol: str, interval: str, n: int, start: datetime = T0) -> list[Candle]:
    step = timedelta(milliseconds=INTERVAL_MS[interval])
    out = []
    for i in range(n):
        open_time = start + i * step
        out.append(
            Candle(
                symbol=symbol,
                interval=interval,
                open_time=open_time,
                close_time=open_time + step - timedelta(milliseconds=1),
                open=Decimal("1"),
                high=Decimal("2"),
                low=Decimal("1"),
                close=Decimal("2"),
                volume=Decimal("10"),
                quote_volume=Decimal("15"),
                trade_count=5,
                taker_buy_base_volume=Decimal("4"),
                taker_buy_quote_volume=Decimal("6"),
            )
        )
    return out


class FakeClient:
    """In-memory stand-in for BinanceClient.fetch_page."""

    def __init__(self, candles=(), now: datetime | None = None, errors=None):
        self.candles = list(candles)
        self.now = now or datetime(2100, 1, 1, tzinfo=timezone.utc)
        self.errors = dict(errors or {})  # symbol -> exception to raise
        self.calls: list[tuple[str, str, int, int]] = []

    def close(self) -> None:
        pass

    @property
    def requests_made(self) -> int:
        return len(self.calls)

    def fetch_page(self, symbol, interval, start_ms, limit=PAGE_LIMIT) -> Page:
        self.calls.append((symbol, interval, start_ms, limit))
        if symbol in self.errors:
            raise self.errors[symbol]
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        rows = [
            c
            for c in self.candles
            if c.symbol == symbol
            and c.interval == interval
            and (c.open_time - epoch) // timedelta(milliseconds=1) >= start_ms
        ][:limit]
        return Page([c for c in rows if c.close_time < self.now], len(rows))
