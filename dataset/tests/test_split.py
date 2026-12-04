import numpy as np

from candleset.config import SplitSpec
from candleset.split import time_split

H = 3_600_000


def test_split_by_time_with_embargo():
    times = np.arange(0, 20 * H, H)  # 0h .. 19h
    spec = SplitSpec(train_end_ms=8 * H, val_end_ms=14 * H, embargo_ms=2 * H)
    parts = time_split(times, spec)
    np.testing.assert_array_equal(times[parts["train"]], np.arange(0, 8 * H, H))
    np.testing.assert_array_equal(times[parts["val"]], np.arange(10 * H, 14 * H, H))
    np.testing.assert_array_equal(times[parts["test"]], np.arange(16 * H, 20 * H, H))


def test_split_parts_are_disjoint_and_time_ordered_with_many_symbols():
    # two symbols, interleaved and unsorted sample order
    times = np.array([5, 1, 9, 3, 7, 1, 5, 9], dtype=np.int64) * H
    spec = SplitSpec(train_end_ms=4 * H, val_end_ms=8 * H, embargo_ms=0)
    parts = time_split(times, spec)
    all_idx = np.concatenate(list(parts.values()))
    assert sorted(all_idx) == list(range(len(times)))
    assert times[parts["train"]].max() < times[parts["val"]].min()
    assert times[parts["val"]].max() < times[parts["test"]].min()
    for idx in parts.values():
        assert (np.diff(times[idx]) >= 0).all()
