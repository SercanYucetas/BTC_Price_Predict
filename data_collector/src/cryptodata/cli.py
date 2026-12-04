"""Command line interface: migrate, update, status."""
from __future__ import annotations

import argparse
import logging
import sys
from typing import Sequence

from cryptodata.binance import BinanceClient, IPBannedError
from cryptodata.config import ConfigError, load_settings
from cryptodata.db import connect, migrate, series_status
from cryptodata.ingest import update_all


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    cells = [[str(c) for c in r] for r in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h)
              for i, h in enumerate(headers)]
    fmt = lambda r: "  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip()
    return "\n".join([fmt(headers), fmt(["-" * w for w in widths]), *map(fmt, cells)])


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cryptodata")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply pending database migrations")
    up = sub.add_parser("update", help="fetch new candles from Binance")
    up.add_argument("--symbol", action="append", help="limit to symbol (repeatable)")
    up.add_argument("--interval", action="append", help="limit to interval (repeatable)")
    up.add_argument("--max-requests", type=int, help="stop after N API requests")
    sub.add_parser("status", help="show coverage per series")
    return p


def _select(name: str, chosen: list[str] | None, allowed: Sequence[str]) -> list[str]:
    if not chosen:
        return list(allowed)
    bad = [c for c in chosen if c not in allowed]
    if bad:
        raise ConfigError(f"unknown {name} {bad}; configured: {list(allowed)}")
    return chosen


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        settings = load_settings()
        logging.basicConfig(
            level=settings.log_level.upper(),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request is noise
        symbols = intervals = None
        if args.command == "update":
            symbols = _select("symbol", args.symbol, settings.symbols)
            intervals = _select("interval", args.interval, settings.intervals)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    with connect(settings.dsn()) as conn:
        if args.command == "migrate":
            applied = migrate(conn)
            print("applied: " + ", ".join(applied) if applied else "up to date")
            return 0

        if args.command == "status":
            rows = [
                (s.symbol, s.interval, s.first_open.isoformat(),
                 s.last_open.isoformat(), s.rows, s.missing)
                for s in series_status(conn)
            ]
            print(_table(["symbol", "interval", "first", "last", "rows", "missing"], rows))
            return 0

        client = BinanceClient(settings.binance_base_url)
        try:
            results = update_all(
                conn, client, symbols, intervals,
                max_requests=args.max_requests, earliest=settings.start,
            )
        except IPBannedError as exc:
            print(f"error: Binance IP ban: {exc}", file=sys.stderr)
            return 2
        finally:
            client.close()
        print(_table(
            ["symbol", "interval", "inserted", "requests", "error"],
            [(r.symbol, r.interval, r.inserted, r.requests, r.error or "")
             for r in results],
        ))
        return 1 if any(r.error for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
