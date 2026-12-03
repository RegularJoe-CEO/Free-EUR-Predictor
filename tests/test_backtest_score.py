"""Scoring math, month-window mapping, and the late-life EUR reference."""

import numpy as np
import pandas as pd
import pytest

from backtest.fetch_public import (
    DAF318_WIDTH,
    _pick_play,
    classify_play,
    parse_daf318_record,
)
from backtest.hindcast import (
    WINDOW_MONTHS,
    actual_cumulative,
    fit_rates,
    hindcast_well,
    late_life_eur,
    month_index_frame,
    scoreboard_table,
)
from backtest.models import ECONOMIC_LIMIT_BBLPD, dmin_per_day
from backtest.score import percent_error, summarize_percent_errors


def test_percent_error_is_signed_and_summary_matches_the_definition():
    assert percent_error(150, 100) == pytest.approx(50.0)
    assert percent_error(80, 100) == pytest.approx(-20.0)
    errors = [10.0, -30.0, 50.0, -10.0]
    stats = summarize_percent_errors(errors)
    assert stats["n_scored"] == 4
    assert stats["median_abs_pct_error"] == pytest.approx(20.0)
    assert stats["bias_signed_median_pct"] == pytest.approx(0.0)
    assert stats["p10_pct_error"] == pytest.approx(float(np.percentile(errors, 10)))
    assert stats["p90_pct_error"] == pytest.approx(float(np.percentile(errors, 90)))
    empty = summarize_percent_errors([np.nan, np.inf])
    assert empty["n_scored"] == 0
    assert np.isnan(empty["median_abs_pct_error"])


def test_day_windows_map_to_month_counts():
    assert WINDOW_MONTHS == {"30d": 1, "60d": 2, "90d": 3, "180d": 6}


def _series(oils, year=2014, month=1):
    rows = []
    y, m = year, month
    for oil in oils:
        rows.append({
            "ym": f"{y}{m:02d}",
            "oil_bbl": oil,
            "days_in_month": 30,
        })
        m += 1
        if m == 13:
            m = 1
            y += 1
    return month_index_frame(pd.DataFrame(rows))


def test_fit_window_uses_the_first_months_and_skips_shutins():
    oils = [3000, 0, 2500, 2000, 1800, 1500] + [1400] * 6
    frame = _series(oils)
    days, rates = fit_rates(frame, 1)
    assert len(days) == 1
    assert rates[0] == pytest.approx(3000 / 30)
    # The shut-in second month is not a rate point, but it pushes month 3 out in time.
    days3, rates3 = fit_rates(frame, 3)
    assert len(days3) == 2
    assert days3[1] > 60
    assert actual_cumulative(frame, 3) == pytest.approx(3000 + 0 + 2500)


def test_late_life_eur_on_an_exponential_tail():
    d_daily = float(dmin_per_day(0.15))
    q0 = 400.0
    oils = []
    for month in range(120):
        t = month * 30 + 15
        oils.append(q0 * math_exp(-d_daily * t) * 30)
    frame = _series(oils)
    reference = late_life_eur(frame)
    assert reference is not None
    assert reference["tail_was_floored"] is False
    assert reference["tail_effective_annual"] == pytest.approx(0.15, abs=0.02)
    q_last = oils[-1] / 30
    expected_remaining = (q_last - ECONOMIC_LIMIT_BBLPD) / d_daily
    assert reference["remaining_bbl"] == pytest.approx(expected_remaining, rel=0.05)
    assert reference["eur_bbl"] == pytest.approx(sum(oils) + expected_remaining, rel=0.05)
    assert 0 < reference["produced_fraction"] < 1


def math_exp(value):
    return float(np.exp(value))


def test_scoreboard_counts_failed_fits_as_unscored():
    # Duong is a 3-parameter curve and is not fit to a single month.
    oils = [9000] + [8000 - 40 * i for i in range(95)]
    frame = _series(oils)
    frame["well_id"] = "4240000001"
    frame["play"] = "wolfcamp"
    rows, reference = hindcast_well(frame)
    assert reference is not None
    errors = pd.DataFrame(rows)
    early = errors[(errors["fit_window"] == "30d") & (errors["model"] == "duong")]
    assert early["fit_ok"].eq(False).all()
    assert early["pct_error"].isna().all()
    table = scoreboard_table(errors)
    cell = table[
        (table["fit_window"] == "30d")
        & (table["model"] == "duong")
        & (table["target"] == "36m")
    ].iloc[0]
    assert cell["n_wells"] == 1
    assert cell["n_scored"] == 0
    # One month is the type-curve prior, so the app still returns a forecast.
    app = errors[(errors["fit_window"] == "30d") & (errors["model"] == "current_app") & (errors["target"] == "36m")]
    assert bool(app["fit_ok"].iloc[0]) is True
    assert np.isfinite(app["pct_error"].iloc[0])
    assert app["n_fit_points"].iloc[0] == 1
    assert np.isfinite(app["b"].iloc[0])


