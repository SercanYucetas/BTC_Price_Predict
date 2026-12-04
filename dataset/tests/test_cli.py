import pytest

from candleset import cli
from candleset.dataset import CandleDataset
from test_dataset import config, series_for


@pytest.fixture
def fake_db(monkeypatch):
    def from_db(cfg, dsn=None):
        return CandleDataset(config(method=cfg.method), series_for())
    monkeypatch.setattr(cli.CandleDataset, "from_db", staticmethod(from_db))


def test_summary_prints_counts_split_and_shapes(fake_db, capsys):
    assert cli.main(["summary"]) == 0
    out = capsys.readouterr().out
    assert "AAA" in out and "41" in out
    assert "warmup" in out
    assert "train" in out and "val" in out and "test" in out
    assert "1h" in out and "(4, 6)" in out


def test_summary_method_override_and_show(fake_db, capsys):
    assert cli.main(["summary", "--method", "patch", "--show", "0"]) == 0
    out = capsys.readouterr().out
    assert "patch" in out
    assert "links" in out
    assert "2024-01-01T08:00:00Z" in out  # decision time of sample 0


def test_config_error_exit_code(tmp_path, capsys):
    assert cli.main(["summary", "--config", str(tmp_path / "missing.toml")]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_show_out_of_range(fake_db, capsys):
    assert cli.main(["summary", "--show", "9999"]) == 2
    assert "out of range" in capsys.readouterr().err
