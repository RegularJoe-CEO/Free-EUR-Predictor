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


def test_long_window_one_rate_uses_the_duong_profile():
    prior = {
        "b_one": 1.2,
        "de_one": 0.70,
        "one_duong": {"a": 1.6, "m": 1.12},
    }
    frame = pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0]})
    predictor = EURPredictor()
    short = predictor.predict(frame, early_days=30, priors=prior)
    assert short["method"] == "type_curve_prior"
    assert short["b"] == pytest.approx(1.2)
    assert short["q1"] is None
    long = predictor.predict(frame, early_days=60, priors=prior)
    assert long["ok"] is True
    assert long["method"] == "type_curve_prior"
    assert long["m"] == pytest.approx(1.12)
    assert long["a"] == pytest.approx(1.6)
    assert long["q1"] == pytest.approx(long["qi"])
    assert "not a fit" in long["reason"]
    q_at_point = float(predictor.duong_rate(15.0, long["q1"], long["a"], long["m"]))
    assert q_at_point == pytest.approx(400.0)
    # A second rate stays on the multi-point path. The profile is one-rate only.
    two = predictor.predict(
        pd.DataFrame({"days": [15.0, 45.0], "rate_bblpd": [400.0, 300.0]}),
        early_days=60,
        priors={**prior, "multi": "legacy", "m": 1.35, "a_prior": 4.0, "k": 8.0},
    )
    assert two["method"] == "modified_hyperbolic"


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


def test_one_rate_90_day_forecast_uses_the_learned_duong_profile():
    predictor = EURPredictor()
    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "one_duong": {"a": 2.0, "m": 1.25},
    }
    packed, method = predictor.forecast_parameters(
        np.array([45.0]), np.array([400.0]), prior, early_days=90.0,
    )
    bare = dict(prior)
    bare.pop("one_duong")
    hyperbolic, hyperbolic_method = predictor.forecast_parameters(
        np.array([45.0]), np.array([400.0]), bare, early_days=90.0,
    )
    assert method == "type_curve_prior"
    assert packed[5] == pytest.approx(0.0)
    assert packed[1] == pytest.approx(2.0)
    assert packed[2] == pytest.approx(1.25)
    assert hyperbolic_method == "type_curve_prior"
    assert hyperbolic[5] == pytest.approx(1.0)


def test_zero_weight_90_day_blend_stays_hyperbolic_when_multi_is_duong():
    days = np.array([15.0, 45.0, 75.0])
    predictor = EURPredictor()
    rate = predictor.arps_hyperbolic(days, 1200.0, 0.004, 0.6)
    prior = {
        "multi": "duong",
        "m": 1.45,
        "a_prior": 8.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "blend_90": {"weight": 0.0, "m": 1.45, "a_prior": 8.0, "k": 8.0},
    }
    result = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        priors=prior,
    )
    hyperbolic = predictor.fit_modified_hyperbolic(days, rate)
    assert result["method"] == "modified_hyperbolic"
    assert result["qi"] == pytest.approx(hyperbolic[0])
    assert result["di"] == pytest.approx(hyperbolic[1])
    assert result["b"] == pytest.approx(hyperbolic[2])
    bare = dict(prior)
    bare.pop("blend_90")
    # The scoreboard still fits Duong here. Three monthly rates leave q1 below
    # 1 and the curve still rising, so the forecast is the hyperbolic fit.
    # The model reason records the guard. The page does not print it.
    held, held_method = predictor.forecast_parameters(days, rate, bare, early_days=90)
    assert held_method == "modified_duong"
    assert result["qi"] != pytest.approx(held[0])
    shown = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        priors=bare,
    )
    assert shown["method"] == "modified_hyperbolic"
    assert "Duong did not fit" in shown["reason"]
    assert shown["q1"] is None
    assert shown["qi"] == pytest.approx(hyperbolic[0])


def test_bone_spring_90_day_window_blends_and_keeps_hyperbolic_names():
    # Three monthly midpoints are the scoreboard's 90-day window. That Duong
    # piece is still rising with q1 below 1, so the forecast is the hyperbolic
    # fit. Six rates inside the same window still blend.
    days = np.array([15.0, 45.0, 75.0])
    predictor = EURPredictor()
    rate = predictor.arps_hyperbolic(days, 1200.0, 0.004, 0.6)
    short = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        play="bone_spring",
    )
    assert short["ok"] is True
    assert short["method"] == "modified_hyperbolic"
    assert "Duong did not fit" in short["reason"]
    hyperbolic = predictor.fit_modified_hyperbolic(days, rate)
    assert short["qi"] == pytest.approx(hyperbolic[0])
    days = np.linspace(10.0, 90.0, 6)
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
    # Without the 60- and 180-day blend weights, those windows stay single curves.
    plain_bone = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "hyperbolic_60": True,
        "blend_90": {"weight": 0.75, "m": 1.45, "a_prior": 8.0, "k": 8.0},
        "duong_180": {"m": 1.25, "a_prior": 4.0, "k": 8.0},
    }
    short = predictor.predict(
        pd.DataFrame({"days": days[:2], "rate_bblpd": rate[:2]}),
        early_days=60,
        priors=plain_bone,
    )
    assert short["method"] == "modified_hyperbolic"
    assert short["blend_weight"] is None
    long_days = np.array([15.0, 45.0, 75.0, 165.0])
    long_rate = np.array([1200.0, 800.0, 500.0, 300.0])
    long = predictor.predict(
        pd.DataFrame({"days": long_days, "rate_bblpd": long_rate}),
        early_days=180,
        priors=plain_bone,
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
    still_blend = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        priors=switched,
    )
    assert still_blend["method"] == "blended"
    assert still_blend["m"] == pytest.approx(1.45)


def test_bone_spring_60_and_180_blends_use_only_their_windows():
    predictor = EURPredictor()
    days = np.array([15.0, 45.0])
    rate = np.array([80.0, 400.0])
    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 2.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "hyperbolic_60": True,
        "blend_60": {"weight": 0.4},
        "one_anchor": {"q_med": 120.0, "s": 1.2, "w": 0.5},
        "tail_scales": {"60d": 1.1, "90d": 1.0, "180d": 1.0},
        "duong_180": {"m": 1.15, "a_prior": 1.0, "k": 8.0},
        "blend_180": {"weight": 0.25},
    }
    blended = predictor.predict(pd.DataFrame({"days": days, "rate_bblpd": rate}), early_days=60, priors=prior)
    assert blended["method"] == "anchor_blend"
    assert blended["blend_weight"] == pytest.approx(0.4)
    hyperbolic = predictor.fit_modified_hyperbolic(days, rate)
    assert blended["qi"] == pytest.approx(hyperbolic[0])
    assert blended["b"] == pytest.approx(hyperbolic[2])
    # Duong would have stored m on b. The 60-day window ignores multi=duong.
    assert blended["b"] <= predictor.b_max + 1e-9
    bare = dict(prior)
    bare["blend_60"] = {"weight": 0.0}
    pure = predictor.predict(pd.DataFrame({"days": days, "rate_bblpd": rate}), early_days=60, priors=bare)
    anchor = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [80.0]}),
        early_days=30,
        priors=prior,
    )
    grid = np.array([20.0, 45.0, 46.0, 200.0])
    mixed = predictor.curve(
        grid,
        pure["qi"], pure["di"], pure["b"],
        kind=3,
        duong_q1=anchor["qi"], duong_a=anchor["di"], duong_m=anchor["b"],
        blend_weight=0.4,
        tail_scale=pure["tail_scale"],
        tail_after=45.0,
    )
    got = predictor.curve(*([grid] + list(predictor.forecast_parameters(days, rate, prior, early_days=60)[0])))
    np.testing.assert_allclose(got, mixed, rtol=1e-6, atol=1e-6)
    # The tail scale lifts only the hyperbolic piece, so the blend moves less than the pure curve.
    assert got[3] < float(predictor.curve(np.array([200.0]), pure["qi"], pure["di"], pure["b"], kind=1, tail_scale=1.1, tail_after=45.0)[0])
    # 90 days ignores both new weights. Six rates stay a blend; three monthly
    # rates are the short Duong the page does not use.
    ninety = np.linspace(10.0, 90.0, 6)
    ninety_rate = predictor.arps_hyperbolic(ninety, 500.0, 0.005, 0.8)
    ninety_prior = dict(prior)
    ninety_prior["blend_90"] = {"weight": 0.75, "m": 1.45, "a_prior": 8.0, "k": 8.0}
    at_ninety = predictor.predict(
        pd.DataFrame({"days": ninety, "rate_bblpd": ninety_rate}),
        early_days=90,
        priors=ninety_prior,
    )
    assert at_ninety["method"] == "blended"
    assert at_ninety["blend_weight"] == pytest.approx(0.75)
    long_days = np.array([15.0, 45.0, 75.0, 105.0, 135.0, 165.0])
    long_rate = np.array([800.0, 600.0, 450.0, 360.0, 300.0, 250.0])
    at_180 = predictor.predict(
        pd.DataFrame({"days": long_days, "rate_bblpd": long_rate}),
        early_days=180,
        priors=prior,
    )
    assert at_180["method"] == "duong_blend"
    assert at_180["blend_weight"] == pytest.approx(0.25)
    assert at_180["qi"] == pytest.approx(at_180["q1"])
    assert at_180["m"] == pytest.approx(1.15)


