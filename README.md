# BTC Price Predict

| Klasör / dosya | İçerik |
|---|---|
| [`data_collector/`](data_collector/) | Binance OHLCV verisini PostgreSQL'e toplayan araç (`cryptodata`). Kurulum ve kullanım: [data_collector/README.md](data_collector/README.md) |
| [`dataset/`](dataset/) | Ortak veri yükleyici (`candleset`): mumları kapanmış son K mumluk pencerelere çevirir, normalizasyon stratejisi config'den seçilir. Ayrıntılar: [dataset/README.md](dataset/README.md) |
| [`VERI_NOTLARI.md`](VERI_NOTLARI.md) | Veri kesintileri ve temiz dönem tespitleri |
| [`docs/`](docs/) | Tasarım ve uygulama planları |
| [`legacy/`](legacy/) | Eski kod (CoinMarketCap + LSTM); değiştirilmez |
