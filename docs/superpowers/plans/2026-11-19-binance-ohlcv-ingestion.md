# Binance OHLCV Ingestion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `cryptodata` Python package and CLI that pulls closed OHLCV candles from Binance for 12 pairs × 3 intervals into a local PostgreSQL database, resumably.

**Architecture:** `config.py` loads `.env` + `config/markets.toml`. `binance.py` fetches one page of closed klines with pacing and retries. `db.py` runs plain SQL migrations and upserts. `ingest.py` loops per (symbol, interval) from the last stored candle, committing each page. `cli.py` exposes `migrate`, `update`, `status`.

**Tech Stack:** Python 3.14, `psycopg[binary]` 3, `httpx`, `python-dotenv`, stdlib `argparse`/`tomllib`/`logging`; tests with `pytest` + `respx`.

**Spec:** `docs/superpowers/specs/2026-11-19-binance-ohlcv-ingestion-design.md`

## Global Constraints

- Work on branch `feat/binance-ingestion`; never modify `legacy/`.
- `.env` is git-ignored; only `.env.example` is committed. No data dumps committed.
- Intervals allowed: `1h`, `4h`, `1d`. Symbols are full Binance pair names (e.g. `BTCUSDT`).
- Default symbols: `BTCUSDT ETHUSDT BNBUSDT SOLUSDT XRPUSDT DOGEUSDT ADAUSDT TRXUSDT AVAXUSDT LINKUSDT LTCUSDT BCHUSDT`.
- Endpoint: `GET {BINANCE_BASE_URL}/api/v3/klines`, `limit=1000`; default base URL `https://api.binance.com`.
- Never store a candle whose `close_time >= now` (UTC).
- All timestamps `TIMESTAMPTZ` in UTC; prices/volumes `NUMERIC` via `Decimal`, never `float`.
- Upserts use `ON CONFLICT (symbol, interval, open_time) DO UPDATE`.
- No test calls the live Binance API.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Re-running `update` when already current** → one request per series, 0 new rows, no duplicates. (Task 4: `test_update_when_current_is_noop`)
2. **The still-forming candle at the edge** is never stored, and is stored on the next run once closed. (Task 2: `test_drops_unclosed_candle`; Task 4: `test_unclosed_then_closed_on_next_run`)
3. **A bad symbol in config** (Binance 400 `Invalid symbol`) fails only that series; others still fill; CLI exits 1. (Task 4: `test_bad_symbol_does_not_stop_others`; Task 5: `test_update_exit_code_on_failure`)
4. **429 / 418** → 429 sleeps `Retry-After` then retries; 418 aborts the whole run with exit code 2. (Task 2: `test_429_retries_after_header`, `test_418_raises_banned`; Task 5: `test_update_exit_code_on_ban`)
5. **Interrupted backfill** (budget hit or crash mid-series) resumes at `last_open_time + interval` with no gap and no overlap. (Task 4: `test_resume_after_budget_exhausted`)

---

## File Structure

```
.gitignore  .env.example  pyproject.toml  README.md
config/markets.toml
migrations/001_create_candles.sql
scripts/setup_db.sh
src/cryptodata/{__init__,config,binance,db,ingest,cli}.py
tests/{conftest,test_config,test_binance,test_db,test_ingest,test_cli}.py
```

---

### Task 1: Project scaffold and configuration

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `config/markets.toml`, `src/cryptodata/__init__.py`, `src/cryptodata/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `class ConfigError(Exception)`
  - `@dataclass(frozen=True) class Settings` with fields `db_host: str, db_port: int, db_name: str, db_user: str, db_password: str, binance_base_url: str, log_level: str, symbols: tuple[str, ...], intervals: tuple[str, ...]`
  - `Settings.dsn(self, dbname: str | None = None) -> str` — libpq conninfo string; `dbname` overrides `db_name`.
  - `ALLOWED_INTERVALS: frozenset[str] = {"1h", "4h", "1d"}`
  - `load_settings(env_file: Path | None = None, markets_file: Path | None = None) -> Settings` — `env_file` defaults to `<repo>/.env`, `markets_file` to `<repo>/config/markets.toml`. Reads env vars `DB_HOST` (default `localhost`), `DB_PORT` (default `5432`), `DB_NAME`, `DB_USER`, `DB_PASSWORD` (required), `BINANCE_BASE_URL` (default above), `LOG_LEVEL` (default `INFO`). Real environment variables win over the file.

- [ ] **Step 1: Branch and scaffold**

`git switch -c feat/binance-ingestion`. Create `pyproject.toml` (setuptools, `src/` layout, `requires-python = ">=3.12"`, deps `psycopg[binary]>=3.2`, `httpx>=0.27`, `python-dotenv>=1.0`; optional `dev` = `pytest`, `respx`; console script `cryptodata = "cryptodata.cli:main"`; pytest `testpaths = ["tests"]`). `.gitignore`: `.env`, `.venv/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`. `.env.example` with the keys above and `DB_PASSWORD=change-me`, `DB_NAME=cryptodata`, `DB_USER=cryptodata`. `config/markets.toml` exactly as the spec's block. Then `python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'`.

