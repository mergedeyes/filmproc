"""Exposing the film: from an input photo to a latent image.

The photo stands in for the scene. Each pixel is turned into a spectrum, filtered by an
optional camera filter, and integrated against each layer's spectral sensitivity. The layer
exposures are then blurred by light scattering in the emulsion and receive halation from the
film base before they are stored as the latent image.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np

from . import __version__
from .filmfile import LatentImage
from .images import srgb_to_linear
from .optics import halation, scatter
from .parallel import per_pixel
from .spectral import blackbody, edge, lobe, rgb_basis, spectrum
from .stocks import FilmStock, get_format, get_stock

MID_GREY = 0.18

# The input photo is assumed to be white balanced for daylight, and daylight film is
# balanced for daylight, so a neutral grey exposes all layers equally.
SCENE_KELVIN = 6500.0

# Transmission of classic black-and-white contrast filters.
CAMERA_FILTERS: dict[str, tuple[str, np.ndarray]] = {
    "yellow": ("Yellow: darker blue sky, natural tones", 0.02 + 0.98 * edge(495.0, 10.0)),
    "orange": ("Orange: dramatic sky, smoother skin", 0.02 + 0.98 * edge(550.0, 10.0)),
    "red": ("Red: near-black sky, strong contrast", 0.01 + 0.99 * edge(595.0, 9.0)),
    "green": ("Green: lighter foliage, darker skin and reds",
              0.04 + 0.86 * lobe(530.0, 38.0, 45.0) + 0.10 * edge(690.0, 12.0)),
}


@dataclass
class ExposureSettings:
    stock: str = "color-400"
    film_format: str = "35mm"
    # Exposure compensation in stops on top of the metered exposure.
    ev: float = 0.0
    # Exposure index the film is rated at; None means the box speed.
    ei: float | None = None
    camera_filter: str | None = None
    # How many stops brighter than white the brightest input pixels are taken to be. Input
    # photos clip at white, film does not; without some headroom, lamps and the sun would
    # not glow or halate.
    headroom: float = 1.5
    # Mid-tone contrast the input photo was rendered with, relative to the scene. Camera
    # JPEGs and edited photos carry a tone curve that adds about 1.3x contrast; it is undone
    # so that the film and paper, which add their own, do not double it. Use 1.0 for
    # scene-linear input.
    input_contrast: float = 1.3
    seed: int | None = None


def exposure_matrix(stock: FilmStock, camera_filter: str | None = None) -> np.ndarray:
    """Matrix (layers, 3) from linear sRGB to relative layer exposure.

    Normalised so that a neutral grey gives the same exposure in every layer, also with a
    filter on the lens: that stands for a light meter that reads through the filter.
    """
    basis = rgb_basis(SCENE_KELVIN)
    light = blackbody(SCENE_KELVIN).copy()
    if camera_filter is not None:
        try:
            light *= CAMERA_FILTERS[camera_filter][1]
        except KeyError:
            raise KeyError(f"unknown camera filter {camera_filter!r}; choose one of "
                           f"{', '.join(CAMERA_FILTERS)}") from None
    rows = []
    for layer in stock.layers:
        weight = light * spectrum(layer.sensitivity)
        rows.append(basis @ weight / weight.sum())
    return np.array(rows, dtype=np.float32)


def expand_highlights(srgb: np.ndarray, linear: np.ndarray, stops: float) -> np.ndarray:
    """Give near-white pixels up to `stops` of extra brightness, keeping their hue."""
    if stops <= 0.0:
        return linear

    def expand(srgb_rows: np.ndarray, linear_rows: np.ndarray) -> np.ndarray:
        t = np.clip((srgb_rows.max(axis=2) - 0.85) / 0.15, 0.0, 1.0)
        gain = np.exp2(np.float32(stops) * t * t)
        return linear_rows * gain[..., None]

    return per_pixel(expand, srgb, linear)


def to_scene(linear: np.ndarray, contrast: float) -> np.ndarray:
    """Undo a display rendering's extra contrast around mid grey (a power law in linear light)."""
    if contrast == 1.0:
        return linear

    def flatten(rows: np.ndarray) -> np.ndarray:
        return (np.float32(MID_GREY) * np.power(rows / np.float32(MID_GREY),
                                                np.float32(1.0 / contrast))).astype(np.float32)

    return per_pixel(flatten, linear)


def pixel_pitch_um(film_format: str, shape: tuple[int, int]) -> float:
    """Size of one image pixel on the film, with the long image edge filling the frame."""
    fmt = get_format(film_format)
    return fmt.width_mm * 1000.0 / max(shape)


def metered_ev(stock: FilmStock, ei: float | None) -> float:
    """Exposure change caused by rating the film at a different exposure index."""
    return float(np.log2(stock.iso / (ei or stock.iso)))


def expose(image_srgb: np.ndarray, settings: ExposureSettings) -> LatentImage:
    stock = get_stock(settings.stock)
    pitch = pixel_pitch_um(settings.film_format, image_srgb.shape[:2])
    linear = expand_highlights(image_srgb, srgb_to_linear(image_srgb), settings.headroom)
    linear = to_scene(linear, settings.input_contrast)
    shift = metered_ev(stock, settings.ei) + settings.ev
    rgb = linear * np.float32(2.0**shift)

    matrix = exposure_matrix(stock, settings.camera_filter)

    def expose_layer(i: int) -> np.ndarray:
        layer = stock.layers[i]
        h = np.tensordot(rgb, matrix[i], axes=([2], [0])).astype(np.float32)
        h = scatter(h, pitch, layer.scatter_um, layer.scatter_tail_um, layer.scatter_tail)
        h = halation(h, pitch, stock.base_um, layer.halation)
        return np.log10(np.maximum(h, 1e-7))

    # The layers do not depend on each other, so colour film exposes its three at once.
    with ThreadPoolExecutor(max_workers=len(stock.layers)) as pool:
        layers = list(pool.map(expose_layer, range(len(stock.layers))))

    seed = settings.seed
    if seed is None:
        seed = int(np.random.SeedSequence().entropy % 2**31)
    meta = {
        "stock": stock.key,
        "film_format": settings.film_format,
        "pitch_um": pitch,
        "ev": settings.ev,
        "ei": settings.ei or stock.iso,
        "camera_filter": settings.camera_filter,
        "headroom": settings.headroom,
        "input_contrast": settings.input_contrast,
        "seed": seed,
        "height": image_srgb.shape[0],
        "width": image_srgb.shape[1],
        "program_version": __version__,
    }
    return LatentImage(np.stack(layers), meta)
