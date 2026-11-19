import os

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

from cryptodata.config import load_settings
from cryptodata.db import connect, migrate


def assert_test_dsn(dsn: str) -> None:
    """Refuse to run destructive fixtures against a non-test database."""
    name = conninfo_to_dict(dsn).get("dbname") or ""
    if not name.endswith("_test"):
        pytest.exit(
            f"refusing to run: test database name {name!r} must end with '_test'",
            returncode=3,
        )


@pytest.fixture
def db_conn():
    dsn = os.environ.get("TEST_DB_DSN") or load_settings().dsn("cryptodata_test")
    assert_test_dsn(dsn)
    conn = connect(dsn)
    try:
        migrate(conn)
        yield conn
    finally:
        try:
            conn.rollback()
            conn.execute("TRUNCATE candles")
            conn.commit()
        except psycopg.Error:
            pass  # e.g. candles missing because migrate failed
        finally:
            conn.close()
