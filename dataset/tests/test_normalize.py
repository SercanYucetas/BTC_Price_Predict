import numpy as np
import pytest

from candleset.columns import CLOSE, OPEN, PRICES, TAKER, VOLUME
from candleset.normalize import NORMALIZERS, last_close, patch


def window(k: int = 4) -> np.ndarray:
    """K candles with simple known values: open, high, low, close, volume, taker_buy."""
    rows = [
        # open  high  low  close  vol  taker_buy
        [100, 110, 90, 105, 10, 4],
        [105, 120, 100, 110, 20, 15],
        [110, 115, 95, 100, 30, 0],
        [100, 130, 99, 125, 40, 40],
        [125, 126, 120, 121, 0, 0],
        [121, 140, 121, 140, 50, 25],
        [140, 141, 130, 135, 60, 30],
        [135, 150, 134, 150, 70, 35],
    ]
    return np.array(rows[:k], dtype=np.float32)


def test_registry_has_both_methods():
    assert set(NORMALIZERS) == {"last_close", "patch"}


def test_last_close_prices_are_log_ratio_to_last_close():
    w = window(4)
    x = last_close(w, patch=2)["x"]
    expected = np.log(w[:, PRICES].astype(np.float64) / 125.0)
    np.testing.assert_allclose(x[:, PRICES], expected, rtol=1e-6)
    assert x[-1, CLOSE] == 0.0
    assert x.dtype == np.float32
    assert x.shape == (4, 6)


def test_last_close_volume_relative_to_window_mean():
    w = window(4)
    x = last_close(w, patch=2)["x"]
    # mean volume = (10 + 20 + 30 + 40) / 4 = 25
    np.testing.assert_allclose(x[:, VOLUME], np.log1p(np.array([10, 20, 30, 40]) / 25), rtol=1e-6)


def test_taker_ratio_and_zero_volume_is_neutral():
    w = window(5)  # 5th candle has volume 0
    x = last_close(w, patch=1)["x"]
    np.testing.assert_allclose(x[:, TAKER], [0.4, 0.75, 0.0, 1.0, 0.5], rtol=1e-6)
    assert np.isfinite(x).all()


def test_all_zero_volume_window_gives_finite_values():
    w = window(4)
    w[:, VOLUME] = 0
    w[:, 5] = 0
    for name, fn in NORMALIZERS.items():
        out = fn(w, patch=2)
        for arr in out.values():
            assert np.isfinite(arr).all(), name
    x = last_close(w, patch=2)["x"]
    assert (x[:, VOLUME] == 0).all()
    assert (x[:, TAKER] == 0.5).all()


def test_patch_shapes_and_each_patch_starts_at_zero():
    w = window(8)
    out = patch(w, patch=4)
    x, links = out["x"], out["links"]
    assert x.shape == (2, 4, 6)
    assert links.shape == (2, 2)
    assert (x[:, 0, OPEN] == 0).all()
    # second patch starts at open 125
    np.testing.assert_allclose(x[1, :, CLOSE], np.log(np.array([121, 140, 135, 150]) / 125), rtol=1e-6)


def test_patch_links_place_each_patch_relative_to_last_close():
    w = window(8)
    links = patch(w, patch=4)["links"]
    np.testing.assert_allclose(links[:, 0], np.log(np.array([100, 125]) / 150), rtol=1e-6)
    # patch volume means: (10+20+30+40)/4 = 25, (0+50+60+70)/4 = 45; window mean = 35
    np.testing.assert_allclose(links[:, 1], np.log1p(np.array([25, 45]) / 35), rtol=1e-6)


def test_patch_plus_link_equals_last_close_prices():
    """Both methods carry the same price information, arranged differently."""
    w = window(8)
    p = patch(w, patch=4)
    rebuilt = p["x"][..., PRICES] + p["links"][:, None, 0:1]
    flat = last_close(w, patch=4)["x"][:, PRICES]
    np.testing.assert_allclose(rebuilt.reshape(8, 4), flat, atol=1e-6)


def test_batch_dimension_is_supported():
    w = np.stack([window(8), window(8) * 2])
    w[1, :, 5] = w[0, :, 5] * 2  # keep taker ratio identical
    for fn in NORMALIZERS.values():
        out = fn(w, patch=4)
        for arr in out.values():
            assert arr.shape[0] == 2
            # prices doubled → ratios unchanged: scale-free
            np.testing.assert_allclose(arr[0], arr[1], atol=1e-6)


def test_patch_rejects_k_not_multiple_of_patch():
    with pytest.raises(ValueError, match="multiple"):
        patch(window(8), patch=3)
