# candleset — ortak veri yükleyici

`data_collector`'ın doldurduğu `candles` tablosunu okur ve modele verilecek
örneklere dönüştürür. Bütün modeller bu yükleyiciyi kullanır; böylece farklı
modeller ve farklı normalizasyon yöntemleri **aynı örneklerle ve aynı
eğitim/doğrulama/test ayrımıyla** karşılaştırılabilir.

Bir örnek şudur: bir coin ve bir karar anı `t` için, 14 zaman aralığının her
birinden **`t` anında kapanmış son K mum**. Bu mumlar ham fiyat olarak değil,
ölçeksiz hâle getirilmiş olarak verilir. Volatilite, RSI, MACD gibi göstergeler
hesaplanmaz. Model bunları ham mumlardan kendisi öğrenir.

Etiket (hedef değişken) bu katmanda **yoktur**; Aşama 2'de eklenecek. Yükleyici
sadece "`t` anında ne biliniyordu" sorusunu cevaplar. "Sonra ne oldu" ayrı
tutulur, böylece geleceği sızdırma (look-ahead) riski tek bir yerde kalır.

Tasarım dokümanı: [`docs/superpowers/specs/2026-12-04-veri-yukleyici-design.md`](../docs/superpowers/specs/2026-12-04-veri-yukleyici-design.md)

---

## Kurulum

Komutlar bu klasörden (`dataset/`) çalışır.

```bash
cd dataset
python3 -m venv .venv
.venv/bin/pip install -e ../data_collector -e '.[dev]'
cp .env.example .env      # data_collector/.env ile aynı DB bilgileri
```

`../data_collector` paketi aralık sürelerinin (`INTERVAL_MS`) tek kaynağı
olduğu için kurulur. Yükleyici veritabanına **salt okunur** bağlanır, hiçbir
şey yazmaz.

## Hızlı başlangıç

```bash
.venv/bin/candleset summary                       # örnek sayıları, elenenler, ayrım, şekiller, bellek
.venv/bin/candleset summary --method patch        # config'deki yöntemi geçici olarak değiştir
.venv/bin/candleset summary --show 0              # 0. örneğin hangi mumları kullandığını ve değerlerini göster
```

Çıkış kodları: `0` başarılı, `1` veritabanı hatası, `2` config veya argüman hatası.

Gerçek veride (BTCUSDT, varsayılan config, 2026-12-04) çıktı:

```
method: last_close   decision interval: 1h   samples: 42133

symbol     decisions   valid  first                 last                  invalid
BTCUSDT        45326   42133  2022-01-24T00:00:00Z  2026-12-01T00:00:00Z  warmup=2798 gap=31 stale=1 excluded=395

train    24612  2022-01-24T00:00:00Z .. 2024-11-30T23:00:00Z
val       6504  2024-12-04T00:00:00Z .. 2025-08-31T23:00:00Z
test     10873  2025-09-04T00:00:00Z .. 2026-12-01T00:00:00Z

memory: candles 138.6 MB, index 2.7 MB
```

Yükleme yaklaşık 10 saniye sürer (1m serisi 5,5 sn). 256 örneklik bir batch
6–7 ms'de üretilir.

## Python'dan kullanım

```python
import numpy as np
from candleset import load_config, CandleDataset, time_split

cfg = load_config()                          # config/dataset.toml
ds = CandleDataset.from_db(cfg)              # veritabanından bir kez okur

parts = time_split(ds.sample_times, cfg.split)   # {"train": idx, "val": idx, "test": idx}

batch = ds.get_batch(parts["train"][:256])
batch["1h"]["x"].shape        # (256, 32, 6)
batch["1w"]["x"].shape        # (256, 16, 6)

ds_patch = ds.with_method("patch")           # aynı veri, farklı normalizasyon; yeniden okuma yok
ds_patch.get_batch([0])["1d"]["x"].shape     # (1, 4, 7, 6)
ds_patch.get_batch([0])["1d"]["links"].shape # (1, 4, 2)

ds[0]                         # tek örnek, batch boyutu olmadan
ds.sample_times[i]            # i. örneğin karar anı (epoch ms, UTC)
ds.sample_symbols[i]          # i. örneğin coini (cfg.symbols içindeki sıra)
ds.window_times(i)            # i. örnekte kullanılan mumların open_time'ları (kontrol için)
ds.manifest()                 # tekrar üretmek için gereken her şey (JSON'a yazılabilir)
```

