from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest
import respx

from cryptodata.binance import (
    BinanceClient,
    CLOSE_MARGIN,
    BinanceError,
    INTERVAL_MS,
    IPBannedError,
    parse_kline,
)

UTC = timezone.utc
BASE = "https://api.test"
ROW = [1502928000000, "4261.48000000", "4485.39000000", "4200.74000000",
       "4285.08000000", "795.15037700", 1503014399999, "3454770.05073206",
       3427, "616.24854100", "2678216.40060401", "0"]
NOW = datetime(2030, 1, 1, tzinfo=UTC)


def make_client(sleeps=None, **kw):
    sleeps = [] if sleeps is None else sleeps
    return BinanceClient(BASE, sleep=sleeps.append, now=lambda: NOW, **kw), sleeps


def test_parse_kline_exact_decimals():
    c = parse_kline("BTCUSDT", "1d", ROW)
    assert c.open == Decimal("4261.48000000")
    assert c.open_time == datetime(2017, 8, 17, tzinfo=UTC)
    assert c.trade_count == 3427


@respx.mock
def test_fetch_page_sends_params():
    route = respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(200, json=[ROW]))
    client, _ = make_client()
    client.fetch_page("BTCUSDT", "1h", 0)
    q = route.calls[0].request.url.params
    assert q["symbol"] == "BTCUSDT"
    assert q["interval"] == "1h"
    assert q["startTime"] == "0"
    assert q["limit"] == "1000"


@respx.mock
def test_drops_unclosed_candle():
    future = list(ROW)
    future[0] = 1893456000000
    future[6] = int(datetime(2031, 1, 1, tzinfo=UTC).timestamp() * 1000)
    respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(200, json=[ROW, future]))
    client, _ = make_client()
    page = client.fetch_page("BTCUSDT", "1d", 0)
    assert len(page.candles) == 1
    assert page.raw_count == 2


@respx.mock
def test_429_retries_after_header():
    respx.get(f"{BASE}/api/v3/klines").mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "3"}),
        httpx.Response(200, json=[ROW]),
    ])
    client, sleeps = make_client()
    page = client.fetch_page("BTCUSDT", "1d", 0)
    assert len(page.candles) == 1
    assert 3 in sleeps
    assert client.requests_made == 2


@respx.mock
def test_418_raises_banned():
    respx.get(f"{BASE}/api/v3/klines").mock(return_value=httpx.Response(418))
    client, _ = make_client()
    with pytest.raises(IPBannedError):
        client.fetch_page("BTCUSDT", "1d", 0)


@respx.mock
def test_400_invalid_symbol_no_retry():
    respx.get(f"{BASE}/api/v3/klines").mock(return_value=httpx.Response(
        400, json={"code": -1121, "msg": "Invalid symbol."}))
    client, _ = make_client()
    with pytest.raises(BinanceError, match="Invalid symbol"):
        client.fetch_page("XXX", "1d", 0)
    assert client.requests_made == 1


@respx.mock
def test_5xx_retries_then_fails():
    respx.get(f"{BASE}/api/v3/klines").mock(return_value=httpx.Response(502))
    client, sleeps = make_client(max_retries=2)
    with pytest.raises(BinanceError):
        client.fetch_page("BTCUSDT", "1d", 0)
    assert client.requests_made == 3
    assert 1 in sleeps and 2 in sleeps


@respx.mock
def test_transport_error_retries_not_counted():
    respx.get(f"{BASE}/api/v3/klines").mock(side_effect=[
        httpx.ConnectError("boom"), httpx.Response(200, json=[ROW])])
    client, _ = make_client()
    client.fetch_page("BTCUSDT", "1d", 0)
    assert client.requests_made == 1


@respx.mock
def test_high_weight_sleeps_before_next_request():
    respx.get(f"{BASE}/api/v3/klines").mock(return_value=httpx.Response(
        200, json=[ROW], headers={"X-MBX-USED-WEIGHT-1M": "4900"}))
    client, sleeps = make_client()
    client.fetch_page("BTCUSDT", "1d", 0)
    assert 10 not in sleeps
    client.fetch_page("BTCUSDT", "1d", 0)
    assert 10 in sleeps


@respx.mock
def test_close_time_boundary():
    edge_ms = int((NOW - CLOSE_MARGIN).timestamp() * 1000)
    at_edge = list(ROW)
    at_edge[6] = edge_ms
    just_before = list(ROW)
    just_before[6] = edge_ms - 1
    respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(200, json=[at_edge, just_before]))
    client, _ = make_client()
    page = client.fetch_page("BTCUSDT", "1d", 0)
    assert [c.close_time.timestamp() * 1000 for c in page.candles] == [edge_ms - 1]
    assert page.raw_count == 2


@respx.mock
def test_200_html_body_raises_binance_error():
    respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(200, text="<html>oops</html>"))
    client, _ = make_client()
    with pytest.raises(BinanceError):
        client.fetch_page("BTCUSDT", "1d", 0)


@respx.mock
def test_200_dict_body_raises_binance_error():
    respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(200, json={"msg": "x"}))
    client, _ = make_client()
    with pytest.raises(BinanceError):
        client.fetch_page("BTCUSDT", "1d", 0)


@pytest.mark.parametrize("bad", [[1, 2], ["x"] * 12, [None], ROW[:3]])
@respx.mock
def test_malformed_row_raises_binance_error(bad):
    respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(200, json=[bad]))
    client, _ = make_client()
    with pytest.raises(BinanceError, match="malformed klines response"):
        client.fetch_page("BTCUSDT", "1d", 0)


@respx.mock
def test_4xx_list_body_raises_binance_error():
    respx.get(f"{BASE}/api/v3/klines").mock(
        return_value=httpx.Response(400, json=["bad"]))
    client, _ = make_client()
    with pytest.raises(BinanceError, match="HTTP 400"):
        client.fetch_page("BTCUSDT", "1d", 0)


@pytest.mark.parametrize("value", ["nan", "-5", "inf", "1e9"])
@respx.mock
def test_retry_after_clamped(value):
    respx.get(f"{BASE}/api/v3/klines").mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": value}),
        httpx.Response(200, json=[ROW]),
    ])
    client, sleeps = make_client()
    page = client.fetch_page("BTCUSDT", "1d", 0)
    assert len(page.candles) == 1
    assert sleeps and all(0 <= s <= 300 and s == s for s in sleeps)


def test_interval_ms_covers_minute_to_week():
    minute = 60_000
    assert INTERVAL_MS == {
        "1m": minute, "3m": 3 * minute, "5m": 5 * minute, "15m": 15 * minute,
        "30m": 30 * minute, "1h": 60 * minute, "2h": 120 * minute,
        "4h": 240 * minute, "6h": 360 * minute, "8h": 480 * minute,
        "12h": 720 * minute, "1d": 1440 * minute, "3d": 3 * 1440 * minute,
        "1w": 7 * 1440 * minute,
    }
