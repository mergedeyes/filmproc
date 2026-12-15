"""Spectral sampling, colour matching functions and colour-space conversion.

Every spectrum in the program shares one wavelength grid: 400-720 nm in 10 nm steps. That is
coarse for colorimetry, but every curve used here (layer sensitivities, dyes, filters, lamps) is
smooth on that scale, and it keeps the per-pixel spectral maths in the printing stage affordable.
"""

from __future__ import annotations

from functools import cache

import numpy as np
from scipy.optimize import lsq_linear

WAVELENGTHS = np.arange(400.0, 721.0, 10.0)
STEP_NM = 10.0

# (amplitude, peak in nm, width below the peak, width above the peak), widths as Gaussian sigma.
Lobe = tuple[float, float, float, float]

SRGB_TO_XYZ = np.array(
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)
XYZ_TO_SRGB = np.linalg.inv(SRGB_TO_XYZ)
D65_WHITE = SRGB_TO_XYZ.sum(axis=1)

_BRADFORD = np.array(
    [
        [0.8951, 0.2664, -0.1614],
        [-0.7502, 1.7135, 0.0367],
        [0.0389, -0.0685, 1.0296],
    ]
)


def _frozen(array: np.ndarray) -> np.ndarray:
    # Cached arrays are shared between callers, so make accidental in-place edits fail loudly.
    array.setflags(write=False)
    return array


def lobe(peak: float, width_short: float, width_long: float | None = None) -> np.ndarray:
    """An asymmetric Gaussian on the wavelength grid with value 1.0 at its peak."""
    if width_long is None:
        width_long = width_short
    width = np.where(WAVELENGTHS < peak, width_short, width_long)
    return np.exp(-0.5 * ((WAVELENGTHS - peak) / width) ** 2)


def spectrum(lobes: tuple[Lobe, ...]) -> np.ndarray:
    """Sum of lobes, the compact way film and paper curves are written down in this program."""
    out = np.zeros_like(WAVELENGTHS)
    for amplitude, peak, width_short, width_long in lobes:
        out += amplitude * lobe(peak, width_short, width_long)
    return out


def edge(cut_nm: float, softness_nm: float = 8.0, rising: bool = True) -> np.ndarray:
    """Smooth step from 0 to 1 at cut_nm (or 1 to 0 when not rising), for filters."""
    x = (WAVELENGTHS - cut_nm) / softness_nm
    step = 1.0 / (1.0 + np.exp(-x))
    return step if rising else 1.0 - step


@cache
def cie_cmf() -> np.ndarray:
    """CIE 1931 2-degree colour matching functions, shape (3, N).

    Uses the multi-lobe analytic fit by Wyman, Sloan and Shirley (JCGT 2013), which is within
    a few percent of the tabulated functions and avoids shipping a data table.
    """
    x = (
        1.056 * lobe(599.8, 37.9, 31.0)
        + 0.362 * lobe(442.0, 16.0, 26.7)
        - 0.065 * lobe(501.1, 20.4, 26.2)
    )
    y = 0.821 * lobe(568.8, 46.9, 40.5) + 0.286 * lobe(530.9, 16.3, 31.1)
    z = 1.217 * lobe(437.0, 11.8, 36.0) + 0.681 * lobe(459.0, 26.0, 13.8)
    return _frozen(np.stack([x, y, z]))


@cache
def blackbody(kelvin: float) -> np.ndarray:
    """Planck radiator spectrum, normalised to 1.0 at 560 nm."""
    lam = WAVELENGTHS * 1e-9
    radiance = lam**-5 / np.expm1(1.4388e-2 / (lam * kelvin))
    return _frozen(radiance / radiance[np.argmin(np.abs(WAVELENGTHS - 560.0))])


def adaptation(src_white: np.ndarray, dst_white: np.ndarray) -> np.ndarray:
    """Bradford chromatic adaptation matrix taking colours seen under src_white to dst_white."""
    src = _BRADFORD @ src_white
    dst = _BRADFORD @ dst_white
    return np.linalg.inv(_BRADFORD) @ np.diag(dst / src) @ _BRADFORD


@cache
def spectral_to_rgb(kelvin: float) -> np.ndarray:
    """Matrix (3, N) from a reflectance or transmittance spectrum to linear sRGB.

    The spectrum is lit by a blackbody of the given temperature and seen by an observer
    adapted to that light, so a flat spectrum of 1.0 maps exactly to RGB (1, 1, 1).
    """
    k = cie_cmf() * blackbody(kelvin) * STEP_NM
    white = k.sum(axis=1)
    k = k / white[1]
    white = white / white[1]
    return _frozen(XYZ_TO_SRGB @ adaptation(white, D65_WHITE) @ k)


@cache
def rgb_basis(kelvin: float = 6500.0) -> np.ndarray:
    """Three smooth reflectance spectra (3, N) that reproduce the sRGB primaries.

    Film responds to spectra, but input photos only carry RGB. Every pixel is turned into the
    spectrum r*B_r + g*B_g + b*B_b. The basis spectra are smooth, stay within [0, 1] and add up
    to a flat white, so neutral greys stay spectrally flat (the idea behind Mallett and Yuksel's
    "spectral primary decomposition"). They are found once by bounded least squares.
    """
    p = spectral_to_rgb(kelvin)
    n = WAVELENGTHS.size
    eye = np.eye(n)
    diff = np.diff(eye, axis=0)
    zero_d = np.zeros_like(diff)
    zero_p = np.zeros_like(p)
    smooth = np.block(
        [[diff, zero_d, zero_d], [zero_d, diff, zero_d], [zero_d, zero_d, diff]]
    )
    sums = np.hstack([eye, eye, eye])
    colour = np.block([[p, zero_p, zero_p], [zero_p, p, zero_p], [zero_p, zero_p, p]])
    weight = 1e3
    a = np.vstack([smooth, weight * sums, weight * colour])
    b = np.concatenate(
        [np.zeros(smooth.shape[0]), weight * np.ones(n), weight * np.eye(3).ravel()]
    )
    result = lsq_linear(a, b, bounds=(0.0, 1.0), method="bvls")
    return _frozen(result.x.reshape(3, n))
