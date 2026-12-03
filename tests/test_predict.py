"""The app forecast: units, the economic limit, the sample well, and one rate."""

import math
import subprocess
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import OptimizeWarning, curve_fit

from backtest.models import (
    APP_FORECAST_DAYS,
    ECONOMIC_LIMIT_BBLPD,
    fit_modified_arps,
    integrate_daily,
    modified_arps_rate,
)
from src.eur_predictor import EURPredictor


def test_sample_well_loads_and_predicts():
    df = pd.read_csv("sample_well.csv")
    assert {"days", "rate_bblpd"} <= set(df.columns)
    assert len(df) >= 45
    assert df["days"].is_monotonic_increasing
    assert (df["rate_bblpd"] > 0).all()

    result = EURPredictor().predict(df, early_days=45)
    assert result["ok"] is True
    assert result["method"] == "modified_hyperbolic"
    assert result["n_points"] == 45
    assert EURPredictor.b_min <= result["b"] <= EURPredictor.b_max
    assert result["eur_volume"] > 0
    assert result["eur_thousands"] == pytest.approx(result["eur_volume"] / 1000.0)
    assert result["rate"].min() >= ECONOMIC_LIMIT_BBLPD - 1e-6
    assert result["eur_volume"] == pytest.approx(float(np.trapezoid(result["rate"], result["days"])))


def test_eur_is_barrels_and_mbo_is_barrels_over_1000():
    days = np.array([30.0, 60.0, 90.0, 120.0, 150.0, 180.0])
    qi, di, b = 800.0, 0.004, 0.8
    rate = EURPredictor().arps_hyperbolic(days, qi, di, b)
    df = pd.DataFrame({"days": days, "rate_bblpd": rate})
    result = EURPredictor().predict(df, early_days=180)
    barrels = integrate_daily(
        lambda t: modified_arps_rate(t, result["qi"], result["di"], result["b"]),
        APP_FORECAST_DAYS,
        q_limit=ECONOMIC_LIMIT_BBLPD,
        max_day=APP_FORECAST_DAYS,
    )
    assert result["eur_volume"] == pytest.approx(barrels)
    assert result["eur_thousands"] == pytest.approx(barrels / 1000.0)
    # The previous print divided the 30-year integral by 365 and called it MBO.
    assert result["eur_thousands"] != pytest.approx(barrels / 365.0, rel=0.05)


def test_economic_limit_is_applied():
    days = np.array([30.0, 60.0, 90.0, 120.0])
    rate = EURPredictor().arps_hyperbolic(days, 800.0, 0.004, 0.8)
    df = pd.DataFrame({"days": days, "rate_bblpd": rate})
    tighter = EURPredictor(economic_limit=50).predict(df, early_days=120)
    looser = EURPredictor(economic_limit=10).predict(df, early_days=120)
    assert tighter["eur_volume"] < looser["eur_volume"]
    assert tighter["economic_limit"] == 50


def test_one_rate_is_a_type_curve_prior():
    result = EURPredictor().predict(pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0]}))
    assert result["ok"] is True
    assert result["method"] == "type_curve_prior"
    assert result["b"] == pytest.approx(EURPredictor.prior_b)
    effective = 1.0 - math.exp(-result["di"] * 365.0)
    assert effective == pytest.approx(EURPredictor.prior_effective_annual)
    q_at_point = float(EURPredictor().arps_hyperbolic(15.0, result["qi"], result["di"], result["b"]))
    assert q_at_point == pytest.approx(800.0)
    assert "not a fit" in result["reason"]


def test_no_positive_rate_is_not_a_forecast():
    result = EURPredictor().predict(pd.DataFrame({"days": [15.0], "rate_bblpd": [0.0]}))
    assert result["ok"] is False
    assert result["method"] == "not_enough_data"
    assert result["eur_volume"] is None


def test_fit_matches_the_modified_arps_baseline():
    days = np.linspace(15.0, 180.0, 6)
    rate = modified_arps_rate(days, 1600.0, 0.004, 0.9)
    got = EURPredictor().fit(days, rate)
    baseline = fit_modified_arps(days, rate)
    np.testing.assert_allclose(got, baseline, rtol=1e-8, atol=1e-8)
    assert got[2] <= EURPredictor.b_max + 1e-9


def test_b_above_the_cap_is_not_returned():
    # Three early rates of a b=1.8 hyperbola. The old b<=2 bound recovers that
    # b. The app cap holds the fit at 1.2.
    days = np.array([15.0, 45.0, 75.0])
    predictor = EURPredictor()
    rate = predictor.arps_hyperbolic(days, 2000.0, 0.003, 1.8)
    result = predictor.predict(pd.DataFrame({"days": days, "rate_bblpd": rate}), early_days=75)
    assert result["ok"] is True
    assert result["b"] == pytest.approx(EURPredictor.b_max, abs=1e-3)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OptimizeWarning)
        free, _ = curve_fit(
            predictor.arps_hyperbolic,
            days,
            rate,
            p0=[2000.0, 0.001, 1.0],
            bounds=(0, [10000.0, 1.0, 2.0]),
            maxfev=8000,
        )
    assert free[2] > 1.5


def test_streamlit_sample_well_shows_the_forecast():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=60)
    app.run()
    assert not app.exception
    app.checkbox[0].check().run()
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception
    assert app.metric
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    assert "MBO" in shown
    assert "2,850" not in shown
    assert "+18%" not in shown
    assert not any("P50" in metric.label or "P10" in metric.label for metric in app.metric)


def test_run_eur_prints_barrels_and_mbo():
    completed = subprocess.run(
        [sys.executable, "run_eur.py", "sample_well.csv", "--days=45"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "bbl" in completed.stdout
    assert "MBO" in completed.stdout
    assert "modified_hyperbolic" in completed.stdout
