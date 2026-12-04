"""Time-based train / validation / test split. Never shuffled.

    train: t < train_end
    val:   train_end + embargo <= t < val_end
    test:  val_end + embargo <= t

Samples in the embargo after each boundary are dropped. Once labels look
ahead (Aşama 2), a train sample near the boundary would otherwise "see" the
same future as the first validation samples. Set embargo to at least the label
horizon.
"""
from __future__ import annotations

import numpy as np

from candleset.config import SplitSpec


def time_split(times: np.ndarray, spec: SplitSpec) -> dict[str, np.ndarray]:
    """Sample indices of each part, ordered by time (stable for equal times)."""
    order = np.argsort(times, kind="stable")
    t = times[order]
    parts = {
        "train": t < spec.train_end_ms,
        "val": (t >= spec.train_end_ms + spec.embargo_ms) & (t < spec.val_end_ms),
        "test": t >= spec.val_end_ms + spec.embargo_ms,
    }
    return {name: order[mask] for name, mask in parts.items()}