def test_short_180_day_blend_drops_a_rising_duong():
    """A 180-day blend must not keep a rising modified Duong with q1 below 1.

    The scoreboard still fits that blend. The forecast is the hyperbolic fit.
    """
    days = np.array([15.5, 45.0, 74.5, 105.0])
    rate = np.array([600.0, 542.86, 390.32, 326.67])
    prior = {
        "multi": "duong",
        "m": 1.45,
        "a_prior": 8.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "duong_180": {"m": 1.45, "a_prior": 8.0, "k": 8.0},
        "blend_180": {"weight": 0.4},
    }
    frame = pd.DataFrame({"days": days, "rate_bblpd": rate})
    shown = EURPredictor().predict(frame, early_days=180, priors=prior)
    assert shown["method"] == "modified_hyperbolic"
    assert "Duong did not fit" in shown["reason"]
    assert shown["q1"] is None
    _packed, method = EURPredictor().forecast_parameters(days, rate, prior, early_days=180)
    assert method == "duong_blend"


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
    markdown = " ".join(block.value for block in app.markdown)
    blob = shown + " " + captions + " " + markdown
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
    assert "late-life EUR" in blob
    assert "Model EUR" in blob
    assert "q1 " in blob


def test_tail_scale_lifts_only_after_the_last_fitted_day():
    days = np.array([15.0, 45.0, 75.0])
    rate = np.array([900.0, 600.0, 420.0])
    frame = pd.DataFrame({"days": days, "rate_bblpd": rate})
    plain = {"multi": "duong", "m": 1.35, "a_prior": 4.0, "k": 8.0, "b_one": 1.2, "de_one": 0.70}
    scaled_prior = dict(plain)
    scaled_prior["tail_scales"] = {"60d": 1.0, "90d": 1.25, "180d": 1.0}
    base = EURPredictor().predict(frame, early_days=90, priors=plain)
    scaled = EURPredictor().predict(frame, early_days=90, priors=scaled_prior)
    assert base["ok"] and scaled["ok"]
    assert scaled["tail_scale"] == pytest.approx(1.25)
    assert scaled["eur_volume"] > base["eur_volume"]
    predictor = EURPredictor()
    grid = np.array([30.0, 75.0, 76.0, 200.0, 400.0])
    base_q = predictor.curve(*([grid] + list(predictor.forecast_parameters(days, rate, plain, early_days=90)[0])))
    scaled_q = predictor.curve(*([grid] + list(predictor.forecast_parameters(days, rate, scaled_prior, early_days=90)[0])))
    np.testing.assert_allclose(scaled_q[:2], base_q[:2])
    assert np.all(scaled_q[2:] > base_q[2:] * 1.2)
    # One rate stays on the type curve even if the 60-day scale is not 1.
    one_prior = dict(plain)
    one_prior["tail_scales"] = {"60d": 1.5, "90d": 1.5, "180d": 1.5}
    one = EURPredictor().predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0]}),
        priors=one_prior,
    )
    untouched = EURPredictor().predict(pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0]}))
    assert one["method"] == "type_curve_prior"
    assert one["tail_scale"] == pytest.approx(1.0)
    assert one["eur_volume"] == pytest.approx(untouched["eur_volume"])


def test_requested_window_picks_the_scale_when_a_month_is_shut_in():
    # Two producing months and a shut-in third. The last rate is at day 45,
    # which on its own is the 60-day bin. A caller who asked for 90 days
    # still uses the 90-day scale.
    days = np.array([15.0, 45.0])
    rate = np.array([900.0, 600.0])
    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "tail_scales": {"60d": 1.0, "90d": 1.25, "180d": 1.5},
    }
    asked = EURPredictor().predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        priors=prior,
    )
    assert asked["tail_scale"] == pytest.approx(1.25)
    assert asked["method"] == "modified_duong"


def test_thirty_day_anchor_moves_the_rate_toward_the_play_median():
    from src.eur_predictor import ANCHOR_CAP, anchor_scale

    anchor = {"q_med": 400.0, "s": 1.5, "w": 0.5}
    frame = pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0]})
    bare = {"b_one": 1.2, "de_one": 0.70, "multi": "legacy", "m": 1.35, "a_prior": 4.0, "k": 8.0}
    anchored_prior = dict(bare)
    anchored_prior["one_anchor"] = anchor
    predictor = EURPredictor()
    plain = predictor.predict(frame, early_days=30, priors=bare)
    anchored = predictor.predict(frame, early_days=30, priors=anchored_prior)
    assert plain["method"] == "type_curve_prior"
    assert anchored["rate_scale"] == pytest.approx(1.5)
    assert anchored["eur_volume"] > plain["eur_volume"]
    # At the median rate the weight drops out and the level s remains.
    q_at_point = float(predictor.arps_hyperbolic(15.0, anchored["qi"], anchored["di"], anchored["b"]))
    assert q_at_point == pytest.approx(400.0 * 1.5)
    low = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [100.0]}),
        early_days=30,
        priors=anchored_prior,
    )
    assert low["rate_scale"] == pytest.approx(1.5 * (400.0 / 100.0) ** 0.5)
    high = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [1600.0]}),
        early_days=30,
        priors=anchored_prior,
    )
    assert high["rate_scale"] == pytest.approx(1.5 * (400.0 / 1600.0) ** 0.5)
    assert high["rate_scale"] < 1.5 < low["rate_scale"]
    # A 60-day one-rate Duong profile does not take the 30-day anchor.
    long_prior = dict(anchored_prior)
    long_prior["one_duong"] = {"a": 1.6, "m": 1.12}
    long = predictor.predict(frame, early_days=60, priors=long_prior)
    assert long["m"] == pytest.approx(1.12)
    assert long["rate_scale"] == pytest.approx(1.0)
    q_long = float(predictor.duong_rate(15.0, long["q1"], long["a"], long["m"]))
    assert q_long == pytest.approx(400.0)
    # Two rates stay on the multi-point fit. The anchor is one month only.
    two = predictor.predict(
        pd.DataFrame({"days": [15.0, 45.0], "rate_bblpd": [400.0, 280.0]}),
        early_days=90,
        priors=anchored_prior,
    )
    assert two["method"] == "modified_hyperbolic"
    assert two["rate_scale"] == pytest.approx(1.0)
    assert anchor_scale(1.0, {"q_med": 800.0, "s": 2.4, "w": 0.8}) == pytest.approx(ANCHOR_CAP)


