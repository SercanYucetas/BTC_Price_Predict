# Trading Bot — Yol Haritası

Tarih: 2026-12-03
Durum: Taslak (açık sorular cevaplanmadı)

Bu doküman projenin nihai hedefini ve oraya giden aşamaları kayıt altına alır.
Her aşama başlamadan önce `docs/superpowers/specs/` altına kendi tasarım
dokümanı yazılır ve onaylanır; bu dosya sadece büyük resmi ve sırayı tutar.

## Nihai hedef

Bir trading bot:

- Bir coin için **14 zaman aralığının hepsine** (`1m` … `1w`) bakar.
- Bu bakışa göre **tek bir aralık ya da birden çok aralık için** işlem önerisi
  oluşturur.
- **Mevcut açık işlemi** kontrol eder; duruma göre şu eylemlerden birini seçer:
  yeni işlem aç, mevcut işlemi düzenle (SL/TP, miktar), işlemi kapat/iptal et,
  bekle.

## Mimari: katmanlar

Her katman ayrı bileşen (kök dizinde kendi klasörü), tek yönlü bağımlılık:

| # | Katman | Görevi | Girdi → Çıktı |
|---|---|---|---|
| 0 | Veri toplama (`data_collector/`) | Binance OHLCV → PostgreSQL | **Var** |
| 1 | Özellik çıkarma | Her an için 14 aralıktan, o ana kadar bilinen veriyle özellik vektörü | `candles` → özellik tablosu |
| 2 | Etiket + tahmin modeli | Coin/ufuk başına sinyal (ör. "4h içinde yükselme olasılığı") | özellikler → tahminler |
| 3 | Karar katmanı | Sinyaller + mevcut pozisyon → eylem (aç / düzenle / kapat / bekle) | tahminler + pozisyon → eylem |
| 4 | Backtest | Karar katmanını geçmiş veride komisyon ve slippage ile çalıştırma | eylemler → performans raporu |
| 5 | Yürütme | Önce paper trading, sonra gerçek Binance hesabı | eylemler → emirler |

İlke: model "ne olacak" sorusunu, karar katmanı "ne yapmalıyım" sorusunu
cevaplar. Karar katmanı ilk aşamada kural tabanlı ve parametreleri ayarlanabilir
olur; doğrudan eylem seçen model (RL) ilk aşamada kapsam dışıdır.

## Aşamalar

