"""Column order of the raw candle arrays and of the model input channels.

Single source for both: source.py reads the database columns in RAW_COLUMNS
order, normalize.py turns them into CHANNELS (same order, last one replaced
by the taker buy ratio).
"""

RAW_COLUMNS: tuple[str, ...] = (
    "open", "high", "low", "close", "volume", "taker_buy_base_volume",
)
CHANNELS: tuple[str, ...] = ("open", "high", "low", "close", "volume", "taker")

OPEN, HIGH, LOW, CLOSE, VOLUME, TAKER = range(len(CHANNELS))
PRICES = slice(OPEN, CLOSE + 1)  # open, high, low, close
