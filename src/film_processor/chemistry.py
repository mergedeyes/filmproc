"""Developers and the reaction-diffusion model of development.

Development is simulated as a progress variable I per layer. I = 1 means "as far as the
recommended time in fresh developer gets you". It grows at a rate set by developer, time and
temperature, but only where developer is available:

* Developing silver uses up developer (and releases bromide, which restrains development).
  That local activity loss is tracked as one field C. It recovers by exchange with fresh
  developer (agitation) and by diffusion sideways through the emulsion.
* Because C diffuses, dense areas next to thin ones get extra fresh developer at their edge
  and thin areas next to dense ones get less: the adjacency effects (border and fringe
  effects, Mackie lines) that make film edges look crisp. Little agitation and dilute
  developers make them stronger, which is why stand development gives such sharp edges.
* Colour film also has DIR couplers: forming dye releases an inhibitor that slows development
  in the same and neighbouring layers over a few micrometres. This gives sharper edges and,
  across layers, more saturated colour (the "inter-image effect").
"""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter

from .optics import parallel_blur

# Effective lateral diffusion coefficient of developer and bromide in the swollen emulsion and
# the liquid boundary layer, in µm² per minute (about 3e-10 m²/s).
DIFFUSION_UM2_PER_MIN = 2.0e4
# From this many values per layer, each development step is spread over all cores. Smaller
# arrays, such as the uniform patches used for calibration, are done in one piece, because
# handing them to threads would cost more than it saves.
PARALLEL_MIN_VALUES = 100_000

# Rate (per minute) at which agitation replaces exhausted developer at the film surface.
AGITATION: dict[str, float] = {
    "continuous": 4.0,
    "intermittent": 1.0,
    "minimal": 0.25,
    "stand": 0.03,
}


@dataclass(frozen=True)
class Developer:
    key: str
    name: str
    kind: str  # "bw" or "color"
    summary: str
    # Recommended time for the reference film at temp_ref; stocks scale it by dev_time_factor.
    time_ref: float
    temp_ref: float
    # Activity lost per unit of density developed, before agitation and diffusion restore it.
    exhaustion: float
    # Silver-solvent action (sulfite): part of the silver is redeposited as very fine grains,
    # which smooths the grain at a small cost in speed and edge sharpness.
    solvent: float
    # Multiplies the induction times of the latent image: below 1 develops smaller latent
    # images, which is what "speed-enhancing" developers do.
    induction: float
    fog: float
    # Development rate gained per degree Celsius (about 9 % per degree for most developers).
    temp_coeff: float = 0.09


DEVELOPERS: dict[str, Developer] = {
    d.key: d
    for d in (
        Developer("d76", "D-76 type, stock", "bw",
                  "Classic fine-grain developer: full speed, smooth grain, normal sharpness.",
                  time_ref=6.75, temp_ref=20.0, exhaustion=0.06, solvent=0.30,
                  induction=1.0, fog=1.0),
        Developer("d76-1+1", "D-76 type, diluted 1+1", "bw",
                  "Diluted fine-grain developer: a little sharper and grainier than stock.",
                  time_ref=9.75, temp_ref=20.0, exhaustion=0.12, solvent=0.18,
                  induction=1.0, fog=0.9),
        Developer("rodinal-1+25", "Rodinal type, 1+25", "bw",
                  "Non-solvent high-acutance developer: crisp, well-defined grain.",
                  time_ref=7.0, temp_ref=20.0, exhaustion=0.16, solvent=0.0,
                  induction=1.08, fog=0.8),
        Developer("rodinal-1+50", "Rodinal type, 1+50", "bw",
                  "Dilute high-acutance developer: strong edge effects and some compensation.",
                  time_ref=13.0, temp_ref=20.0, exhaustion=0.35, solvent=0.0,
                  induction=1.08, fog=0.8),
        Developer("hc110-b", "HC-110 type, dilution B", "bw",
                  "Versatile liquid developer: medium grain, good sharpness, clean fog.",
                  time_ref=7.5, temp_ref=20.0, exhaustion=0.10, solvent=0.12,
                  induction=1.0, fog=0.9),
        Developer("xtol", "XTOL type, stock", "bw",
                  "Ascorbate fine-grain developer with a little more shadow speed.",
                  time_ref=6.25, temp_ref=20.0, exhaustion=0.06, solvent=0.25,
                  induction=0.9, fog=0.9),
        Developer("c41", "C-41 colour negative process", "color",
                  "Standard colour negative process at 37.8 °C with continuous replenishment.",
                  time_ref=3.25, temp_ref=37.8, exhaustion=0.05, solvent=0.0,
                  induction=1.0, fog=1.0, temp_coeff=0.10),
    )
}


def get_developer(key: str) -> Developer:
    try:
        return DEVELOPERS[key]
    except KeyError:
        raise KeyError(
            f"unknown developer {key!r}; choose one of {', '.join(DEVELOPERS)}"
        ) from None


# layer_mean(layer_index, log_exposure, progress) -> expected density
LayerMean = Callable[[int, np.ndarray, np.ndarray], np.ndarray]