- [x] **Aşama 0 — Veri toplama.** `data_collector/` (12 sembol × 14 aralık,
  `2021-09-29T09:00Z`'den itibaren).
- [ ] **Aşama 1 — Özellik çıkarma.** ← sıradaki
- [ ] **Aşama 2 — Etiketler ve tahmin modeli** (önce tek coin: BTCUSDT).
- [ ] **Aşama 3 — Karar katmanı** (pozisyon durumu + eylemler).
- [ ] **Aşama 4 — Backtest** (komisyon, slippage, zamana göre walk-forward).
- [ ] **Aşama 5 — Paper trading.**
- [ ] **Aşama 6 — Gerçek işlem** (en son; ayrı onay ile).

## Aşama 1 — Özellik çıkarma: konuşulacaklar

Tasarım dokümanından önce netleşmesi gerekenler:

1. **Zaman ızgarası:** Özellikler hangi anlar için üretilir? (ör. her `1h`
   kapanışı, her `15m` kapanışı.) Bu, karar sıklığını da belirler.
2. **Çoklu aralık hizalaması:** Bir `t` anında her aralıktan sadece **kapanmış
   son mum** kullanılır. Örnek: 10:15'te `1h` için son mum 09:00 mumudur,
   10:00 mumu değil; `1d` ve `1w` için de aynı kural. Bu katmanın en kritik
   testi budur (look-ahead yok).
3. **Özellik listesi:** Getiriler, volatilite, hacim, taker oranı, teknik
   göstergeler (RSI, MACD, …), aralıklar arası trend uyumu, vb. Ham fiyat
   yerine oran/getiri gibi ölçek bağımsız değerler.
4. **Coinler arası özellikler:** BTC'nin durumu diğer coinlerin özelliği olarak
   kullanılacak mı?
5. **Eksik veri:** Kesinti boşluklarına (`VERI_NOTLARI.md`) denk gelen anlar
   nasıl işaretlenir/atlanır? (Eksik mum uydurulmaz.)
6. **Çıktı nereye:** PostgreSQL'de ayrı tablo mu, dosya (Parquet) mu?
   Yeniden üretilebilirlik için özellik seti sürümlenecek mi?
7. **Bileşen yapısı:** Yeni klasör adı (ör. `features/`) ve `data_collector`
   veritabanına hangi arayüzle bağlanacağı.

## Açık sorular (bütün proje)

Bunlar karar katmanını ve riski belirler; Aşama 3'ten önce cevaplanmalı, ama
bazıları özellik/etiket tasarımını da etkiler:

1. **Spot mu, futures mu?** Short ve kaldıraç olacak mı?
2. **Bir işlemin içeriği:** Yön, giriş fiyatı, stop-loss, take-profit, miktar?
   "Bir zaman aralığı için işlem" = işlemin tutulma süresi mi?
3. **Coinler arası:** Aynı anda birden fazla coinde pozisyon olabilir mi?
   Coinlerin birbirine etkisi karar katmanında kullanılacak mı?
4. **Karar sıklığı:** Her dakika mı, saatlik mi? (Veri toplama şu an saatlik
   cron ile güncelleniyor.)
5. **Başarı ölçütü:** Hangi metrik, hangi basit referansın (ör. al-tut,
   "değişmez" tahmini) geçilmesi gerekir?

## Kararlar günlüğü

Konuşulup karar verilen her şey buraya tarih ile eklenir.

- 2026-12-03 — Katmanlı mimari (özellik → model → karar → backtest → yürütme)
  benimsendi; ilk iş özellik çıkarma.
- 2026-12-03 — İlk hedef tek coin (BTCUSDT) önerildi; onay bekliyor.
- 2026-12-04 — Göstergeler (volatilite, RSI, MACD) hesaplanmayacak; model
  ham mumların ölçeksiz hâlinden öğrenecek. Model girdisi: her aralıktan
  kapanmış son K mum.
- 2026-12-04 — İki normalizasyon denenecek: `last_close` (her şey şu anki
  fiyata göre) ve `patch` (pencere parçalara bölünür, parçalar şu anki fiyata
  bağlanır). Seçim config'den; ortak yükleyici `dataset/` (candleset).
- 2026-12-04 — Pencereler saklanmaz, batch anında üretilir (kayan pencere ve
  çoklu coin belleği büyütmesin). Model ileride birden çok coinle eğitilecek.
- 2026-12-04 — Etiketler Aşama 2'de; çok vadeli tahmin ve üçlü bariyer
  seçenekleri orada değerlendirilecek.
- 2026-12-04 — Coin embedding kullanılmayacak: model coin kimliğini ezberlemesin,
  coinden bağımsız piyasa davranışı öğrensin; ayrıca hata ayıklaması zorlaşır.
  Aralık (1m … 1w) kimliği embedding olarak verilebilir (Aşama 2).
- 2026-12-04 — Kanal ölçek dengesizliği (1m fiyat std ≈ 0,003, 1w ≈ 0,24;
  1m hacim ≈ 0,30) öğrenilebilir normalizasyonla çözülecek (DAIN/RevIN
  benzeri, modelin ilk katmanı; Aşama 2). Yükleyicide statik ya da pencere
  bazlı ek ölçekleme yapılmayacak. Katmanın gerçekten işe yaradığı,
  katmansız bir referans modelle karşılaştırılarak doğrulanacak.
