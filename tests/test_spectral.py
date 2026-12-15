import numpy as np

from film_processor.spectral import WAVELENGTHS, rgb_basis, spectral_to_rgb


def test_flat_spectrum_is_white_under_any_light():
    for kelvin in (3200.0, 5000.0, 6500.0):
        rgb = spectral_to_rgb(kelvin) @ np.ones(WAVELENGTHS.size)
        np.testing.assert_allclose(rgb, 1.0, atol=1e-6)


def test_rgb_basis_reproduces_primaries():
    basis = rgb_basis(6500.0)
    np.testing.assert_allclose(spectral_to_rgb(6500.0) @ basis.T, np.eye(3), atol=1e-3)


def test_rgb_basis_is_physical_and_adds_up_to_white():
    basis = rgb_basis(6500.0)
    assert basis.min() >= -1e-12
    assert basis.max() <= 1.0 + 1e-12
    np.testing.assert_allclose(basis.sum(axis=0), 1.0, atol=1e-5)
