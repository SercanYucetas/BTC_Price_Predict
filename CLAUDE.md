# CLAUDE.md

Bu repoda çalışan Claude için kurallar. Repodaki **her** kod, script, notebook ve doküman için geçerlidir; şu anki ve ileride eklenecek bileşenler dahil (veri toplama, özellik çıkarma, model, eğitim, değerlendirme, servis). Kullanıcıyla Türkçe konuş.

## Repo düzeni

- **Kök dizin sade kalır.** Her bileşen kendi klasöründe yaşar (ör. `data_collector/`); kendi `README.md`, bağımlılık dosyası (`pyproject.toml`), testleri, `.env` ve `.venv`'i o klasörde olur. Köke yeni kod dosyası koyma.
- Yeni bileşen eklerken kök `README.md`'deki tabloya bir satır ekle.
- Kökte kalması gerekenler: `README.md`, `CLAUDE.md`, `VERI_NOTLARI.md`, `.gitignore`, `.gitattributes`, `docs/`, `legacy/` ve bileşen klasörleri.
- `VERI_NOTLARI.md` **kök dizinde kalır**; taşınmaz, adı değişmez, silinmez. Veriyle ilgili yeni tespit olunca yerinde güncellenir.
- `legacy/` eski koddur, **değiştirilmez**. Sadece referans için okunur.
- Tasarım dokümanları `docs/superpowers/specs/`, uygulama planları `docs/superpowers/plans/` altına gider.

## Temel yazılım prensipleri

- **Önce anla, sonra yaz.** Değiştireceğin kodu ve ona bağlı yerleri oku. Var olan desenleri takip et; aynı işi yapan bir şey zaten varsa onu kullan, kopyalama.
- **Tek sorumluluk.** Her modül ve fonksiyon tek bir iş yapar. Katmanları ayrı tut: dış kaynak erişimi (API, dosya), depolama, iş mantığı ve arayüz (CLI) birbirine karışmaz.
- **Açık arayüzler.** Fonksiyonların tip ipuçları olur; modüller arası bağımlılık tek yönlü ve az olur. Bir bileşen diğerinin iç detayına değil, dışa açtığı arayüze dayanır.
- **YAGNI.** İstenmeyen özellik, "ileride lazım olur" soyutlaması, gereksiz ayar ekleme.
- **DRY, ama erken soyutlama yok.** Bir bilginin tek bir kaynağı olsun (ör. sabitler tek yerde). Aynı mantık üçüncü kez tekrar ediyorsa ortak hale getir.
- **Küçük, okunur kod.** Açık isimler; sihirli sayı yerine adlandırılmış sabit; kısa ve odaklı dosyalar; gerektiğinde neden'i anlatan kısa yorum.
- **Konfigürasyon koddan ayrı.** Değişebilecek değerler (semboller, aralıklar, yollar, hiperparametreler) config dosyasında; gizli bilgiler `.env`'de.
- **Hatalar yutulmaz.** Beklenen hatayı yakala ve anlamlı bir hataya çevir; beklenmeyeni gizleme. Mesaj kullanıcıya ne olduğunu ve ne yapacağını söylesin.
- **Gözlemlenebilirlik.** Uzun süren işler ilerlemesini loglar; kullanıcı programın çalışıp çalışmadığını terminalden anlayabilmeli.
- **Tekrarlanabilirlik.** Aynı girdi aynı çıktıyı verir: rastgelelik varsa seed sabitlenir, bağımlılık sürümleri belirtilir, veri seçimi (tarih aralığı, semboller) config'de ya da kodda açıkça yazılır.

## Veri ve model doğruluğu

- Fiyat/hacim depolamada `Decimal`/`NUMERIC`; zaman damgaları her yerde UTC.
- Kapanmamış mum kaydedilmez, eksik mum uydurulmaz. Kesintiler `VERI_NOTLARI.md`'de belgelenir.
- **Geleceği sızdırma (look-ahead) yok.** Özellik ve etiketler sadece o ana kadar bilinen veriden üretilir. Eğitim/doğrulama/test ayrımı zamana göre yapılır, karıştırılmaz (shuffle yok).
- Model sonuçları tekrar üretilebilir şekilde kaydedilir: kullanılan config, veri aralığı, metrikler.

## Çalışma şekli

- **TDD.** Önce testi yaz, kırıldığını gör, sonra kodu yaz, geçtiğini gör. Bug düzeltmesi de önce onu yakalayan bir testle başlar.
- **Doğrulamadan "bitti" deme.** Her iddiayı bir komut çıktısıyla göster (test, sorgu, çalıştırma). Raporladığın sayıları kendin kontrol et; alt ajanların raporlarına körü körüne güvenme.
- **Büyük işte önce plan.** Birden fazla dosyayı etkileyen yeni bir özellik için önce kısa bir tasarım/plan yaz ve onay al.
- **Kapsamı aşma.** İstenen işi yap; fark ettiğin başka sorunları kendiliğinden düzeltmek yerine kullanıcıya bildir.
- **Küçük ve sık commit.** Her commit tek bir mantıksal değişiklik; mesaj ne yapıldığını söyler. `main` üzerinde doğrudan çalışma; branch aç. Sadece kullanıcı isterse push/merge et.
- **Uzun işler kullanıcının terminalinde.** Saatler sürecek işleri (tam veri doldurma, uzun eğitim) arka planda ayrı süreç olarak başlatma; komutu kullanıcıya ver.

## Güvenlik

- `.env`, şifreler ve API anahtarları asla commit'lenmez, ekrana ya da loga yazılmaz. Kullanıcının verdiği `sudo` şifresi hiçbir dosyaya kaydedilmez.
- Testler gerçek veritabanına ve canlı dış servislere (Binance vb.) dokunmaz; test veritabanının adı `_test` ile biter.
- Gerçek veritabanında `DELETE`/`TRUNCATE`/`DROP`, dosya silme, force push, git geçmişini yeniden yazma gibi geri alınamaz işlemlerden önce onay al.

## Bileşenlere özel notlar

### `data_collector/`

- Komutlar bu klasörden çalışır: `.venv/bin/cryptodata update|status|migrate`, `.venv/bin/pytest`.
- Aralıkların tek kaynağı `src/cryptodata/binance.py` içindeki `INTERVAL_MS`; izlenen semboller/aralıklar `config/markets.toml`.
- Şema değişikliği yeni bir numaralı dosya olarak `migrations/` altına eklenir; mevcut migration dosyaları düzenlenmez.
- Testler `cryptodata_test` veritabanını kullanır.
