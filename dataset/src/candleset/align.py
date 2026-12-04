"""Time alignment: which candles are known at a decision time t.

The single rule that prevents look-ahead:

    a candle is known at t  ⇔  open_time + interval_ms <= t

(the candle has closed). close_time from the database is not used because
Binance shortens it for some candles (see VERI_NOTLARI.md).

A window for interval a at time t is the last K known candles. It is stored
only as `end`, the exclusive index of its last candle in the series arrays:
candles [end - K, end). Windows are never copied here.

All functions are vectorized over many decision times and work on sorted,
unique `open_time` arrays (epoch ms).
"""
from __future__ import annotations

import numpy as np

INVALID_REASONS = ("warmup", "gap", "stale", "excluded")


def decision_times(open_time: np.ndarray, interval_ms: int, start_ms: int, end_ms: int) -> np.ndarray:
    """Close times of the decision-interval candles that lie in [start_ms, end_ms].

    A missing decision candle (exchange outage) gives no decision time.
    """
    t = open_time + interval_ms
    return t[(t >= start_ms) & (t <= end_ms)]


def window_ends(open_time: np.ndarray, interval_ms: int, times: np.ndarray) -> np.ndarray:
    """For each t: number of candles closed by t = exclusive end index of the window."""
    return np.searchsorted(open_time + interval_ms, times, side="right")


def _prefix_count(flags: np.ndarray) -> np.ndarray:
    """c[i] = number of True values in flags[:i] (length len(flags) + 1)."""
    return np.concatenate(([0], np.cumsum(flags, dtype=np.int64)))


def invalid_masks(
    open_time: np.ndarray,
    interval_ms: int,
    ends: np.ndarray,
    times: np.ndarray,
    k: int,
    exclude: tuple[tuple[int, int], ...] = (),
) -> dict[str, np.ndarray]:
    """Why each window [end - k, end) cannot be used. One bool mask per reason.

    warmup   fewer than k candles closed by t
    gap      a missing candle inside the window (consecutive opens not interval_ms apart)
    stale    the candle after the window's last one should have closed by t but is
             missing (gap at the end of the window, or the series stopped updating)
    excluded a candle in the window has its open_time in a configured exclude range
    """
    warmup = ends < k
    if len(open_time) == 0:
        none = np.zeros(len(ends), dtype=bool)
        return {"warmup": warmup, "gap": none, "stale": none.copy(), "excluded": none.copy()}

    end = np.maximum(ends, k).clip(max=len(open_time))  # safe indices for warmup rows
    start = end - k

    # gap: breaks between candle i and i+1, counted for pairs inside [start, end)
    breaks = _prefix_count(np.diff(open_time) != interval_ms)
    gap = breaks[end - 1] - breaks[start] > 0

    # stale: the next candle after the last one would have closed by t
    last_open = open_time[np.maximum(ends, 1) - 1]
    stale = (ends > 0) & (last_open + 2 * interval_ms <= times)

    flagged = np.zeros(len(open_time), dtype=bool)
    for lo, hi in exclude:
        flagged |= (open_time >= lo) & (open_time < hi)
    excl = _prefix_count(flagged)
    excluded = excl[end] - excl[start] > 0

    return {
        "warmup": warmup,
        "gap": gap & ~warmup,
        "stale": stale,
        "excluded": excluded & ~warmup,
    }
