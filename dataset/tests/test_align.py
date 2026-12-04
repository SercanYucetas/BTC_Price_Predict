import numpy as np

from candleset.align import decision_times, invalid_masks, window_ends

M = 60_000
H = 60 * M
D = 24 * H


def grid(start: int, step: int, n: int) -> np.ndarray:
    return start + step * np.arange(n, dtype=np.int64)


# --- decision times ---------------------------------------------------------

def test_decision_times_are_candle_closes_within_range():
    opens = grid(0, H, 10)  # closes at 1h .. 10h
    t = decision_times(opens, H, start_ms=3 * H, end_ms=6 * H)
    np.testing.assert_array_equal(t, [3 * H, 4 * H, 5 * H, 6 * H])


def test_missing_decision_candle_gives_no_decision_time():
    opens = np.array([0, H, 3 * H], dtype=np.int64)  # 2h candle missing
    np.testing.assert_array_equal(decision_times(opens, H, 0, 10 * H), [H, 2 * H, 4 * H])


# --- window ends: the look-ahead rule --------------------------------------

def test_4h_window_at_10_uses_04_candle_not_08():
    opens = grid(0, 4 * H, 6)  # 00, 04, 08, 12, 16, 20
    end = window_ends(opens, 4 * H, np.array([10 * H]))[0]
    assert opens[end - 1] == 4 * H  # 04:00 candle closed at 08:00
    # 08:00 candle closes at 12:00, after t: not in the window


def test_candle_closing_exactly_at_t_is_included():
    opens = grid(0, 4 * H, 6)
    end = window_ends(opens, 4 * H, np.array([12 * H]))[0]
    assert opens[end - 1] == 8 * H


def test_1d_window_at_10_uses_previous_day():
    opens = grid(0, D, 5)
    t = 3 * D + 10 * H
    end = window_ends(opens, D, np.array([t]))[0]
    assert opens[end - 1] == 2 * D


def test_no_window_candle_is_unclosed_random():
    """Property: every candle up to `end` is closed at t; the next one is not."""
    rng = np.random.default_rng(0)
    for interval in (M, 5 * M, H, 4 * H, D, 3 * D, 7 * D):
        opens = grid(1_000 * M, interval, 200)
        opens = np.delete(opens, rng.choice(200, 10, replace=False))  # add gaps
        times = np.sort(rng.integers(opens[0], opens[-1] + 2 * interval, 500))
        ends = window_ends(opens, interval, times)
        for t, e in zip(times, ends):
            if e > 0:
                assert opens[e - 1] + interval <= t
            if e < len(opens):
                assert opens[e] + interval > t


# --- invalid masks ---------------------------------------------------------

def masks(opens, interval, times, k, exclude=()):
    ends = window_ends(opens, interval, times)
    return invalid_masks(opens, interval, ends, times, k, exclude)


def test_warmup_when_fewer_than_k_candles():
    opens = grid(0, H, 10)
    times = np.array([2 * H, 3 * H, 4 * H])  # 2, 3, 4 closed candles
    m = masks(opens, H, times, k=3)
    np.testing.assert_array_equal(m["warmup"], [True, False, False])


def test_gap_inside_window_is_invalid():
    opens = np.delete(grid(0, H, 10), 4)  # 04:00 candle missing
    times = np.array([4 * H, 7 * H, 8 * H, 9 * H])
    m = masks(opens, H, times, k=3)
    # t=4h: window 01,02,03 ok; t=7h: 03,05,06 has gap; t=8h: 05,06,07 ok
    np.testing.assert_array_equal(m["gap"], [False, True, False, False])


def test_stale_when_last_candle_missing_at_end_of_window():
    opens = np.delete(grid(0, H, 10), 4)  # 04:00 candle (closes 05:00) missing
    m = masks(opens, H, np.array([4 * H, 5 * H, 6 * H]), k=2)
    # t=5h: last closed candle is 03:00, but 04:00 should have closed → stale
    np.testing.assert_array_equal(m["stale"], [False, True, False])


def test_stale_when_series_stops_updating():
    opens = grid(0, D, 5)  # daily data ends with the day-4 candle (closes day 5)
    m = masks(opens, D, np.array([5 * D, 6 * D + H]), k=2)
    np.testing.assert_array_equal(m["stale"], [False, True])


def test_excluded_candle_in_window_is_invalid():
    opens = grid(0, H, 10)
    exclude = ((3 * H + 30 * M, 4 * H + 1),)  # covers the 04:00 open
    m = masks(opens, H, np.array([4 * H, 5 * H, 6 * H, 7 * H]), k=2, exclude=exclude)
    # windows: (02,03) (03,04) (04,05) (05,06)
    np.testing.assert_array_equal(m["excluded"], [False, True, True, False])


def test_empty_series_is_warmup():
    m = masks(np.array([], dtype=np.int64), H, np.array([H, 2 * H]), k=1)
    assert m["warmup"].all()