def test_one_anchor_search_stays_at_one_when_the_type_curve_matches():
    from backtest.priors import choose_one_anchor
    from src.eur_predictor import dmin_per_day

    prior = {"b_one": 1.2, "de_one": 0.70, "multi": "legacy", "m": 1.35, "a_prior": 4.0, "k": 8.0}
    predictor = EURPredictor()
    cases = []
    for rate in (100.0, 200.0, 400.0, 800.0, 1600.0):
        b = 1.2
        di = dmin_per_day(0.70)
        qi = rate * (1.0 + b * di * 15.0) ** (1.0 / b)
        grid = np.arange(1, predictor.forecast_days + 1, dtype=float)
        daily = np.asarray(predictor.rate(grid, qi, di, b), dtype=float)
        horizons = {"12m": 365.0, "24m": 730.0, "36m": 1095.0}
        actual = {
            name: float(np.trapezoid(daily[: int(day)], grid[: int(day)]))
            for name, day in horizons.items()
        }
        above = np.flatnonzero(daily >= 50.0)
        last = int(above[-1]) + 1
        actual["eur"] = float(np.trapezoid(daily[:last], grid[:last]))
        cases.append({
            "window": "30d",
            "t": np.array([15.0]),
            "q": np.array([rate]),
            "early_uptime": 1.0,
            "early_until": 0.0,
            "hday": horizons,
            "actual": actual,
        })
    spec = choose_one_anchor(cases, prior, s_grid=(1.0, 1.5), w_grid=(0.0, 0.5))
    assert spec["s"] == pytest.approx(1.0)
    assert spec["w"] == pytest.approx(0.0)
    assert spec["q_med"] == pytest.approx(400.0)


def test_one_positive_rate_stays_unscaled_while_the_tail_is_chosen():
    from backtest.priors import _candidate_scale

    assert _candidate_scale({"t": np.array([15.0])}, 1.2) == pytest.approx(1.0)
    assert _candidate_scale({"t": np.array([15.0, 45.0])}, 1.2) == pytest.approx(1.2)


def test_bone_spring_gas_90_day_board_ramps_after_the_first_year():
    """Month 12 is the year scale. Later horizons stay, and every well is scored."""
    import pandas as pd
    from pathlib import Path

    board = pd.read_csv(Path(__file__).resolve().parents[1] / "backtest" / "results" / "scoreboard.csv")

    def cell(target):
        return board[
            (board["stream"] == "gas")
            & (board["play"] == "bone_spring")
            & (board["fit_window"] == "90d")
            & (board["target"] == target)
            & (board["model"] == "current_app")
        ].iloc[0]

    first = cell("12m")
    assert int(first["n_scored"]) == 222
    assert first["median_abs_pct_error"] == pytest.approx(24.62)
    assert first["bias_signed_median_pct"] == pytest.approx(-3.29)
    assert cell("24m")["median_abs_pct_error"] == pytest.approx(33.33)
    assert cell("36m")["median_abs_pct_error"] == pytest.approx(37.10)
    assert cell("eur")["n_scored"] == 215
    midland = board[
        (board["stream"] == "gas")
        & (board["play"] == "midland")
        & (board["fit_window"] == "60d")
        & (board["target"] == "12m")
        & (board["model"] == "current_app")
    ].iloc[0]
    assert midland["median_abs_pct_error"] == pytest.approx(32.16)
    assert int(midland["n_scored"]) == 240


def test_shipped_gas_tail_ramps_after_day_365():
    """The early Bone Spring gas scale stays shrunk. The late scale is the full-sample choice."""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    gas = json.loads((root / "src" / "play_priors_gas.json").read_text())
    oil = json.loads((root / "src" / "play_priors.json").read_text())
    bone = gas["bone_spring"]
    assert bone["tail_scales"]["90d"] == pytest.approx(1.054545)
    assert bone["tail_late"]["90d"]["scale"] == pytest.approx(1.75)
    assert bone["tail_late"]["90d"]["hold_day"] == pytest.approx(365.0)
    assert bone["tail_late"]["90d"]["pay_day"] == pytest.approx(730.0)
    assert bone["year_scale"]["90d"]["scale"] == pytest.approx(1.45)
    assert bone["year_scale"]["90d"]["min_year"] == 2016
    assert bone["year_scale"]["90d"]["hold_day"] == pytest.approx(365.0)
    assert bone["year_scale"]["90d"]["pay_day"] == pytest.approx(730.0)
    assert bone["year_scale"]["60d"]["scale"] == pytest.approx(1.40)
    assert bone["year_scale"]["60d"]["min_year"] == 2018
    assert "tail_late" not in gas["wolfcamp"]
    assert "year_scale" not in gas["wolfcamp"]
    assert oil["bone_spring"]["tail_scales"]["90d"] == pytest.approx(1.005455)


def test_gas_era_keeps_two_points_on_the_hyperbolic_and_splits_the_later_window():
    """Old and new wells use different curves. A 60-day window stays hyperbolic."""
    prior = {
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "multi": "duong",
        "hyperbolic_60": True,
        "era": {
            "cutoff": 2015,
            "old": {
                "m": 1.15, "a_prior": 1.0, "k": 2.0, "multi": "duong",
                "b_one": 0.8, "de_one": 0.55, "hyperbolic_60": True,
            },
            "new": {
                "m": 1.45, "a_prior": 8.0, "k": 8.0, "multi": "legacy",
                "b_one": 1.5, "de_one": 0.90, "hyperbolic_60": True,
            },
        },
    }
    predictor = EURPredictor()
    two_t = np.array([15.0, 45.0])
    two_q = np.array([800.0, 1000.0])
    _packed, method = predictor.forecast_parameters(
        two_t, two_q, prior, early_days=60, first_year=2012,
    )
    assert method == "modified_hyperbolic"
    three_t = np.array([15.0, 45.0, 75.0])
    three_q = np.array([1000.0, 800.0, 640.0])
    old_packed, old_method = predictor.forecast_parameters(
        three_t, three_q, prior, early_days=90, first_year=2012,
    )
    assert old_method == "modified_duong"
    assert old_packed[2] == pytest.approx(1.15)
    _new_packed, new_method = predictor.forecast_parameters(
        three_t, three_q, prior, early_days=90, first_year=2018,
    )
    assert new_method == "modified_hyperbolic"
    bare, bare_method = predictor.forecast_parameters(
        three_t, three_q, prior, early_days=90, first_year=None,
    )
    assert bare_method == "modified_duong"
    assert bare[2] == pytest.approx(1.35)