- [ ] **Step 2: Write failing tests** in `tests/test_config.py` (use `tmp_path` and `monkeypatch.delenv` to isolate):
  - `test_loads_env_and_markets`: env file + toml → `settings.db_port == 5432`, `settings.symbols[0] == "BTCUSDT"`, `settings.intervals == ("1h", "4h", "1d")`.
  - `test_dsn_override`: `"dbname=cryptodata_test" in settings.dsn("cryptodata_test")`.
  - `test_missing_password_raises`: no `DB_PASSWORD` → `ConfigError`.
  - `test_unknown_interval_raises`: `intervals = ["15m"]` → `ConfigError`.
  - `test_empty_symbols_raises`: `symbols = []` → `ConfigError`.
  - `test_repo_markets_file_is_valid`: `load_settings(env_file=<tmp env>)` with default markets file → 12 symbols.

- [ ] **Step 3:** `.venv/bin/pytest tests/test_config.py -v` → FAIL (import error).
- [ ] **Step 4:** Implement `config.py`.
- [ ] **Step 5:** `.venv/bin/pytest tests/test_config.py -v` → all PASS.
- [ ] **Step 6:** Commit `feat: project scaffold and settings loader`.

---

### Task 2: Binance klines client

**Files:**
- Create: `src/cryptodata/binance.py`
- Test: `tests/test_binance.py`

**Interfaces:**
- Produces:
  - `INTERVAL_MS: dict[str, int] = {"1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}`
  - `PAGE_LIMIT = 1000`
  - `@dataclass(frozen=True) class Candle`: `symbol: str, interval: str, open_time: datetime, close_time: datetime, open: Decimal, high: Decimal, low: Decimal, close: Decimal, volume: Decimal, quote_volume: Decimal, trade_count: int, taker_buy_base_volume: Decimal, taker_buy_quote_volume: Decimal` (datetimes tz-aware UTC).
  - `class BinanceError(Exception)`; `class IPBannedError(BinanceError)`.
  - `parse_kline(symbol: str, interval: str, row: list) -> Candle` — Binance row indices 0..10 (index 11 ignored).
  - `@dataclass(frozen=True) class Page: candles: list[Candle], raw_count: int` — `raw_count` is rows returned before dropping unclosed ones.
  - `class BinanceClient(base_url: str, *, http: httpx.Client | None = None, min_interval_s: float = 0.1, max_retries: int = 5, sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = <utc now>)`
    - `fetch_page(symbol: str, interval: str, start_ms: int, limit: int = PAGE_LIMIT) -> Page`
    - `requests_made: int` — counts HTTP attempts that got a response.
    - `close() -> None`
  - Behaviour: pace so consecutive requests are ≥ `min_interval_s` apart; if `X-MBX-USED-WEIGHT-1M` > 4800, sleep 10 s before the next request. 429 → sleep `Retry-After` (default 60) and retry. 418 → `IPBannedError`. 4xx other → `BinanceError` with Binance's `msg`, no retry. 5xx / `httpx.TransportError` → retry with backoff `2**attempt` s up to `max_retries`, then `BinanceError`.

- [ ] **Step 1: Write failing tests** (mock with `respx`; inject `sleep` as a recorder and fixed `now`):
  - `test_parse_kline_exact_decimals`: row from the real BTC sample `[1502928000000,"4261.48000000","4485.39000000","4200.74000000","4285.08000000","795.15037700",1503014399999,"3454770.05073206",3427,"616.24854100","2678216.40060401","0"]` → `open == Decimal("4261.48000000")`, `open_time == datetime(2017,8,17,tzinfo=UTC)`, `trade_count == 3427`.
  - `test_fetch_page_sends_params`: request query has `symbol=BTCUSDT`, `interval=1h`, `startTime=0`, `limit=1000`.
  - `test_drops_unclosed_candle`: two rows, second has `close_time` after `now` → `len(page.candles) == 1`, `page.raw_count == 2`.
  - `test_429_retries_after_header`: first 429 with `Retry-After: 3`, then 200 → returns page; `3` in recorded sleeps.
  - `test_418_raises_banned`: → `IPBannedError`.
  - `test_400_invalid_symbol_no_retry`: 400 `{"code":-1121,"msg":"Invalid symbol."}` → `BinanceError` containing `Invalid symbol`; exactly one request made.
  - `test_5xx_retries_then_fails`: always 502, `max_retries=2` → `BinanceError`; 3 requests made.