Eğitim döngüsünde örnek tek tek alınmaz; `get_batch` ile topluca alınır:

```python
rng = np.random.default_rng(seed=42)
train = parts["train"]
for epoch in range(n_epochs):
    for idx in np.array_split(rng.permutation(train), len(train) // 256):
        batch = ds.get_batch(idx)
        ...
```

Eğitim kümesinin **içinde** karıştırmak sorun değildir. Önemli olan, kümelerin
zamana göre ayrılmış olması ve kümeler arasında örnek karışmamasıdır.
`ds.__len__`/`ds.__getitem__` PyTorch'un `DataLoader`'ının beklediği arayüze
uyar, ama torch henüz kurulu olmadığı için `DataLoader` ile denenmedi. Bu
Aşama 2'de doğrulanacak.

---

## Nasıl çalışır

Akış:

```
candles tablosu ──(1) oku──▶ ham diziler (RAM) ──(2) karar anları──▶ (3) pencere sonları
                                                                       │
                       model ◀──(6) normalize ◀──(5) batch'te pencereyi kes ◀──(4) geçersizleri ele
```

Kod katmanları tek yönlü bağımlıdır. Sadece `source.py` veritabanını bilir.
`align.py`, `normalize.py` ve `split.py` sadece numpy dizileriyle çalışan saf
fonksiyonlardır, sentetik veriyle test edilir.

| Dosya | Görevi |
|---|---|
| `columns.py` | Ham sütun ve kanal sırası (tek kaynak) |
| `config.py` | `dataset.toml` + `.env` okuma ve doğrulama; bütün zamanlar UTC epoch ms'ye çevrilir |
| `source.py` | Veritabanından okuma (salt okunur, parça parça) |
| `align.py` | Karar anları, "kapanmış son mum" kuralı, geçersizlik nedenleri |
| `normalize.py` | Normalizasyon stratejileri (`last_close`, `patch`) |
| `split.py` | Zamana göre ayrım + embargo |
| `dataset.py` | `CandleDataset`: hepsini birleştirir, batch üretir |
| `cli.py` | `candleset summary` |

### 1. Okuma (`source.py`)

Her (coin, aralık) için şu mumlar okunur: `open_time >= start` olanlar ve
`end` anına kadar **kapanmış** olanlar. Her mumdan 7 değer alınır:
`open_time` ve `open, high, low, close, volume, taker_buy_base_volume`.

- Veritabanında `NUMERIC` olan değerler okunurken `float8`'e çevrilir; Python'da
  `Decimal` nesnesi üretmek çok yavaş olurdu. Bellekte `float32` tutulur.
  float32'nin göreli hassasiyeti yaklaşık 1e-7, dakikalık getiriler ise yaklaşık
  1e-4 mertebesinde, yani kayıp önemsiz. Logaritmalar float64 ile hesaplanır.
- Zaman `int64` epoch milisaniye (UTC) olarak tutulur. Bir mum 32 bayt yer kaplar.
- Okuma **sunucu taraflı imleçle** 100.000'er satırlık parçalar hâlinde yapılır.
  Sorgu sonucunun tamamı bir anda Python nesnesi olarak belleğe alınmaz.
- Bağlantı `read_only` açılır: yanlışlıkla bir yazma denemesi olursa veritabanı reddeder.

### 2. Karar anları

Karar anları `decision_interval` aralığındaki mumların kapanış anlarıdır.
`"1h"` için her saat başı: 00:00, 01:00, … Bu, kayan pencerenin **adımıdır**.
`"15m"` yapılırsa 4 kat örnek çıkar, ama bellek değişmez (bkz. 7. bölüm).
Borsada mum oluşmamış bir saat (kesinti) için karar anı da oluşmaz.

### 3. Kapanmış son mum kuralı (look-ahead yok)

Geleceği sızdırmayı engelleyen tek kural şu:

```
bir mum t anında bilinir  ⇔  open_time + aralık_süresi <= t      (mum kapanmıştır)
```

`t` anındaki pencere, bu kurala uyan **son K mumdur**. `np.searchsorted` ile
bütün karar anları için tek seferde bulunur.

Örnek, `t = 10:00`:

