"""Normalization strategies: raw candle windows → scale-free model inputs.

Every strategy has the same signature:

    fn(window, patch) -> dict[str, np.ndarray]

`window` has shape (..., K, 6) in RAW_COLUMNS order; leading dimensions (the
batch) are kept. `patch` is the patch length from the config (ignored by
strategies that do not split the window).

No strategy computes indicators. They only rewrite prices relative to a
reference price and volumes relative to a mean, so the absolute price level
never reaches the model and the raw prices can be recovered from the
reference.
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np

from candleset.columns import CLOSE, OPEN, PRICES, TAKER, VOLUME

Normalizer = Callable[[np.ndarray, int], dict[str, np.ndarray]]

NEUTRAL_TAKER = 0.5  # taker buy ratio when nothing traded: neither side aggressive


def _ratio_log1p(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    """log1p(num / den), and 0 where den == 0 (no volume to compare against)."""
    out = np.zeros(np.broadcast_shapes(num.shape, den.shape), dtype=np.float64)
    np.divide(num, den, out=out, where=den > 0)
    return np.log1p(out)


def _taker_ratio(volume: np.ndarray, taker_buy: np.ndarray) -> np.ndarray:
    """Share of volume bought by takers (0..1); NEUTRAL_TAKER for zero volume."""
    out = np.full(volume.shape, NEUTRAL_TAKER, dtype=np.float64)
    np.divide(taker_buy, volume, out=out, where=volume > 0)
    return out


def _channels(w: np.ndarray, ref_price: np.ndarray, vol_mean: np.ndarray) -> np.ndarray:
    """Build the 6 channels for candles in `w` (..., n, 6).

    ref_price and vol_mean have shape (..., 1) and broadcast over the candles.
    """
    out = np.empty(w.shape, dtype=np.float64)
    out[..., PRICES] = np.log(w[..., PRICES] / ref_price[..., None])
    out[..., VOLUME] = _ratio_log1p(w[..., VOLUME], vol_mean)
    out[..., TAKER] = _taker_ratio(w[..., VOLUME], w[..., TAKER])
    return out


def last_close(window: np.ndarray, patch: int) -> dict[str, np.ndarray]:
    """Everything relative to the last candle's close (the price at decision time).

    price: ln(p / C_last)      → last close is 0
    volume: log1p(V / mean V over the window)
    Output x: (..., K, 6)
    """
    w = window.astype(np.float64)
    c_last = w[..., -1:, CLOSE]                       # (..., 1)
    vol_mean = w[..., VOLUME].mean(axis=-1, keepdims=True)
    return {"x": _channels(w, c_last, vol_mean).astype(np.float32)}


def patch(window: np.ndarray, patch: int) -> dict[str, np.ndarray]:
    """Window split into K/patch patches, each normalized on its own, then linked.

    inside patch k: price ln(p / O_k)  (O_k = open of the patch's first candle → 0)
                    volume log1p(V / mean V of the patch)
    links[k]: [ln(O_k / C_last), log1p(mean V of patch / mean V of window)]
    Output x: (..., K/patch, patch, 6), links: (..., K/patch, 2)

    x price channels + links[..., 0] equals last_close's price channels.
    """
    k = window.shape[-2]
    if patch <= 0 or k % patch:
        raise ValueError(f"window length {k} must be a multiple of patch {patch}")
    w = window.astype(np.float64)
    c_last = w[..., -1, CLOSE]                                    # (...,)
    p = w.reshape(*w.shape[:-2], k // patch, patch, w.shape[-1])  # (..., n, P, 6)

    o_first = p[..., 0, OPEN]                                     # (..., n)
    patch_vol = p[..., VOLUME].mean(axis=-1)                      # (..., n)
    window_vol = w[..., VOLUME].mean(axis=-1)                     # (...,)

    x = _channels(p, o_first[..., None], patch_vol[..., None])
    links = np.stack(
        [
            np.log(o_first / c_last[..., None]),
            _ratio_log1p(patch_vol, window_vol[..., None]),
        ],
        axis=-1,
    )
    return {"x": x.astype(np.float32), "links": links.astype(np.float32)}


NORMALIZERS: dict[str, Normalizer] = {
    "last_close": last_close,
    "patch": patch,
}
