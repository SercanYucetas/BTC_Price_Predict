"""CandleDataset: the shared loader every model uses.

How it is built (once, in __init__):
  1. Decision times t = close times of the decision-interval candles, per symbol.
  2. For every interval: window end index at each t (align.window_ends) and the
     reasons a window cannot be used (align.invalid_masks).
  3. Samples = (symbol, t) pairs whose windows are valid in every interval.
     A sample stores only one int32 row index per interval.

How a batch is served (get_batch / __getitem__):
  4. rows = end - K + [0..K)  → gather the K raw candles of each sample
  5. normalize with the configured method → {"interval": {"x": ..., ...}}

All symbols' candles of one interval sit in one concatenated array, so a batch
mixing symbols is a single gather. Windows are never stored: memory is the raw
candles plus the index, whatever the number of samples.
"""
from __future__ import annotations

import copy
import logging
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone

import numpy as np

from candleset.align import INVALID_REASONS, decision_times, invalid_masks, window_ends
from candleset.columns import RAW_COLUMNS
from candleset.config import INTERVAL_MS, DatasetConfig, load_dsn
from candleset.normalize import NORMALIZERS
from candleset.source import Series, connect, load_series

log = logging.getLogger(__name__)


def iso_utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CandleDataset:
    """Map-style dataset: len(ds), ds[i], ds.get_batch(indices).

    Compatible with torch.utils.data.DataLoader without depending on torch.
    """

    def __init__(self, config: DatasetConfig, series: dict[str, dict[str, Series]]):
        self.config = config
        self._normalize = NORMALIZERS[config.method]
        self.stats: dict[str, dict] = {}

        intervals = list(config.windows)
        values: dict[str, list[np.ndarray]] = {i: [] for i in intervals}
        opens: dict[str, list[np.ndarray]] = {i: [] for i in intervals}
        ends: dict[str, list[np.ndarray]] = {i: [] for i in intervals}
        sample_times, sample_symbols = [], []
        offsets = dict.fromkeys(intervals, 0)

        for sym_id, symbol in enumerate(config.symbols):
            if symbol not in series or config.decision_interval not in series[symbol]:
                raise ValueError(f"no {config.decision_interval} series for {symbol}")
            dec = series[symbol][config.decision_interval]
            times = decision_times(dec.open_time, INTERVAL_MS[config.decision_interval],
                                   config.start_ms, config.end_ms)

            invalid = dict.fromkeys(INVALID_REASONS, np.zeros(len(times), dtype=bool))
            sym_ends = {}
            for interval, spec in config.windows.items():
                s = series[symbol].get(interval)
                if s is None:
                    raise ValueError(f"no {interval} series for {symbol}")
                e = window_ends(s.open_time, INTERVAL_MS[interval], times)
                masks = invalid_masks(s.open_time, INTERVAL_MS[interval], e, times,
                                      spec.k, config.exclude)
                invalid = {r: invalid[r] | masks[r] for r in INVALID_REASONS}
                sym_ends[interval] = e

            valid = ~np.any(np.stack(list(invalid.values())), axis=0) if len(times) else \
                np.zeros(0, dtype=bool)
            for interval in intervals:
                s = series[symbol][interval]
                ends[interval].append((sym_ends[interval][valid] + offsets[interval]).astype(np.int32))
                values[interval].append(s.values)
                opens[interval].append(s.open_time)
                offsets[interval] += len(s)
            sample_times.append(times[valid])
            sample_symbols.append(np.full(int(valid.sum()), sym_id, dtype=np.int16))

            kept = times[valid]
            self.stats[symbol] = {
                "decision_times": int(len(times)),
                "valid": int(valid.sum()),
                "invalid": {r: int(m.sum()) for r, m in invalid.items()},
                "first": iso_utc(int(kept[0])) if len(kept) else None,
                "last": iso_utc(int(kept[-1])) if len(kept) else None,
            }
            log.info("%s: %d of %d decision times usable %s", symbol, valid.sum(),
                     len(times), self.stats[symbol]["invalid"])

        self._values = {i: np.concatenate(values[i]) for i in intervals}
        self._opens = {i: np.concatenate(opens[i]) for i in intervals}
        self._ends = {i: np.concatenate(ends[i]) for i in intervals}
        self.sample_times: np.ndarray = np.concatenate(sample_times)      # (N,) int64 ms
        self.sample_symbols: np.ndarray = np.concatenate(sample_symbols)  # (N,) index into config.symbols

    # --- construction -----------------------------------------------------

    @classmethod
    def from_db(cls, config: DatasetConfig, dsn: str | None = None) -> "CandleDataset":
        """Read every needed (symbol, interval) series from the database."""
        dsn = dsn or load_dsn()
        needed = list(dict.fromkeys([*config.windows, config.decision_interval]))
        started = time.monotonic()
        series: dict[str, dict[str, Series]] = {}
        with connect(dsn) as conn:
            for symbol in config.symbols:
                series[symbol] = {
                    interval: load_series(conn, symbol, interval, config.start_ms, config.end_ms)
                    for interval in needed
                }
        log.info("read %d series in %.1fs", len(config.symbols) * len(needed),
                 time.monotonic() - started)
        return cls(config, series)

    def with_method(self, method: str) -> "CandleDataset":
        """Same samples and arrays (not copied), different normalization."""
        if method not in NORMALIZERS:
            raise ValueError(f"unknown method {method!r}; allowed: {list(NORMALIZERS)}")
        other = copy.copy(self)
        other.config = replace(self.config, method=method)
        other._normalize = NORMALIZERS[method]
        return other

    # --- access -----------------------------------------------------------

    def __len__(self) -> int:
        return len(self.sample_times)

    def _rows(self, indices: np.ndarray, interval: str) -> np.ndarray:
        k = self.config.windows[interval].k
        end = self._ends[interval][indices].astype(np.int64)
        return end[:, None] - k + np.arange(k)                          # (B, K)

    def get_batch(self, indices: np.ndarray) -> dict[str, dict[str, np.ndarray]]:
        """Normalized windows of the given samples, batch dimension first."""
        indices = np.asarray(indices)
        out = {}
        for interval, spec in self.config.windows.items():
            raw = self._values[interval][self._rows(indices, interval)]  # (B, K, 6)
            out[interval] = self._normalize(raw, spec.patch)
        return out

    def __getitem__(self, i: int) -> dict[str, dict[str, np.ndarray]]:
        if not -len(self) <= i < len(self):
            raise IndexError(f"sample {i} out of range ({len(self)} samples)")
        batch = self.get_batch(np.array([i]))
        return {iv: {name: arr[0] for name, arr in d.items()} for iv, d in batch.items()}

    def window_times(self, i: int) -> dict[str, np.ndarray]:
        """open_time (epoch ms) of every candle in sample i's windows, for inspection."""
        return {iv: self._opens[iv][self._rows(np.array([i]), iv)[0]] for iv in self.config.windows}

    # --- reporting --------------------------------------------------------

    def memory_bytes(self) -> dict[str, int]:
        candles = sum(self._values[i].nbytes + self._opens[i].nbytes for i in self._values)
        index = sum(e.nbytes for e in self._ends.values()) + self.sample_times.nbytes \
            + self.sample_symbols.nbytes
        return {"candles": candles, "index": index}

    def input_shapes(self) -> dict[str, dict[str, list[int]]]:
        """Shape of one sample's arrays per interval (without batch dimension)."""
        shapes = {}
        for interval, spec in self.config.windows.items():
            dummy = np.ones((1, spec.k, len(RAW_COLUMNS)), dtype=np.float32)
            shapes[interval] = {n: list(a.shape[1:]) for n, a in self._normalize(dummy, spec.patch).items()}
        return shapes

    def manifest(self) -> dict:
        """Everything needed to reproduce this dataset; JSON-serializable."""
        cfg = asdict(self.config)
        cfg["symbols"] = list(cfg["symbols"])
        cfg["exclude"] = [list(r) for r in cfg["exclude"]]
        return {
            "config": cfg,
            "samples": len(self),
            "per_symbol": self.stats,
            "input_shapes": self.input_shapes(),
            "memory_bytes": self.memory_bytes(),
        }
