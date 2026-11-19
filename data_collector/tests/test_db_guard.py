import pytest
from conftest import assert_test_dsn


def test_guard_rejects_non_test_database():
    with pytest.raises(pytest.exit.Exception):
        assert_test_dsn("host=localhost dbname=cryptodata user=u")


def test_guard_accepts_test_database():
    assert_test_dsn("host=localhost dbname=cryptodata_test user=u")
