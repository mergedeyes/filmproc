import numpy as np
from scipy.ndimage import gaussian_filter

from film_processor.images import linear_to_srgb
from film_processor.parallel import MIN_VALUES, per_pixel
from film_processor.printing import _blur


def _big(shape, seed=0):
    assert np.prod(shape) >= MIN_VALUES
    return np.random.default_rng(seed).random(shape, dtype=np.float32)


def test_per_pixel_matches_one_piece_along_any_axis():
    # Odd sizes, so the blocks do not divide the rows evenly.
    image = _big((701, 389, 3))
    np.testing.assert_array_equal(per_pixel(np.sqrt, image), np.sqrt(image))
    layers = _big((3, 389, 701), seed=1)
    scale = np.array([0.5, 1.0, 2.0])[:, None, None]
    np.testing.assert_array_equal(per_pixel(lambda x: np.exp(scale * x), layers, axis=-2),
                                  np.exp(scale * layers))


def test_per_pixel_cuts_every_array_the_same_way():
    a, b = _big((701, 389, 3)), _big((701, 389, 3), seed=1)
    np.testing.assert_array_equal(per_pixel(np.power, a, b), np.power(a, b))


def test_small_inputs_are_done_in_one_piece():
    assert linear_to_srgb(np.float32(0.18)).shape == ()
    ramp = np.linspace(0.0, 1.0, 50, dtype=np.float32)
    np.testing.assert_array_equal(per_pixel(np.sqrt, ramp), np.sqrt(ramp))


def test_print_blur_matches_scipy_for_every_layer():
    layers = _big((3, 389, 701))
    expected = gaussian_filter(layers, 1.7, mode="nearest", truncate=3.0, axes=(1, 2))
    np.testing.assert_array_equal(_blur(layers, 1.7 * 6.0, 6.0), expected)
