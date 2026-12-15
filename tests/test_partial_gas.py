"""A rising 60-day gas pair no longer anchors the type curve on a partial first month."""

import json
from pathlib import Path

import numpy as np
import pytest

from src.eur_predictor import EURPredictor
from ui.forecast import compute_case, method_note, parameter_text
from ui.parse_production import load_production

ROOT = Path(__file__).resolve().parents[1]


def _gas_prior(play):
    table = json.loads((ROOT / "src" / "play_priors_gas.json").read_text())
    return table[play]


def _eur(prior, rates, early_days=60.0, first_year=2014):
    predictor = EURPredictor(economic_limit=50.0)
    frame_days = np.array([15.5, 45.5], dtype=float)
    packed, method = predictor.forecast_parameters(
        frame_days, np.asarray(rates, dtype=float), prior,
        early_days=early_days, first_year=first_year,
    )
    grid = np.arange(1, 1096, dtype=float)
    rate = np.asarray(predictor.curve(grid, *packed), dtype=float)
    volume = float(np.trapezoid(rate, grid))
    return method, volume, packed, predictor


def test_midland_rising_pair_declines_from_the_second_month():
    prior = _gas_prior("midland")
    assert prior["partial_60"] == {"mode": "stitch", "b": 1.2, "de": 0.7}
    bare = dict(prior)
    bare.pop("partial_60")
    rates = np.array([1.83870968, 814.68965517])
    old_method, old_volume, _old, _predictor = _eur(bare, rates, first_year=2016)
    method, volume, packed, predictor = _eur(prior, rates, first_year=2016)
    assert old_method == "type_curve_prior"
    assert method == "partial_decline"
    assert old_volume < 20_000
    assert volume > 200_000
    # The tail starts at the second rate. The first-year scale begins on that day.
    at_join = float(predictor.curve(np.array([45.5]), *packed)[0])
    assert at_join > 800.0
    later = float(predictor.curve(np.array([200.0]), *packed)[0])
    assert later < at_join


def test_dj_rising_pair_matches_the_window_volume():
    prior = _gas_prior("dj_basin")
    assert prior["partial_60"]["mode"] == "cumulative"
    rates = np.array([40.0, 220.0])
    method, _volume, packed, predictor = _eur(prior, rates)
    assert method == "window_type_curve"
    grid = np.arange(1, 61, dtype=float)
    integral = float(np.trapezoid(predictor.curve(grid, *packed), grid))
    # January-length 31 days at 40 plus February-length 29 days at 220.
    observed = 40.0 * 31.0 + 220.0 * 29.0
    assert integral == pytest.approx(observed, rel=0.02)


def test_day_numbered_months_still_scale_to_the_window():
    prior = _gas_prior("dj_basin")
    predictor = EURPredictor()
    days = np.array([30.0, 60.0])
    rates = np.array([40.0, 220.0])
    packed, method = predictor.forecast_parameters(days, rates, prior, early_days=60.0)
    assert method == "window_type_curve"
    grid = np.arange(1, 61, dtype=float)
    integral = float(np.trapezoid(predictor.curve(grid, *packed), grid))
    assert integral == pytest.approx(40.0 * 30.0 + 220.0 * 30.0, rel=0.02)


def test_a_declining_pair_and_a_longer_window_stay_on_the_old_curve():
    prior = _gas_prior("midland")
    predictor = EURPredictor()
    _packed, method = predictor.forecast_parameters(
        np.array([15.5, 45.5]), np.array([800.0, 400.0]), prior, early_days=60.0,
    )
    assert method == "modified_hyperbolic"
    _packed, method = predictor.forecast_parameters(
        np.array([15.5, 45.5, 75.5]), np.array([20.0, 800.0, 600.0]), prior, early_days=90.0,
    )
    assert method != "partial_decline"
    bakken = _gas_prior("middle_bakken")
    assert "partial_60" not in bakken
    _packed, method = predictor.forecast_parameters(
        np.array([15.5, 45.5]), np.array([10.0, 400.0]), bakken, early_days=60.0,
    )
    assert method == "type_curve_prior"


def test_the_page_states_the_rule_without_a_warning():
    parsed = load_production("Date,Oil (BBL),Gas (MCF)\nJan 2016,100,57\nFeb 2016,4000,23626\n")
    case = compute_case(
        parsed, fit_window=60, play="midland", rate_col="rate_mscfd", economic_limit=50,
    )
    assert case.ok
    assert case.method == "partial_decline"
    text = parameter_text(case) + " " + method_note(case)
    lowered = text.lower()
    for word in ("fail", "fault", "caveat", "warning", "error"):
        assert word not in lowered
    assert "second month" in lowered
    dj = load_production("Date,Oil (BBL),Gas (MCF)\nJan 2016,800,1200\nFeb 2016,900,6600\n")
    dj_case = compute_case(
        dj, fit_window=60, play="dj_basin", rate_col="rate_mscfd", economic_limit=50,
    )
    assert dj_case.ok
    assert dj_case.method == "window_type_curve"
    dj_text = (parameter_text(dj_case) + " " + method_note(dj_case)).lower()
    for word in ("fail", "fault", "caveat", "warning", "error"):
        assert word not in dj_text