def test_late_gas_ramp_stays_flat_through_the_first_year():
    """The extra gas scale is off through day 365 and fully on by day 730."""
    from src.eur_predictor import _apply_tail, _split_late

    grid = np.array([100.0, 200.0, 365.0, 547.5, 730.0, 800.0])
    rate = np.full(grid.shape, 100.0)
    late, rest = _split_late((1.80, 365.0, 730.0))
    assert rest == ()
    assert late == (1.80, 365.0, 730.0)
    # A last-rate re-level ends in the fitted day, not a ramp.
    assert _split_late((1.2, 365.0, 60.0))[0] is None
    out = _apply_tail(grid, rate, 1.05, 90.0, late)
    assert out[0] == pytest.approx(105.0)
    assert out[1] == pytest.approx(105.0)
    assert out[2] == pytest.approx(105.0)
    assert out[3] == pytest.approx(105.0 * (1.0 + 0.5 * (1.80 / 1.05 - 1.0)))
    assert out[4] == pytest.approx(180.0)
    assert out[5] == pytest.approx(180.0)


def test_keep_grid_cap_ramps_only_when_the_raw_scale_is_at_the_cap(monkeypatch):
    """The flag lives on the tail step. A capped raw scale still shrinks, then gets a late ramp.

    An interior raw scale with the flag on does not. Turning the flag off drops the ramp.
    """
    from backtest import priors

    raws = {"60d": 1.02, "90d": 1.20, "180d": 0.90}
    calls = []

    def fake_raw(group, prior):
        return raws[group[0]["window"]]

    def fake_late(cases, prior, window, early):
        calls.append((window, early))
        return 1.75

    monkeypatch.setattr(priors, "_best_raw_tail", fake_raw)
    monkeypatch.setattr(priors, "choose_late_tail", fake_late)
    cases = [{"window": window, "t": np.array([30.0, 60.0])} for window in ("60d", "90d", "180d")]

    scales, got = priors.choose_tail_scales(cases, {})
    shrunk_cap = 1.0 + (3 / 11) * 0.20
    assert got["90d"] == pytest.approx(1.20)
    assert scales["90d"] == pytest.approx(shrunk_cap)
    assert scales["60d"] == pytest.approx(1.0 + (2 / 10) * 0.02)
    assert scales["180d"] == pytest.approx(1.0 + (6 / 14) * (0.90 - 1.0))

    plain = priors._with_tail_scales({}, cases, keep_grid_cap=False)
    assert calls == []
    assert "tail_late" not in plain
    assert plain["tail_scales"]["90d"] == pytest.approx(shrunk_cap)

    capped = priors._with_tail_scales({}, cases, keep_grid_cap=True)
    assert len(calls) == 1
    assert calls[0][0] == "90d"
    assert calls[0][1] == pytest.approx(shrunk_cap)
    assert capped["tail_scales"] == plain["tail_scales"]
    assert set(capped["tail_late"]) == {"90d"}
    assert capped["tail_late"]["90d"]["scale"] == pytest.approx(1.75)
    assert capped["tail_late"]["90d"]["hold_day"] == pytest.approx(365.0)
    assert capped["tail_late"]["90d"]["pay_day"] == pytest.approx(730.0)


def test_tail_scale_shrinks_like_the_duong_data_weight():
    from backtest.priors import GAS_KEEP_GRID_CAP, TAIL_SCALE_GRID, TAIL_STRENGTH, _shrink_tail

    # Two months against strength 8 is the same 2/10 weight as a 60-day Duong a.
    assert _shrink_tail(1.20, 2) == pytest.approx(1.0 + 0.20 * 0.20)
    assert _shrink_tail(0.90, 6) == pytest.approx(1.0 + (6 / 14) * (0.90 - 1.0))
    assert _shrink_tail(1.0, 3) == pytest.approx(1.0)
    assert TAIL_STRENGTH == 8.0
    assert GAS_KEEP_GRID_CAP is True
    assert TAIL_SCALE_GRID[-1] == pytest.approx(1.20)
    # The cap is kept. Three months of 1.20 would otherwise become ~1.055.
    assert _shrink_tail(1.20, 3, strength=0.0) == pytest.approx(1.20)
    assert _shrink_tail(1.20, 3, strength=TAIL_STRENGTH) == pytest.approx(1.0 + (3 / 11) * 0.20)


def test_relevel_predict_returns_a_forecast_and_ignores_the_output_grid():
    predictor = EURPredictor()
    frame = pd.DataFrame({"days": [20.0, 45.5], "rate_bblpd": [500.0, 280.0]})
    prior = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "hyperbolic_60": True,
        "relevel": {"end_day": 400.0},
    }
    out = predictor.predict(frame, early_days=60.0, priors=prior)
    assert out["ok"]
    assert out["eur_volume"] > 0
    packed, _method = predictor.forecast_parameters(
        frame["days"].to_numpy(), frame["rate_bblpd"].to_numpy(), prior, early_days=60.0,
    )
    # The scale is fixed at the fitted day. A grid that skips that day
    # still produces the same rate at a shared later day.
    later = 120.0
    on_day = float(np.asarray(predictor.curve(np.array([45.5, later]), *packed))[1])
    skipped = float(np.asarray(predictor.curve(np.array([10.0, later, 300.0]), *packed))[1])
    assert on_day == pytest.approx(skipped)


def test_missing_play_cases_keep_the_shipped_relevel():
    from backtest.priors import _with_relevel

    prior = {"relevel": {"end_day": 365.0}, "m": 1.35}
    kept = _with_relevel("dj_basin", prior, [])
    assert kept["relevel"]["end_day"] == 365.0


def test_gas_year_scale_holds_the_first_year_and_returns_the_volume_by_day_730():
    """A constant scale holds through day 365. Day 730 matches the unscaled curve."""
    predictor = EURPredictor()
    days = np.array([15.0, 45.0, 75.0])
    rates = np.array([800.0, 500.0, 320.0])
    prior = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "blend_90": {"weight": 0.75, "m": 1.45, "a_prior": 8.0, "k": 8.0},
        "tail_scales": {"60d": 1.0, "90d": 1.05, "180d": 1.0},
        "tail_late": {"90d": {"scale": 1.75, "hold_day": 365.0, "pay_day": 730.0}},
        "year_scale": {
            "90d": {
                "scale": 1.20,
                "min_year": 2016,
                "hold_day": 365.0,
                "pay_day": 730.0,
                "floor": 0.05,
            }
        },
    }
    bare = {key: value for key, value in prior.items() if key != "year_scale"}
    plain, _method = predictor.forecast_parameters(days, rates, bare, early_days=90.0, first_year=2019)
    scaled, _method = predictor.forecast_parameters(days, rates, prior, early_days=90.0, first_year=2019)
    older, _method = predictor.forecast_parameters(days, rates, prior, early_days=90.0, first_year=2014)
    assert len(scaled) == len(plain) + 5
    assert len(older) == len(plain)
    grid = np.arange(1, 1101, dtype=float)
    base = np.asarray(predictor.curve(grid, *plain), dtype=float)
    adjusted = np.asarray(predictor.curve(grid, *scaled), dtype=float)
    untouched = np.asarray(predictor.curve(grid, *older), dtype=float)
    assert untouched == pytest.approx(base)
    assert float(np.trapezoid(adjusted[:730], grid[:730])) == pytest.approx(
        float(np.trapezoid(base[:730], grid[:730])), rel=1e-6
    )
    assert float(np.trapezoid(adjusted[:365], grid[:365])) > float(np.trapezoid(base[:365], grid[:365]))
    # The hold is flat, so day 200 and day 365 carry the same multiplier.
    assert adjusted[199] / base[199] == pytest.approx(adjusted[364] / base[364], rel=1e-6)
    assert adjusted[364] > base[364]
    scalar = float(np.asarray(predictor.curve(365.0, *scaled)).reshape(-1)[0])
    assert scalar == pytest.approx(float(adjusted[364]))


