"""Silver halide grain physics and its tabulation into lookup tables.

The model follows one grain from exposure to development:

1. Photon absorption (hit theory). A grain with projected area a and sensitivity e, exposed
   to H, absorbs a Poisson-distributed number of photons m with mean s0 * e * a * H. Bigger
   grains catch more light, which is why fast film has big grains.
2. Latent image. A grain that absorbed m photons carries a latent-image speck whose size grows
   with m. Bigger specks start developing sooner: the induction time is
   tau(m) = induction * (latent_threshold / m) ** induction_power, so grains near the
   threshold only develop with long or active development. That is where push processing
   finds its (small) extra speed.
3. Development. Once started, the developed fraction of the grain's silver is
   f = 1 - exp(-r * (I - tau)), where I is the development progress (see chemistry.py) and r
   falls with grain size, because large grains take longer to reduce completely. Less
   progress means every grain is less complete, which is why contrast rises with time.
4. Fog. A few grains (more of the large ones) carry spontaneous development centres and
   develop slowly whether exposed or not.
5. Density. A developed grain blocks light over covering * a, adding 0.434 * covering * a of
   density-times-area (Nutting's law); in colour film this is the dye cloud it forms.

Grains lie at random in the film plane, so the number of each kind in a pixel of area A is
Poisson distributed. The pixel density then has mean mu and variance nu / A with
mu = sum(n * delta * E[f]) and nu = sum(n * delta**2 * E[f**2]). Both depend only on the log
exposure and the development progress, so they are tabulated once for each sublayer, summed
over a log-normal spread of grain sizes and per-grain sensitivities.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

import numpy as np
from numpy.polynomial.hermite import hermgauss
from scipy.optimize import brentq
from scipy.special import gammainc, gammaln

from .chemistry import AGITATION, apply_dir_inhibition, get_developer, run_development
from .stocks import FilmStock, Sublayer, get_stock

LOGH_MIN = -9.0
LOGH_MAX = 5.5
LOGH_STEP = 1.0 / 64.0
PROGRESS_POINTS = 72
# Photon counts 0..HIT_BINS-1 are tracked separately; higher counts share the last bin.
HIT_BINS = 14
# Fog centres start developing at this progress and develop at this fraction of the rate of
# latent-image grains.
FOG_INDUCTION = 0.45
FOG_RATE = 0.6
MID_GREY = 0.18


@dataclass(frozen=True)
class GrainClasses:
    """A sublayer's grain population, discretised by size and sensitivity."""

    number: np.ndarray  # relative number per µm² (before the layer's calibration scale)
    sens: np.ndarray  # mean photon hits per grain at relative exposure 1 (before calibration)
    delta: np.ndarray  # density * µm² added by one fully developed grain
    rate: np.ndarray  # development rate constant
    fog: np.ndarray  # relative chance of carrying a fog centre
    diameter: np.ndarray


def grain_classes(sub: Sublayer, stock: FilmStock, sizes: int = 5, sens_nodes: int = 9
                  ) -> GrainClasses:
    """Discretise the log-normal size and sensitivity distributions with Gauss-Hermite nodes."""
    xs, ws = hermgauss(sizes)
    xe, we = hermgauss(sens_nodes)
    xs, ws = xs * np.sqrt(2.0), ws / np.sqrt(np.pi)
    xe, we = xe * np.sqrt(2.0), we / np.sqrt(np.pi)

    diameter = sub.grain_um * np.exp(sub.spread * xs)
    area = np.pi / 4.0 * diameter**2
    # Sensitivity per unit area such that a median grain sits sub.speed stops from a median
    # grain of a 1 µm² reference; calibration later fixes the absolute scale per layer.
    median_area = np.pi / 4.0 * sub.grain_um**2
    per_area = 2.0**sub.speed / median_area
    spread = 2.0 ** (sub.speed_spread * xe)

    number = np.outer(ws, we).ravel()
    sens = np.outer(area * per_area, spread).ravel()
    delta = np.repeat(0.434 * sub.covering * area, sens_nodes)
    rate = np.repeat(stock.dev_rate / np.sqrt(diameter), sens_nodes)
    fog = np.repeat(area, sens_nodes)
    number = number * sub.share / np.sum(number * delta)
    return GrainClasses(number, sens, delta, rate, fog, np.repeat(diameter, sens_nodes))


