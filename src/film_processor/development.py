"""Developing the film: from latent image to negative.

Three steps:

1. Development progress. The developer field (exhaustion, bromide, agitation, diffusion) is
   smooth on the scale of tens of micrometres, so it is simulated on a coarser grid and
   interpolated back. DIR inhibition in colour film reaches only a few micrometres and is
   applied at full resolution.
2. Grain. For every pixel, every sublayer's developed density is drawn from the grain
   statistics tabulated in emulsion.py: a Poisson count of "effective grains" whose mean and
   variance match the real mixture of grain sizes, latent-image sizes and development states.
   Sublayers whose silver or dye clouds are larger than a fraction of a pixel are blurred by
   that cloud size, so grain stays physically sized at high resolutions.
3. Dye. In colour film the developed silver forms dye in proportion until the coupler runs out.
"""

from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter

from .chemistry import (
    AGITATION,
    Developer,
    apply_dir_inhibition,
    get_developer,
    run_development,
    temperature_factor,
)
from .emulsion import MID_GREY, Emulsion, calibration, coupler_dye
from .exposure import metered_ev
from .filmfile import LatentImage, Negative
from .optics import block_mean, upsample
from .stocks import FilmStock, get_stock

log = logging.getLogger(__name__)

# Each stop of push lengthens development by about a third (and each stop of pull shortens
# it to about three quarters), the usual rule for both black-and-white and C-41.
PUSH_TIME_FACTOR = 1.33
# Fog grows a little faster with temperature than the image does.
FOG_TEMP_COEFF = 0.04
# Grid spacing of the developer-field simulation, in µm: a whole number of pixels, as close to
# FIELD_PITCH_UM as possible but at least FIELD_MIN_PITCH_UM. Rounding alone keeps the grid
# between 20 and 33 µm, except with one pixel per cell: pixels of 17 to 20 µm (1800 to 2160 px
# wide on 35 mm) would get a grid up to 2.2 times as fine. That made development there more
# than twice as slow while changing the expected density by less than 0.01.
FIELD_PITCH_UM = 25.0
FIELD_MIN_PITCH_UM = 20.0
# Card exposures used to time prints: one stop under, the metered grey, one stop over.
CARD_STOPS = (-1.0, 0.0, 1.0)


@dataclass
class DevelopSettings:
    developer: str | None = None
    minutes: float | None = None
    temp_c: float | None = None
    agitation: str = "intermittent"
    # Push (positive) or pull (negative) in stops; ignored when minutes is given.
    push: float = 0.0
    seed: int | None = None


@dataclass(frozen=True)
class DevelopmentPlan:
    developer: Developer
    minutes: float
    temp_c: float
    agitation: str
    push: float
    nominal_minutes: float
    # Development progress per minute in fresh developer.
    rate: float

    @property
    def progress(self) -> float:
        return self.minutes * self.rate


def plan_development(stock: FilmStock, settings: DevelopSettings) -> DevelopmentPlan:
    developer = get_developer(settings.developer or stock.reference_developer)
    if developer.kind != stock.kind:
        kinds = {"bw": "black-and-white", "color": "colour"}
        raise ValueError(f"{stock.name} is a {kinds[stock.kind]} film, but {developer.name} "
                         f"is a {kinds[developer.kind]} developer")
    if settings.agitation not in AGITATION:
        raise ValueError(f"unknown agitation {settings.agitation!r}; choose one of "
                         f"{', '.join(AGITATION)}")
    nominal = developer.time_ref * stock.dev_time_factor
    temp = developer.temp_ref if settings.temp_c is None else settings.temp_c
    speedup = temperature_factor(developer, temp)
    if settings.minutes is None:
        # Like a time-temperature chart: other temperatures get a compensated time.
        minutes = nominal * PUSH_TIME_FACTOR**settings.push / speedup
        push = settings.push
    else:
        if settings.minutes <= 0:
            raise ValueError("development time must be positive")
        minutes = settings.minutes
        push = float(np.log(minutes * speedup / nominal) / np.log(PUSH_TIME_FACTOR))
    return DevelopmentPlan(developer, minutes, temp, settings.agitation, push, nominal,
                           speedup / nominal)


