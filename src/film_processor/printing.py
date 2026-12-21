"""Looking at, printing and scanning the developed negative.

* view_negative shows the negative on a light table. Colour negatives carry an orange mask:
  the unused couplers in the magenta and cyan layers are themselves coloured, and as dye
  forms the coupler colour disappears in step with the dye's own unwanted absorption, so it
  is constant across the image and can be filtered out when printing.
* print_negative simulates an optical print. Enlarger light passes filters and the negative
  (spectrally), exposes paper whose layers have their own spectral sensitivities and
  characteristic curves, and the resulting paper dyes or silver are viewed under 5000 K light.
  The printer's exposure and filtration are found by printing a grey card shot on the same
  film and developed the same way, as a lab would.
* With method "scan" the negative is instead read by a scanner with narrow-band light and
  inverted digitally, channel by channel, then given a gentle paper-like tone curve.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.optimize import fsolve

from .emulsion import MID_GREY
from .filmfile import Negative
from .images import linear_to_srgb
from .optics import block_mean, parallel_blur
from .parallel import MIN_VALUES, per_pixel
from .spectral import WAVELENGTHS, blackbody, edge, spectral_to_rgb, spectrum
from .stocks import FilmStock, get_stock

LIGHT_TABLE_KELVIN = 5000.0
ENLARGER_KELVIN = 3200.0
VIEW_KELVIN = 5000.0
LOG2 = float(np.log10(2.0))

# Colour negative dyes (density at each wavelength per unit of peak density) and the colour
# of the matching unused couplers. The masks cancel most of the dyes' unwanted absorption.
FILM_DYES = {
    "yellow": ((1.0, 455.0, 30.0, 32.0),),
    "magenta": ((1.0, 550.0, 32.0, 30.0), (0.12, 435.0, 28.0, 25.0)),
    "cyan": ((1.0, 690.0, 60.0, 45.0), (0.10, 530.0, 40.0, 40.0), (0.06, 440.0, 35.0, 35.0)),
}
MASK_EFFICIENCY = 1.0
FILM_MASKS = {
    "yellow": (),
    "magenta": ((0.12, 435.0, 28.0, 25.0),),
    "cyan": ((0.10, 530.0, 40.0, 40.0), (0.06, 440.0, 35.0, 35.0)),
}
# Density of the clear film base itself, on top of the stock's own base density.
FILM_BASE = 0.03

# Colour paper: layers sensitive to blue, green and red light form yellow, magenta and cyan.
PAPER_SENSITIVITY = (
    ((1.0, 465.0, 18.0, 14.0),),
    ((1.0, 545.0, 16.0, 16.0),),
    ((1.0, 690.0, 16.0, 14.0),),
)
PAPER_DYES = (
    ((1.0, 440.0, 28.0, 32.0),),
    ((1.0, 545.0, 35.0, 32.0), (0.10, 440.0, 30.0, 30.0)),
    ((1.0, 655.0, 55.0, 50.0), (0.08, 540.0, 40.0, 40.0)),
)
# Relative speeds (log10) of the paper's blue, green and red layers. The slower red layer
# means a typical masked negative prints with about 50Y 40M, as in a real darkroom.
PAPER_SPEED = (1.1, 0.8, 0.0)
# Dye amount (printing density) at which film dyes are normalised, see film_spectra.
PRINTING_DENSITY_REF = 1.0
PAPER_WHITE = 0.90
PAPER_FLARE = 0.0015  # light reflected by the glossy surface before it reaches any dye
COLOUR_PAPER_DMAX = 2.4
COLOUR_PAPER_SLOPE = 2.6
# Enlarger dichroic filters as densities per unit of filtration.
FILTER_Y = edge(505.0, 8.0, rising=False)
FILTER_M = edge(495.0, 8.0) * edge(590.0, 8.0, rising=False)

# Paper curves are straight in the middle with a soft toe towards paper white and a shorter
# shoulder towards maximum black. Softness is in units of the curve's full rise.
TOE_SOFTNESS = 0.18
SHOULDER_SOFTNESS = 0.10
# Black-and-white paper. A grade is defined (ISO 6846) by the log exposure range the paper
# needs to go from just above paper white (density 0.04) to 90 % of its maximum density;
# these are the middle of each grade's range.
BW_PAPER_DMAX = 2.25
BW_GRADE_RANGE = {0: 1.55, 1: 1.30, 2: 1.10, 3: 0.90, 4: 0.72, 5: 0.57}
# Silver in condenser enlargers prints harder than its diffuse density suggests, because
# grains scatter light out of the collimated beam (the Callier effect).
CALLIER_Q = {"diffuser": 1.0, "condenser": 1.3}
PAPER_TONES = {
    # (paper white RGB reflectance, density multiplier per channel for the silver image)
    "neutral": ((0.90, 0.90, 0.90), (1.0, 1.0, 1.0)),
    "warm": ((0.90, 0.885, 0.85), (0.95, 1.0, 1.08)),
    "cool": ((0.885, 0.895, 0.91), (1.04, 1.0, 0.96)),
}

# Scanner channels: narrow-band LEDs.
SCAN_CHANNELS = ((1.0, 450.0, 12.0, 12.0), (1.0, 545.0, 12.0, 12.0), (1.0, 655.0, 12.0, 12.0))
SCAN_DMAX = 2.3
# Slope of the scan's tone curve against scene log exposure (the input contrast is undone
# at exposure, so this restores about the input's own contrast).
SCAN_SLOPE = 1.6
MID_GREY_DENSITY = float(-np.log10(MID_GREY))


@dataclass
class PrintSettings:
    method: str = "print"  # "print" or "scan"
    timing: str = "metered"  # "metered" (grey card) or "auto" (image average)
    brightness: float = 0.0  # stops; positive prints lighter (less paper exposure)
    filter_y: float = 0.0  # extra yellow filtration, CC units (0.01 density)
    filter_m: float = 0.0  # extra magenta filtration, CC units
    contrast: float = 1.0  # multiplies the paper or scan contrast
    grade: float = 2.0  # black-and-white paper grade, 0 (soft) to 5 (hard)
    enlarger: str = "diffuser"
    paper_tone: str = "neutral"
    blur_um: float = 2.5  # enlarger lens / scanner optics, measured at the film plane


# -- spectral helpers --------------------------------------------------------------------

def film_spectra(stock: FilmStock) -> tuple[np.ndarray, np.ndarray]:
    """Per-layer spectral density (layers, N) and the constant base-plus-mask density (N,).

    Dye amounts are in printing density: one unit of a dye is as dense as the matching paper
    layer sees it, under the enlarger lamp. Negative films are balanced this way, so that
    their three records print with equal contrast; normalising at the dyes' absorption peaks
    instead would print the yellow record too soft (the paper's blue layer sees the yellow
    dye off its peak), giving blue shadows and yellow highlights.
    """
    if stock.kind == "bw":
        return np.ones((1, WAVELENGTHS.size)), np.full(WAVELENGTHS.size,
                                                       stock.base_density + FILM_BASE)
    lamp = blackbody(ENLARGER_KELVIN)
    dyes, base = [], np.full(WAVELENGTHS.size, stock.base_density + FILM_BASE)
    for layer, paper in zip(stock.layers, PAPER_SENSITIVITY, strict=True):
        weight = lamp * spectrum(paper)
        dye = spectrum(FILM_DYES[layer.dye])
        # The paper integrates transmitted light over its band, so measure the density it
        # sees the same way: from the band-averaged transmittance at a reference amount.
        seen = -np.log10(np.sum(weight * 10.0 ** (-PRINTING_DENSITY_REF * dye)) / np.sum(weight))
        scale = PRINTING_DENSITY_REF / seen
        mask = MASK_EFFICIENCY * spectrum(FILM_MASKS[layer.dye]) * scale
        dyes.append(dye * scale - mask)
        base = base + stock.coupler_max * mask
    return np.array(dyes), base


def _parallel_rows(fn: Callable[[slice], None], rows: int, width: int) -> None:
    step = max(1, 400_000 // max(width, 1))
    slices = [slice(r, min(r + step, rows)) for r in range(0, rows, step)]
    with ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, len(slices))) as pool:
        list(pool.map(fn, slices))


def _through_film(density: np.ndarray, dyes: np.ndarray, base: np.ndarray,
                  weights: np.ndarray) -> np.ndarray:
    """Integrate light through the film: density (layers, h, w) -> (k, h, w) for weights (N, k)."""
    layers, h, w = density.shape
    out = np.empty((weights.shape[1], h, w), dtype=np.float32)
    dyes32 = dyes.astype(np.float32)
    base32 = (-np.log(10.0) * base).astype(np.float32)
    weights32 = weights.astype(np.float32)

    def work(rows: slice) -> None:
        d = density[:, rows].reshape(layers, -1).T  # (p, layers)
        spectral = np.exp(base32 - np.float32(np.log(10.0)) * (d @ dyes32))
        out[:, rows] = (spectral @ weights32).T.reshape(-1, rows.stop - rows.start, w)

    _parallel_rows(work, h, w)
    return out


def _render_reflectance(dyes_amount: np.ndarray, dye_spectra: np.ndarray, white: np.ndarray,
                        kelvin: float) -> np.ndarray:
    """Linear sRGB (h, w, 3) of a print: amounts (k, h, w), paper white normalised to 1."""
    to_rgb = spectral_to_rgb(kelvin)
    white_rgb = to_rgb @ (white * PAPER_WHITE + PAPER_FLARE)
    luminance = float(np.array([0.2126729, 0.7151522, 0.0721750]) @ white_rgb)
    k, h, w = dyes_amount.shape
    out = np.empty((h, w, 3), dtype=np.float32)
    spectra32 = dye_spectra.astype(np.float32)
    white32 = (white * PAPER_WHITE).astype(np.float32)
    rgb32 = (to_rgb.T / luminance).astype(np.float32)

    def work(rows: slice) -> None:
        c = dyes_amount[:, rows].reshape(k, -1).T
        refl = white32 * np.exp(-np.float32(np.log(10.0)) * (c @ spectra32)) + PAPER_FLARE
        out[rows] = (refl @ rgb32).reshape(rows.stop - rows.start, w, 3)

    _parallel_rows(work, h, w)
    return out


def _softplus(x: np.ndarray, width: float) -> np.ndarray:
    return width * np.logaddexp(0.0, x / width)


def _paper_curve(log_e: np.ndarray, slope: float | np.ndarray, dmax: float) -> np.ndarray:
    """Paper density at log exposure log_e: a straight line of the given slope through
    (0, dmax / 2) with a soft toe at paper white and a soft shoulder at maximum density."""
    slope = np.asarray(slope)

    def curve(rows: np.ndarray) -> np.ndarray:
        u = 0.5 + slope * rows / dmax
        return dmax * (_softplus(u, TOE_SOFTNESS) - _softplus(u - 1.0, SHOULDER_SOFTNESS))

    # The image rows are the second-to-last axis, for one layer (h, w) and several (k, h, w).
    return per_pixel(curve, np.asarray(log_e), axis=-2)


_CURVE_U = np.linspace(-3.0, 3.0, 6001)
_CURVE_D = _softplus(_CURVE_U, TOE_SOFTNESS) - _softplus(_CURVE_U - 1.0, SHOULDER_SOFTNESS)


def _paper_curve_inverse(density: np.ndarray, slope: float | np.ndarray, dmax: float
                         ) -> np.ndarray:
    u = np.interp(np.asarray(density) / dmax, _CURVE_D, _CURVE_U)
    return (u - 0.5) * dmax / np.asarray(slope)


# -- light table --------------------------------------------------------------------------

def view_negative(neg: Negative) -> np.ndarray:
    """The negative as seen on a 5000 K light table, sRGB-encoded (h, w, 3)."""
    stock = get_stock(neg.meta["stock"])
    if stock.kind == "bw":
        t = np.power(10.0, -(neg.density[0] + stock.base_density + FILM_BASE))
        rgb = t[..., None] * np.asarray(stock.base_tint, dtype=np.float32)
        return linear_to_srgb(rgb)
    dyes, base = film_spectra(stock)
    rgb = _through_film(neg.density, dyes, base, spectral_to_rgb(LIGHT_TABLE_KELVIN).T)
    return linear_to_srgb(np.moveaxis(rgb, 0, -1))


# -- colour print -------------------------------------------------------------------------

def _paper_weights(filter_y: float, filter_m: float) -> np.ndarray:
    """(N, 3) weights giving paper layer exposure from a film transmittance spectrum."""
    lamp = blackbody(ENLARGER_KELVIN)
    filters = np.power(10.0, -(filter_y * FILTER_Y + filter_m * FILTER_M))
    cols = []
    for lobes, speed in zip(PAPER_SENSITIVITY, PAPER_SPEED, strict=True):
        sens = spectrum(lobes)
        cols.append(10.0**speed * lamp * filters * sens / np.sum(lamp * sens))
    return np.array(cols).T


def _neutral_paper_dyes() -> np.ndarray:
    """Paper dye amounts that render as a neutral 18 % grey under the viewing light."""
    spectra = np.array([spectrum(d) for d in PAPER_DYES])
    to_rgb = spectral_to_rgb(VIEW_KELVIN)
    white = to_rgb @ np.full(WAVELENGTHS.size, PAPER_WHITE + PAPER_FLARE)

    def residual(c: np.ndarray) -> np.ndarray:
        refl = PAPER_WHITE * np.power(10.0, -(c @ spectra)) + PAPER_FLARE
        return np.log10(to_rgb @ refl / white) - np.log10(MID_GREY)

    return fsolve(residual, np.full(3, 0.75))


def _card_log_exposure(stock: FilmStock, card: np.ndarray, y: float, m: float) -> np.ndarray:
    """Paper log exposure (card patches, paper layers) at unit time; card is (layers, patches)."""
    dyes, base = film_spectra(stock)
    transmittance = np.power(10.0, -(card.T @ dyes + base))
    return np.log10(transmittance @ _paper_weights(y, m))


def _colour_paper_slopes(stock: FilmStock, card: np.ndarray, stops: list[float],
                         contrast: float) -> np.ndarray:
    """Contrast of the paper's blue, green and red layers, balanced for this film.

    Colour papers are made to print the films they are sold for with neutral greys from
    shadow to highlight. Here the balance is taken from the grey card patches one stop
    either side of mid grey: a record the paper sees with less contrast gets a steeper layer.
    """
    lo, hi = stops.index(-1.0), stops.index(1.0)
    log_e = _card_log_exposure(stock, card[:, [lo, hi]], 0.0, 0.0)
    slope = np.abs(log_e[1] - log_e[0])
    return COLOUR_PAPER_SLOPE * contrast * slope.mean() / slope


def _colour_timing(stock: FilmStock, card: np.ndarray, slopes: np.ndarray
                   ) -> tuple[float, float, float, np.ndarray]:
    """Exposure (log10), Y and M filtration that print the grey card as neutral mid grey.

    Also returns the paper log exposures (blue, green, red layer) that the card reaches.
    """
    target = _paper_curve_inverse(_neutral_paper_dyes(), slopes, COLOUR_PAPER_DMAX)

    def residual(x: np.ndarray) -> np.ndarray:
        log_t, y, m = x
        return log_t + _card_log_exposure(stock, card[:, None], y, m)[0] - target

    log_t, y, m = fsolve(residual, np.array([0.0, 0.5, 0.4]))
    return float(log_t), float(y), float(m), target


def _average_log(image: np.ndarray) -> float:
    """Mean of a log image, measured on a reduced copy the way a printer's sensor would."""
    return float(np.mean(block_mean(image, max(1, image.shape[-1] // 256))))


def _print_colour(neg: Negative, stock: FilmStock, settings: PrintSettings, info: dict
                  ) -> np.ndarray:
    stops = list(neg.meta["card_stops"])
    cards = np.asarray(neg.meta["card_density"])
    slopes = _colour_paper_slopes(stock, cards, stops, settings.contrast)
    log_t, y, m, target = _colour_timing(stock, cards[:, stops.index(0.0)], slopes)
    y += settings.filter_y / 100.0
    m += settings.filter_m / 100.0
    dyes, base = film_spectra(stock)
    exposure = _through_film(neg.density, dyes, base, _paper_weights(y, m))
    log_e = np.log10(np.maximum(exposure, 1e-12))
    if settings.timing == "auto":
        # A lab printer assumes the scene averages to grey and sets the exposure from the
        # green record. The colour stays as the grey card set it, because correcting colour
        # from the image itself fails on pictures dominated by one colour.
        log_t = float(target[1]) - _average_log(log_e[1])
    log_t -= settings.brightness * LOG2
    info.update(filter_y=round(100 * y), filter_m=round(100 * m), exposure_stops=log_t / LOG2)
    log_e += np.float32(log_t)
    exposure = _blur(np.power(10.0, log_e), settings.blur_um, neg.meta["pitch_um"])
    paper = _paper_curve(np.log10(np.maximum(exposure, 1e-12)), slopes[:, None, None],
                         COLOUR_PAPER_DMAX)
    spectra = np.array([spectrum(d) for d in PAPER_DYES])
    rgb = _render_reflectance(paper.astype(np.float32), spectra,
                              np.ones(WAVELENGTHS.size), VIEW_KELVIN)
    return linear_to_srgb(rgb)


# -- black-and-white print ----------------------------------------------------------------

def _grade_slope(grade: float) -> float:
    """Straight-line slope of black-and-white paper of a (possibly fractional) grade."""
    if not 0.0 <= grade <= 5.0:
        raise ValueError("paper grade must be between 0 and 5")
    grades = np.array(sorted(BW_GRADE_RANGE))
    ranges = np.array([BW_GRADE_RANGE[g] for g in grades])
    log_range = float(np.interp(grade, grades, ranges))
    # The curve's shape depends on slope only through its log exposure scale, so the ISO
    # range fixes the slope directly.
    u_low, u_high = np.interp([0.04 / BW_PAPER_DMAX, 0.9], _CURVE_D, _CURVE_U)
    return float((u_high - u_low) * BW_PAPER_DMAX / log_range)


def _print_bw(neg: Negative, stock: FilmStock, settings: PrintSettings, info: dict
              ) -> np.ndarray:
    if settings.paper_tone not in PAPER_TONES:
        raise ValueError(f"unknown paper tone {settings.paper_tone!r}; choose one of "
                         f"{', '.join(PAPER_TONES)}")
    if settings.enlarger not in CALLIER_Q:
        raise ValueError(f"unknown enlarger {settings.enlarger!r}; choose one of "
                         f"{', '.join(CALLIER_Q)}")
    q = CALLIER_Q[settings.enlarger]
    slope = _grade_slope(settings.grade) * settings.contrast
    white, tone = PAPER_TONES[settings.paper_tone]
    card = float(np.asarray(neg.meta["card_density"])[0][list(neg.meta["card_stops"]).index(0.0)])
    base = stock.base_density + FILM_BASE
    # Paper density relative to paper white that renders as 18 % grey.
    target = float(_paper_curve_inverse(MID_GREY_DENSITY, slope, BW_PAPER_DMAX))
    log_e = -(q * neg.density[0] + base)
    log_t = float(target + q * card + base)
    if settings.timing == "auto":
        log_t = float(target) - _average_log(log_e)
    log_t -= settings.brightness * LOG2
    info.update(grade=settings.grade, exposure_stops=log_t / LOG2)
    log_e = log_e + np.float32(log_t)
    exposure = _blur(np.power(10.0, log_e), settings.blur_um, neg.meta["pitch_um"])
    paper = _paper_curve(np.log10(np.maximum(exposure, 1e-12)), slope, BW_PAPER_DMAX)
    white = np.asarray(white, dtype=np.float32)
    tone = np.asarray(tone, dtype=np.float32)
    refl = white * np.power(10.0, -paper[..., None] * tone) + PAPER_FLARE
    luminance = float(np.array([0.2126729, 0.7151522, 0.0721750]) @ (white + PAPER_FLARE))
    return linear_to_srgb(refl / luminance)


# -- scanning -----------------------------------------------------------------------------

def _scan_densities(density: np.ndarray, stock: FilmStock) -> np.ndarray:
    if stock.kind == "bw":
        return (density[:1] + stock.base_density + FILM_BASE).astype(np.float32)
    dyes, base = film_spectra(stock)
    weights = np.array([spectrum((ch,)) for ch in SCAN_CHANNELS])
    weights = (weights / weights.sum(axis=1, keepdims=True)).T
    t = _through_film(density, dyes, base, weights)
    return -np.log10(np.maximum(t, 1e-12))


def _scan(neg: Negative, stock: FilmStock, settings: PrintSettings) -> np.ndarray:
    measured = _scan_densities(neg.density, stock)
    card = np.asarray(neg.meta["card_density"], dtype=np.float32)
    card_scan = _scan_densities(card[:, :, None], stock)[..., 0]  # (channels, card stops)
    stops = list(neg.meta["card_stops"])
    lo, mid, hi = stops.index(-1.0), stops.index(0.0), stops.index(1.0)
    gamma = (card_scan[:, hi] - card_scan[:, lo]) / (2.0 * LOG2)
    # Scene log exposure relative to mid grey, per channel.
    rel = (measured - card_scan[:, mid, None, None]) / gamma[:, None, None]
    if settings.timing == "auto":
        rel = rel - np.float32(_average_log(rel.mean(axis=0)))
    rel = rel + np.float32(settings.brightness * LOG2)
    rel = _blur(rel, settings.blur_um, neg.meta["pitch_um"])
    slope = SCAN_SLOPE * settings.contrast
    offset = float(_paper_curve_inverse(MID_GREY_DENSITY, slope, SCAN_DMAX))
    out_density = _paper_curve(offset - rel, slope, SCAN_DMAX)
    rgb = np.power(10.0, -out_density)
    rgb = np.repeat(rgb, 3, axis=0) if rgb.shape[0] == 1 else rgb[::-1]
    return linear_to_srgb(np.moveaxis(rgb, 0, -1))


def _blur(image: np.ndarray, blur_um: float, pitch_um: float) -> np.ndarray:
    sigma = blur_um / pitch_um
    if sigma < 0.25:
        return image
    if image.size < MIN_VALUES:
        axes = (image.ndim - 2, image.ndim - 1)
        return gaussian_filter(image, sigma, mode="nearest", truncate=3.0, axes=axes)
    # Every layer is blurred on its own, as SciPy does with axes, but on all cores.
    planes = image.reshape(-1, *image.shape[-2:])
    with ThreadPoolExecutor() as pool:
        blurred = np.stack([parallel_blur(plane, sigma, pool) for plane in planes])
    return blurred.reshape(image.shape)


def print_negative(neg: Negative, settings: PrintSettings, info: dict | None = None
                   ) -> np.ndarray:
    """Make a positive from the negative, sRGB-encoded (h, w, 3).

    If info is given, it receives what the printer chose: exposure in stops relative to unit
    time and, for colour prints, the Y and M filtration in CC units.
    """
    info = {} if info is None else info
    stock = get_stock(neg.meta["stock"])
    if settings.timing not in ("metered", "auto"):
        raise ValueError("timing must be 'metered' or 'auto'")
    if settings.method == "scan":
        return _scan(neg, stock, settings)
    if settings.method != "print":
        raise ValueError("method must be 'print' or 'scan'")
    if stock.kind == "bw":
        return _print_bw(neg, stock, settings, info)
    return _print_colour(neg, stock, settings, info)
