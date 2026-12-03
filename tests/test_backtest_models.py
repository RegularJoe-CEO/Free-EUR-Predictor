"""Fitter behavior: formulas, a synthetic recovery, and the app's predict path."""

import math

import numpy as np
import pandas as pd
import pytest

from src.eur_predictor import EURPredictor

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


def test_current_app_fit_matches_modified_arps_and_stops_at_the_limit():
    qi, di, b = 900.0, 0.002, 1.1
    t = _monthly_grid(8)
    q = arps_hyperbolic_rate(t, qi, di, b)
    got = fit_current_app(t, q)
    np.testing.assert_allclose(got, fit_modified_arps(t, q), rtol=1e-8, atol=1e-8)
    assert got[2] <= EURPredictor.b_max + 1e-9
    barrels = integrate_daily(
        lambda time: current_app_rate(time, *got),
        APP_FORECAST_DAYS,
        q_limit=ECONOMIC_LIMIT_BBLPD,
        max_day=APP_FORECAST_DAYS,
    )
    manual = EURPredictor().cumulative(*got, q_limit=ECONOMIC_LIMIT_BBLPD)[0]
    assert barrels == pytest.approx(manual)
    np.testing.assert_allclose(
        current_app_rate(np.linspace(1, 8000, 40), *got),
        modified_arps_rate(np.linspace(1, 8000, 40), *got),
    )


def test_current_app_rejects_a_window_with_no_positive_rate():
    with pytest.raises(Exception):
        fit_current_app([15.0], [0.0])


def test_one_monthly_point_uses_the_type_curve_prior():
    # One RRC month cannot identify qi, di, and b. The app scales a fixed
    # type curve through that rate and the scoreboard records that forecast.
    params = fit_current_app([15.0], [800.0])
    assert len(params) == 3
    assert params[2] == pytest.approx(EURPredictor.prior_b)
    effective = 1.0 - math.exp(-params[1] * 365.0)
    assert effective == pytest.approx(EURPredictor.prior_effective_annual)
    q_at_point = float(arps_hyperbolic_rate(15.0, *params))
    assert q_at_point == pytest.approx(800.0)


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
    assert EURPredictor.forecast_days == APP_FORECAST_DAYS
    assert EURPredictor().economic_limit == ECONOMIC_LIMIT_BBLPD
    assert math.isclose(dmin_per_day(0.06) * 365, -math.log(0.94))
