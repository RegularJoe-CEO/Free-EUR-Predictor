"""DJ Basin water does not carry a partial first-month producing rate into later months."""

import json
from pathlib import Path

import numpy as np
import pytest

from src.eur_predictor import EURPredictor

ROOT = Path(__file__).resolve().parents[1]


def _prior():
    table = json.loads((ROOT / "src" / "play_priors_water.json").read_text())
    return table["dj_basin"]


def test_shipped_dj_water_prior_keeps_both_partial_month_corrections():
    prior = _prior()
    assert prior["calendar_30"] is True
    assert prior["multi_uptime"] is True
    bakken = json.loads((ROOT / "src" / "play_priors_water.json").read_text())["middle_bakken"]
    assert "calendar_30" not in bakken
    assert "multi_uptime" not in bakken


def test_anchor_search_uses_the_calendar_average_rate():
    from backtest.priors import _anchor_curve

    prior = dict(_prior())
    case = {
        "window": "30d",
        "t": [15.5],
        "q": [800.0],
        "early_uptime": 0.25,
        "early_until": 31.0,
        "hday": {"12m": 365.0, "24m": 730.0, "36m": 1095.0},
        "actual": {"12m": 1.0, "24m": 1.0, "36m": 1.0, "eur": 1.0},
    }
    built = _anchor_curve(case, prior)
    assert built is not None
    assert built[0] == pytest.approx(200.0)


def test_partial_thirty_day_rate_is_the_calendar_average():
    prior = dict(_prior())
    prior.pop("one_anchor", None)
    predictor = EURPredictor()
    days = np.array([15.5])
    rates = np.array([800.0])
    packed, method = predictor.forecast_parameters(
        days, rates, prior, early_uptime=0.25, early_until=31.0, early_days=30.0,
    )
    assert method == "type_curve_prior"
    # The producing-day rate is scaled by uptime, and the first month is not scaled again.
    assert packed[3] == pytest.approx(1.0)
    bare = dict(prior)
    bare.pop("calendar_30")
    old, _method = predictor.forecast_parameters(
        days, rates, bare, early_uptime=0.25, early_until=31.0, early_days=30.0,
    )
    grid = np.arange(1, 366, dtype=float)
    new_rate = predictor.curve(grid, *packed)
    old_rate = predictor.curve(grid, *old)
    # After the first month the corrected curve sits near one quarter of the old one.
    assert float(new_rate[60]) < 0.4 * float(old_rate[60])
    # First-month volume stays on the observed calendar month, not the producing-day rate.
    assert float(np.trapezoid(new_rate[:31], grid[:31])) == pytest.approx(
        float(np.trapezoid(old_rate[:31], grid[:31])), rel=0.05
    )


def test_multi_point_forecast_scales_only_the_partial_first_month():
    prior = _prior()
    predictor = EURPredictor()
    days = np.array([15.5, 46.0, 76.5])
    rates = np.array([400.0, 180.0, 90.0])
    packed, _method = predictor.forecast_parameters(
        days, rates, prior, early_uptime=0.5, early_until=31.0, early_days=90.0,
    )
    assert packed[3] == pytest.approx(0.5)
    assert packed[4] == pytest.approx(31.0)
    bare = dict(prior)
    bare.pop("multi_uptime")
    old, _method = predictor.forecast_parameters(
        days, rates, bare, early_uptime=0.5, early_until=31.0, early_days=90.0,
    )
    assert old[3] == pytest.approx(1.0)
    grid = np.arange(1, 120, dtype=float)
    new_rate = predictor.curve(grid, *packed)
    old_rate = predictor.curve(grid, *old)
    assert float(new_rate[10]) == pytest.approx(0.5 * float(old_rate[10]), rel=1e-6)
    assert float(new_rate[40]) == pytest.approx(float(old_rate[40]), rel=1e-6)
