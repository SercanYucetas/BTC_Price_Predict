"""candleset: load candles from the cryptodata database as model-ready windows.

    from candleset import load_config, CandleDataset, time_split

    cfg = load_config()                      # config/dataset.toml
    ds = CandleDataset.from_db(cfg)
    parts = time_split(ds.sample_times, cfg.split)
    batch = ds.get_batch(parts["train"][:256])
"""
from candleset.config import ConfigError, DatasetConfig, load_config
from candleset.dataset import CandleDataset
from candleset.normalize import NORMALIZERS
from candleset.split import time_split

__all__ = [
    "NORMALIZERS",
    "CandleDataset",
    "ConfigError",
    "DatasetConfig",
    "load_config",
    "time_split",
]
