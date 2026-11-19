"""Binance spot klines client with pacing and retries."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from decimal import Decimal
from typing import Callable

import httpx

_MINUTE_MS = 60_000
INTERVAL_MS: dict[str, int] = {
    "1m": _MINUTE_MS,
    "3m": 3 * _MINUTE_MS,
    "5m": 5 * _MINUTE_MS,
    "15m": 15 * _MINUTE_MS,
    "30m": 30 * _MINUTE_MS,
    "1h": 60 * _MINUTE_MS,
    "2h": 2 * 60 * _MINUTE_MS,
    "4h": 4 * 60 * _MINUTE_MS,
    "6h": 6 * 60 * _MINUTE_MS,
    "8h": 8 * 60 * _MINUTE_MS,
    "12h": 12 * 60 * _MINUTE_MS,
    "1d": 24 * 60 * _MINUTE_MS,
    "3d": 3 * 24 * 60 * _MINUTE_MS,
    "1w": 7 * 24 * 60 * _MINUTE_MS,
}
PAGE_LIMIT = 1000
WEIGHT_HEADER = "X-MBX-USED-WEIGHT-1M"
WEIGHT_THRESHOLD = 4800
WEIGHT_PAUSE_S = 10
RETRY_AFTER_DEFAULT_S = 60.0
RETRY_AFTER_MAX_S = 300.0
CLOSE_MARGIN = timedelta(seconds=5)


class BinanceError(Exception):
    pass


class IPBannedError(BinanceError):
    pass


@dataclass(frozen=True)
class Candle:
    symbol: str
    interval: str
    open_time: datetime
    close_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal
    trade_count: int
    taker_buy_base_volume: Decimal
    taker_buy_quote_volume: Decimal


@dataclass(frozen=True)
class Page:
    candles: list[Candle]
    raw_count: int


def _dt(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def parse_kline(symbol: str, interval: str, row: list) -> Candle:
    return Candle(
        symbol=symbol,
        interval=interval,
        open_time=_dt(row[0]),
        open=Decimal(row[1]),
        high=Decimal(row[2]),
        low=Decimal(row[3]),
        close=Decimal(row[4]),
        volume=Decimal(row[5]),
        close_time=_dt(row[6]),
        quote_volume=Decimal(row[7]),
        trade_count=int(row[8]),
        taker_buy_base_volume=Decimal(row[9]),
        taker_buy_quote_volume=Decimal(row[10]),
    )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BinanceClient:
    def __init__(
        self,
        base_url: str,
        *,
        http: httpx.Client | None = None,
        min_interval_s: float = 0.1,
        max_retries: int = 5,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._http = http or httpx.Client(timeout=30.0)
        self._owns_http = http is None
        self._min_interval_s = min_interval_s
        self._max_retries = max_retries
        self._sleep = sleep
        self._now = now
        self._last_request: float | None = None
        self._heavy_weight = False
        self.requests_made = 0

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def _pace(self) -> None:
        if self._heavy_weight:
            self._heavy_weight = False
            self._sleep(WEIGHT_PAUSE_S)
        elif self._last_request is not None:
            wait = self._min_interval_s - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = time.monotonic()

    def _get(self, params: dict) -> list:
        url = f"{self._base_url}/api/v3/klines"
        attempt = 0
        while True:
            self._pace()
            try:
                resp = self._http.get(url, params=params)
            except httpx.TransportError as exc:
                if attempt >= self._max_retries:
                    raise BinanceError(f"transport error after retries: {exc}") from exc
                self._sleep(2**attempt)
                attempt += 1
                continue
            self.requests_made += 1
            used = resp.headers.get(WEIGHT_HEADER)
            if used is not None and used.isdigit() and int(used) > WEIGHT_THRESHOLD:
                self._heavy_weight = True
            status = resp.status_code
            if status == 200:
                try:
                    body = resp.json()
                except ValueError as exc:
                    raise BinanceError(f"non-JSON response body: {exc}") from exc
                if not isinstance(body, list):
                    raise BinanceError(
                        f"unexpected klines response type: {type(body).__name__}"
                    )
                return body
            if status == 418:
                raise IPBannedError("IP banned by Binance (HTTP 418)")
            if status == 429:
                if attempt >= self._max_retries:
                    raise BinanceError("rate limited (HTTP 429) after retries")
                try:
                    delay = float(resp.headers.get("Retry-After", RETRY_AFTER_DEFAULT_S))
                except ValueError:
                    delay = RETRY_AFTER_DEFAULT_S
                if not math.isfinite(delay):
                    delay = RETRY_AFTER_DEFAULT_S
                self._sleep(min(max(delay, 0.0), RETRY_AFTER_MAX_S))
                attempt += 1
                continue
            if 400 <= status < 500:
                try:
                    body = resp.json()
                    msg = body.get("msg", resp.text) if isinstance(body, dict) else resp.text
                except ValueError:
                    msg = resp.text
                raise BinanceError(f"HTTP {status}: {msg}")
            if attempt >= self._max_retries:
                raise BinanceError(f"HTTP {status} after {attempt} retries")
            self._sleep(2**attempt)
            attempt += 1

    def fetch_page(
        self, symbol: str, interval: str, start_ms: int, limit: int = PAGE_LIMIT
    ) -> Page:
        rows = self._get(
            {"symbol": symbol, "interval": interval, "startTime": start_ms, "limit": limit}
        )
        now = self._now()
        try:
            candles = [parse_kline(symbol, interval, r) for r in rows]
        except (TypeError, IndexError, ValueError, ArithmeticError, OSError) as exc:
            raise BinanceError(f"malformed klines response: {exc!r}") from exc
        cutoff = now - CLOSE_MARGIN
        closed = [c for c in candles if c.close_time < cutoff]
        return Page(candles=closed, raw_count=len(rows))
