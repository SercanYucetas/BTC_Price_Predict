import os

import pytest

from cryptodata.config import load_settings
from cryptodata.db import connect, migrate


@pytest.fixture
def db_conn():
    dsn = os.environ.get("TEST_DB_DSN") or load_settings().dsn("cryptodata_test")
    conn = connect(dsn)
    migrate(conn)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.execute("TRUNCATE candles")
        conn.commit()
        conn.close()