| Aralık | Penceredeki son mum | Neden |
|---|---|---|
| 1h | 09:00 mumu | 09:00 mumu 10:00'da kapandı, dahil (tam `t`'de kapanan dahil) |
| 4h | 04:00 mumu | 08:00 mumu 12:00'de kapanacak, henüz bilinmiyor |
| 1d | dünün mumu | bugünün mumu gece yarısı kapanacak |

Mumun süresi veritabanındaki `close_time` sütunundan **alınmaz**. Binance bazı
mumlarda `close_time` değerini kısaltıyor (bkz. kök dizindeki `VERI_NOTLARI.md`).
Süre `cryptodata.binance.INTERVAL_MS` sabitinden gelir.

Testler bu kuralı hem elle hesaplanmış örneklerle hem de rastgele verilerle
kontrol eder: penceredeki her mum `t`'de kapanmış, pencereden sonraki ilk mum
henüz kapanmamış olmalı.

### 4. Geçersiz örnekler

Bir aralığın penceresi kullanılamıyorsa o örnek atlanır. Nedenler (gerçek BTC
verisindeki sayılarla):

| Neden | Anlamı | BTC |
|---|---|---|
| `warmup` | Bir aralıkta henüz K mum yok. En uzunu 1w: 16 hafta gerekiyor, ilk örnek 2022-01-24 | 2798 |
| `gap` | Pencerenin içinde eksik mum var | 31 |
| `stale` | Pencerenin son mumundan sonraki mumun `t`'ye kadar kapanmış olması gerekirdi ama veride yok (pencerenin sonunda boşluk ya da güncellenmemiş seri) | 1 |
| `excluded` | Penceredeki bir mumun `open_time`'ı config'deki `exclude` aralığında | 395 |

Bir örnek birden çok nedenle elenebilir, bu yüzden sayıların toplamı elenen
örnek sayısından büyük olabilir. BTC'de `gap`, `stale` ve `excluded` ile elenen
örneklerin hepsi 2023-03-24 kesintisinden geliyor.

`exclude` neden var: 2023-03-24'te işlem 11:28'de durdu ama Binance 12:39'a
kadar hacmi 0 olan düz mumlar (O=H=L=C) üretmeye devam etti. Bu mumlar eksik
görünmez ama gerçek işlemi de yansıtmaz. `exclude` bunları içeren pencereleri
eler. Kural `open_time`'a bakar, yani o gün açılan 1d mumu (00:00) etkilenmez,
12:00'de açılan 12h mumu etkilenir. En uzun etki 12h penceresinde: 32 × 12 saat = 16 gün.

### 5. Kanallar

Her mum modele 6 sayı olarak gider, sıra sabittir (`columns.CHANNELS`):

| # | Kanal | Ne |
|---|---|---|
| 0–3 | `open, high, low, close` | Referans fiyata göre log oranı (referans stratejiye göre değişir) |
| 4 | `volume` | `log1p(V / ortalama V)`. 0 hacim → 0. Ortalama 0 ise → 0 |
| 5 | `taker` | `taker_buy_base_volume / volume`: hacmin ne kadarının agresif alım olduğu (0–1). Hacim 0 ise 0,5 (nötr) |

