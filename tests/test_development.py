from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from scipy.ndimage import gaussian_filter

from film_processor import chemistry
from film_processor.chemistry import AGITATION, apply_dir_inhibition, run_development
from film_processor.development import (
    DevelopSettings,
    build_emulsion,
    develop,
    development_progress,
    plan_development,
    sample_grain,
)
from film_processor.emulsion import MID_GREY
from film_processor.exposure import ExposureSettings, expose
from film_processor.optics import parallel_blur
from film_processor.stocks import get_stock


def _setup(key, agitation="intermittent", developer=None):
    stock = get_stock(key)
    plan = plan_development(stock, DevelopSettings(developer=developer, agitation=agitation))
    return stock, plan, build_emulsion(stock, plan)


def test_granularity_follows_selwyns_law():
    # RMS density fluctuation times the square root of the measuring area is a constant of
    # the film (Selwyn's law), so the grain must not change with the simulation resolution.
    stock, plan, emulsion = _setup("bw-400")
    logh = np.full((1, 192, 192), np.log10(MID_GREY), dtype=np.float32)
    values = []
    for pitch in (4.0, 8.0):
        progress = development_progress(emulsion, stock, plan, logh, pitch)
        density = sample_grain(emulsion, stock, logh, progress, pitch, 1, 0.0)
        values.append(density.std() * pitch)
    assert values[0] == pytest.approx(values[1], rel=0.08)


def test_stand_development_gives_stronger_edge_effects():
    # Next to a thin area, a dense area gets extra developer and comes out denser along the
    # edge (border effect). Less agitation means stronger effects, and a dilute developer
    # that exhausts quickly shows them most.
    pitch = 10.0
    logh = np.full((1, 16, 800), np.log10(MID_GREY) - 2.0, dtype=np.float32)
    logh[..., 400:] = np.log10(MID_GREY) + 1.0
    overshoot = {}
    for agitation in ("continuous", "stand"):
        stock, plan, emulsion = _setup("bw-400", agitation, "rodinal-1+50")
        progress = development_progress(emulsion, stock, plan, logh, pitch)
        density = emulsion.layer_mean(0, logh[0], progress[0]).mean(axis=0)
        overshoot[agitation] = density[405:420].mean() - density[700:780].mean()
    assert overshoot["stand"] > 0.05
    assert overshoot["stand"] > 5.0 * overshoot["continuous"]


def test_parallel_blur_matches_scipy():
    # Odd sizes, so the blocks do not divide the picture evenly.
    image = np.random.default_rng(1).random((123, 457), dtype=np.float32)
    with ThreadPoolExecutor(max_workers=4) as pool:
        blurred = parallel_blur(image, 2.7, pool)
    np.testing.assert_array_equal(blurred, gaussian_filter(image, 2.7, mode="nearest",
                                                           truncate=3.0))


def test_development_in_blocks_matches_one_piece(monkeypatch):
    # Big pictures spread every development step over the cores; that must not change a value.
    stock, plan, emulsion = _setup("color-400")
    noise = np.random.default_rng(0).normal(0.0, 1.0, (3, 400, 300))
    logh = (np.log10(MID_GREY) + noise).astype(np.float32)
    args = (emulsion.layer_mean, logh, plan.minutes, plan.rate, plan.developer.exhaustion,
            AGITATION[plan.agitation], 25.0)
    in_blocks = run_development(*args)
    monkeypatch.setattr(chemistry, "PARALLEL_MIN_VALUES", logh[0].size + 1)
    in_one_piece = run_development(*args)
    np.testing.assert_array_equal(in_blocks, in_one_piece)


def test_dir_inhibition_in_blocks_matches_one_piece(monkeypatch):
    stock, plan, emulsion = _setup("color-400")
    rng = np.random.default_rng(2)
    logh = (np.log10(MID_GREY) + rng.normal(0.0, 1.0, (3, 400, 300))).astype(np.float32)
    progress = rng.uniform(0.5, 1.5, logh.shape).astype(np.float32)
    args = (emulsion.layer_mean, logh, progress, stock.dir_self, stock.dir_cross, stock.dir_um,
            4.0)
    in_blocks = apply_dir_inhibition(*args)
    monkeypatch.setattr(chemistry, "PARALLEL_MIN_VALUES", logh[0].size + 1)
    in_one_piece = apply_dir_inhibition(*args)
    np.testing.assert_array_equal(in_blocks, in_one_piece)


def _grey_latent(seed=3, stock="bw-400"):
    image = np.full((48, 64, 3), 0.46, dtype=np.float32)
    return expose(image, ExposureSettings(stock=stock, seed=seed))


def test_grain_is_reproducible_with_a_seed():
    latent = _grey_latent()
    a = develop(latent, DevelopSettings())
    b = develop(latent, DevelopSettings())
    c = develop(latent, DevelopSettings(seed=99))
    np.testing.assert_array_equal(a.density, b.density)
    assert not np.array_equal(a.density, c.density)


def test_grain_does_not_depend_on_how_the_work_is_split(monkeypatch):
    # Small pictures draw every sublayer as a job of its own to use more cores. The same seed
    # must still give exactly the grain it gives when each row chunk is a single job.
    latent = _grey_latent(stock="color-400")
    split = develop(latent, DevelopSettings())
    monkeypatch.setattr(development, "GRAIN_SPLIT_CHUNKS", 0)
    whole = develop(latent, DevelopSettings())
    np.testing.assert_array_equal(split.density, whole.density)


def test_wrong_developer_kind_is_refused():
    with pytest.raises(ValueError, match="developer"):
        plan_development(get_stock("color-400"), DevelopSettings(developer="d76"))
