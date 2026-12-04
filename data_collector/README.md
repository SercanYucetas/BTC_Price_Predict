# cryptodata

Binance spot piyasasından OHLCV (mum) verisini çekip PostgreSQL'e yazan, kaldığı yerden devam edebilen (resumable) bir veri toplama aracı. Amaç: BTC fiyat tahmini için temiz, eksiksiz ve tekrarlanabilir bir veri tabanı oluşturmak.

Takip edilen semboller ve aralıklar `config/markets.toml` içindedir: 12 sembol (BTCUSDT, ETHUSDT, BNBUSDT, ...) x 14 aralık (`1m`, `3m`, `5m`, `15m`, `30m`, `1h`, `2h`, `4h`, `6h`, `8h`, `12h`, `1d`, `3d`, `1w`) = 168 seri.

İlk doldurma `config/markets.toml` içindeki `start` anından başlar (şu an `2021-09-29T09:00:00Z`; öncesi Binance kesintileri nedeniyle kullanılmıyor, bkz. kökteki `VERI_NOTLARI.md`). `start` verilmezse her paritenin Binance'teki ilk mumundan başlar. Daha önce kaydedilmiş veri varsa son mumdan devam edilir.

## Gereksinimler

- Python 3.12+
- PostgreSQL (yerel kurulum, `sudo` yetkisi olan bir kullanıcı)
- Binance public API'ye internet erişimi (API anahtarı gerekmez)

## Kurulum

Tüm komutlar bu klasörden (`data_collector/`) çalıştırılır; `.env`, `.venv` ve `logs/` de burada durur.

```bash
cd data_collector
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'

cp .env.example .env        # DB_PASSWORD değerini değiştirin
bash scripts/setup_db.sh    # kendi kullanıcınızla çalıştırın; script içeride `sudo -u postgres psql` çağırır
.venv/bin/cryptodata migrate
```

`setup_db.sh` idempotenttir: rolü, ana veritabanını (`cryptodata`) ve test veritabanını (`cryptodata_test`) yoksa oluşturur.

## Kullanım

```bash
# Tüm seriler için yeni mumları çek (kaldığı yerden devam eder)
.venv/bin/cryptodata update

# Sadece belirli seriler
.venv/bin/cryptodata update --symbol BTCUSDT --interval 1d
.venv/bin/cryptodata update --symbol BTCUSDT --symbol ETHUSDT

# En fazla N sayfa çekimi yap (kademeli doldurma / deneme için; bir çekimin yeniden denemeleri ayrıca sayılmaz)
.venv/bin/cryptodata update --max-requests 20

# Seri başına kapsama: ilk/son mum, satır sayısı, eksik mum sayısı
.venv/bin/cryptodata status
```

Çıkış kodları (`update`): `0` başarılı, `1` en az bir seri hata verdi, `2` yapılandırma/argüman hatası veya Binance IP engeli (HTTP 418 ile run iptal edilir). HTTP 429 `Retry-After` süresi kadar beklenip yeniden denenir; denemeler biterse o seri hata verir (çıkış kodu `1`). Yapılandırma hataları stderr'e yazılır.

Filtreler (`--symbol`, `--interval`) yalnızca `config/markets.toml` içindeki değerleri kabul eder.

`status` çıktısındaki `missing`, ilk ve son mum arasındaki beklenen mum sayısı ile gerçek satır sayısı arasındaki farktır; borsa bakım/kesinti boşluklarını gösterir.

### Cron ile saatlik güncelleme

```cron
2 * * * * cd /path/to/BTC_Price_Predict/data_collector && flock -n /tmp/cryptodata-update.lock .venv/bin/cryptodata update >> logs/update.log 2>&1
```

Dakika 2'de çalışır (mumun kapanışından sonra güvenlik payı); `flock -n` üst üste binen çalıştırmaları atlar.

`logs/` dizinini önceden oluşturun (`mkdir -p logs`); git tarafından yok sayılır.

## Şema

Tek tablo: `candles` (birincil anahtar: `symbol, interval, open_time`).

| Sütun | Tip | Açıklama |
|---|---|---|
| symbol | TEXT | ör. `BTCUSDT` |
| interval | TEXT | `1m` … `1w` (14 aralık, bkz. `config/markets.toml`) |
| open_time | TIMESTAMPTZ | mum açılış zamanı (UTC) |
| close_time | TIMESTAMPTZ | mum kapanış zamanı |
| open, high, low, close | NUMERIC | fiyatlar |
| volume | NUMERIC | baz varlık hacmi |
| quote_volume | NUMERIC | kote varlık hacmi |
| trade_count | INTEGER | işlem sayısı |
| taker_buy_base_volume | NUMERIC | taker alım hacmi (baz) |
| taker_buy_quote_volume | NUMERIC | taker alım hacmi (kote) |
| ingested_at | TIMESTAMPTZ | kayıt zamanı |

Henüz kapanmamış mumlar kaydedilmez. Şema değişiklikleri `migrations/` altındaki numaralı SQL dosyalarıyla yapılır.

## Planlanan

USDT dominance verisi Binance'ten gelmez; ayrı bir veri kaynağı olarak eklenmesi planlanıyor.

## Testler

```bash
.venv/bin/pytest
```

Testler yalnızca `cryptodata_test` veritabanını kullanır (adı `_test` ile bitmeyen veritabanında çalışmayı reddeder) ve gerçek Binance'e bağlanmaz.

## Dizin yapısı

```
config/markets.toml   izlenen semboller ve aralıklar
migrations/           numaralı SQL migration dosyaları
scripts/setup_db.sh   rol ve veritabanlarını oluşturur
src/cryptodata/       config, binance (istemci), db, ingest, cli
tests/                pytest testleri
```

Repo kökünde ayrıca: `legacy/` (eski kod; değiştirilmez), `docs/` (tasarım ve plan), `VERI_NOTLARI.md` (veri kesintisi tespitleri).
