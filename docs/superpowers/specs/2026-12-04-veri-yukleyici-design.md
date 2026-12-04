# Ortak Veri Yükleyici (`dataset/`) — Tasarım

Tarih: 2026-12-04
Durum: Onaylandı 2026-12-04

## Amaç

`candles` tablosundaki mumları modele verilecek örneklere dönüştüren tek, ortak
bir yükleyici. Her model aynı yükleyiciyi kullanır. Verinin modele **nasıl**
verileceği (normalizasyon stratejisi) config'deki tek bir parametreyle seçilir,
böylece farklı yaklaşımlar aynı veri, aynı karar anları ve aynı
eğitim/doğrulama/test ayrımı ile karşılaştırılabilir.

Yol haritasındaki Aşama 1'in karşılığıdır. Gösterge (volatilite, RSI, MACD vb.)
hesaplanmaz: model ham mumların ölçeksiz hâlini görür, gerisini kendisi öğrenir.

## Kapsam

Var:
- Veritabanından salt okuma.
- Karar anı ızgarası ve her aralıktan "kapanmış son K mum" penceresi (look-ahead yok).
- Bozuk/eksik pencereli örneklerin elenmesi.
- İki normalizasyon stratejisi: `last_close` ve `patch`.
- Zamana göre eğitim/doğrulama/test ayrımı.
- Tekrar üretilebilirlik için manifest (config + veri aralığı + örnek sayıları).

Yok:
- Etiketler (hedef değişken) → Aşama 2. Yükleyici "o an ne biliniyordu"yu verir,
  "sonra ne oldu" ayrı tutulur; look-ahead riski tek bir yerde kalır.
