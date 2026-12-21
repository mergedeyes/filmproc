"""Light inside the film: scattering in the emulsion and halation from the film base.

Also holds the resampling helpers used to run slowly varying fields at a coarser resolution,
and a Gaussian blur that runs on all cores.
"""

from __future__ import annotations

import os
from concurrent.futures import Executor
from functools import lru_cache

import numpy as np
from scipy.ndimage import gaussian_filter, gaussian_filter1d, zoom
from scipy.signal import fftconvolve


def parallel_blur(image: np.ndarray, sigma: float, pool: Executor, mode: str = "nearest",
                  truncate: float = 3.0) -> np.ndarray:
    """gaussian_filter(image, sigma, mode=mode, truncate=truncate) of a 2-D image, on all cores.

    SciPy blurs down the columns first, then along the rows, and releases the GIL while it
    does. Each column, and then each row, is filtered on its own, so both passes can be split
    into blocks and the result is exactly the same as SciPy's.
    """
    h, w = image.shape
    parts = os.cpu_count() or 1
    down = np.empty_like(image)
    out = np.empty_like(image)

    def columns(cols: slice) -> None:
        down[:, cols] = gaussian_filter1d(image[:, cols], sigma, axis=0, mode=mode,
                                          truncate=truncate)

    def rows(rs: slice) -> None:
        out[rs] = gaussian_filter1d(down[rs], sigma, axis=1, mode=mode, truncate=truncate)

    per_col, per_row = -(-w // parts), -(-h // parts)
    list(pool.map(columns, [slice(c, c + per_col) for c in range(0, w, per_col)]))
    list(pool.map(rows, [slice(r, r + per_row) for r in range(0, h, per_row)]))
    return out


def block_mean(image: np.ndarray, factor: int) -> np.ndarray:
    """Average non-overlapping factor x factor blocks over the last two axes (edges padded)."""
    if factor <= 1:
        return image
    h, w = image.shape[-2:]
    ph, pw = -h % factor, -w % factor
    if ph or pw:
        pad = [(0, 0)] * (image.ndim - 2) + [(0, ph), (0, pw)]
        image = np.pad(image, pad, mode="edge")
    shape = image.shape[:-2] + (image.shape[-2] // factor, factor, image.shape[-1] // factor,
                                factor)
    return image.reshape(shape).mean(axis=(-3, -1), dtype=np.float32)


def upsample(image: np.ndarray, factor: int, shape: tuple[int, int]) -> np.ndarray:
    """Bilinear upsampling that undoes block_mean's geometry, cropped to shape."""
    if factor <= 1:
        return image
    out = zoom(image, factor, order=1, mode="nearest", grid_mode=True)
    return np.ascontiguousarray(out[: shape[0], : shape[1]], dtype=np.float32)


def scatter(exposure: np.ndarray, pitch_um: float, core_um: float, tail_um: float,
            tail_weight: float) -> np.ndarray:
    """Blur by light scattering in the emulsion: a sharp core plus a wide, weak tail.

    Silver halide crystals scatter light strongly, so the image formed deep in the emulsion is
    softer than at the surface. Real film point spread functions are peaked with long tails,
    which a narrow and a wide Gaussian approximate well.
    """
    core = core_um / pitch_um
    out = gaussian_filter(exposure, core, mode="nearest", truncate=3.0) if core > 0.25 \
        else exposure
    tail = tail_um / pitch_um
    if tail_weight > 0.0 and tail > 0.25:
        out = (1.0 - tail_weight) * out + tail_weight * gaussian_filter(
            exposure, tail, mode="nearest", truncate=3.0)
    return out.astype(np.float32)


def _fresnel_reflectance(theta: np.ndarray, n: float) -> np.ndarray:
    """Unpolarised reflectance at the back of the base (glass-like, index n, to air)."""
    sin_t = n * np.sin(theta)
    total = sin_t >= 1.0
    cos_i = np.cos(theta)
    cos_t = np.sqrt(np.clip(1.0 - sin_t**2, 0.0, 1.0))
    rs = ((n * cos_i - cos_t) / (n * cos_i + cos_t)) ** 2
    rp = ((n * cos_t - cos_i) / (n * cos_t + cos_i)) ** 2
    return np.where(total, 1.0, 0.5 * (rs + rp))


@lru_cache(maxsize=16)
def halation_profile(base_um: float, n: float = 1.5, absorption_per_mm: float = 0.2
                     ) -> tuple[np.ndarray, np.ndarray]:
    """Radial profile of light that comes back to the emulsion after reflecting off the base.

    Light scattered by the emulsion enters the base at all angles. Beyond the critical angle
    (about 42 degrees for n = 1.5) it is totally reflected at the back surface and lands
    2 * thickness * tan(angle) away. That is why halation forms a ring with a sharp inner
    edge around bright points. Returns radii (µm) and energy per unit area, normalised to 1.
    """
    theta = np.linspace(0.0, np.radians(80.0), 4000)
    radius = 2.0 * base_um * np.tan(theta)
    path_mm = 2.0 * base_um / np.cos(theta) / 1000.0
    weight = (np.cos(theta) * np.sin(theta) * _fresnel_reflectance(theta, n)
              * np.exp(-absorption_per_mm * path_mm))
    edges = np.linspace(0.0, 6.0 * base_um, 241)
    energy, _ = np.histogram(radius, bins=edges, weights=weight)
    centres = 0.5 * (edges[1:] + edges[:-1])
    annulus = np.pi * (edges[1:] ** 2 - edges[:-1] ** 2)
    density = energy / annulus
    density /= np.sum(density * annulus)
    return centres, density


def halation_kernel(base_um: float, pitch_um: float) -> np.ndarray:
    centres, density = halation_profile(round(base_um, 1))
    r_max = centres[-1]
    half = int(np.ceil(r_max / pitch_um))
    y, x = np.mgrid[-half : half + 1, -half : half + 1] * pitch_um
    kernel = np.interp(np.hypot(x, y), centres, density, right=0.0)
    return (kernel / kernel.sum()).astype(np.float32)


def halation(exposure: np.ndarray, pitch_um: float, base_um: float, strength: float
             ) -> np.ndarray:
    """Add light reflected back from the film base (works on a single layer's exposure)."""
    if strength <= 0.0:
        return exposure
    # The ring is hundreds of micrometres wide, so it can be computed on a coarse grid.
    ring_px = 1.79 * base_um / pitch_um
    factor = max(1, int(ring_px // 10))
    small = block_mean(exposure, factor)
    kernel = halation_kernel(base_um, pitch_um * factor)
    glow = fftconvolve(np.pad(small, kernel.shape[0] // 2, mode="edge"), kernel, mode="valid")
    glow = upsample(glow.astype(np.float32), factor, exposure.shape)
    return (exposure + strength * glow).astype(np.float32)