- [ ] **Step 2:** `.venv/bin/pytest tests/test_binance.py -v` → FAIL.
- [ ] **Step 3:** Implement `binance.py`.
- [ ] **Step 4:** `.venv/bin/pytest tests/test_binance.py -v` → all PASS.
- [ ] **Step 5:** Commit `feat: Binance klines client with pacing and retries`.

---

### Task 3: Database setup, migrations and storage

**Files:**
- Create: `scripts/setup_db.sh`, `migrations/001_create_candles.sql`, `src/cryptodata/db.py`, `tests/conftest.py`
- Test: `tests/test_db.py`

**Interfaces:**
- Consumes: `Settings.dsn()`, `load_settings()` (Task 1); `Candle`, `INTERVAL_MS` (Task 2).
- Produces:
  - `MIGRATIONS_DIR: Path` = `<repo>/migrations`
  - `connect(dsn: str) -> psycopg.Connection` (autocommit off).
  - `migrate(conn, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]` — creates `schema_migrations(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())` if absent; applies each `NNN_*.sql` not yet recorded, sorted by name, each in its own transaction; returns versions applied (file stems).
  - `upsert_candles(conn, candles: Sequence[Candle]) -> int` — one `executemany`, returns count; does not commit.
  - `last_open_time(conn, symbol: str, interval: str) -> datetime | None`
  - `@dataclass(frozen=True) class SeriesStatus: symbol: str, interval: str, first_open: datetime, last_open: datetime, rows: int, expected_rows: int` with property `missing -> int` (= `expected_rows - rows`). `expected_rows = (last - first) / interval + 1`.
  - `series_status(conn) -> list[SeriesStatus]` ordered by symbol, interval.
- `conftest.py` fixture `db_conn`: connects to `settings.dsn("cryptodata_test")` (override with env `TEST_DB_DSN`), runs `migrate`, yields, then `TRUNCATE candles` and closes.

- [ ] **Step 1: Write `scripts/setup_db.sh` and `migrations/001_create_candles.sql`**

Script reads `.env`, then via `psql` (run as `sudo -u postgres`) creates role `$DB_USER` with `$DB_PASSWORD` if missing, and databases `$DB_NAME` and `${DB_NAME}_test` owned by it if missing; idempotent. Migration = the `CREATE TABLE candles` from the spec verbatim.

- [ ] **Step 2: Create `.env` and run setup**

Copy `.env.example` → `.env` with a generated password (`openssl rand -hex 16`). Run `sudo -u postgres bash scripts/setup_db.sh`. **Needs the user's sudo password — ask them to run it if sudo prompts.** Verify: `psql "$(dsn)" -c 'select 1'` succeeds for both databases.

- [ ] **Step 3: Write failing tests** in `tests/test_db.py`:
  - `test_migrate_is_idempotent`: second `migrate()` returns `[]`; `candles` table exists.
  - `test_upsert_and_last_open_time`: insert 3 hourly candles → `last_open_time == third.open_time`; `last_open_time` for unknown symbol is `None`.
  - `test_upsert_overwrites_on_conflict`: same key with different `close` → still 1 row, new `close` stored.
  - `test_decimal_roundtrip`: `Decimal("0.00000123")` comes back equal.
  - `test_series_status_counts_gap`: candles at hours 0,1,3 → `rows == 3`, `expected_rows == 4`, `missing == 1`.

- [ ] **Step 4:** `.venv/bin/pytest tests/test_db.py -v` → FAIL.
- [ ] **Step 5:** Implement `db.py`.
- [ ] **Step 6:** `.venv/bin/pytest tests/test_db.py -v` → all PASS.
- [ ] **Step 7:** Commit `feat: postgres schema, migrations and candle storage` (not `.env`).

---

### Task 4: Resumable ingestion

**Files:**
- Create: `src/cryptodata/ingest.py`
- Test: `tests/test_ingest.py`

**Interfaces:**
- Consumes: `BinanceClient.fetch_page`, `Page`, `INTERVAL_MS`, `PAGE_LIMIT`, `BinanceError`, `IPBannedError` (Task 2); `upsert_candles`, `last_open_time` (Task 3).
- Produces:
  - `@dataclass class SeriesResult: symbol: str, interval: str, inserted: int, requests: int, error: str | None = None`
  - `class Budget(max_requests: int | None)` with `take() -> bool` (False once exhausted; `None` = unlimited).
  - `update_series(conn, client, symbol: str, interval: str, budget: Budget) -> SeriesResult`
  - `update_all(conn, client, symbols: Sequence[str], intervals: Sequence[str], *, max_requests: int | None = None) -> list[SeriesResult]`