def test_hindcast_uses_the_oil_year_when_gas_starts_across_the_cutoff():
    """Oil in 2015 and first gas in 2016 stays on the unscaled side of the cutoff.

    Training reads the well table. The gas series itself starts the next year.
    Held-out scoring has to use that same oil year, or it scales a well the
    training rule left alone.
    """
    from backtest.hindcast import hindcast_well, month_index_frame
    from backtest.run_scoreboard import run_hindcast

    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "year_scale": {
            "90d": {
                "scale": 1.40,
                "min_year": 2016,
                "hold_day": 365.0,
                "pay_day": 730.0,
                "floor": 0.05,
            }
        },
    }
    rows = []
    for index in range(40):
        year = 2016 + index // 12
        month = index % 12 + 1
        rows.append({
            "well_id": "1",
            "ym": f"{year}{month:02d}",
            "oil_bbl": 8000.0 * (0.9 ** index),
            "days_in_month": 30.0,
        })
    production = pd.DataFrame(rows)
    wells = pd.DataFrame({
        "well_id": ["1"],
        "play": ["bone_spring"],
        "first_ym": ["201512"],
    })
    frame = month_index_frame(production)
    frame["well_id"] = "1"
    frame["play"] = "bone_spring"
    gas_year, _ref = hindcast_well(frame, app_prior=prior)
    oil_year, _ref = hindcast_well(frame, app_prior=prior, first_year=2015)
    scored, _ref = run_hindcast(wells, production, app_priors={"1": prior})

    def forecast(rows, target="12m"):
        table = pd.DataFrame(rows)
        cell = table[
            (table["fit_window"] == "90d")
            & (table["model"] == "current_app")
            & (table["target"] == target)
        ]
        return float(cell["forecast_bbl"].iloc[0])

    # The gas month is 2016, so reading it applies the scale and lifts month 12.
    assert forecast(gas_year) > forecast(oil_year) * 1.01
    # The well table says 2015. Scoring and the explicit oil year agree.
    assert forecast(scored.to_dict("records")) == pytest.approx(forecast(oil_year))
    assert forecast(scored.to_dict("records"), "36m") == pytest.approx(forecast(oil_year, "36m"))


def test_choose_year_scale_lifts_newer_wells_and_leaves_the_long_wells():
    from backtest.priors import choose_year_scale

    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "tail_scales": {"60d": 1.0, "90d": 1.0, "180d": 1.0},
    }
    horizons = {"12m": 365.0, "24m": 730.0, "36m": 1095.0}
    predictor = EURPredictor()

    def make_case(index, year, months, actual_scale):
        rate0 = 400.0 + (index % 7) * 30.0
        days = np.array([15.0, 45.0, 75.0])
        rates = np.array([rate0, rate0 * 0.75, rate0 * 0.58])
        case = {
            "well_id": f"w{index}",
            "play": "bone_spring",
            "window": "90d",
            "t": days,
            "q": rates,
            "early_uptime": 1.0,
            "early_until": 0.0,
            "first_year": year,
            "n_months": months,
            "hday": dict(horizons),
            "actual": {},
        }
        packed, _method = predictor.forecast_parameters(
            days, rates, prior, early_days=90.0, first_year=year,
        )
        grid = np.arange(1, 1201, dtype=float)
        curve = np.asarray(predictor.curve(grid, *packed), dtype=float)
        for name, day in horizons.items():
            last = int(np.floor(day))
            forecast = float(np.trapezoid(curve[:last], grid[:last]))
            case["actual"][name] = forecast * actual_scale
        case["actual"]["eur"] = case["actual"]["36m"] * 1.5
        return case

    low = [make_case(i, 2019, 48, 1.35) for i in range(16)]
    old = [make_case(100 + i, 2012, 120, 1.0) for i in range(16)]
    spec = choose_year_scale(low + old, prior, "90d")
    assert spec is not None
    assert spec["min_year"] == 2016 or spec["min_year"] == 2018
    assert spec["scale"] > 1.0
    assert spec["hold_day"] == pytest.approx(365.0)
    assert spec["pay_day"] == pytest.approx(730.0)
    centered = [make_case(i, 2019, 48, 1.0) for i in range(16)]
    centered += [make_case(100 + i, 2012, 120, 1.0) for i in range(16)]
    assert choose_year_scale(centered, prior, "90d") is None


def test_year_level_matches_the_last_rate_and_returns_the_barrels_by_day_730():
    predictor = EURPredictor()
    days = np.array([15.0, 45.0])
    rates = np.array([1600.0, 250.0])
    prior = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "hyperbolic_60": True,
        "blend_60": {"weight": 0.4},
        "one_anchor": {"q_med": 400.0, "s": 1.3, "w": 0.5},
        "year_level": {"hold_day": 365.0, "pay_day": 730.0, "floor": 0.05},
    }
    bare = {k: v for k, v in prior.items() if k != "year_level"}
    plain, _method = predictor.forecast_parameters(days, rates, bare, early_days=60.0)
    leveled, _method = predictor.forecast_parameters(days, rates, prior, early_days=60.0)
    assert len(leveled) == len(plain) + 5
    # The anchor blend does not pass through the last rate, so the re-anchor has work to do.
    assert abs(leveled[-5] - 1.0) > 0.05
    grid = np.arange(1, 1101, dtype=float)
    base = np.asarray(predictor.curve(grid, *plain), dtype=float)
    adjusted = np.asarray(predictor.curve(grid, *leveled), dtype=float)
    # The anchor day is the second fit point. The rate there is the observed rate.
    anchor = float(days[-1])
    at_anchor = float(np.interp(anchor, grid, adjusted))
    assert at_anchor == pytest.approx(float(rates[-1]), rel=0.02)
    # Day 730 is where the extra barrels have been given back.
    assert float(np.trapezoid(adjusted[:730], grid[:730])) == pytest.approx(
        float(np.trapezoid(base[:730], grid[:730])), rel=1e-6
    )
    assert float(np.trapezoid(adjusted[:1096], grid[:1096])) == pytest.approx(
        float(np.trapezoid(base[:1096], grid[:1096])), rel=1e-6
    )
    # The first year does move, and the rate stays at least the floor.
    assert float(np.trapezoid(adjusted[:365], grid[:365])) != pytest.approx(
        float(np.trapezoid(base[:365], grid[:365])), rel=1e-4
    )
    assert np.min(adjusted[:730] / np.maximum(base[:730], 1e-9)) >= 0.05 - 1e-8
    # A scalar query is the same rate as that day on the daily grid.
    scalar = predictor.curve(365.0, *leveled)
    assert float(np.asarray(scalar).reshape(-1)[0]) == pytest.approx(float(adjusted[364]))
    # A 90-day window does not pick up the 60-day re-anchor.
    longer = np.array([15.0, 45.0, 75.0])
    longer_rate = np.array([900.0, 500.0, 320.0])
    ninety, _method = predictor.forecast_parameters(longer, longer_rate, prior, early_days=90.0)
    assert len(ninety) == 12