def build_emulsion(stock: FilmStock, plan: DevelopmentPlan) -> Emulsion:
    dev = plan.developer
    fog_scale = dev.fog * float(np.exp(FOG_TEMP_COEFF * (plan.temp_c - dev.temp_ref)))
    emulsion = Emulsion(stock, dev.induction, fog_scale,
                        max_progress=max(1.3, 1.1 * plan.progress + 0.05))
    emulsion.set_calibration(*calibration(stock.key))
    return emulsion


def development_progress(emulsion: Emulsion, stock: FilmStock, plan: DevelopmentPlan,
                         log_exposure: np.ndarray, pitch_um: float) -> np.ndarray:
    factor = max(1, int(round(FIELD_PITCH_UM / pitch_um)),
                 int(np.ceil(FIELD_MIN_PITCH_UM / pitch_um)))
    small = np.log10(np.maximum(block_mean(np.power(10.0, log_exposure), factor), 1e-12))
    progress = run_development(emulsion.layer_mean, small.astype(np.float32), plan.minutes,
                               plan.rate, plan.developer.exhaustion,
                               AGITATION[plan.agitation], pitch_um * factor)
    shape = log_exposure.shape[1:]
    with ThreadPoolExecutor(max_workers=len(progress)) as pool:
        progress = np.stack(list(pool.map(lambda p: upsample(p, factor, shape), progress)))
    if stock.kind == "color":
        progress = apply_dir_inhibition(emulsion.layer_mean, log_exposure, progress,
                                        stock.dir_self, stock.dir_cross, stock.dir_um,
                                        pitch_um)
    return progress


def _scaled_poisson(rng: np.random.Generator, mean: np.ndarray, var: np.ndarray) -> np.ndarray:
    """Draw values with the given mean and variance as unit * Poisson(mean / unit).

    The unit is the density one "effective grain" adds; it keeps the distribution discrete
    and skewed where only a few grains develop, as in deep shadows.
    """
    mean = np.maximum(mean, 0.0)
    unit = np.maximum(var, 1e-12) / np.maximum(mean, 1e-12)
    counts = rng.poisson(mean / unit)
    return (counts * unit).astype(np.float32)