def test_classify_play_keeps_the_two_plays_apart():
    assert classify_play("PHANTOM (WOLFCAMP)") == "wolfcamp"
    assert classify_play("SANDBAR (BONE SPRING)") == "bone_spring"
    assert classify_play("MCKITTRICK (UPPER BONE SPRINGS)") == "bone_spring"
    assert classify_play("EAGLEVILLE (EAGLE FORD-1)") == "eagle_ford"
    assert classify_play("BRISCOE RANCH (EAGLEFORD)") == "eagle_ford"
    assert classify_play("SPRABERRY (TREND AREA)") is None
    assert classify_play("SALLIE ANN (SPRABERRY-WOLFCAMP)") is None
    assert classify_play("WOLFBONE (TREND AREA)") is None
    assert classify_play("EAGLE FORD-WOLFCAMP") is None


def test_expansion_keeps_core_wells_and_adds_shorter_histories():
    from backtest.fetch_public import choose_sample

    wells = []
    for index in range(30):
        wells.append({"api8": f"{index:08d}", "play": "wolfcamp", "first_year": 2014, "n_months": 120})
        wells.append({"api8": f"{1000 + index:08d}", "play": "bone_spring", "first_year": 2014, "n_months": 120})
    for index in range(15):
        wells.append({"api8": f"{2000 + index:08d}", "play": "wolfcamp", "first_year": 2018, "n_months": 48})
        wells.append({"api8": f"{3000 + index:08d}", "play": "bone_spring", "first_year": 2018, "n_months": 48})
        wells.append({"api8": f"{4000 + index:08d}", "play": "eagle_ford", "first_year": 2014, "n_months": 120})
        wells.append({"api8": f"{5000 + index:08d}", "play": "eagle_ford", "first_year": 2019, "n_months": 40})
    sample, rule = choose_sample(wells)
    kept = {well["api8"] for well in sample}
    assert all(f"{index:08d}" in kept for index in range(30))
    assert all(f"{1000 + index:08d}" in kept for index in range(30))
    assert rule["added_beyond_core"]["wolfcamp"] == 15
    assert rule["added_beyond_core"]["bone_spring"] == 15
    assert rule["counts"]["eagle_ford"] == 30
    assert rule["min_months"] == 36
    assert rule["core"]["min_months"] >= 84


def test_daf318_record_positions():
    body = [" "] * DAF318_WIDTH
    def put(text, start):
        body[start:start + len(text)] = list(text)
    put("0322228", 0)
    put("98", 7)
    put("10", 9)
    put("REEVES", 11)
    put("38930123", 24)
    put("20140601", 102)
    put("PHANTOM (WOLFCAMP)", 200)
    put("PHANTOM (WOLFCAMP)", 232)
    put("O", 304)
    put("012345", 305)
    parsed = parse_daf318_record("".join(body))
    assert parsed["district"] == "10"
    assert parsed["api8"] == "38930123"
    assert parsed["oil_gas"] == "O"
    assert parsed["lease_no"] == "012345"
    assert parsed["validated_field"] == "PHANTOM (WOLFCAMP)"
    assert parsed["issued"] == "20140601"


def test_sample_fill_is_deterministic_and_caps_a_vintage():
    pool = []
    for index in range(50):
        pool.append({
            "api8": f"{index:08d}",
            "first_year": 2014 if index < 40 else 2015,
            "n_months": 100 + index,
        })
    picked = _pick_play(pool, per_year=12, year_min=2012, year_max=2016)
    assert len(picked) == 40
    from_2014 = [well for well in picked if well["first_year"] == 2014]
    # The vintage cap keeps the lowest APIs, then longer histories fill the rest.
    assert [well["api8"] for well in from_2014[:12]] == [f"{index:08d}" for index in range(12)]