def induction_times(stock: FilmStock, scale: float) -> np.ndarray:
    """Progress at which a grain with m absorbed photons starts developing, m = 0..HIT_BINS."""
    hits = np.arange(HIT_BINS + 1, dtype=np.float64)
    with np.errstate(divide="ignore"):
        tau = scale * stock.induction * (stock.latent_threshold / hits) ** stock.induction_power
    tau[0] = np.inf
    return tau


def hit_distribution(mean_hits: np.ndarray) -> np.ndarray:
    """Poisson probabilities of 0..HIT_BINS-1 hits plus the tail, shape (..., HIT_BINS + 1)."""
    lam = np.asarray(mean_hits, dtype=np.float64)[..., None]
    m = np.arange(HIT_BINS, dtype=np.float64)
    with np.errstate(divide="ignore"):
        log_pmf = m * np.log(lam) - lam - gammaln(m + 1.0)
    pmf = np.exp(np.nan_to_num(log_pmf, nan=-np.inf))
    tail = gammainc(HIT_BINS, lam)
    return np.concatenate([pmf, tail], axis=-1)


def _moments(classes: GrainClasses, logh: np.ndarray, progress: np.ndarray, stock: FilmStock,
             induction_scale: float, light: float) -> tuple[np.ndarray, ...]:
    """Tabulate latent and fog parts of mean and second moment, each shaped (logh, progress).

    The fog part is kept separate because calibration scales it linearly afterwards.
    """
    exposure = 10.0 ** logh * light
    tau = induction_times(stock, induction_scale)
    lat_mean = np.zeros((logh.size, progress.size))
    fog_mean = np.zeros_like(lat_mean)
    lat_m2 = np.zeros_like(lat_mean)
    fog_m2 = np.zeros_like(lat_mean)
    started = np.clip(progress[None, :] - tau[:, None], 0.0, None)
    fog_started = np.clip(progress - FOG_INDUCTION * induction_scale, 0.0, None)
    for c in range(classes.number.size):
        hits = hit_distribution(exposure * classes.sens[c])
        f_lat = 1.0 - np.exp(-classes.rate[c] * started)
        f_fog = 1.0 - np.exp(-classes.rate[c] * FOG_RATE * fog_started)
        f_any = np.maximum(f_lat, f_fog[None, :])
        weight = classes.number[c] * classes.delta[c]
        lat_mean += weight * (hits @ f_lat)
        fog_mean += weight * classes.fog[c] * (hits @ (f_any - f_lat))
        lat_m2 += weight * classes.delta[c] * (hits @ f_lat**2)
        fog_m2 += weight * classes.delta[c] * classes.fog[c] * (hits @ (f_any**2 - f_lat**2))
    return lat_mean, fog_mean, lat_m2, fog_m2