Algorithm for `update_series`:

```
start = last_open_time + INTERVAL_MS[interval]  if a row exists  else 0
while budget.take():
    page = client.fetch_page(symbol, interval, start)
    if page.candles: upsert_candles(...); conn.commit()
    if page.raw_count < PAGE_LIMIT or not page.candles: break
    start = page.candles[-1].open_time_ms + INTERVAL_MS[interval]
```

`update_all` catches `BinanceError` / `httpx.HTTPError` per series (rollback, record `error`, continue); `IPBannedError` is re-raised. Logs one INFO line per series.

- [ ] **Step 1: Write failing tests** with a `FakeClient` that serves pages from an in-memory list of candles (respecting `start_ms`, `limit`, and a fixed "now" for dropping unclosed ones) and records calls; uses `db_conn`.
  - `test_full_backfill_paginates`: 2500 hourly candles, page limit 1000 → 2500 rows, 3 requests.
  - `test_update_when_current_is_noop`: run twice → second run `inserted == 0`, `requests == 1`, row count unchanged.
  - `test_resume_after_budget_exhausted`: `max_requests=1` stores 1000; second run without limit stores the remaining 1500; `series_status` shows `missing == 0`.
  - `test_unclosed_then_closed_on_next_run`: last candle unclosed → not stored; advance fake now → next run stores it.
  - `test_bad_symbol_does_not_stop_others`: fake raises `BinanceError("Invalid symbol.")` for `BADUSDT` → its result has `error`, `BTCUSDT` still filled.
  - `test_ip_ban_propagates`: fake raises `IPBannedError` → `update_all` raises.

- [ ] **Step 2:** `.venv/bin/pytest tests/test_ingest.py -v` → FAIL.
- [ ] **Step 3:** Implement `ingest.py`.
- [ ] **Step 4:** `.venv/bin/pytest -v` → whole suite PASS.
- [ ] **Step 5:** Commit `feat: resumable per-series ingestion`.

---

### Task 5: CLI, README, and first real fill

**Files:**
- Create: `src/cryptodata/cli.py`, `README.md`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `main(argv: list[str] | None = None) -> int`
  - `migrate` → prints applied versions or "up to date"; exit 0.
  - `update [--symbol S ...] [--interval I ...] [--max-requests N]` → filters must be within configured lists (else exit 2 with message); prints a summary table (symbol, interval, inserted, requests, error); exit 0 if no errors, 1 if any series failed, 2 on `IPBannedError`.
  - `status` → table: symbol, interval, first, last, rows, missing.
  - Logging configured from `settings.log_level`.

- [ ] **Step 1: Write failing tests** (monkeypatch `load_settings` to point at the test DB and `BinanceClient` to the `FakeClient` from Task 4 — move `FakeClient` into `conftest.py`):
  - `test_migrate_command`: exit 0.
  - `test_update_exit_code_on_failure`: one bad symbol → exit 1.
  - `test_update_exit_code_on_ban`: → exit 2.
  - `test_update_rejects_unknown_symbol_filter`: `--symbol FOOUSDT` → exit 2.
  - `test_status_prints_rows`: after update, output contains `BTCUSDT` and `1h`.

- [ ] **Step 2:** `.venv/bin/pytest tests/test_cli.py -v` → FAIL.
- [ ] **Step 3:** Implement `cli.py`.
- [ ] **Step 4:** `.venv/bin/pytest -v` → all PASS.
- [ ] **Step 5: Write `README.md`** (Turkish, since the user is): purpose; requirements; setup (venv, `pip install -e '.[dev]'`, `.env`, `sudo -u postgres bash scripts/setup_db.sh`, `cryptodata migrate`); usage of `update` / `status` with examples incl. `--max-requests`; schema table; note that USDT dominance is planned as a separate source; cron example `0 * * * * cd <repo> && .venv/bin/cryptodata update >> logs/update.log 2>&1`; running tests; layout; `legacy/` note.

- [ ] **Step 6: First real fill against live Binance**

`.venv/bin/cryptodata migrate` → applies `001_create_candles`. `.venv/bin/cryptodata update --symbol BTCUSDT --interval 1d` → ~3 requests, ~3000 rows, exit 0. `.venv/bin/cryptodata update` → exit 0. `.venv/bin/cryptodata status` → 42 rows; BTCUSDT 1d first = 2017-08-17; `missing` small (exchange outages only). Re-run `update` → every series `inserted` 0 or 1.

- [ ] **Step 7:** Commit `feat: cryptodata CLI and README`.