def test_upward_year_level_keeps_the_floor_at_the_tent_midpoint():
    """A large upward re-anchor is limited by the floor at day 547.5, not only on integer days."""
    predictor = EURPredictor()
    # Kind 1 is the modified hyperbolic. The last five numbers are the year re-anchor.
    qi, di, b = 800.0, 0.004, 1.0
    plain = (qi, di, b, 1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    leveled = plain + (8.0, 45.0, 365.0, 730.0, 0.05)
    grid = np.arange(1, 731, dtype=float)
    base = np.asarray(predictor.curve(grid, *plain), dtype=float)
    adjusted = np.asarray(predictor.curve(grid, *leveled), dtype=float)
    mid = 547.5
    base_mid = float(predictor.curve(mid, *plain))
    adjusted_mid = float(predictor.curve(mid, *leveled))
    assert base_mid > 0.0
    assert adjusted_mid / base_mid >= 0.05 - 1e-8
    assert float(np.trapezoid(adjusted, grid)) == pytest.approx(float(np.trapezoid(base, grid)), rel=1e-6)
    # The anchor is above the unreanchored rate: this case pushes up, then the tent pays it back.
    assert float(adjusted[364]) > float(base[364])


def test_rising_pair_uses_the_peak_type_curve_and_a_decline_does_not():
    predictor = EURPredictor()
    prior = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "hyperbolic_60": True,
        "year_level": {"hold_day": 365.0, "pay_day": 730.0, "floor": 0.05},
        "peak_60": {"b": 1.0, "de": 0.90},
    }
    days = np.array([15.0, 45.0])
    rising = np.array([200.0, 800.0])
    packed, method = predictor.forecast_parameters(days, rising, prior, early_days=60.0)
    assert method == "peak_type_curve"
    assert float(predictor.curve(45.0, *packed)) == pytest.approx(800.0, rel=1e-6)
    # Daily 100 -> 1000 -> 500. The monthly midpoints are about 763 then 688,
    # a decline, so the fit stays hyperbolic. The endpoints alone would have
    # called it a rise and drawn the type curve through 500.
    from src.eur_predictor import monthly_midpoint_rates

    daily_days = np.array([1.0, 20.0, 60.0])
    daily_rates = np.array([100.0, 1000.0, 500.0])
    _mids, monthly = monthly_midpoint_rates(daily_days, daily_rates)
    assert monthly[0] == pytest.approx(763.16, abs=0.1)
    assert monthly[1] == pytest.approx(687.5, abs=0.1)
    daily, daily_method = predictor.forecast_parameters(
        daily_days, daily_rates, prior, early_days=60.0,
    )
    assert daily_method != "peak_type_curve"
    bare_daily, _bare_method = predictor.forecast_parameters(
        daily_days, daily_rates, {k: v for k, v in prior.items() if k != "peak_60"}, early_days=60.0,
    )
    assert daily == bare_daily
    bare = {key: value for key, value in prior.items() if key != "peak_60"}
    declining = np.array([800.0, 400.0])
    plain, _plain_method = predictor.forecast_parameters(days, declining, bare, early_days=60.0)
    stayed, stayed_method = predictor.forecast_parameters(days, declining, prior, early_days=60.0)
    assert stayed_method != "peak_type_curve"
    assert stayed == plain
    # A longer window does not pick up the 60-day type curve.
    longer_days = np.array([15.0, 45.0, 75.0])
    longer_rates = np.array([200.0, 400.0, 600.0])
    _packed, longer_method = predictor.forecast_parameters(
        longer_days, longer_rates, prior, early_days=90.0,
    )
    assert longer_method != "peak_type_curve"


def test_peak_60_is_oil_bone_spring_only():
    from backtest.priors import _with_peak_60

    prior = {"m": 1.35, "peak_60": {"b": 1.0, "de": 0.9}}
    assert "peak_60" not in _with_peak_60("wolfcamp", prior, [])
    assert "peak_60" not in _with_peak_60("bone_spring", prior, [], stream="gas")


def test_relevel_matches_the_last_rate_and_leaves_the_tail():
    predictor = EURPredictor()
    days = np.array([20.0, 50.0])
    rates = np.array([500.0, 280.0])
    prior = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.7,
        "hyperbolic_60": True,
    }
    plain, _method = predictor.forecast_parameters(days, rates, prior, early_days=60.0)
    leveled_prior = {**prior, "relevel": {"end_day": 400.0}}
    leveled, _method = predictor.forecast_parameters(days, rates, leveled_prior, early_days=60.0)
    grid = np.array([50.0, 200.0, 500.0])
    q_plain = np.asarray(predictor.curve(grid, *plain), dtype=float)
    q_level = np.asarray(predictor.curve(grid, *leveled), dtype=float)
    assert q_level[0] == pytest.approx(280.0)
    assert q_level[2] == pytest.approx(q_plain[2])
    assert min(q_plain[1], 280.0) - 1e-6 <= q_level[1] <= max(q_plain[1], 280.0) + 1e-6


def test_vintage_factor_lifts_only_a_newer_well_after_the_fitted_day():
    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "tail_scales": {"60d": 1.0, "90d": 1.10, "180d": 1.0},
        "vintage_scales": {"min_year": 2018, "30d": 1.20, "60d": 1.0, "90d": 1.20, "180d": 1.0},
    }
    days = np.array([15.0, 45.0, 75.0])
    rate = np.array([900.0, 600.0, 420.0])
    predictor = EURPredictor()
    newer = predictor.predict(
        pd.DataFrame({
            "days": days,
            "rate_bblpd": rate,
            "date": ["2019-01-15", "2019-02-15", "2019-03-15"],
        }),
        early_days=90,
        priors=prior,
    )
    older = predictor.predict(
        pd.DataFrame({
            "days": days,
            "rate_bblpd": rate,
            "date": ["2014-01-15", "2014-02-15", "2014-03-15"],
        }),
        early_days=90,
        priors=prior,
    )
    undated = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}),
        early_days=90,
        priors=prior,
    )
    assert newer["ok"] and older["ok"] and undated["ok"]
    assert newer["vintage_scale"] == pytest.approx(1.20)
    assert older["vintage_scale"] == pytest.approx(1.0)
    assert undated["vintage_scale"] == pytest.approx(1.0)
    assert newer["tail_scale"] == pytest.approx(1.10 * 1.20)
    assert older["tail_scale"] == pytest.approx(1.10)
    assert newer["eur_volume"] > older["eur_volume"]
    packed_new, _method = predictor.forecast_parameters(
        days, rate, prior, early_days=90, first_year=2019,
    )
    packed_old, _method = predictor.forecast_parameters(
        days, rate, prior, early_days=90, first_year=2014,
    )
    grid = np.array([75.0, 76.0, 400.0])
    q_new = np.asarray(predictor.curve(grid, *packed_new), dtype=float)
    q_old = np.asarray(predictor.curve(grid, *packed_old), dtype=float)
    assert q_new[0] == pytest.approx(q_old[0])
    assert q_new[1] > q_old[1] * 1.15
    # A 30-day one-rate fit has no play tail. The vintage factor is the whole scale.
    one_new = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0], "date": ["2019-01-15"]}),
        early_days=30,
        priors=prior,
    )
    one_old = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [800.0], "date": ["2014-01-15"]}),
        early_days=30,
        priors=prior,
    )
    assert one_new["method"] == "type_curve_prior"
    assert one_new["tail_scale"] == pytest.approx(1.20)
    assert one_old["tail_scale"] == pytest.approx(1.0)
    assert one_new["eur_volume"] > one_old["eur_volume"]
    assert "extra 1.20" in newer["reason"]


