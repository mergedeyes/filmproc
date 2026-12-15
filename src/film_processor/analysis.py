"""Measurements of a simulated film: characteristic curves, speed, contrast, granularity."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .development import (
    DevelopSettings,
    build_emulsion,
    card_exposures,
    plan_development,
    uniform_densities,
)
from .emulsion import coupler_dye
from .stocks import get_stock

LOG2 = float(np.log10(2.0))
# Granularity is conventionally measured through a 48 µm circular aperture at density 1.0.
GRANULARITY_APERTURE_UM = 48.0


@dataclass
class FilmReport:
    stops: np.ndarray  # exposure relative to a metered mid grey
    density: np.ndarray  # (layers, stops), including base fog but not the film base
    layer_names: list[str]
    fog: np.ndarray
    speed_point: np.ndarray  # stops where the density first rises 0.10 (bw) / 0.15 above fog
    gradient: np.ndarray  # average gradient from mid grey to 3 stops over
    granularity: np.ndarray  # RMS granularity x 1000 at density 1.0 above fog
    minutes: float
    temp_c: float
    developer: str
    push: float


def measure(stock_key: str, settings: DevelopSettings | None = None,
            stops: np.ndarray | None = None) -> FilmReport:
    stock = get_stock(stock_key)
    settings = settings or DevelopSettings()
    plan = plan_development(stock, settings)
    emulsion = build_emulsion(stock, plan)
    if stops is None:
        stops = np.arange(-9.0, 12.01, 0.125)
    logh = card_exposures(stock, stock.iso, tuple(stops))
    density = uniform_densities(emulsion, stock, plan, logh)
    fog = uniform_densities(emulsion, stock, plan,
                            np.full((emulsion.layers, 1), -8.0, dtype=np.float32))[:, 0]
    net = density - fog[:, None]
    threshold = 0.10 if stock.kind == "bw" else 0.15
    speed = np.array([np.interp(threshold, row, stops) for row in net])
    mid = np.array([np.interp(0.0, stops, row) for row in net])
    over = np.array([np.interp(3.0, stops, row) for row in net])
    gradient = (over - mid) / (3.0 * LOG2)
    granularity = _granularity(emulsion, stock, plan, logh, net)
    return FilmReport(stops, density, [layer.name for layer in stock.layers], fog, speed,
                      gradient, granularity, plan.minutes, plan.temp_c, plan.developer.key,
                      plan.push)


def _granularity(emulsion, stock, plan, logh: np.ndarray, net: np.ndarray) -> np.ndarray:
    from .chemistry import AGITATION, apply_dir_inhibition, run_development

    progress = run_development(emulsion.layer_mean, logh, plan.minutes, plan.rate,
                               plan.developer.exhaustion, AGITATION[plan.agitation])
    if stock.kind == "color":
        progress = apply_dir_inhibition(emulsion.layer_mean, logh, progress, stock.dir_self,
                                        stock.dir_cross, stock.dir_um)
    area = np.pi * (GRANULARITY_APERTURE_UM / 2.0) ** 2
    out = []
    for i in range(emulsion.layers):
        idx = emulsion.index(i, logh[i], progress[i])
        var = sum(emulsion.gather(t, idx) for t in emulsion.sub_m2[i]) / area
        var = var * (1.0 - plan.developer.solvent) ** 2
        if stock.kind == "color":
            silver = emulsion.layer_mean(i, logh[i], progress[i])
            # Dye saturation flattens the noise along with the density.
            slope = np.gradient(coupler_dye(silver, stock.coupler_max)) / np.maximum(
                np.gradient(silver), 1e-9)
            var = var * slope**2
        j = min(int(np.searchsorted(net[i], 1.0)), net.shape[1] - 1)
        out.append(1000.0 * float(np.sqrt(var[j])))
    return np.array(out)
