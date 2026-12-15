import numpy as np
import pytest

from film_processor import filmfile
from film_processor.development import DevelopSettings, develop
from film_processor.exposure import ExposureSettings, expose
from film_processor.images import linear_to_srgb
from film_processor.printing import PrintSettings, print_negative

# sRGB value of an 18 % grey card.
GREY = float(linear_to_srgb(np.float32(0.18)))


def _grey_frame(stock, **settings):
    image = np.full((60, 90, 3), GREY, dtype=np.float32)
    latent = expose(image, ExposureSettings(stock=stock, seed=5, **settings))
    return develop(latent, DevelopSettings())


@pytest.mark.parametrize("stock", ["color-100", "color-400", "bw-400"])
@pytest.mark.parametrize("method", ["print", "scan"])
def test_metered_grey_card_comes_out_neutral_mid_grey(stock, method):
    neg = _grey_frame(stock)
    positive = print_negative(neg, PrintSettings(method=method))
    mean = positive[10:-10, 10:-10].reshape(-1, 3).mean(axis=0)
    assert np.abs(mean - GREY).max() < 0.04
    assert mean.max() - mean.min() < 0.015


def test_exposure_compensation_reaches_the_print():
    info_dark, info_bright = {}, {}
    dark = print_negative(_grey_frame("bw-400", ev=-1.0), PrintSettings(timing="metered"),
                          info_dark)
    bright = print_negative(_grey_frame("bw-400", ev=1.0), PrintSettings(timing="metered"),
                            info_bright)
    # Metered printing keeps the paper time fixed, so exposure changes show in the print.
    assert dark.mean() < GREY - 0.05 < GREY + 0.05 < bright.mean()


def test_colour_negative_has_an_orange_mask():
    neg = _grey_frame("color-400")
    from film_processor.printing import view_negative

    rgb = view_negative(neg).reshape(-1, 3).mean(axis=0)
    assert rgb[0] > rgb[1] > rgb[2]


def test_halation_is_strongest_in_the_red_layer():
    # Light reaching the film base is mostly red: the blue and green layers above, and the
    # yellow filter, absorb the rest. The glow around a bright spot is therefore red.
    image = np.zeros((200, 2000, 3), dtype=np.float32)
    image[95:105, 995:1005] = 1.0
    latent = expose(image, ExposureSettings(stock="color-800-halation", seed=1))
    light = np.power(10.0, latent.log_exposure.astype(np.float64))
    background = light[:, :20, :20].mean(axis=(1, 2))
    ring = light[:, 100, 1012:1018].mean(axis=1) - background
    assert ring[2] > 2.0 * ring[1] > 0.0
    assert ring[1] > ring[0]


def test_film_files_round_trip(tmp_path):
    neg = _grey_frame("bw-400")
    path = tmp_path / "frame.neg.npz"
    filmfile.save(path, neg)
    loaded = filmfile.load(path)
    assert isinstance(loaded, filmfile.Negative)
    assert loaded.meta == neg.meta
    np.testing.assert_allclose(loaded.density, neg.density, atol=2e-3)
