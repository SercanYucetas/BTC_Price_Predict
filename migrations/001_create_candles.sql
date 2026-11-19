CREATE TABLE candles (
    symbol                 TEXT        NOT NULL,   -- e.g. 'BTCUSDT'
    interval               TEXT        NOT NULL,   -- '1h' | '4h' | '1d'
    open_time              TIMESTAMPTZ NOT NULL,
    close_time             TIMESTAMPTZ NOT NULL,
    open                   NUMERIC     NOT NULL,
    high                   NUMERIC     NOT NULL,
    low                    NUMERIC     NOT NULL,
    close                  NUMERIC     NOT NULL,
    volume                 NUMERIC     NOT NULL,   -- base asset
    quote_volume           NUMERIC     NOT NULL,
    trade_count            INTEGER     NOT NULL,
    taker_buy_base_volume  NUMERIC     NOT NULL,
    taker_buy_quote_volume NUMERIC     NOT NULL,
    ingested_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, interval, open_time)
);
