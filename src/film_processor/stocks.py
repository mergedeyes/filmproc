"""Film stocks, film formats and the physical parameters that describe them.

A stock is a stack of emulsion layers. Each layer records one band of the spectrum (blue,
green and red in colour film; one panchromatic or orthochromatic layer in black-and-white)
and is itself coated as several sublayers: a fast one with large grains on top and slower ones
with finer grains below. That split is how real negative film gets its long exposure latitude.

The stocks are generic. Their parameters are chosen to behave like well-known classes of film
(speed, contrast, grain, colour), not copied from any manufacturer's data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .spectral import Lobe


@dataclass(frozen=True)
class Sublayer:
    """One coating of silver halide grains inside an emulsion layer."""

    # Median grain size as the diameter of a circle with the grain's projected area, in µm.
    grain_um: float
    # Share of the layer's maximum density this sublayer can contribute when fully developed.
    share: float
    # Speed of a median grain relative to the layer's fastest sublayer, in stops. The program
    # derives the sensitivity per unit grain area from this and the grain size.
    speed: float = 0.0
    # Log-normal spread (sigma of ln diameter) of the grain size distribution.
    spread: float = 0.30
    # Spread of sensitivity between grains of the same size, in stops (sigma). Grains differ
    # in how well their sensitivity specks work; this spread, more than size, is what gives
    # pictorial film its long, straight characteristic curve.
    speed_spread: float = 1.3
    # Optical cross-section of a developed grain relative to its projected area. Larger values
    # mean fewer, denser grains for the same density and therefore coarser-looking grain.
    covering: float = 1.0
    # Fraction of the light reaching the layer that is left when it reaches this sublayer.
    light: float = 1.0
    # Diameter over which one developed grain spreads its silver or dye, in µm.
    cloud_um: float = 2.0
    # Flat tabular ("T-grain") crystals instead of cubic ones; changes the microscope rendering.
    tabular: bool = False


@dataclass(frozen=True)
class Layer:
    """One colour record of the film: a spectral sensitivity and its sublayers."""

    name: str
    sensitivity: tuple[Lobe, ...]
    sublayers: tuple[Sublayer, ...]
    # Light scattering inside the emulsion ("irradiation"): a sharp core plus a wide tail.
    scatter_um: float = 3.0
    scatter_tail_um: float = 20.0
    scatter_tail: float = 0.1
    # Share of the light that passes this layer, reflects off the back of the film base and
    # comes back to expose it again ("halation").
    halation: float = 0.004
    # Dye formed by this layer in colour film; None for black-and-white silver images.
    dye: str | None = None


@dataclass(frozen=True)
class FilmStock:
    key: str
    name: str
    kind: str  # "color" or "bw"
    iso: int
    summary: str
    layers: tuple[Layer, ...]
    # Calibration targets at the reference development, as densities above base and fog.
    # The speed point follows ISO 6 (black-and-white) and ISO 5800 (colour negative): the
    # exposure that gives this density lies speed_stops below a metered mid grey.
    mid_density: float = 0.65
    speed_density: float = 0.10
    speed_stops: float = 3.33
    fog: float = 0.08
    # Density of the clear film base (neutral) and, for black-and-white, its colour tint.
    base_density: float = 0.08
    base_tint: tuple[float, float, float] = (1.0, 1.0, 1.0)
    base_um: float = 125.0
    # Latent image physics: a grain needs about this many absorbed photons before it carries
    # a developable latent image. Grains with more hits start developing sooner.
    latent_threshold: float = 4.0
    induction: float = 0.15
    induction_power: float = 3.0
    dev_rate: float = 1.2
    # Colour film chemistry: most dye one layer can form, and the strength and reach of the
    # development inhibitors released by DIR couplers (own layer and neighbouring layers).
    coupler_max: float = 3.0
    dir_self: float = 0.0
    dir_cross: float = 0.0
    dir_um: float = 12.0
    reference_developer: str = "d76"
    dev_time_factor: float = 1.0
    extra: dict = field(default_factory=dict)


# Spectral sensitivities. Colour layers follow typical daylight colour negative film; the
# green and red layers sit below a yellow filter, so they carry no blue sensitivity.
_BLUE = ((1.0, 445.0, 28.0, 22.0), (0.25, 405.0, 15.0, 20.0))
_GREEN = ((1.0, 548.0, 24.0, 22.0), (0.12, 505.0, 12.0, 15.0))
_RED = ((1.0, 645.0, 22.0, 17.0), (0.10, 595.0, 15.0, 15.0))
# Panchromatic black-and-white: native blue sensitivity of silver bromide plus green and red
# sensitising dyes, with the typical dip around 500 nm and a cut-off near 670 nm.
_PAN = ((0.95, 425.0, 30.0, 32.0), (0.70, 550.0, 28.0, 25.0), (0.80, 630.0, 25.0, 16.0))
# Orthochromatic: no red sensitising dye, so reds record as if they were dark.
_ORTHO = ((1.0, 425.0, 30.0, 32.0), (0.85, 545.0, 28.0, 20.0))


def _colour_layers(
    blue: tuple[Sublayer, ...],
    green: tuple[Sublayer, ...],
    red: tuple[Sublayer, ...],
    *,
    scatter: tuple[float, float, float],
    halation: tuple[float, float, float],
) -> tuple[Layer, ...]:
    # Blue is coated on top, red closest to the base: the red layer sees the most scattered
    # light and almost all of the halation.
    return (
        Layer("blue", _BLUE, blue, scatter_um=scatter[0], scatter_tail_um=14.0,
              scatter_tail=0.06, halation=halation[0], dye="yellow"),
        Layer("green", _GREEN, green, scatter_um=scatter[1], scatter_tail_um=20.0,
              scatter_tail=0.10, halation=halation[1], dye="magenta"),
        Layer("red", _RED, red, scatter_um=scatter[2], scatter_tail_um=28.0,
              scatter_tail=0.14, halation=halation[2], dye="cyan"),
    )


def _sublayers(sizes: tuple[float, float, float], shares: tuple[float, float, float],
               spacing: float, speed_spread: float, covering: float, cloud_um: float,
               tabular: bool = False) -> tuple[Sublayer, ...]:
    """Fast, medium and slow coatings, each `spacing` stops slower and lying deeper than the last.

    The sublayers overlap in speed, so together they give one long straight curve.
    """
    light = (1.0, 0.85, 0.7)
    cloud = (1.25, 1.0, 0.8)
    return tuple(
        Sublayer(grain_um=sizes[i], share=shares[i], speed=-spacing * i,
                 speed_spread=speed_spread, covering=covering, light=light[i],
                 cloud_um=cloud_um * cloud[i], tabular=tabular)
        for i in range(3)
    )


STOCKS: dict[str, FilmStock] = {}


def _register(stock: FilmStock) -> None:
    STOCKS[stock.key] = stock


_register(FilmStock(
    key="color-100",
    name="Colour 100 (vivid)",
    kind="color",
    iso=100,
    summary="Fine-grain daylight colour negative with punchy contrast and saturated colour, "
            "in the spirit of Kodak Ektar 100.",
    layers=_colour_layers(
        _sublayers((0.95, 0.65, 0.42), (0.34, 0.33, 0.33), 3.5, 1.4, 0.5, 3.0),
        _sublayers((0.95, 0.65, 0.42), (0.34, 0.33, 0.33), 3.5, 1.4, 0.5, 3.0),
        _sublayers((1.00, 0.70, 0.45), (0.34, 0.33, 0.33), 3.5, 1.4, 0.5, 3.5),
        scatter=(2.0, 2.8, 3.8), halation=(0.0004, 0.0015, 0.004),
    ),
    mid_density=0.72, speed_density=0.15, speed_stops=3.0, fog=0.10,
    base_density=0.05, coupler_max=4.0, dir_self=0.12, dir_cross=0.18,
    reference_developer="c41",
))

_register(FilmStock(
    key="color-400",
    name="Colour 400 (portrait)",
    kind="color",
    iso=400,
    summary="Low-contrast, wide-latitude colour negative with soft skin tones and moderate "
            "grain, in the spirit of Kodak Portra 400.",
    layers=_colour_layers(
        _sublayers((1.45, 0.95, 0.60), (0.29, 0.32, 0.39), 4.25, 1.7, 0.7, 4.0),
        _sublayers((1.45, 0.95, 0.60), (0.29, 0.32, 0.39), 4.25, 1.7, 0.7, 4.0),
        _sublayers((1.55, 1.00, 0.65), (0.29, 0.32, 0.39), 4.25, 1.7, 0.7, 4.5),
        scatter=(2.5, 3.5, 4.8), halation=(0.0005, 0.002, 0.005),
    ),
    mid_density=0.65, speed_density=0.15, speed_stops=3.0, fog=0.12,
    base_density=0.05, coupler_max=4.0, dir_self=0.12, dir_cross=0.10,
    reference_developer="c41",
))

_register(FilmStock(
    key="color-800-halation",
    name="Colour 800 (no anti-halation layer)",
    kind="color",
    iso=800,
    summary="Fast colour negative without an anti-halation layer: visible grain and red-orange "
            "glows around bright lights, in the spirit of CineStill 800T (simulated here as "
            "a daylight film).",
    layers=_colour_layers(
        _sublayers((1.75, 1.15, 0.72), (0.30, 0.32, 0.38), 4.25, 1.7, 0.75, 4.5),
        _sublayers((1.75, 1.15, 0.72), (0.30, 0.32, 0.38), 4.25, 1.7, 0.75, 4.5),
        _sublayers((1.85, 1.20, 0.75), (0.30, 0.32, 0.38), 4.25, 1.7, 0.75, 5.0),
        scatter=(2.8, 3.8, 5.2), halation=(0.01, 0.06, 0.22),
    ),
    mid_density=0.66, speed_density=0.15, speed_stops=3.0, fog=0.14,
    base_density=0.05, coupler_max=4.0, dir_self=0.12, dir_cross=0.10,
    reference_developer="c41",
))

_register(FilmStock(
    key="bw-100",
    name="B&W 100 (T-grain)",
    kind="bw",
    iso=100,
    summary="Very fine-grain panchromatic film with flat tabular crystals and crisp detail, "
            "in the spirit of Kodak T-Max 100.",
    layers=(
        Layer("pan", _PAN,
              _sublayers((1.05, 0.75, 0.50), (0.42, 0.32, 0.26), 3.75, 1.5, 0.36, 1.2, True),
              scatter_um=2.2, scatter_tail_um=12.0, scatter_tail=0.06, halation=0.003),
    ),
    mid_density=0.65, speed_density=0.10, speed_stops=3.33, fog=0.06,
    base_density=0.10, base_tint=(0.97, 0.96, 1.0), dev_time_factor=1.05,
))

_register(FilmStock(
    key="bw-400",
    name="B&W 400 (classic)",
    kind="bw",
    iso=400,
    summary="Classic cubic-grain panchromatic film: gritty, forgiving and contrasty when "
            "pushed, in the spirit of Kodak Tri-X and Ilford HP5 Plus.",
    layers=(
        Layer("pan", _PAN,
              _sublayers((1.25, 0.90, 0.60), (0.42, 0.32, 0.26), 3.75, 1.5, 1.15, 1.6),
              scatter_um=3.8, scatter_tail_um=20.0, scatter_tail=0.12, halation=0.004),
    ),
    mid_density=0.65, speed_density=0.10, speed_stops=3.33, fog=0.09,
    base_density=0.18,
))

_register(FilmStock(
    key="bw-3200",
    name="B&W 3200 (high speed)",
    kind="bw",
    iso=3200,
    summary="Very fast panchromatic film for low light, with large grains, raised fog and "
            "strong grain, in the spirit of Ilford Delta 3200.",
    layers=(
        Layer("pan", _PAN,
              _sublayers((1.90, 1.35, 0.90), (0.44, 0.32, 0.24), 3.75, 1.6, 1.0, 2.0, True),
              scatter_um=4.5, scatter_tail_um=24.0, scatter_tail=0.14, halation=0.005),
    ),
    mid_density=0.60, speed_density=0.10, speed_stops=3.33, fog=0.16,
    base_density=0.12, base_tint=(0.98, 0.97, 1.0), dev_time_factor=1.4,
))

_register(FilmStock(
    key="bw-ortho-80",
    name="B&W 80 (orthochromatic)",
    kind="bw",
    iso=80,
    summary="Orthochromatic film that is blind to red light: lips and red objects go dark, "
            "skies go pale, in the spirit of Ilford Ortho Plus.",
    layers=(
        Layer("ortho", _ORTHO,
              _sublayers((0.95, 0.68, 0.48), (0.40, 0.33, 0.27), 3.5, 1.3, 0.55, 1.2),
              scatter_um=2.5, scatter_tail_um=14.0, scatter_tail=0.07, halation=0.003),
    ),
    mid_density=0.72, speed_density=0.10, speed_stops=3.33, fog=0.05,
    base_density=0.08, dev_time_factor=0.9,
))


@dataclass(frozen=True)
class FilmFormat:
    key: str
    name: str
    width_mm: float
    height_mm: float


FORMATS: dict[str, FilmFormat] = {
    f.key: f
    for f in (
        FilmFormat("super8", "Super 8 cine frame", 5.79, 4.01),
        FilmFormat("16mm", "16 mm cine frame", 10.26, 7.49),
        FilmFormat("110", "110 cartridge", 17.0, 13.0),
        FilmFormat("half", "35 mm half frame", 24.0, 18.0),
        FilmFormat("35mm", "35 mm full frame", 36.0, 24.0),
        FilmFormat("645", "120 roll film, 6x4.5", 56.0, 41.5),
        FilmFormat("6x6", "120 roll film, 6x6", 56.0, 56.0),
        FilmFormat("6x7", "120 roll film, 6x7", 70.0, 56.0),
        FilmFormat("6x9", "120 roll film, 6x9", 84.0, 56.0),
        FilmFormat("4x5", "4x5 inch sheet film", 121.0, 97.0),
    )
}


def get_stock(key: str) -> FilmStock:
    try:
        return STOCKS[key]
    except KeyError:
        raise KeyError(f"unknown film stock {key!r}; choose one of {', '.join(STOCKS)}") from None


def get_format(key: str) -> FilmFormat:
    try:
        return FORMATS[key]
    except KeyError:
        raise KeyError(f"unknown film format {key!r}; choose one of {', '.join(FORMATS)}") from None
