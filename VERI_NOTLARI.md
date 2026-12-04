# Veri Notları

Binance OHLCV verisindeki kesintilerle ilgili tespitler. Kaynak: `candles` tablosu (yerel PostgreSQL), 12 USDT paritesi.
Son kontrol: 2026-11-19.

## Temiz dönem (saatlik ve üstü)

**2021-09-29 09:00 UTC'den itibaren saatlik (1h) veride tek bir eksik mum var:**

- Eksik mum: **2023-03-24 13:00 UTC** (1 saat) — 12 coinin hepsinde aynı saat, yani borsa genelinde işlem durmuş.
- 2021-09-29 09:00 → 2023-03-24 13:00: ~541 gün kesintisiz.
- 2023-03-24 14:00 → bugün: kesintisiz.

```
2021-09-29 09:00 ── 541 gün temiz ── 2023-03-24 13:00 (1 mum eksik) ── temiz ── bugün
```

## Aralık bazında son kesinti

| Aralık | Son kesinti | Not |
|---|---|---|
| 1h | 2023-03-24 13:00 UTC (1 mum) | Öncesindeki kesinti 2021-09-29 |
| 4h | 2020-02-19 | SOL ve AVAX'ta hiç kesinti yok |
| 1d | yok | Bütün seriler baştan sona kesintisiz |

## Kesintilerin niteliği

- Kesintiler Binance'in kendi verisinde de yok (borsa bakımı/işlem durdurma). Tekrar çekmek bir şey getirmez; uydurma mumla doldurulmuyor.
  Örnek: 2018-02-08 01:00 – 2018-02-09 09:00 (33 saat) BTC ve ETH için Binance 0 mum döndürüyor.
- 2017–2019 arası sık ve uzun (en uzun 33 saat), 2020–2021 arası 14 kesinti (1–5 saat), 2021-09-29 sonrası yalnızca yukarıdaki tek mum.

## Açık konular

- 2026-11-19: toplayıcı `start = 2021-09-29T09:00:00Z` ile çalışıyor ve bu tarihten önceki 2.591.999 satır veritabanından silindi. Veritabanında artık yalnızca temiz dönem var.

## 1m kontrolü (2026-12-04)

- 2021-09-29 sonrası 1m serisinde 12 coinin hepsinde **tek boşluk** var: **2023-03-24 12:40 – 13:59 UTC (80 mum)**. Son mum 12:39, sonraki 14:00. 1h'teki eksik 13:00 mumuyla aynı olay.
- `status` çıktısındaki 3m (26), 5m (16), 15m (5), 30m (2) eksikleri de bu boşluktan geliyor.
- Kesinti aslında daha erken başlıyor: BTC'de **11:28 – 12:39 UTC arası 72 adet 1m mum hacmi 0 ve düz** (O=H=L=C). İşlem durmuş ama Binance mum üretmeye devam etmiş. 15m'de 11:30–12:30, 1h ve 2h'de 12:00 mumları da hacmi 0 ve düz. Yani gerçek kesinti yaklaşık **11:28 – 14:00 UTC**.
- Bu kesintinin son mumlarının `close_time` değeri normalden kısa (örn. 1h 12:00 mumu 2381,6 sn sonra kapanmış). 2021-12-24 04:59 1m ve 04:00 1h mumlarında da birkaç saniyelik kısa kapanış var. Bu yüzden mum süresi `close_time`'dan çıkarılmamalı, aralığın sabit süresi kullanılmalı.

## Hacmi 0 olan mumlar (2026-12-04)

Kesinti dışında da hacmi 0 olan mumlar var; bunlar o dakikada işlem olmamış demek, hata değil. En çok BCHUSDT 1m'de (75.223 adet, en yoğun 2022–2023 ve 2026). Sonra AVAX 1m (13.019), LINK 1m (7.083), ADA 1m (2.101). BTC'de kesinti dışında yok. Hacim oranı hesaplayan kod sıfıra bölmeye karşı korunmalı.

## 3d mumların başlangıç günü coine göre değişiyor (2026-12-04)

Binance 3d mumlarını her parite için farklı bir güne hizalıyor. 2021-09-29 sonrası ilk 3d mum:

| İlk 3d mum (UTC) | Coinler |
|---|---|
| 2021-09-30 | XRP, BCH |
| 2021-10-01 | BTC, ETH, BNB, DOGE, ADA |
| 2021-10-02 | SOL, LINK, LTC, TRX, AVAX |

Coinler arası özelliklerde 3d mumları aynı `open_time` ile eşleştirilemez; her coinin kendi "son kapanmış mum"u kullanılmalı.
