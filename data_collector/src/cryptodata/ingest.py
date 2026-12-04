"""Resumable per-series ingestion of Binance klines into Postgres."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Sequence

import httpx

from cryptodata.binance import INTERVAL_MS, PAGE_LIMIT, BinanceError, IPBannedError
from cryptodata.db import last_open_time, upsert_candles

log = logging.getLogger(__name__)

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MS = timedelta(milliseconds=1)


def _to_ms(dt: datetime) -> int:
    return (dt - _EPOCH) // _MS


@dataclass
class SeriesResult:
    symbol: str
    interval: str
    inserted: int
    requests: int
    error: str | None = None


class Budget:
    def __init__(self, max_requests: int | None) -> None:
        self._remaining = max_requests

    def take(self) -> bool:
        if self._remaining is None:
            return True
        if self._remaining <= 0:
            return False
        self._remaining -= 1
        return True


def _fmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def update_series(
    conn,
    client,
    symbol: str,
    interval: str,
    budget: Budget,
    earliest: datetime | None = None,
) -> SeriesResult:
    step = INTERVAL_MS[interval]
    floor = _to_ms(earliest) if earliest is not None else 0
    last = last_open_time(conn, symbol, interval)
    resume = _to_ms(last) + step if last is not None else 0
    start = max(resume, floor)
    if start == resume and last is not None:
        log.info("%s %s: resuming after %s", symbol, interval, _fmt(last))
    elif earliest is not None:
        log.info("%s %s: starting from %s", symbol, interval, _fmt(earliest))
    else:
        log.info("%s %s: starting from the beginning", symbol, interval)
    inserted = 0
    requests = 0
    while budget.take():
        page = client.fetch_page(symbol, interval, start)
        requests += 1
        if page.candles:
            n = upsert_candles(conn, page.candles)
            conn.commit()
            inserted += n
            log.info(
                "%s %s: +%d rows (total %d), up to %s",
                symbol, interval, n, inserted, _fmt(page.candles[-1].open_time),
            )
        if page.raw_count < PAGE_LIMIT or not page.candles:
            break
        start = _to_ms(page.candles[-1].open_time) + step
    return SeriesResult(symbol, interval, inserted, requests)


def update_all(
    conn,
    client,
    symbols: Sequence[str],
    intervals: Sequence[str],
    *,
    max_requests: int | None = None,
    earliest: datetime | None = None,
) -> list[SeriesResult]:
    budget = Budget(max_requests)
    results: list[SeriesResult] = []
    for symbol in symbols:
        for interval in intervals:
            try:
                res = update_series(conn, client, symbol, interval, budget, earliest)
            except IPBannedError:
                conn.rollback()
                raise
            except (BinanceError, httpx.HTTPError) as exc:
                conn.rollback()
                res = SeriesResult(symbol, interval, 0, 0, error=str(exc))
            log.info(
                "%s %s: inserted=%d requests=%d%s",
                symbol, interval, res.inserted, res.requests,
                f" error={res.error}" if res.error else "",
            )
            results.append(res)
    return results
