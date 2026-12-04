# Ortak Veri Yükleyici — Uygulama Planı

Tasarım: `docs/superpowers/specs/2026-12-04-veri-yukleyici-design.md`
Branch: `feat/dataset-loader`

Her adım TDD: önce test, kırıldığını gör, kodu yaz, geçtiğini gör, commit.

1. **İskelet:** `dataset/` klasörü, `pyproject.toml`, `.env.example`,
   `config/dataset.toml`, `.venv` kurulumu (`cryptodata` editable).
2. **`config.py`:** TOML → `DatasetConfig`; doğrulama hataları (`ConfigError`);
   `.env` → DSN.
3. **`normalize.py`:** `last_close`, `patch`, `NORMALIZERS`; hacim 0 korumaları;
   `patch` + bağlantı = `last_close` eşitlik testi.
4. **`align.py`:** karar anları, pencere sonu indeksleri (`searchsorted`),
   geçerlilik maskeleri (`warmup`, `gap`, `stale`, `excluded`). Look-ahead testleri.
5. **`split.py`:** zamana göre ayrım + embargo.
6. **`source.py`:** sunucu taraflı imleçle okuma; `cryptodata_test` DB testi.
7. **`dataset.py`:** `CandleDataset` (birleştirme, `get_batch`, `__getitem__`,
   `manifest`); sentetik seriyle uçtan uca test.
8. **`cli.py`:** `candleset summary`; gerçek veride çalıştırıp çıktıyı kontrol.
9. **README** (formüller, örnekler, neden'ler) ve kök README tablosu.
