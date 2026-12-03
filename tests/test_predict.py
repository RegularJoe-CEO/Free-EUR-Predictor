"""The app forecast: units, the economic limit, the sample well, and one rate."""

import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.models import (
    ECONOMIC_LIMIT_BBLPD,
    fit_modified_arps,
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
    assert result["method"] == "modified_duong"
    assert result["n_points"] == 45
    assert result["m"] == pytest.approx(result["b"])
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
    barrels = float(np.trapezoid(result["rate"], result["days"]))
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


def test_bone_spring_90_day_window_blends_and_keeps_hyperbolic_names():
    # Three monthly midpoints are the scoreboard's 90-day window.
    days = np.array([15.0, 45.0, 75.0])
    predictor = EURPredictor()
    rate = predictor.arps_hyperbolic(days, 1200.0, 0.004, 0.6)
    result = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        play="bone_spring",
    )
    assert result["ok"] is True
    assert result["method"] == "blended"
    assert result["blend_weight"] == pytest.approx(0.75)
    assert result["m"] == pytest.approx(1.45)
    assert result["q1"] is not None and result["a"] is not None
    # qi, di, b stay the hyperbolic fit. They are not q1, a, m.
    hyperbolic = predictor.fit_modified_hyperbolic(days, rate)
    assert result["qi"] == pytest.approx(hyperbolic[0])
    assert result["di"] == pytest.approx(hyperbolic[1])
    assert result["b"] == pytest.approx(hyperbolic[2])
    assert result["qi"] != pytest.approx(result["q1"])
    blended = predictor.curve(
        np.array([30.0, 400.0]),
        result["qi"], result["di"], result["b"],
        kind=2,
        duong_q1=result["q1"], duong_a=result["a"], duong_m=result["m"],
        blend_weight=result["blend_weight"],
    )
    pure_h = predictor.rate(np.array([30.0, 400.0]), result["qi"], result["di"], result["b"])
    pure_d = predictor.forecast_rate(np.array([30.0, 400.0]), result["q1"], result["a"], result["m"])
    np.testing.assert_allclose(blended, 0.25 * pure_h + 0.75 * pure_d)
    # 60 days stays on the hyperbolic. 180 days uses that window's Duong prior.
    short = predictor.predict(
        pd.DataFrame({"days": days[:2], "rate_bblpd": rate[:2]}),
        early_days=60,
        play="bone_spring",
    )
    assert short["method"] == "modified_hyperbolic"
    assert short["blend_weight"] is None
    long_days = np.array([15.0, 45.0, 75.0, 165.0])
    long_rate = np.array([1200.0, 800.0, 500.0, 300.0])
    long = predictor.predict(
        pd.DataFrame({"days": long_days, "rate_bblpd": long_rate}),
        early_days=180,
        play="bone_spring",
    )
    assert long["method"] == "modified_duong"
    assert long["blend_weight"] is None
    assert long["qi"] == pytest.approx(long["q1"])
    assert long["b"] == pytest.approx(long["m"])
    # An explicit 180-day prior does not leak into the 60-day or 90-day fit.
    switched = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "duong_180": {"m": 1.25, "a_prior": 4.0, "k": 8.0},
        "blend_90": {"weight": 0.75, "m": 1.45, "a_prior": 8.0, "k": 8.0},
    }
    held = predictor.predict(
        pd.DataFrame({"days": long_days, "rate_bblpd": long_rate}),
        early_days=180,
        priors=switched,
    )
    assert held["method"] == "modified_duong"
    assert held["m"] == pytest.approx(1.25)
    still_hyperbolic = predictor.predict(
        pd.DataFrame({"days": days[:2], "rate_bblpd": rate[:2]}),
        early_days=60,
        priors=switched,
    )
    assert still_hyperbolic["method"] == "modified_hyperbolic"
    # The shipped Bone Spring prior uses modified Arps at 60 days. One rate
    # is unscored. Thirty days stays the type curve. Two rates match the baseline.
    one = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0]}),
        early_days=60,
        play="bone_spring",
    )
    assert one["ok"] is False
    thirty = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0]}),
        early_days=30,
        play="bone_spring",
    )
    assert thirty["ok"] is True
    assert thirty["method"] == "type_curve_prior"
    two_days = np.array([15.0, 45.0])
    two_rate = np.array([1200.0, 800.0])
    two = predictor.predict(
        pd.DataFrame({"days": two_days, "rate_bblpd": two_rate}),
        early_days=60,
        play="bone_spring",
    )
    baseline = fit_modified_arps(two_days, two_rate)
    assert two["method"] == "modified_hyperbolic"
    assert two["qi"] == pytest.approx(baseline[0])
    assert two["di"] == pytest.approx(baseline[1])
    assert two["b"] == pytest.approx(baseline[2])
    # A request past 60 days is the 90-day blend, not modified Arps.
    wider = predictor.predict(
        pd.DataFrame({"days": [15.0, 45.0, 75.0], "rate_bblpd": [1200.0, 800.0, 500.0]}),
        early_days=75,
        play="bone_spring",
    )
    assert wider["method"] == "blended"
    assert wider["blend_weight"] == pytest.approx(0.75)
    still_blend = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        priors=switched,
    )
    assert still_blend["method"] == "blended"
    assert still_blend["m"] == pytest.approx(1.45)


def test_short_window_uses_the_prior_m_and_stays_finite():
    # Three early rates of a b=1.8 hyperbola. A free b would follow that
    # curve. The app keeps the play prior's m and still stops at the limit.
    days = np.array([15.0, 45.0, 75.0])
    predictor = EURPredictor()
    rate = predictor.arps_hyperbolic(days, 2000.0, 0.003, 1.8)
    result = predictor.predict(pd.DataFrame({"days": days, "rate_bblpd": rate}), early_days=75)
    assert result["ok"] is True
    assert result["method"] == "modified_duong"
    assert result["m"] == pytest.approx(1.35)
    assert result["eur_volume"] > 0
    assert result["rate"].min() >= predictor.economic_limit - 1e-6


def test_streamlit_sample_well_shows_the_forecast():
    from streamlit.testing.v1 import AppTest

    from ui.hindcast_band import display_band, format_edge, format_number

    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=90)
    app.run()
    assert not app.exception
    sample = next(button for button in app.button if "sample" in button.label.lower())
    sample.click().run()
    assert not app.exception
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    captions = " ".join(caption.value for caption in app.caption)
    blob = shown + " " + captions
    assert "MBO" in shown
    assert "2,850" not in blob
    assert "+18%" not in blob
    assert any("P50" in metric.label for metric in app.metric)
    assert any("P10" in metric.label for metric in app.metric)
    assert any("P90" in metric.label for metric in app.metric)
    direct = EURPredictor().predict(pd.read_csv("sample_well.csv"), early_days=90, play="wolfcamp")
    band = display_band(direct["eur_thousands"], "wolfcamp", 90)
    assert format_number(band.p50) in shown
    assert format_edge(band.p90, capped_low=band.p90_capped) in shown
    assert format_edge(band.p10, capped_high=band.p10_capped) in shown
    assert "36-month" in captions
    assert "Model EUR" in captions
    assert "q1 " in captions


def test_run_eur_prints_barrels_and_mbo():
    completed = subprocess.run(
        [sys.executable, "run_eur.py", "sample_well.csv", "--days=45"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "bbl" in completed.stdout
    assert "MBO" in completed.stdout
    assert "modified_duong" in completed.stdout