def test_upload_with_days_and_dates_keeps_the_wolfcamp_vintage():
    """A BOPD file that already has day numbers still carries its dates.

    The fit clock stays the day column. The dates are what select the vintage
    factor. Dropping them would leave a 2019 Wolfcamp well at 1.
    """
    from ui.forecast import compute_case
    from ui.parse_production import load_production

    parsed = load_production(
        "days,date,BOPD\n15,2019-01-15,900\n45,2019-02-15,600\n75,2019-03-15,420\n"
    )
    assert parsed.frame["days"].tolist() == [15.0, 45.0, 75.0]
    assert list(parsed.frame["date"]) == ["2019-01-15", "2019-02-15", "2019-03-15"]
    direct = EURPredictor(economic_limit=50).predict(
        parsed.frame, early_days=90, rate_col="rate_bblpd", play="wolfcamp",
    )
    case = compute_case(
        parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50,
    )
    assert direct["vintage_scale"] == pytest.approx(1.22)
    assert case.eur_volume == pytest.approx(direct["eur_volume"])
    older = load_production(
        "days,date,BOPD\n15,2014-01-15,900\n45,2014-02-15,600\n75,2014-03-15,420\n"
    )
    plain = EURPredictor(economic_limit=50).predict(
        older.frame, early_days=90, rate_col="rate_bblpd", play="wolfcamp",
    )
    assert plain["vintage_scale"] == pytest.approx(1.0)
    assert direct["eur_volume"] > plain["eur_volume"]


def test_leading_zero_month_does_not_set_the_vintage_year():
    """December with no oil is not first production. January is."""
    from ui.parse_production import load_production

    parsed = load_production(
        "Date,Oil (BBL)\nDec 2017,0\nJan 2018,12000\nFeb 2018,9000\nMar 2018,7000\n"
    )
    result = EURPredictor().predict(parsed.frame, early_days=90, play="wolfcamp")
    assert result["ok"]
    assert result["vintage_scale"] == pytest.approx(1.22)
    older = load_production(
        "Date,Oil (BBL)\nDec 2016,0\nJan 2017,12000\nFeb 2017,9000\nMar 2017,7000\n"
    )
    assert EURPredictor().predict(
        older.frame, early_days=90, play="wolfcamp",
    )["vintage_scale"] == pytest.approx(1.0)


def test_shipped_wolfcamp_prior_scales_a_2019_well_and_leaves_2014():
    """The full-sample factors in play_priors.json are what a dated upload uses."""
    days = np.array([15.0, 45.0, 75.0])
    rate = np.array([900.0, 600.0, 420.0])
    predictor = EURPredictor()
    newer = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate, "date": ["2019-01-15", "2019-02-15", "2019-03-15"]}),
        early_days=90,
        play="wolfcamp",
    )
    older = predictor.predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate, "date": ["2014-01-15", "2014-02-15", "2014-03-15"]}),
        early_days=90,
        play="wolfcamp",
    )
    assert newer["ok"] and older["ok"]
    assert newer["vintage_scale"] == pytest.approx(1.22)
    assert older["vintage_scale"] == pytest.approx(1.0)
    assert newer["eur_volume"] > older["eur_volume"]


def test_vintage_scale_is_chosen_on_training_wells_and_stays_at_one_when_centered():
    from backtest.priors import _forecast_curve, _with_vintage_scales, choose_vintage_scales

    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "tail_scales": {"60d": 1.0, "90d": 1.0, "180d": 1.0},
    }
    horizons = {"12m": 365.0, "24m": 730.0, "36m": 1095.0}

    def make_case(index, year, actual_scale):
        rate0 = 400.0 + index * 25.0
        days = np.array([15.0, 45.0, 75.0])
        rates = np.array([rate0, rate0 * 0.72, rate0 * 0.55])
        case = {
            "well_id": f"w{index}",
            "play": "wolfcamp",
            "window": "90d",
            "t": days,
            "q": rates,
            "early_uptime": 1.0,
            "early_until": 0.0,
            "first_year": year,
            "hday": dict(horizons),
            "actual": {},
        }
        grid, curve, _cut = _forecast_curve(case, prior)
        for name, day in horizons.items():
            last = int(np.floor(day))
            forecast = float(np.trapezoid(curve[:last], grid[:last]))
            case["actual"][name] = forecast * actual_scale
        case["actual"]["eur"] = case["actual"]["36m"] * 1.45
        return case

    low = [make_case(i, 2019, 1.30) for i in range(12)]
    old = [make_case(100 + i, 2014, 1.0) for i in range(12)]
    # The held-out well is not in the training list. Its year does not choose the factor.
    spec = choose_vintage_scales(low + old, prior)
    assert spec is not None
    assert spec["min_year"] == 2018
    assert spec["90d"] > 1.0
    centered = [make_case(i, 2019, 1.0) for i in range(12)]
    centered += [make_case(100 + i, 2014, 1.0) for i in range(12)]
    assert choose_vintage_scales(centered, prior) is None
    untouched = _with_vintage_scales("bone_spring", dict(prior), low + old)
    assert "vintage_scales" not in untouched


def test_county_factor_lifts_only_that_county_on_a_30_day_fit():
    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "county_scales": {"30d": {"LOVING": 1.25}},
    }
    predictor = EURPredictor()
    loving = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0], "county": ["Loving"]}),
        early_days=30,
        priors=prior,
    )
    other = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0], "county": ["Reeves"]}),
        early_days=30,
        priors=prior,
    )
    unnamed = predictor.predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0]}),
        early_days=30,
        priors=prior,
    )
    assert loving["ok"] and other["ok"] and unnamed["ok"]
    assert loving["county_scale"] == pytest.approx(1.25)
    assert other["county_scale"] == pytest.approx(1.0)
    assert unnamed["county_scale"] == pytest.approx(1.0)
    assert loving["tail_scale"] == pytest.approx(1.0)
    assert other["tail_scale"] == pytest.approx(1.0)
    # Without a play ratio the integral gives the early barrels back by day 730.
    assert loving["eur_volume"] == pytest.approx(other["eur_volume"])
    assert other["eur_volume"] == pytest.approx(unnamed["eur_volume"])
    carried = {**prior, "eur_ratio": 1.5}
    loving_tail = EURPredictor().predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0], "county": ["Loving"]}),
        early_days=30,
        priors=carried,
    )
    other_tail = EURPredictor().predict(
        pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0], "county": ["Reeves"]}),
        early_days=30,
        priors=carried,
    )
    assert loving_tail["eur_volume"] > other_tail["eur_volume"]
    packed, _method = predictor.forecast_parameters(
        np.array([15.0]), np.array([400.0]), prior, early_days=30, county="LOVING",
    )
    plain, _method = predictor.forecast_parameters(
        np.array([15.0]), np.array([400.0]), prior, early_days=30, county="REEVES",
    )
    grid = np.array([15.0, 16.0, 400.0])
    q_loving = np.asarray(predictor.curve(grid, *packed), dtype=float)
    q_plain = np.asarray(predictor.curve(grid, *plain), dtype=float)
    assert q_loving[0] == pytest.approx(q_plain[0])
    assert q_loving[1] > q_plain[1]
    late = np.array([800.0])
    assert float(predictor.curve(late, *packed)[0]) == pytest.approx(float(predictor.curve(late, *plain)[0]))
    # A 60-day fit uses the well's own rates. The 30-day county factor stays off.
    longer = np.array([15.0, 45.0])
    rates = np.array([400.0, 280.0])
    loved = predictor.predict(
        pd.DataFrame({"days": longer, "rate_bblpd": rates, "county": ["Loving", "Loving"]}),
        early_days=60,
        priors=prior,
    )
    plain_60 = predictor.predict(
        pd.DataFrame({"days": longer, "rate_bblpd": rates, "county": ["Reeves", "Reeves"]}),
        early_days=60,
        priors=prior,
    )
    assert loved["county_scale"] == pytest.approx(1.0)
    assert loved["eur_volume"] == pytest.approx(plain_60["eur_volume"])
    assert "LOVING" in loving["reason"]