class Emulsion:
    """Lookup tables for every sublayer of a stock, plus its calibration.

    Tables are indexed by log10 of the layer's relative exposure (mid grey metered at box
    speed is 0.18) and by development progress. Values are density for the mean table and
    density² * µm² for the second-moment table, so a pixel of area A has variance m2 / A.
    """

    def __init__(self, stock: FilmStock, induction_scale: float = 1.0, fog_scale: float = 1.0,
                 max_progress: float = 1.5):
        self.stock = stock
        self.fog_scale = fog_scale
        self.logh = np.arange(LOGH_MIN, LOGH_MAX + 1e-9, LOGH_STEP)
        self.progress = np.linspace(0.0, max_progress, PROGRESS_POINTS)
        self.progress_step = self.progress[1]
        self.max_progress = max_progress
        self.classes = [[grain_classes(sub, stock) for sub in layer.sublayers]
                        for layer in stock.layers]
        self.parts = [
            [_moments(gc, self.logh, self.progress, stock, induction_scale, sub.light)
             for gc, sub in zip(classes, layer.sublayers, strict=True)]
            for classes, layer in zip(self.classes, stock.layers, strict=True)
        ]
        layers = len(stock.layers)
        self.set_calibration(np.zeros(layers), np.ones(layers), np.zeros(layers))

    @property
    def layers(self) -> int:
        return len(self.stock.layers)

    def set_calibration(self, shift: np.ndarray, scale: np.ndarray, fog_k: np.ndarray) -> None:
        """shift: log10 sensitivity factor; scale: grain number factor; fog_k: fog centre rate."""
        self.shift = np.asarray(shift, dtype=np.float64)
        self.scale = np.asarray(scale, dtype=np.float64)
        self.fog_k = np.asarray(fog_k, dtype=np.float64)
        self.sub_mean: list[list[np.ndarray]] = []
        self.sub_m2: list[list[np.ndarray]] = []
        self.layer_table: list[np.ndarray] = []
        for i, parts in enumerate(self.parts):
            fog = self.fog_k[i] * self.fog_scale
            means = [(self.scale[i] * (p[0] + fog * p[1])).astype(np.float32) for p in parts]
            m2s = [(self.scale[i] * (p[2] + fog * p[3])).astype(np.float32) for p in parts]
            self.sub_mean.append(means)
            self.sub_m2.append(m2s)
            self.layer_table.append(np.sum(means, axis=0, dtype=np.float32))

    # -- table lookup ---------------------------------------------------------------------

    def index(self, layer: int, logh: np.ndarray, progress: np.ndarray
              ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Flat table index and interpolation weights for bilinear lookups."""
        n_h, n_i = self.logh.size, self.progress.size
        x = (np.asarray(logh, dtype=np.float32) + np.float32(self.shift[layer] - LOGH_MIN)) \
            * np.float32(1.0 / LOGH_STEP)
        np.clip(x, 0.0, n_h - 1.001, out=x)
        y = np.asarray(progress, dtype=np.float32) * np.float32(1.0 / self.progress_step)
        y = np.clip(y, 0.0, n_i - 1.001)
        ix = x.astype(np.int32)
        iy = y.astype(np.int32)
        x -= ix
        y -= iy
        return ix * n_i + iy, x, y

    def gather(self, table: np.ndarray, idx: tuple[np.ndarray, np.ndarray, np.ndarray]
               ) -> np.ndarray:
        flat_idx, fx, fy = idx
        n_i = table.shape[1]
        flat = table.ravel()
        a = flat[flat_idx]
        b = flat[flat_idx + 1]
        c = flat[flat_idx + n_i]
        d = flat[flat_idx + n_i + 1]
        top = a + (b - a) * fy
        bottom = c + (d - c) * fy
        return top + (bottom - top) * fx

    def layer_mean(self, layer: int, logh: np.ndarray, progress: np.ndarray) -> np.ndarray:
        """Expected density of a layer (all sublayers, fog included)."""
        return self.gather(self.layer_table[layer], self.index(layer, logh, progress))

    def unit(self, layer: int, part: int, logh: np.ndarray, progress: np.ndarray) -> np.ndarray:
        """Uncalibrated latent (part 0) or fog (part 1) mean, summed over sublayers (float64)."""
        table = np.sum([p[part] for p in self.parts[layer]], axis=0)
        x = np.clip((np.asarray(logh, dtype=np.float64) - LOGH_MIN) / LOGH_STEP,
                    0.0, self.logh.size - 1.001)
        y = np.clip(np.asarray(progress, dtype=np.float64) / self.progress_step,
                    0.0, self.progress.size - 1.001)
        ix, iy = x.astype(np.int64), y.astype(np.int64)
        fx, fy = x - ix, y - iy
        top = table[ix, iy] * (1 - fy) + table[ix, iy + 1] * fy
        bottom = table[ix + 1, iy] * (1 - fy) + table[ix + 1, iy + 1] * fy
        return top * (1 - fx) + bottom * fx


def coupler_dye(silver_density: np.ndarray, coupler_max: float) -> np.ndarray:
    """Dye formed from developed silver; it saturates as the layer runs out of coupler."""
    return coupler_max * -np.expm1(-silver_density / coupler_max)


def coupler_silver(dye_density: float, coupler_max: float) -> float:
    """Inverse of coupler_dye."""
    return float(-coupler_max * np.log1p(-dye_density / coupler_max))


@cache
def calibration(stock_key: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sensitivity shift, grain number scale and fog rate for each layer of a stock.

    Chosen so that, after the reference development and seen on a neutral grey patch, every
    layer gives the stock's fog density without exposure, its speed density at the ISO speed
    point and its mid density at a metered mid grey. Everything else about the curve (toe,
    gradient, shoulder, latitude) follows from the grain populations.
    """
    stock = get_stock(stock_key)
    dev = get_developer(stock.reference_developer)
    emulsion = Emulsion(stock, dev.induction, dev.fog, max_progress=1.3)
    layers = emulsion.layers

    x_zero = LOGH_MIN + 0.5
    x_mid = np.log10(MID_GREY)
    x_speed = x_mid - stock.speed_stops * np.log10(2.0)
    logh = np.tile(np.array([x_zero, x_speed, x_mid], dtype=np.float32), (layers, 1))

    if stock.kind == "color":
        fog_t = coupler_silver(stock.fog, stock.coupler_max)
        speed_t = coupler_silver(stock.fog + stock.speed_density, stock.coupler_max) - fog_t
        mid_t = coupler_silver(stock.fog + stock.mid_density, stock.coupler_max) - fog_t
    else:
        fog_t, speed_t, mid_t = stock.fog, stock.speed_density, stock.mid_density

    shift = np.zeros(layers)
    scale = np.ones(layers)
    fog_k = np.zeros(layers)
    minutes = dev.time_ref * stock.dev_time_factor
    for _ in range(12):
        emulsion.set_calibration(shift, scale, fog_k)
        progress = run_development(emulsion.layer_mean, logh, minutes, 1.0 / minutes,
                                   dev.exhaustion, AGITATION["intermittent"])
        progress = apply_dir_inhibition(emulsion.layer_mean, logh, progress, stock.dir_self,
                                        stock.dir_cross, stock.dir_um)
        new_shift, new_scale, new_fog = shift.copy(), scale.copy(), fog_k.copy()
        for i in range(layers):
            new_shift[i], new_scale[i], new_fog[i] = _calibrate_layer(
                emulsion, i, progress[i], (x_zero, x_speed, x_mid), (fog_t, speed_t, mid_t),
                fog_k[i] * dev.fog, dev.fog, stock_key)
        converged = (np.abs(new_shift - shift).max() < 1e-4
                     and np.abs(new_scale / scale - 1).max() < 1e-4)
        shift, scale, fog_k = new_shift, new_scale, new_fog
        if converged:
            break
    return shift, scale, fog_k


def _calibrate_layer(emulsion: Emulsion, i: int, progress: np.ndarray,
                     points: tuple[float, float, float], targets: tuple[float, float, float],
                     fog_weight: float, fog_scale: float, stock_key: str
                     ) -> tuple[float, float, float]:
    """One layer's shift, scale and fog rate, holding its development progress fixed."""
    x_zero, x_speed, x_mid = points
    fog_t, speed_t, mid_t = targets
    p_zero, p_speed, p_mid = (float(v) for v in progress)

    def total(x: float, p: float, s: float) -> float:
        return float(emulsion.unit(i, 0, x + s, p) + fog_weight * emulsion.unit(i, 1, x + s, p))

    def net(x: float, p: float, s: float) -> float:
        return total(x, p, s) - total(x_zero, p_zero, s)

    def mismatch(s: float) -> float:
        ratio = net(x_mid, p_mid, s) / max(net(x_speed, p_speed, s), 1e-30)
        return np.log(max(ratio, 1e-30)) - np.log(mid_t / speed_t)

    # Walk down from a sensitivity where the curve is saturated until the ratio is too large.
    # Starting far down instead would compare fog with fog and drown the signal in rounding.
    low = 5.5
    while mismatch(low) < 0.0:
        low -= 0.5
        if low < -6.0:
            raise RuntimeError(f"cannot calibrate {stock_key}: speed point unreachable")
    shift = brentq(mismatch, low, low + 0.5, xtol=1e-6)
    scale = mid_t / net(x_mid, p_mid, shift)
    fog_unit = float(emulsion.unit(i, 1, x_zero + shift, p_zero)) * fog_scale
    return shift, scale, fog_t / (scale * fog_unit)
