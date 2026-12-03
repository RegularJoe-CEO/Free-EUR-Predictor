"""Fitter behavior: formulas, a synthetic recovery, and the app's own curve_fit path."""

import math

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import curve_fit

from src.eur_predictor import EURPredictor
import src.eur_predictor as model_module

from backtest.models import (
    B_MAX,
    ECONOMIC_LIMIT_BBLPD,
    APP_FORECAST_DAYS,
    arps_hyperbolic_rate,
    current_app_rate,
    dmin_per_day,
    duong_rate,
    fit_current_app,
    fit_duong,
    fit_modified_arps,
    fit_sepd,
    integrate_daily,
    modified_arps_rate,
    sepd_rate,
)


def _monthly_grid(n_months, days=30.5):
    end = np.cumsum(np.full(n_months, days))
    return end - days / 2.0


def test_economic_limit_matches_the_value_the_app_stores():
    assert EURPredictor().economic_limit == ECONOMIC_LIMIT_BBLPD


def test_modified_arps_switches_to_six_percent_effective():
    dmin = dmin_per_day(0.06)
    qi, di, b = 1000.0, 0.01, 0.8
    t_switch = (di / dmin - 1.0) / (b * di)
    q_switch = float(modified_arps_rate(t_switch, qi, di, b))
    q_later = float(modified_arps_rate(t_switch + 365.0, qi, di, b))
    assert q_later / q_switch == pytest.approx(0.94, rel=1e-6)
    # Before the switch the curve is still the pure hyperbolic.
    t_early = t_switch * 0.5
    assert float(modified_arps_rate(t_early, qi, di, b)) == pytest.approx(
        float(arps_hyperbolic_rate(t_early, qi, di, b))
    )


def test_modified_arps_fit_recovers_a_hyperbolic_series():
    truth = (1600.0, 0.004, 0.9)
    t = _monthly_grid(18)
    q = arps_hyperbolic_rate(t, *truth)
    qi, di, b = fit_modified_arps(t, q)
    assert b <= B_MAX + 1e-9
    assert qi == pytest.approx(truth[0], rel=0.05)
    assert di == pytest.approx(truth[1], rel=0.08)
    assert b == pytest.approx(truth[2], rel=0.08)


def test_duong_rate_is_q1_at_day_one_and_fits_a_long_series():
    assert float(duong_rate(1.0, 2000.0, 0.8, 1.2)) == pytest.approx(2000.0)
    truth = (2000.0, 0.8, 1.2)
    t = _monthly_grid(24)
    q = duong_rate(t, *truth)
    fitted = fit_duong(t, q)
    forecast = integrate_daily(lambda time: duong_rate(time, *fitted), 36 * 30.5)
    actual = integrate_daily(lambda time: duong_rate(time, *truth), 36 * 30.5)
    assert forecast == pytest.approx(actual, rel=0.05)


def test_sepd_fit_recovers_cumulative():
    truth = (1800.0, 500.0, 0.5)
    t = _monthly_grid(24)
    q = sepd_rate(t, *truth)
    fitted = fit_sepd(t, q)
    day = 36 * 30.5
    forecast = integrate_daily(lambda time: sepd_rate(time, *fitted), day)
    actual = integrate_daily(lambda time: sepd_rate(time, *truth), day)
    assert forecast == pytest.approx(actual, rel=0.05)


def test_current_app_fit_is_the_predict_curve_fit():
    qi, di, b = 900.0, 0.002, 1.1
    t = _monthly_grid(8)
    q = arps_hyperbolic_rate(t, qi, di, b)
    got = fit_current_app(t, q)
    direct, _ = curve_fit(
        EURPredictor().arps_hyperbolic,
        t,
        q,
        p0=[2000, 0.001, 1.0],
        bounds=(0, [10000, 1, 2]),
    )
    np.testing.assert_allclose(got, direct)
    barrels = integrate_daily(lambda time: current_app_rate(time, *got), 365.0)
    manual = float(np.trapezoid(current_app_rate(np.arange(1, 366), *got), np.arange(1, 366)))
    assert barrels == pytest.approx(manual)
    assert model_module.curve_fit is curve_fit


def test_current_app_restores_curve_fit_when_the_fit_fails():
    # A zero rate is dropped, so predict is never given a point and the fit raises.
    with pytest.raises(Exception):
        fit_current_app([15.0], [0.0])
    assert model_module.curve_fit is curve_fit


def test_current_app_returns_a_vector_on_one_monthly_point():
    # scipy curve_fit does not refuse a 3-parameter fit to one point. That is
    # what EURPredictor.predict will do with a single RRC month. The covariance
    # is not identified; the scoreboard still records the forecast.
    params = fit_current_app([15.0], [800.0])
    assert len(params) == 3
    assert np.all(np.isfinite(params))
    assert model_module.curve_fit is curve_fit


def test_economic_limit_keeps_a_non_monotone_forecast_until_the_last_day_above_it():
    def rate(t):
        t = np.asarray(t, dtype=float)
        q = np.full(t.shape, 10.0)
        q[(t >= 10) & (t <= 20)] = 100.0
        return q

    total = integrate_daily(rate, 40, q_limit=50)
    days = np.arange(1, 21)
    assert total == pytest.approx(float(np.trapezoid(rate(days), days)))


def test_app_forecast_length_matches_predict_arange():
    assert APP_FORECAST_DAYS == len(np.arange(1, 365 * 30))
    assert math.isclose(dmin_per_day(0.06) * 365, -math.log(0.94))