def test_county_scale_is_chosen_on_training_wells_and_stays_off_when_centered():
    from backtest.priors import _county_curve, _with_county_scales, choose_county_scales

    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
    }
    horizons = {"12m": 365.0, "24m": 730.0, "36m": 1095.0}

    def make_case(index, county, actual_scale):
        case = {
            "well_id": f"{county}-{index}",
            "play": "wolfcamp",
            "window": "30d",
            "county": county,
            "t": np.array([15.0]),
            "q": np.array([200.0 + index]),
            "early_uptime": 1.0,
            "early_until": 0.0,
            "first_year": 2014,
            "hday": dict(horizons),
            "actual": {},
        }
        grid, curve, _cut = _county_curve(case, prior)
        for name, day in horizons.items():
            last = int(np.floor(day))
            forecast = float(np.trapezoid(curve[:last], grid[:last]))
            case["actual"][name] = forecast * actual_scale
        case["actual"]["eur"] = case["actual"]["36m"] * 1.5
        return case

    low = [make_case(i, "LOVING", 1.40) for i in range(16)]
    level = [make_case(100 + i, "REEVES", 1.0) for i in range(16)]
    # Eight wells are not enough, even when the forecast is low.
    assert choose_county_scales(low[:8], prior) is None
    spec = choose_county_scales(low + level, prior)
    assert spec is not None
    # The early level is paid back by day 730, and the payback floor caps how
    # large a factor the first year can carry. The search still lifts Loving.
    assert spec["30d"]["LOVING"] > 1.1
    assert "REEVES" not in spec["30d"]
    centered = [make_case(i, "LOVING", 1.0) for i in range(16)]
    centered += [make_case(100 + i, "REEVES", 1.0) for i in range(16)]
    assert choose_county_scales(centered, prior) is None
    untouched = _with_county_scales("bone_spring", dict(prior), low + level)
    assert "county_scales" not in untouched
    # A well with no county is not adjusted, and it stays in the play check.
    blank = [make_case(200 + i, "", 1.0) for i in range(4)]
    for case in blank:
        case["county"] = ""
    with_blank = choose_county_scales(low + level + blank, prior)
    assert with_blank is not None
    assert "" not in with_blank["30d"]
    assert "LOVING" in with_blank["30d"]


def test_shrunk_county_factor_has_to_pass_the_gate():
    """A raw 0.60 can pass and then shrink to 0.76, which misses the 12-month allowance."""
    from backtest.priors import COUNTY_SLACK_12, _best_county_scale, _county_stats

    def piece(head, tail, actual):
        return (float(head), float(tail), float(actual))

    actuals = (173.64, 102.30, 87.25, 42.79, 184.11, 181.70, 88.82, 77.14, 173.44, 215.05, 43.92, 104.58)
    prepared = []
    for index, actual in enumerate(actuals):
        prepared.append((
            "REEVES",
            {
                "12m": piece(0.0, 100.0, actual),
                # Zero at 0.60, so the raw grid point looks like the bias winner.
                "24m": piece(0.0, 100.0, 100.0 / 0.60),
                "36m": piece(0.0, 100.0, 100.0 / 0.60),
                "eur": piece(0.0, 100.0, 100.0 / 0.60),
            },
        ))
    base = _county_stats(prepared, {})
    at_raw = _county_stats(prepared, {"REEVES": 0.60})
    at_shrunk = _county_stats(prepared, {"REEVES": 0.76})
    assert at_raw["12m"]["med"] <= base["12m"]["med"] + COUNTY_SLACK_12
    assert at_shrunk["12m"]["med"] > base["12m"]["med"] + COUNTY_SLACK_12
    chosen = _best_county_scale(prepared, "REEVES", base)
    assert chosen != pytest.approx(0.76)
    if chosen is not None:
        got = _county_stats(prepared, {"REEVES": chosen})
        assert got["12m"]["med"] <= base["12m"]["med"] + COUNTY_SLACK_12 + 1e-9


def test_wells_without_a_county_stay_in_the_play_gate():
    """Twelve unnamed wells keep a named-only factor from blowing up the play median."""
    from backtest.priors import _best_county_scale, _county_stats

    def flat(error):
        # error percent, independent of the factor
        actual = 100.0
        head = actual * (1.0 + error / 100.0)
        return (head, 0.0, actual)

    def swing():
        # 40% at scale 1, 80% at scale 1.396
        actual = 100.0
        head = 38.99
        tail = 101.01
        return (head, tail, actual)

    def level_36(scale_at_zero):
        # Signed error is zero at ``scale_at_zero``.
        actual = 100.0
        tail = actual / scale_at_zero
        return (0.0, tail, actual)

    named = []
    for index in range(10):
        named.append(("LOVING", {
            "12m": flat(0.0),
            "24m": flat(0.0),
            "36m": level_36(1.396),
            "eur": flat(0.0),
        }))
    for index in range(2):
        named.append(("LOVING", {
            "12m": swing(),
            "24m": flat(0.0),
            "36m": level_36(1.396),
            "eur": flat(0.0),
        }))
    unnamed = [("" , {
        "12m": flat(80.0),
        "24m": flat(0.0),
        "36m": flat(0.0),
        "eur": flat(0.0),
    }) for _ in range(12)]
    full = named + unnamed
    base_full = _county_stats(full, {})
    base_named = _county_stats(named, {})
    blown = _county_stats(full, {"LOVING": 1.396})
    assert base_full["12m"]["med"] == pytest.approx(60.0)
    assert blown["12m"]["med"] == pytest.approx(80.0)
    # Named wells alone still like the factor. The play does not.
    named_only = _best_county_scale(named, "LOVING", base_named)
    assert named_only is not None and named_only > 1.3
    kept = _best_county_scale(full, "LOVING", base_full)
    if kept is not None:
        got = _county_stats(full, {"LOVING": kept})
        assert got["12m"]["med"] <= base_full["12m"]["med"] + 0.5 + 1e-6
    assert kept is None or kept < 1.2


def test_county_factor_rejects_a_scale_that_hurts_long_wells():
    from backtest.priors import _best_county_scale, _county_stats

    def row(n_months, error_24):
        # 24-month error is ``error_24`` at scale 1 and rises by 20 points at 1.20.
        # Other horizons stay put, and 36-month bias improves as the scale rises.
        actual = 100.0
        head_24 = actual * (1.0 + error_24 / 100.0)
        return (
            "LOVING",
            {
                "12m": (actual, 0.0, actual),
                "24m": (head_24 - 100.0, 100.0, actual),
                "36m": (0.0, 100.0, 100.0 / 1.20),
                "eur": (actual, 0.0, actual),
            },
            n_months,
        )

    # At scale 1 the 24-month error is 0. At 1.20 it is +20, so the long wells get worse.
    long_rows = [row(120.0, 0.0) for _ in range(12)]
    prepared = long_rows
    base = _county_stats(prepared, {})
    base_long = _county_stats(prepared, {}, long_only=True)
    assert base_long["24m"]["med"] == pytest.approx(0.0)
    worse = _county_stats(prepared, {"LOVING": 1.20}, long_only=True)
    assert worse["24m"]["med"] == pytest.approx(20.0)
    assert _best_county_scale(prepared, "LOVING", base, base_long) is None


def test_county_header_is_case_insensitive():
    from run_eur import _rename_county

    frame = pd.DataFrame({"days": [15.0], "rate_bblpd": [400.0], "County": ["Loving"]})
    renamed = _rename_county(frame)
    assert list(renamed.columns) == ["days", "rate_bblpd", "county"]
    prior = {
        "multi": "duong",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "county_scales": {"30d": {"LOVING": 1.25}},
    }
    result = EURPredictor().predict(renamed, early_days=30, priors=prior)
    assert result["county_scale"] == pytest.approx(1.25)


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