def _row_blocks(field: np.ndarray) -> list[slice]:
    """Blocks of rows (first axis) of one layer's field, one per core; one block if small."""
    n_rows = field.shape[0]
    parts = min(os.cpu_count() or 1, n_rows) if field.size >= PARALLEL_MIN_VALUES else 1
    per = -(-n_rows // parts)
    return [slice(r, r + per) for r in range(0, n_rows, per)]


def run_development(
    layer_mean: LayerMean,
    log_exposure: np.ndarray,
    minutes: float,
    rate: float,
    exhaustion: float,
    exchange: float,
    pitch_um: float | None = None,
) -> np.ndarray:
    """Integrate development progress I for every layer.

    log_exposure has shape (layers, ...). With pitch_um set, the trailing two axes are an image
    with that pixel pitch and the developer field diffuses sideways; without it every element
    is treated as a uniform patch of film (used for calibration and characteristic curves).
    rate is the progress per minute in fresh developer.
    """
    layers = log_exposure.shape[0]
    shape = log_exposure.shape[1:]
    activity = np.ones(shape, dtype=np.float32)
    progress = np.zeros((layers, *shape), dtype=np.float32)
    density = np.stack([layer_mean(i, log_exposure[i], progress[i]) for i in range(layers)])

    steps = int(np.clip(np.ceil(minutes / 0.2), 12, 120))
    dt = minutes / steps
    refresh = 1.0 - np.exp(-exchange * dt)
    sigma = 0.0
    if pitch_um is not None:
        sigma = np.sqrt(2.0 * DIFFUSION_UM2_PER_MIN * dt) / pitch_um

    def advance(rows: slice) -> None:
        # Works in place on one block of rows of every array.
        a = activity[rows]
        p = progress[:, rows]
        p += a * np.float32(rate * dt)
        new_density = np.stack(
            [layer_mean(i, log_exposure[i, rows], p[i]) for i in range(layers)]
        )
        a -= np.float32(exhaustion) * (new_density - density[:, rows]).sum(axis=0)
        np.maximum(a, 0.0, out=a)
        a += (1.0 - a) * np.float32(refresh)
        density[:, rows] = new_density

    # Within a step everything but the diffusion is per pixel, so blocks of rows can go to
    # different cores and still give exactly the same numbers.
    blocks = _row_blocks(activity)
    with ThreadPoolExecutor(max_workers=len(blocks)) as pool:
        for _ in range(steps):
            if len(blocks) == 1:
                advance(blocks[0])
                if sigma > 0.2:
                    activity = gaussian_filter(activity, sigma, mode="nearest", truncate=3.0)
            else:
                list(pool.map(advance, blocks))
                if sigma > 0.2:
                    activity = parallel_blur(activity, sigma, pool)
    return progress


def apply_dir_inhibition(
    layer_mean: LayerMean,
    log_exposure: np.ndarray,
    progress: np.ndarray,
    self_strength: float,
    cross_strength: float,
    reach_um: float,
    pitch_um: float | None = None,
    iterations: int = 2,
) -> np.ndarray:
    """Slow development where DIR couplers released inhibitor (colour film only).

    The inhibitor released by a layer is proportional to the dye it formed and spreads over
    reach_um. It lowers progress in its own layer (self_strength) and in the others
    (cross_strength). Solved as a short fixed-point iteration on the final densities.
    """
    if self_strength == 0.0 and cross_strength == 0.0:
        return progress
    layers = progress.shape[0]
    coupling = np.full((layers, layers), cross_strength, dtype=np.float32)
    np.fill_diagonal(coupling, self_strength)
    sigma = reach_um / pitch_um if pitch_um is not None else 0.0
    current = progress

    def lookup(rows: slice) -> None:
        density[:, rows] = np.stack(
            [layer_mean(i, log_exposure[i, rows], current[i, rows]) for i in range(layers)]
        )

    # As in run_development, big pictures go to all cores in blocks of rows, and the blur in
    # blocks of rows and columns; the numbers stay exactly the same.
    blocks = _row_blocks(progress[0])
    with ThreadPoolExecutor(max_workers=len(blocks)) as pool:
        for _ in range(iterations):
            if len(blocks) == 1:
                density = np.stack(
                    [layer_mean(i, log_exposure[i], current[i]) for i in range(layers)]
                )
                if sigma > 0.3:
                    density = np.stack(
                        [gaussian_filter(d, sigma, mode="nearest", truncate=3.0)
                         for d in density]
                    )
            else:
                density = np.empty_like(current)
                list(pool.map(lookup, blocks))
                if sigma > 0.3:
                    density = np.stack([parallel_blur(d, sigma, pool) for d in density])
            inhibitor = np.tensordot(coupling, density, axes=1)
            current = progress / (1.0 + inhibitor)
    return current.astype(np.float32)


def temperature_factor(developer: Developer, temp_c: float) -> float:
    """How much faster development runs at temp_c than at the developer's reference temperature."""
    return float(np.exp(developer.temp_coeff * (temp_c - developer.temp_ref)))