`taker` oranı fiyat ve hacimden türetilemeyen ayrı bir bilgi olduğu için
modele hazır verilir. Hacmi 0 olan mumlar hata değil; o dakikada hiç işlem
olmamış demek (BCH 1m'de 75 bin tane var). Bu yüzden bütün bölmeler sıfıra karşı korunur.

### 6. Normalizasyon stratejileri

Ham fiyat modele verilmez. BTC 2021'de 40 bin, sonra 100 binin üstünde; test
dönemindeki fiyat seviyeleri eğitimde hiç görülmemiş olur. Bu yüzden fiyatlar
bir **referans fiyata göre log oranı** olarak yazılır. Bilgi kaybolmaz
(referans bilinirse ham fiyat geri hesaplanır), sadece birim değişir.

İki strateji var. Config'de seçilir:

```toml
[normalization]
method = "last_close"     # veya "patch"
```

ya da kodda `CandleDataset.from_db(load_config(method="patch"))` veya hazır bir
dataset için `ds.with_method("patch")` ile.

#### A — `last_close`: her şey şu anki fiyata göre

```
fiyat:  x = ln(p / C_son)            C_son = penceredeki son mumun kapanışı (≈ t anındaki fiyat)
hacim:  log1p(V / pencerenin ortalama hacmi)
çıktı:  x → (K, 6)
```

Son mumun close'u her zaman 0'dır. Bütün aralıklar aynı referansa (şu anki
fiyata) göre yazıldığı için aynı koordinat sisteminde durur. Örneğin 1w
penceresinde `close = −0,15`, şu anki fiyatın %15 altı demektir. İşlem
seviyeleri (TP/SL) de şu anki fiyata göre tanımlandığı için girdi ile çıktı aynı ölçekte olur.

Sayısal örnek (K = 4):

| mum | close | x_close = ln(close / 125) |
|---|---|---|
| 1 | 105 | −0,174 |
| 2 | 110 | −0,128 |
| 3 | 100 | −0,223 |
| 4 | 125 | 0 |

#### B — `patch`: pencere parçalara bölünür, parçalar birbirine bağlanır

Pencere `K / patch` parçaya bölünür. Örneğin 1d için 28 gün = 4 × 7 gün.
Her parça kendi içinde normalize edilir, sonra parçalar şu anki fiyata
bağlanır:

```
parça içi fiyat:  x = ln(p / O_k)                    O_k = k. parçanın ilk mumunun açılışı → 0
parça içi hacim:  log1p(V / parçanın ortalama hacmi)
bağlantılar:      links[k] = [ ln(O_k / C_son),                         parçanın başı şu anki fiyata göre nerede
                               log1p(parça ort. hacmi / pencere ort. hacmi) ]   parçanın göreli hacmi
çıktı:            x → (K/patch, patch, 6),  links → (K/patch, 2)
```

Bu yöntemle model desenin **şeklini** (parça içi) ve **seviyesini**
(bağlantılar) ayrı ayrı görür. Literatürdeki karşılığı: SAN (Liu vd.,
NeurIPS 2023), PatchTST (Nie vd., ICLR 2023), Pathformer (ICLR 2024).

İki strateji fiyat açısından **aynı bilgiyi** taşır:

```
patch.x[fiyat] + links[:, 0]  ==  last_close.x[fiyat]
```

Bu eşitlik bir testle kontrol edilir (`test_patch_plus_link_equals_last_close_prices`).
Fark sadece bilginin modele nasıl düzenlenip verildiği; hangisinin daha iyi
öğrenildiğini Aşama 2'de deneyerek göreceğiz.

#### Yeni strateji eklemek

`normalize.py`'de aynı imzaya sahip bir fonksiyon yazın ve `NORMALIZERS`
sözlüğüne ekleyin:

```python
def benim_yontemim(window: np.ndarray, patch: int) -> dict[str, np.ndarray]:
    # window: (..., K, 6) ham değerler, RAW_COLUMNS sırasında; baştaki boyutlar batch
    return {"x": ...}

NORMALIZERS["benim_yontemim"] = benim_yontemim
```

Config'de `method = "benim_yontemim"` yazmak yeterli. Config doğrulaması
bilinmeyen adı reddeder.

### 7. Batch üretimi ve bellek

Kayan pencerede örnek sayısı çok büyüyebilir. Pencereleri önceden üretip
saklamak (eski LSTM kodunda olduğu gibi) belleği örnek sayısıyla birlikte büyütür.
Bu yüzden **pencereler saklanmaz**:

- Bellekte sadece ham mumlar durur, her mum bir kez.
- Bir örnek, her aralık için tek bir sayıdır: pencerenin bittiği satır (`int32`).
- Batch istendiğinde `satırlar = son − K + [0, 1, …, K−1]` hesaplanır, bu
  satırlar ham diziden tek seferde seçilir ve normalize edilir. Batch işlenince bu bellek bırakılır.
- Bütün coinlerin aynı aralıktaki mumları tek bir dizide arka arkaya durur.
  Farklı coinlerden örnek içeren bir batch de tek seçimle üretilir.

| Senaryo (BTC) | Örnek | Pencereler saklansaydı | candleset |
|---|---|---|---|
| saatte bir karar | ~42 bin | ~430 MB | 139 MB + 2,7 MB indeks |
| 15 dakikada bir | ~170 bin | ~1,7 GB | 139 MB + ~11 MB indeks |
| dakikada bir | ~2,6 milyon | ~27 GB | 139 MB + ~170 MB indeks |

İlk satırın candleset değeri ölçüldü; diğer satırlar hesaplandı. Her coin
yaklaşık 140 MB ekler, 12 coin yaklaşık 1,7 GB eder. Bellek karar sıklığından
değil, coin sayısından etkilenir. Testlerde de bu kontrol ediliyor
(`test_memory_does_not_grow_with_window_count`).

### 8. Zamana göre ayrım ve embargo (`split.py`)

```
train:  t < train_end
val:    train_end + embargo ≤ t < val_end
test:   val_end + embargo ≤ t
```

Ayrım karıştırılmadan, zamana göre yapılır. Her sınırın hemen ardından
`embargo_hours` kadar örnek atılır. Neden: Aşama 2'de etiketler geleceğe
bakacak (örneğin "sonraki 24 saatte fiyat ne oldu"). Eğitimin son örneklerinin
etiketi doğrulamanın ilk saatlerine uzanır. Embargo olmazsa iki küme aynı
geleceği "görür". Embargo en az etiketin ileriye baktığı süre kadar olmalı;
şu an 72 saat, etiketler belli olunca güncellenecek.

Birden çok coin olduğunda ayrım yine zamana göre yapılır: aynı `t`'deki bütün
coin örnekleri aynı kümeye düşer.

### 9. Tekrar üretilebilirlik

- Yükleyicide rastgelelik yoktur. Aynı config ve aynı veri aynı örnekleri verir.
- `end` tarihi config'de sabittir ("bugün" değildir). Veritabanı güncellense
  de aynı config aynı veri aralığını okur.
- `ds.manifest()`: config, coin başına örnek sayıları, ilk/son karar anı,
  elenme nedenleri, girdi şekilleri ve bellek. Aşama 2'de her eğitim
  çalıştırması bunu metriklerle birlikte kaydedecek.

---

## Config referansı (`config/dataset.toml`)

| Anahtar | Ne | Varsayılan |
|---|---|---|
| `symbols` | Coin listesi; örnek = (coin, karar anı) | `["BTCUSDT"]` |
| `decision_interval` | Karar anlarının aralığı = kayan pencerenin adımı | `"1h"` |
| `start`, `end` | Okunacak veri aralığı (UTC, `Z` ile) | 2021-09-29 09:00 → 2026-12-01 |
| `normalization.method` | `"last_close"` veya `"patch"` | `"last_close"` |
| `windows."<aralık>".k` | Penceredeki mum sayısı | 32; 1d: 28; 1w: 16 |
| `windows."<aralık>".patch` | Parça boyu (`k`'nin tam böleni olmalı) | 8; 1d: 7; 1w: 4 |
| `[[exclude]] from/to` | Kullanılmayacak `open_time` aralığı `[from, to)` | 2023-03-24 11:28–14:00 |
| `split.train_end`, `split.val_end` | Ayrım sınırları | 2024-12-01, 2025-09-01 |
| `split.embargo_hours` | Sınırların ardından atılacak saat | 72 |

Bir aralığı kullanmamak için `[windows]` altındaki satırını silmeniz yeterli.
Hatalı bir config (bilinmeyen aralık, `k` değeri `patch`'in katı değil, UTC
olmayan tarih vb.) çalışmadan önce anlamlı bir mesajla reddedilir.

## Testler

```bash
.venv/bin/pytest
```

- `normalize`, `align`, `split`, `dataset` testleri sentetik numpy verisiyle
  çalışır, veritabanı gerektirmez.
- `source` testleri yalnızca `cryptodata_test` veritabanını kullanır. Adı
  `_test` ile bitmeyen bir veritabanında çalışmayı reddeder. Gerçek veritabanına
  ve Binance'e dokunulmaz.

## Bilinen sınırlar / sonraki adımlar

- Etiketler yok (Aşama 2).
- Her örnek tek bir coinin kendi verisidir. "BTC'nin durumunu ETH örneğine
  eklemek" gibi coinler arası girdiler henüz yok.
- RAM yetmeyecek kadar coin eklenirse `source.py` diske `.npy` yazıp
  bellek eşlemeli (memmap) okuyacak şekilde değiştirilebilir. Diğer modüller
  etkilenmez.
- Hacmi 0 olan mumların çok olduğu coinlerde (BCH 1m) ek bir kural gerekip
  gerekmediği, o coinlere geçildiğinde değerlendirilecek.