def sample_grain(emulsion: Emulsion, stock: FilmStock, log_exposure: np.ndarray,
                 progress: np.ndarray, pitch_um: float, seed: int, solvent: float
                 ) -> np.ndarray:
    """Developed density per layer, with grain, shape (layers, h, w)."""
    layers, height, width = log_exposure.shape
    area = pitch_um**2
    out = np.zeros((layers, height, width), dtype=np.float32)
    # Silver filaments and dye clouds spread a grain's density over cloud_um; sigma ~ d / 4.
    blurred: dict[tuple[int, int], tuple[float, np.ndarray]] = {}
    for i, layer in enumerate(stock.layers):
        for j, sub in enumerate(layer.sublayers):
            sigma = sub.cloud_um / 4.0 / pitch_um
            if sigma >= 0.3:
                blurred[(i, j)] = (sigma, np.zeros((height, width), dtype=np.float32))

    # Every sublayer of every row chunk draws from its own random stream, seeded by its
    # position, so the grain depends only on the seed. The chunk size is therefore part of
    # the grain: changing it would give different grain for the same seed. A stream cannot be
    # split either, because Poisson draws use a varying amount of randomness. Small pictures
    # have only a chunk or two, so to keep the cores busy there each stream is a job of its own.
    rows = max(8, 1_000_000 // width)
    chunks = [(k, r, min(r + rows, height)) for k, r in enumerate(range(0, height, rows))]
    streams = [(i, j) for i in range(layers) for j in range(len(emulsion.sub_mean[i]))]
    cpus = os.cpu_count() or 1
    split = len(chunks) <= GRAIN_SPLIT_CHUNKS and len(chunks) < cpus
    if split:
        jobs = [(k, r0, r1, [s]) for k, r0, r1 in chunks for s in streams]
    else:
        jobs = [(k, r0, r1, streams) for k, r0, r1 in chunks]

    def work(job: tuple[int, int, int, list[tuple[int, int]]]) -> list[tuple[int, np.ndarray]]:
        k, r0, r1, todo = job
        drawn = []
        indexed = None
        for i, j in todo:
            if i != indexed:
                idx = emulsion.index(i, log_exposure[i, r0:r1], progress[i, r0:r1])
                indexed = i
            mean = emulsion.gather(emulsion.sub_mean[i][j], idx)
            var = emulsion.gather(emulsion.sub_m2[i][j], idx) / np.float32(area)
            rng = np.random.default_rng([seed, i, j, k])
            d = _scaled_poisson(rng, mean, var)
            if solvent > 0.0:
                # Solvent developers redeposit part of the silver as very fine grains,
                # which carry the same density with almost no grain.
                d = (1.0 - solvent) * d + solvent * mean
            target = blurred.get((i, j))
            if target is not None:
                target[1][r0:r1] = d
            elif split:
                drawn.append((i, d))
            else:
                # The job has every sublayer of its rows, so it adds them up itself, in order.
                out[i, r0:r1] += d
        return drawn

    with ThreadPoolExecutor(max_workers=min(cpus, len(jobs))) as pool:
        # Split jobs share rows, so the main thread adds their results up. They come back in
        # job order, so each layer's sublayers are added in a fixed order and the float32 sums
        # do not depend on which thread finished first.
        for (_, r0, r1, _), drawn in zip(jobs, pool.map(work, jobs), strict=True):
            for i, d in drawn:
                out[i, r0:r1] += d
    for (i, _), (sigma, data) in blurred.items():
        out[i] += gaussian_filter(data, sigma, mode="nearest", truncate=3.0)
    return out


def uniform_densities(emulsion: Emulsion, stock: FilmStock, plan: DevelopmentPlan,
                      log_exposure: np.ndarray) -> np.ndarray:
    """Expected densities (no grain) of uniform patches, log_exposure shaped (layers, n)."""
    logh = np.asarray(log_exposure, dtype=np.float32)
    progress = run_development(emulsion.layer_mean, logh, plan.minutes, plan.rate,
                               plan.developer.exhaustion, AGITATION[plan.agitation])
    if stock.kind == "color":
        progress = apply_dir_inhibition(emulsion.layer_mean, logh, progress, stock.dir_self,
                                        stock.dir_cross, stock.dir_um)
    density = np.stack([emulsion.layer_mean(i, logh[i], progress[i])
                        for i in range(emulsion.layers)])
    if stock.kind == "color":
        density = coupler_dye(density, stock.coupler_max)
    return density


def card_exposures(stock: FilmStock, ei: float, stops: tuple[float, ...]) -> np.ndarray:
    """Log exposures (layers, n) of a uniform grey card metered at exposure index ei."""
    base = MID_GREY * 2.0 ** metered_ev(stock, ei)
    out = []
    for layer in stock.layers:
        # On a uniform field halation adds its full strength, since its kernel sums to 1.
        h = base * (1.0 + layer.halation) * 2.0 ** np.asarray(stops)
        out.append(np.log10(h))
    return np.array(out, dtype=np.float32)


def develop(latent: LatentImage, settings: DevelopSettings) -> Negative:
    stock = get_stock(latent.meta["stock"])
    plan = plan_development(stock, settings)
    pitch = float(latent.meta["pitch_um"])
    log.info("developing %s in %s for %.2f min at %.1f °C (%s agitation)", stock.name,
             plan.developer.name, plan.minutes, plan.temp_c, plan.agitation)
    emulsion = build_emulsion(stock, plan)
    progress = development_progress(emulsion, stock, plan, latent.log_exposure, pitch)
    seed = latent.meta["seed"] if settings.seed is None else settings.seed
    density = sample_grain(emulsion, stock, latent.log_exposure, progress, pitch, seed,
                           plan.developer.solvent)
    if stock.kind == "color":
        density = coupler_dye(density, stock.coupler_max)

    card = uniform_densities(emulsion, stock, plan,
                             card_exposures(stock, latent.meta["ei"], CARD_STOPS))
    unexposed = uniform_densities(emulsion, stock, plan,
                                  np.full((emulsion.layers, 1), -8.0, dtype=np.float32))
    meta = {
        key: latent.meta[key]
        for key in ("stock", "film_format", "pitch_um", "ev", "ei", "camera_filter",
                    "headroom", "input_contrast", "seed", "height", "width", "program_version")
    }
    meta.update({
        "developer": plan.developer.key,
        "minutes": plan.minutes,
        "temp_c": plan.temp_c,
        "agitation": plan.agitation,
        "push": plan.push,
        "grain_seed": seed,
        "card_stops": list(CARD_STOPS),
        "card_density": card.tolist(),
        "dmin": unexposed[:, 0].tolist(),
    })
    return Negative(density.astype(np.float32), meta)
