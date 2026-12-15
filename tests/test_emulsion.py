import numpy as np
import pytest

from film_processor.analysis import measure
from film_processor.development import (
    DevelopSettings,
    build_emulsion,
    plan_development,
    uniform_densities,
)
from film_processor.emulsion import LOGH_MIN, MID_GREY
from film_processor.stocks import STOCKS, get_stock


@pytest.mark.parametrize("key", list(STOCKS))
def test_calibration_hits_fog_speed_and_mid_grey(key):
    stock = get_stock(key)
    plan = plan_development(stock, DevelopSettings())
    emulsion = build_emulsion(stock, plan)
    x_mid = np.log10(MID_GREY)
    x_speed = x_mid - stock.speed_stops * np.log10(2.0)
    points = np.array([LOGH_MIN + 0.5, x_speed, x_mid], dtype=np.float32)
    density = uniform_densities(emulsion, stock, plan, np.tile(points, (emulsion.layers, 1)))
    for fog, speed, mid in density:
        assert fog == pytest.approx(stock.fog, abs=0.005)
        assert speed - fog == pytest.approx(stock.speed_density, abs=0.005)
        assert mid - fog == pytest.approx(stock.mid_density, abs=0.005)


@pytest.mark.parametrize("key", list(STOCKS))
def test_characteristic_curve_rises_and_is_long(key):
    report = measure(key)
    assert np.all(np.diff(report.density, axis=1) >= -1e-4)
    # Negative film has a long straight-ish section: gradients like real films, and at
    # least seven stops of latitude above the speed point before it flattens.
    assert np.all((report.gradient > 0.5) & (report.gradient < 0.85))
    seven_over = np.array([np.interp(7.0, report.stops, row) for row in report.density])
    six_over = np.array([np.interp(6.0, report.stops, row) for row in report.density])
    assert np.all(seven_over - six_over > 0.08)


def test_push_raises_contrast_speed_and_fog_and_pull_lowers_them():
    pull, normal, push = (measure("bw-400", DevelopSettings(push=p)) for p in (-1, 0, 1))
    assert pull.gradient[0] < normal.gradient[0] < push.gradient[0]
    assert pull.speed_point[0] > normal.speed_point[0] > push.speed_point[0]
    assert pull.fog[0] < normal.fog[0] < push.fog[0]


def test_bigger_grains_give_more_grain():
    grain = {key: measure(key).granularity.max() for key in ("bw-100", "bw-400", "bw-3200")}
    assert grain["bw-100"] < grain["bw-400"] < grain["bw-3200"]
