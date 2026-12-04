from datetime import datetime, timezone

import numpy as np
import pytest

from candleset.columns import CLOSE
from candleset.config import parse_config
from candleset.dataset import CandleDataset
from candleset.normalize import last_close
from candleset.source import Series

H = 3_600_000
T0 = int(datetime(2024, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)


def utc(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def make_series(interval_ms: int, n: int, base: float, start: int = T0) -> Series:
    """n consecutive candles whose close is base + i (distinct per symbol via base)."""
    close = base + np.arange(n, dtype=np.float64)
    open_ = np.concatenate(([base], close[:-1]))
    values = np.stack([open_, close + 1, open_ - 1, close, np.full(n, 10.0), np.full(n, 4.0)], axis=1)
    return Series(open_time=start + interval_ms * np.arange(n, dtype=np.int64),
                  values=values.astype(np.float32))


def config(decision: str = "1h", exclude=(), method: str = "last_close", symbols=("AAA",)):
    return parse_config({
        "symbols": list(symbols),
        "decision_interval": decision,
        "start": utc(T0),
        "end": utc(T0 + 48 * H),
        "normalization": {"method": method},
        "windows": {"1h": {"k": 4, "patch": 2}, "4h": {"k": 2, "patch": 1}},
        "exclude": [{"from": utc(a), "to": utc(b)} for a, b in exclude],
        "split": {"train_end": utc(T0 + 24 * H), "val_end": utc(T0 + 36 * H), "embargo_hours": 0},
    })


def series_for(symbols=("AAA",), bases=(100.0,), with_15m=False):
    out = {}
    for sym, base in zip(symbols, bases):
        out[sym] = {"1h": make_series(H, 48, base), "4h": make_series(4 * H, 12, base * 10)}
        if with_15m:
            out[sym]["15m"] = make_series(H // 4, 192, base)
    return out


def test_samples_skip_warmup():
    ds = CandleDataset(config(), series_for())
    # decision times 1h..48h; 1h needs 4 closed candles (t >= 4h), 4h needs 2 (t >= 8h)
    assert ds.sample_times[0] == T0 + 8 * H
    assert ds.sample_times[-1] == T0 + 48 * H
    assert len(ds) == 41
    assert ds.stats["AAA"]["invalid"]["warmup"] == 7


def test_windows_only_contain_candles_closed_at_decision_time():
    ds = CandleDataset(config(), series_for())
    for i in range(len(ds)):
        t = ds.sample_times[i]
        for interval, ms in (("1h", H), ("4h", 4 * H)):
            opens = ds.window_times(i)[interval]
            assert (opens + ms <= t).all()
            assert opens[-1] + 2 * ms > t  # the next candle is not closed yet


def test_get_batch_shapes_for_both_methods():
    ds = CandleDataset(config(), series_for())
    b = ds.get_batch(np.array([0, 1, 2]))
    assert b["1h"]["x"].shape == (3, 4, 6)
    assert b["4h"]["x"].shape == (3, 2, 6)
    p = ds.with_method("patch").get_batch(np.array([0, 1, 2]))
    assert p["1h"]["x"].shape == (3, 2, 2, 6)
    assert p["1h"]["links"].shape == (3, 2, 2)


def test_getitem_is_one_sample_without_batch_dimension():
    ds = CandleDataset(config(), series_for())
    item = ds[5]
    assert item["1h"]["x"].shape == (4, 6)
    np.testing.assert_array_equal(item["1h"]["x"], ds.get_batch(np.array([5]))["1h"]["x"][0])
    with pytest.raises(IndexError):
        ds[len(ds)]


def test_each_sample_uses_its_own_symbol_data():
    syms = ("AAA", "BBB")
    raw = series_for(syms, (100.0, 5000.0))
    ds = CandleDataset(config(symbols=syms), raw)
    assert len(ds) == 82
    for i in (0, 40, 41, 81):
        sym = syms[ds.sample_symbols[i]]
        opens = ds.window_times(i)["1h"]
        s = raw[sym]["1h"]
        rows = np.searchsorted(s.open_time, opens)
        expected = last_close(s.values[rows], patch=2)["x"]
        np.testing.assert_allclose(ds[i]["1h"]["x"], expected, atol=1e-6)


def test_excluded_range_removes_samples_and_is_counted():
    ds = CandleDataset(config(exclude=[(T0 + 20 * H, T0 + 21 * H)]), series_for())
    # 1h candle 20:00 is in windows at t = 21h..24h; 4h candle 20:00 (opens 20h) at t = 24h..31h
    assert ds.stats["AAA"]["invalid"]["excluded"] == 11
    assert len(ds) == 41 - 11
    assert not np.isin(ds.sample_times, T0 + np.arange(21, 32) * H).any()


def test_last_close_x_ends_at_zero():
    ds = CandleDataset(config(), series_for())
    x = ds.get_batch(np.arange(len(ds)))["1h"]["x"]
    assert (x[:, -1, CLOSE] == 0).all()


def test_memory_does_not_grow_with_window_count():
    hourly = CandleDataset(config("1h", ), series_for(with_15m=True))
    quarter = CandleDataset(config("15m"), series_for(with_15m=True))
    assert len(quarter) > 3 * len(hourly)
    assert hourly.memory_bytes()["candles"] == quarter.memory_bytes()["candles"]
    # index: per sample one int32 per interval + time (int64) + symbol (int16)
    assert quarter.memory_bytes()["index"] == len(quarter) * (2 * 4 + 8 + 2)


def test_manifest_is_json_serializable_and_complete():
    import json
    ds = CandleDataset(config(), series_for())
    m = json.loads(json.dumps(ds.manifest()))
    assert m["config"]["method"] == "last_close"
    assert m["samples"] == len(ds)
    assert m["per_symbol"]["AAA"]["valid"] == len(ds)
    assert m["per_symbol"]["AAA"]["first"] == "2024-01-01T08:00:00Z"
    assert m["input_shapes"]["1h"]["x"] == [4, 6]