- Model, eğitim döngüsü, PyTorch bağımlılığı. (Yükleyici PyTorch `DataLoader`'ın
  kabul ettiği arayüze uyar ama torch'a bağımlı değildir.)
- Dosyaya ara kayıt (Parquet vb.). BTC 1m serisi veritabanından 7 sn'de okunuyor;
  gerek görülürse sonra eklenir.
- Coinler arası özellikler (BTC'nin durumunu ETH örneğine eklemek vb.). Birden
  çok coin desteklenir ama her örnek tek bir coinin kendi verisidir.
- Bellek eşlemeli (memmap) disk önbelleği. RAM yetmediğinde `source.py`
  değiştirilerek eklenir.

## Veri gerçekleri (tasarımı etkileyenler)

Kaynak: `VERI_NOTLARI.md`, 2026-12-04 kontrolleri.

1. Veri 2021-09-29 09:00 UTC'den başlar. 1d/1w mumları sonraki ilk gün/haftadan başlar.
2. Tek kesinti 2023-03-24: işlem ~11:28 UTC'de durmuş, 12:40–13:59 arası mum yok,
   11:28–12:39 arası mumlar hacmi 0 ve düz (O=H=L=C).
3. `close_time` bazı mumlarda kısadır → mum süresi `close_time`'dan değil,
   `cryptodata.binance.INTERVAL_MS`'den alınır.
4. Hacmi 0 olan mumlar normaldir (özellikle BCH 1m'de 75 bin adet) → hacim
   oranları sıfıra bölmeye karşı korunur.
5. 3d mumların başlangıç günü coine göre değişir → hizalama her zaman
   "kapanmış son mum" kuralıyla yapılır, `open_time` eşleştirmesiyle değil.

## Bileşen yapısı

```
dataset/
  README.md              ne yapılıyor, neden, nasıl kullanılır (formüllerle)
  pyproject.toml         numpy, psycopg, python-dotenv, cryptodata (../data_collector, editable)
  .env.example           DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
  config/dataset.toml    sembol, aralıklar, pencere boyları, strateji, ayrım tarihleri
  src/candleset/
    config.py            toml + .env → DatasetConfig (doğrulamalı)
    source.py            DB → aralık başına numpy dizileri (float64, UTC ms)
    align.py             karar anları, kapanmış son mum indeksi, geçerlilik
    normalize.py         strateji kaydı: last_close, patch
    dataset.py           CandleDataset: hepsini birleştirir
    split.py             zamana göre ayrım
    cli.py               `candleset summary`
  tests/
```

Bağımlılık yönü tek: `cli → dataset → (source, align, normalize, split) → config`.
`source` dışında hiçbir modül veritabanını bilmez; `align`, `normalize` ve
`split` sadece numpy dizileriyle çalışan saf fonksiyonlardır ve sentetik
veriyle test edilir.

`data_collector`'a tek bağlantı noktası: `cryptodata.binance.INTERVAL_MS`
(CLAUDE.md'ye göre aralıkların tek kaynağı) ve `candles` tablosunun şeması.
`data_collector`'un config'i veya iç fonksiyonları kullanılmaz; DB bilgisi
`dataset/.env`'den okunur.

## Config (`config/dataset.toml`)

Varsayılan değerler önerilir; hepsi değiştirilebilir.

```toml
symbols = ["BTCUSDT"]            # birden çok coin verilebilir; örnek = (coin, karar anı)
decision_interval = "1h"          # karar anları = kayan pencerenin adımı: her 1h mumunun kapanışı
start = 2021-09-29T09:00:00Z      # veri okuma aralığı
end   = 2026-12-01T00:00:00Z      # sabit; tekrar üretilebilirlik için "bugün" değil

[normalization]
method = "last_close"             # "last_close" | "patch"

# Aralık başına pencere boyu (K) ve patch boyu (P). K, P'nin katı olmalı.
[windows]
"1m"  = { k = 32, patch = 8 }
"3m"  = { k = 32, patch = 8 }
"5m"  = { k = 32, patch = 8 }
"15m" = { k = 32, patch = 8 }
"30m" = { k = 32, patch = 8 }
"1h"  = { k = 32, patch = 8 }
"2h"  = { k = 32, patch = 8 }
"4h"  = { k = 32, patch = 8 }
"6h"  = { k = 32, patch = 8 }
"8h"  = { k = 32, patch = 8 }
"12h" = { k = 32, patch = 8 }
"1d"  = { k = 28, patch = 7 }     # 4 hafta × 7 gün
"3d"  = { k = 32, patch = 8 }
"1w"  = { k = 16, patch = 4 }     # 4 × 4 hafta; ısınma süresini kısa tutmak için

# Bilinen kesintiler (VERI_NOTLARI.md). open_time'ı bu aralıkta olan mumu
# içeren pencere geçersiz sayılır.
[[exclude]]
from = 2023-03-24T11:28:00Z
to   = 2023-03-24T14:00:00Z

[split]
train_end = 2024-12-01T00:00:00Z
val_end   = 2025-09-01T00:00:00Z  # sonrası test
embargo_hours = 72                # sınırların ardındaki bu kadar örnek atılır; Aşama 2'de etiket ufkuna göre güncellenir
```

## Hizalama: karar anı ve kapanmış son mum

- Karar anları `t`: `decision_interval` mumlarının kapanış anları
  (`open_time + süre`), `start`–`end` arasında.
- Her aralık `a` için mumun bilinir olduğu an: `available_at = open_time + INTERVAL_MS[a]`.
- `t` anında `a` aralığının penceresi: `available_at <= t` olan son K mum.
  (`np.searchsorted(available_at, t, side="right")` ile bulunur.)

Örnek, `t = 10:00`: 1h için son mum 09:00 mumu; 4h için 04:00 mumu
(08:00 mumu 12:00'de kapanır, alınmaz); 1d için dünün mumu.

Bir örnek şu durumlarda **geçersiz** sayılır ve atlanır (sayısı loglanır):
1. `warmup`: bir aralıkta K mumdan az geçmiş var.
2. `gap`: pencere kesintili, ardışık `open_time` farkı `INTERVAL_MS[a]`'dan farklı.
3. `stale`: pencerenin son mumundan sonraki mum `t`'den önce kapanmış olmalıydı
   ama veride yok (pencerenin sonunda boşluk ya da güncellenmemiş seri).
4. `excluded`: penceredeki bir mumun `open_time`'ı bir `exclude` aralığında.

Varsayılan pencerelerle ilk geçerli örnek yaklaşık 2022-01-24 (1w için 16 hafta
ısınma). Kesinti kuralı 12h penceresi yüzünden en fazla ~16 günlük örneği eler.

## Mum başına kanallar (F = 6)

Ham sütunlar: `open, high, low, close, volume, taker_buy_base_volume`.
Kanal sırası sabittir: `[open, high, low, close, volume, taker]`.

- `taker = taker_buy_base_volume / volume`; `volume = 0` ise `0.5` (nötr).
  Bu oran fiyat/hacimden çıkarılamaz, stratejiden bağımsızdır.

## Bellek: pencereler saklanmaz

Kayan pencerede örnek sayısı çok büyüyebilir (dakikalık kararda BTC için ~2,6
milyon). Bu yüzden:

- Bellekte sadece ham mumlar tutulur, her mum bir kez: zaman `int64`, değerler
  `float32` (6 sütun) → satır başına 32 bayt. BTC (14 aralık, 4,55 milyon satır)
  ≈ 145 MB, 12 coin ≈ 1,75 GB.
- Bir örnek, her aralık için yalnızca "pencerenin bittiği satır" indeksidir
  (`int32`). Pencere, batch istendiğinde bu indeksten geriye K satır seçilerek
  üretilir ve normalize edilir.
- Bellek = ham veri + indeksler + tek batch. Karar sıklığı (kaydırma adımı)
  örnek sayısını değiştirir, ham veri belleğini değiştirmez.
- Veritabanından okuma sunucu taraflı imleçle parça parça yapılır; sonuç kümesi
  bir kerede istemci belleğine alınmaz.
- float32 hassasiyeti (göreli ~1e-7), dakikalık getirilerin (~1e-4) çok altındadır.
  Logaritmalar float64 ile hesaplanıp float32'ye çevrilir.

## Normalizasyon stratejileri

İki strateji de aynı ham pencereyi (K × 6) alır ve bilgi kaybetmez: referans
fiyat bilinirse ham fiyatlar geri hesaplanabilir. Mutlak fiyat seviyesi modele
hiç girmez.

### A — `last_close`

Referans: pencerenin son mumunun kapanışı `C_son` (= karar anındaki fiyat).

- fiyat kanalları: `ln(p / C_son)` → son mumun close'u 0.
- hacim: `log1p(V / ort(V_pencere))`; pencere ortalaması 0 ise 0.

Çıktı: `x` → `(K, 6)`.

### B — `patch` (pencere parçalara bölünür, parçalar referansla bağlanır)

Pencere `K / P` parçaya bölünür. `k`. parçanın ilk mumunun açılışı `O_k`.

- parça içi fiyat: `ln(p / O_k)` → her parçanın ilk açılışı 0.
- parça içi hacim: `log1p(V / ort(V_parça))`.
- bağlantılar (parça başına 2 değer):
  - `ln(O_k / C_son)` → parça başlangıcının şu anki fiyata göre yeri,
  - `log1p(ort(V_parça) / ort(V_pencere))` → parçanın göreli hacmi.

Çıktı: `x` → `(K/P, P, 6)`, `links` → `(K/P, 2)`.

`x + links[:, 0]` fiyat kanallarında A stratejisinin çıktısını verir, yani iki
strateji aynı bilgiyi farklı düzende taşır. Bu eşitlik bir test olarak yazılır.

Yeni bir strateji eklemek: `normalize.py`'de fonksiyon yazıp `NORMALIZERS`
sözlüğüne kaydetmek ve config'de adını vermek.

## Arayüz

```python
from candleset import load_config, CandleDataset, time_split

cfg = load_config("config/dataset.toml")                 # method burada seçilir
ds  = CandleDataset.from_db(cfg)                         # veya override: method="patch"

len(ds)                  # geçerli örnek sayısı
ds.times                 # (N,) karar anları, UTC ms
ds[i]                    # {"1m": {"x": ...}, ..., "1w": {"x": ..., "links": ...}}
idx = time_split(ds.times, cfg.split)   # {"train": array, "val": array, "test": array}
ds.manifest()            # config, coin başına örnek sayısı, ilk/son karar anı, elenenler (nedene göre)
ds.get_batch(indices)    # vektörel batch: {"1m": {"x": (B, ...)}, ...}
ds.sample_symbols, ds.sample_times   # Aşama 2'de etiketleri eşlemek için
```

- Ham diziler bellekte bir kez tutulur (BTC için ~200 MB). Normalizasyon
  `__getitem__` sırasında örnek başına yapılır; strateji değiştirmek veriyi
  yeniden okumayı gerektirmez.
- `__len__`/`__getitem__` nedeniyle `torch.utils.data.DataLoader(ds)` ile
  doğrudan kullanılabilir (numpy sözlüklerini varsayılan collate birleştirir).
- Rastgelelik yoktur; aynı config ve aynı veri aynı örnekleri verir.

## CLI

```bash
.venv/bin/candleset summary              # örnek sayıları, ilk/son karar anı, elenenler, ayrım boyları
.venv/bin/candleset summary --method patch --show 0   # ilk örneğin şekilleri ve ilk değerleri
```

Okuma sırasında aralık başına ilerleme loglanır.

## Testler (TDD)

Saf fonksiyonlar sentetik dizilerle:
- **Look-ahead:** `t` anında hiçbir aralıkta `available_at > t` olan mum
  pencereye girmez; 10:00 örneğinde 4h için 08:00 mumu yoktur, 04:00 vardır.
- Kapanış anı tam `t` olan mum dahildir (sınır testi).
- Isınma, kesinti ve `exclude` kuralları örneği eler ve sayaçları doğru artırır.
- `last_close`: son close 0; bilinen fiyatlarla elle hesaplanmış değerler.
- `patch`: her parçanın ilk open'ı 0; `x + links[:,0]` = `last_close` çıktısı.
- Hacim 0 olan mum/pencere: NaN/inf üretmez, `taker = 0.5`.
- `time_split`: kümeler zaman sıralı ve kesişmez; embargo uygulanır.
- Config doğrulaması: K, P'nin katı değilse, bilinmeyen strateji veya aralık
  varsa anlamlı hata.

Veritabanı testi (`cryptodata_test`): `source` birkaç sentetik mumu doğru tip,
sıra ve UTC ile okur. Gerçek veritabanına ve Binance'e dokunulmaz.

## Açık noktalar

- Varsayılan K/P değerleri ve ayrım tarihleri ilk denemeler içindir; Aşama 2'de
  değişebilir (config'de oldukları için kod değişmez).
- `embargo_hours` etiket ufku belli olunca güncellenecek.
- Başka coinlerde kesinti dışı sık hacim-0 mumları (BCH) için ek kural gerekip
  gerekmediği, o coinlere geçince değerlendirilecek.
