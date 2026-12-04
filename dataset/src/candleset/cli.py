"""Command line: `candleset summary` — build the dataset and report what it contains.

Exit codes: 0 ok, 1 database error, 2 configuration or argument error.
"""
from __future__ import annotations

import argparse
import logging
import sys

import numpy as np
import psycopg

from candleset.config import DEFAULT_CONFIG, ConfigError, load_config
from candleset.dataset import CandleDataset, iso_utc
from candleset.normalize import NORMALIZERS
from candleset.split import time_split

MB = 1024 * 1024


def _print_summary(ds: CandleDataset) -> None:
    cfg = ds.config
    print(f"method: {cfg.method}   decision interval: {cfg.decision_interval}   "
          f"samples: {len(ds)}")
    print()
    print(f"{'symbol':<10}{'decisions':>10}{'valid':>8}  first                 last"
          "                  invalid (a sample may have several reasons)")
    for symbol, s in ds.stats.items():
        reasons = " ".join(f"{r}={n}" for r, n in s["invalid"].items())
        print(f"{symbol:<10}{s['decision_times']:>10}{s['valid']:>8}  {s['first'] or '-':<22}"
              f"{s['last'] or '-':<22}{reasons}")
    print()
    parts = time_split(ds.sample_times, cfg.split)
    for name, idx in parts.items():
        span = f"{iso_utc(int(ds.sample_times[idx].min()))} .. {iso_utc(int(ds.sample_times[idx].max()))}" \
            if len(idx) else "-"
        print(f"{name:<6}{len(idx):>8}  {span}")
    print()
    print("input shapes per sample:")
    for interval, shapes in ds.input_shapes().items():
        desc = "  ".join(f"{n}={tuple(s)}" for n, s in shapes.items())
        print(f"  {interval:<4} {desc}")
    mem = ds.memory_bytes()
    print(f"\nmemory: candles {mem['candles'] / MB:.1f} MB, index {mem['index'] / MB:.1f} MB")


def _print_sample(ds: CandleDataset, i: int) -> None:
    sample = ds[i]
    times = ds.window_times(i)
    symbol = ds.config.symbols[ds.sample_symbols[i]]
    print(f"\nsample {i}: {symbol} at {iso_utc(int(ds.sample_times[i]))}")
    with np.printoptions(precision=5, suppress=True, linewidth=120):
        for interval, arrays in sample.items():
            t = times[interval]
            print(f"  {interval}: candles {iso_utc(int(t[0]))} .. {iso_utc(int(t[-1]))}")
            for name, arr in arrays.items():
                flat = arr.reshape(-1, arr.shape[-1])
                print(f"    {name} {arr.shape} last row: {flat[-1]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="candleset")
    sub = parser.add_subparsers(dest="command", required=True)
    summary = sub.add_parser("summary", help="build the dataset and print what it contains")
    summary.add_argument("--config", default=str(DEFAULT_CONFIG), help="path to dataset.toml")
    summary.add_argument("--method", choices=list(NORMALIZERS), help="override normalization.method")
    summary.add_argument("--show", type=int, metavar="I", help="also print sample I")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        stream=sys.stderr)
    try:
        cfg = load_config(args.config, method=args.method)
        ds = CandleDataset.from_db(cfg)
    except ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    except psycopg.Error as e:
        print(f"database error: {e}\nCheck dataset/.env and that PostgreSQL is running.",
              file=sys.stderr)
        return 1

    _print_summary(ds)
    if args.show is not None:
        if not 0 <= args.show < len(ds):
            print(f"--show {args.show} out of range (0..{len(ds) - 1})", file=sys.stderr)
            return 2
        _print_sample(ds, args.show)
    return 0


if __name__ == "__main__":
    sys.exit(main())
