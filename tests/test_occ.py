"""SCOOP/STACK filters: one API per PUN, Woodford or Meramec, netted OTC filings."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.occ import formation_bench, net_filing_rows, normalize_pun, oil_series, single_well_puns
from src.eur_predictor import DEFAULT_PRIOR, resolve_prior

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "backtest" / "data"
COUNTIES = {
    "BLAINE", "CANADIAN", "CARTER", "CUSTER", "DEWEY",
    "GARVIN", "GRADY", "KINGFISHER", "MCCLAIN", "STEPHENS",
}


def test_formation_bench_keeps_woodford_and_meramec_and_drops_other_names():
    assert formation_bench(["WOODFORD"], ["319WDFD"]) == "woodford"
    assert formation_bench(["MERAMEC"], ["353MRMC"]) == "meramec"
    assert formation_bench(["MISS LM (MERAMEC)"], ["354MSMR"]) == "meramec"
    assert formation_bench(["WOODFORD", "MERAMEC"], []) == "woodford_meramec"
    assert formation_bench(["MISSISSIPPIAN"], ["359MSSP"]) is None
    assert formation_bench(["SYCAMORE"], ["352SCMR"]) is None
    assert formation_bench(["WOODFORD", "HUNTON"], []) is None
    assert formation_bench(["WOODFORD", "SPRINGER"], []) is None


def test_normalize_pun_accepts_the_three_unambiguous_shapes():
    assert normalize_pun("011-232523-0-0000", "011") == "011-232523-0-0000"
    assert normalize_pun("011-205582", "011") == "011-205582-0-0000"
    assert normalize_pun("1120417800000", "011") == "011-204178-0-0000"
    assert normalize_pun("011-205582", "017") is None
    assert normalize_pun("011-24180", "011") is None
    assert normalize_pun("35011206352", "011") is None
    assert normalize_pun("017-224209 | 015-224209", "017") is None


def test_single_well_puns_drop_a_lease_with_two_apis():
    rows = [
        {"api": "3501123255", "pun": "011-205582-0-0000"},
        {"api": "3501123256", "pun": "011-205582-0-0000"},
        {"api": "3501720001", "pun": "017-200001-0-0000"},
    ]
    kept = single_well_puns(rows)
    assert [row["api"] for row in kept] == ["3501720001"]


def test_net_filing_rows_drops_the_nameless_twin_and_sums_purchaser_lines():
    # March oil on the public page is 566: two 283 filings, each exported twice.
    # September oil is one 235 filing, exported twice. January gas nets the
    # reversal the public 12-month page shows as -3298.
    rows = []
    for name in ("", "DIVERSIFIED PRODUCTION LLC"):
        rows.append({
            "pun": "07321873000000", "period": "2026-03-31", "product": "Crude Oil - 1",
            "volume": "283", "producer_no": "24780", "purchaser_no": "16132",
            "producer_name": name, "purchaser_name": "DCP" if name else "",
        })
        rows.append({
            "pun": "073-218730-0-0000", "period": "2026-03-31", "product": "Crude Oil - 1",
            "volume": "283", "producer_no": "24780", "purchaser_no": "16132",
            "producer_name": name, "purchaser_name": "DCP" if name else "",
        })
        rows.append({
            "pun": "07321873000000", "period": "2026-09-30", "product": "Crude Oil - 1",
            "volume": "235", "producer_no": "24780", "purchaser_no": "16132",
            "producer_name": name, "purchaser_name": "DCP" if name else "",
        })
    for volume in ("-5030", "-5030", "866", "866", "5030"):
        for name in ("", "DIVERSIFIED PRODUCTION LLC"):
            rows.append({
                "pun": "07321873000000", "period": "2026-01-31", "product": "Natural Gas - 5",
                "volume": volume, "producer_no": "24780", "purchaser_no": "16132",
                "producer_name": name, "purchaser_name": "DCP" if name else "",
            })
    rows.append({
        "pun": "07321873000000", "period": "2026-09-30", "product": "Natural Gas Liquid - 6",
        "volume": "50", "producer_no": "1", "purchaser_no": "2",
        "producer_name": "X", "purchaser_name": "Y",
    })
    totals = net_filing_rows(rows)
    assert totals[("07321873000000", "202603")]["oil"] == 566
    # One named/blank pair plus a second identical blank-only filing is two filings.
    extra = [
        {
            "pun": "01120768600000", "period": "2012-04-30", "product": "Crude Oil - 1",
            "volume": "100", "producer_no": "1", "purchaser_no": "2",
            "producer_name": "OPERATOR", "purchaser_name": "BUYER",
        },
        {
            "pun": "01120768600000", "period": "2012-04-30", "product": "Crude Oil - 1",
            "volume": "100", "producer_no": "1", "purchaser_no": "2",
            "producer_name": "", "purchaser_name": "",
        },
        {
            "pun": "01120768600000", "period": "2012-04-30", "product": "Crude Oil - 1",
            "volume": "100", "producer_no": "1", "purchaser_no": "2",
            "producer_name": "", "purchaser_name": "",
        },
    ]
    extra_totals = net_filing_rows(extra)
    assert extra_totals[("01120768600000", "201204")]["oil"] == 200
    assert totals[("07321873000000", "202609")]["oil"] == 235
    assert totals[("07321873000000", "202601")]["gas"] == -3298
    assert totals[("07321873000000", "202609")]["gas"] == 0


def test_the_app_keeps_the_default_curve_and_the_oil_eur_ratio():
    prior = resolve_prior(None, "scoop_stack")
    assert prior["m"] == DEFAULT_PRIOR["m"] == 1.35
    assert prior["a_prior"] == 4.0
    assert prior["k"] == 8.0
    assert prior["multi"] == "duong"
    assert prior["eur_ratio"] == pytest.approx(1.40384389319749)
    assert prior["eur_ratio_k"] == 0.0
    assert prior["eur_vintage_k"] == 8.0
    assert prior["eur_vintage"]["2015"] == pytest.approx(0.955989)
    assert "tail_scales" not in prior
    raw = json.loads((ROOT / "src" / "play_priors.json").read_text())["scoop_stack"]
    assert set(raw) == {"eur_ratio", "eur_ratio_k", "eur_vintage", "eur_vintage_k", "year_scale"}
    assert raw["year_scale"]["60d"]["scale"] == 1.25
    assert raw["year_scale"]["90d"]["scale"] == 1.15
    assert raw["year_scale"]["180d"]["scale"] == 1.25
    for window in ("60d", "90d", "180d"):
        assert raw["year_scale"][window]["hold_day"] == 365.0
        assert raw["year_scale"][window]["pay_day"] == 730.0
        assert raw["year_scale"][window]["floor"] == 0.05
    gas = json.loads((ROOT / "src" / "play_priors_gas.json").read_text())["scoop_stack"]
    assert gas["hyperbolic_60"] is True
    assert gas["multi"] == "duong"
    assert "tail_scales" not in gas
    assert "eur_ratio" not in gas
    era = gas["era"]
    assert era["cutoff"] == 2015
    assert era["old"]["multi"] == "duong"
    assert era["old"]["m"] == pytest.approx(1.25)
    assert era["old"]["a_prior"] == pytest.approx(2.0)
    assert era["old"]["k"] == pytest.approx(2.0)
    assert era["new"]["multi"] == "legacy"
    assert era["new"]["b_one"] == pytest.approx(1.2)
    assert era["new"]["de_one"] == pytest.approx(0.55)
    assert era["old"]["hyperbolic_60"] is True
    assert era["new"]["hyperbolic_60"] is True
    from backtest.streams import _first_years

    years = _first_years()
    assert set(pd.read_csv(DATA / "occ_wells.csv", dtype=str)["well_id"]) <= set(years["well_id"])


def test_cached_wells_are_single_well_woodford_or_meramec_puns():
    wells = pd.read_csv(DATA / "occ_wells.csv", dtype=str)
    production = pd.read_csv(DATA / "occ_production.csv", dtype={"well_id": str, "ym": str})
    assert set(wells["play"]) == {"scoop_stack"}
    assert len(wells) == 240
    assert wells["lease_no"].is_unique
    assert set(wells["formation"]) <= {"woodford", "meramec", "woodford_meramec"}
    assert "meramec" in set(wells["formation"])
    assert set(wells["county_name"]) <= COUNTIES
    assert wells["first_ym"].str[:4].astype(int).between(2012, 2017).all()
    assert wells["n_months"].astype(int).min() >= 36
    assert set(production["well_id"]) == set(wells["well_id"])
    assert production.groupby("well_id").size().min() >= 36


def test_scoop_oil_eur_is_the_held_out_play_ratio_and_gas_stays_put():
    """Oil EUR is forecast_36 times the other folds' median. Gas is the vintage score."""
    from backtest.eur_ratio import OIL_RATIO_PLAYS, apply_eur_ratios, shipped_ratios
    from backtest.score import summarize_percent_errors

    errors = pd.read_csv(ROOT / "backtest" / "results" / "well_errors.csv", dtype={"well_id": str})
    wells = pd.read_csv(DATA / "occ_wells.csv", dtype={"well_id": str})
    years = {
        str(well_id): int(str(first)[:4])
        for well_id, first in zip(wells["well_id"], wells["first_ym"])
        if str(first)[:4].isdigit()
    }
    months = {
        str(well_id): float(count)
        for well_id, count in zip(wells["well_id"], wells["n_months"])
    }
    scoop = errors[(errors["play"] == "scoop_stack") & (errors["model"] == "current_app")].copy()
    updated, report = apply_eur_ratios(
        scoop, ratio_plays=OIL_RATIO_PLAYS, years=years, months=months,
    )
    assert {float(row["k"]) for row in report} == {0.0}
    vintage = {int(row["fold"]): row["vintage_k"] for row in report}
    assert vintage == {0: 8.0, 1: 16.0, 2: 16.0, 3: None, 4: 4.0}
    # A fold's own reference EUR is not in the ratio that chooses its year factor.
    from backtest.priors import SEED, assign_folds

    folds = assign_folds(scoop["well_id"].astype(str).unique(), seed=SEED)
    held_ids = {well_id for well_id, fold in folds.items() if fold == 0}
    shifted = scoop.copy()
    shift = (shifted["target"] == "eur") & (shifted["well_id"].isin(held_ids))
    shifted.loc[shift, "actual_bbl"] = shifted.loc[shift, "actual_bbl"] * 1.5
    shifted_out, shifted_report = apply_eur_ratios(
        shifted, ratio_plays=OIL_RATIO_PLAYS, years=years, months=months,
    )
    shifted_vintage = {int(row["fold"]): row["vintage_k"] for row in shifted_report}
    assert shifted_vintage[0] == vintage[0]
    base_held = updated[(updated["target"] == "eur") & (updated["well_id"].isin(held_ids))]
    next_held = shifted_out[(shifted_out["target"] == "eur") & (shifted_out["well_id"].isin(held_ids))]
    compared = base_held.merge(next_held, on=["well_id", "fit_window"], suffixes=("_base", "_shift"))
    assert np.allclose(compared["forecast_bbl_base"], compared["forecast_bbl_shift"])
    assert {int(row["n_test"]) for row in report} == {48}
    ratios, ks = shipped_ratios(updated, ratio_plays=OIL_RATIO_PLAYS)
    raw = json.loads((ROOT / "src" / "play_priors.json").read_text())["scoop_stack"]
    assert ratios["scoop_stack"] == raw["eur_ratio"]
    assert ks["scoop_stack"] == raw["eur_ratio_k"] == 0.0

    fresh = updated[(updated["model"] == "current_app") & (updated["target"] == "eur")]
    stored = scoop[scoop["target"] == "eur"]
    merged = fresh.merge(
        stored,
        on=["well_id", "fit_window"],
        suffixes=("_fresh", "_stored"),
    )
    assert len(merged) == 960
    assert np.allclose(merged["forecast_bbl_fresh"], merged["forecast_bbl_stored"])
    assert np.allclose(merged["pct_error_fresh"], merged["pct_error_stored"])

    board = pd.read_csv(ROOT / "backtest" / "results" / "scoreboard.csv")
    expected = {
        "30d": (70.33, -45.02),
        "60d": (34.26, -26.20),
        "90d": (26.33, -13.31),
        "180d": (23.90, -4.13),
    }
    for window, (abs_error, bias) in expected.items():
        cell = board[
            (board["stream"] == "oil")
            & (board["play"] == "scoop_stack")
            & (board["fit_window"] == window)
            & (board["target"] == "eur")
            & (board["model"] == "current_app")
        ].iloc[0]
        stats = summarize_percent_errors(fresh.loc[fresh["fit_window"] == window, "pct_error"])
        assert int(cell["n_scored"]) == int(cell["n_wells"]) == stats["n_scored"] == 240
        assert cell["median_abs_pct_error"] == pytest.approx(abs_error)
        assert cell["bias_signed_median_pct"] == pytest.approx(bias)
        assert round(stats["median_abs_pct_error"], 2) == pytest.approx(abs_error)
        assert round(stats["bias_signed_median_pct"], 2) == pytest.approx(bias)

    # The ratio does not move 12-month oil. The first-year scale does.
    for window, abs_error, bias in (
        ("60d", 25.76, -12.17),
        ("90d", 17.32, -3.20),
        ("180d", 8.42, 0.20),
    ):
        cell = board[
            (board["stream"] == "oil")
            & (board["play"] == "scoop_stack")
            & (board["fit_window"] == window)
            & (board["target"] == "12m")
            & (board["model"] == "current_app")
        ].iloc[0]
        assert cell["median_abs_pct_error"] == pytest.approx(abs_error)
        assert cell["bias_signed_median_pct"] == pytest.approx(bias)
        assert int(cell["n_scored"]) == 240
    gas = board[
        (board["stream"] == "gas")
        & (board["play"] == "scoop_stack")
        & (board["fit_window"] == "180d")
        & (board["target"] == "eur")
        & (board["model"] == "current_app")
    ].iloc[0]
    assert gas["median_abs_pct_error"] == pytest.approx(46.60)
    assert gas["bias_signed_median_pct"] == pytest.approx(-4.54)
    assert int(gas["n_scored"]) == 190
    horizons = updated[updated["target"] != "eur"].merge(
        scoop[scoop["target"] != "eur"],
        on=["well_id", "fit_window", "target"],
        suffixes=("_fresh", "_stored"),
    )
    assert np.allclose(horizons["forecast_bbl_fresh"], horizons["forecast_bbl_stored"])

    wells = pd.read_csv(DATA / "occ_wells.csv", dtype={"well_id": str})
    long_ids = set(wells.loc[pd.to_numeric(wells["n_months"]) >= 108, "well_id"].astype(str))
    assert len(long_ids) == 230
    long_abs = {}
    for window in expected:
        lifted = fresh[(fresh["fit_window"] == window) & (fresh["well_id"].isin(long_ids))]
        long_abs[window] = summarize_percent_errors(lifted["pct_error"])
        assert long_abs[window]["n_scored"] == 230
    assert long_abs["30d"]["median_abs_pct_error"] == pytest.approx(68.385, abs=0.01)
    assert long_abs["60d"]["median_abs_pct_error"] == pytest.approx(33.463, abs=0.01)
    assert long_abs["90d"]["median_abs_pct_error"] == pytest.approx(26.084, abs=0.01)
    assert long_abs["180d"]["median_abs_pct_error"] == pytest.approx(23.903, abs=0.01)


def test_untuned_play_keeps_the_curve_eur():
    from backtest.eur_ratio import apply_eur_ratios

    rows = []
    for play, well_id in (("wolfcamp", "w1"), ("wolfcamp", "w2"), ("scoop_stack", "s1")):
        for window in ("30d", "60d", "90d", "180d"):
            for target, actual, forecast in (
                ("36m", 1000.0, 800.0),
                ("eur", 2000.0, 900.0),
            ):
                rows.append({
                    "well_id": well_id,
                    "play": play,
                    "fit_window": window,
                    "model": "current_app",
                    "target": target,
                    "actual_bbl": actual,
                    "forecast_bbl": forecast,
                    "pct_error": (forecast - actual) / actual * 100.0,
                })
    frame = pd.DataFrame(rows)
    updated, report = apply_eur_ratios(frame)
    scoop = updated[(updated["play"] == "scoop_stack") & (updated["target"] == "eur")]
    assert set(scoop["forecast_bbl"]) == {900.0}
    assert "scoop_stack" not in {row["play"] for row in report}


def test_missing_coverage_sample_is_not_another_basin(tmp_path):
    from ui.hindcast_band import fit_coverage

    path = tmp_path / "fit_diagnostics.csv"
    path.write_text(
        "sample,fit_window,n_wells,n_fit,fit_rate,n_prior,n_underdetermined,median_m\n"
        "texas,30d,462,462,1.0,462,462,1.2\n"
    )
    assert fit_coverage(30, "scoop_stack", path) is None
    texas = fit_coverage(30, "wolfcamp", path)
    assert texas is not None and texas.n_wells == 462


def test_scoop_coverage_is_its_own_sample():
    from ui.hindcast_band import fit_coverage

    row = fit_coverage(30, "scoop_stack")
    assert row is not None
    assert row.sample == "scoop_stack"
    assert row.n_wells == 240


def test_oil_score_covers_every_cached_well():
    board = pd.read_csv(Path(__file__).resolve().parents[1] / "backtest" / "results" / "scoreboard.csv")
    oil = board[(board["stream"] == "oil") & (board["play"] == "scoop_stack") & (board["model"] == "current_app")]
    assert len(oil) == 16
    assert (oil["n_wells"] == 240).all()
    assert (oil["n_scored"] == 240).all()


def test_shipped_scoop_prior_chooses_the_year_scale_without_a_curve_key():
    """The scoreboard passes play_priors.json straight in. That file has no m."""
    from backtest.priors import _with_scoop_oil_year_scale, build_cases
    from backtest.run_scoreboard import load_inputs

    raw = json.loads((ROOT / "src" / "play_priors.json").read_text())["scoop_stack"]
    assert "m" not in raw
    wells, production, _source = load_inputs()
    wells = wells[wells["play"] == "scoop_stack"]
    production = production[production["well_id"].isin(set(wells["well_id"]))]
    cases = [case for case in build_cases(wells, production) if case["play"] == "scoop_stack"]
    chosen = _with_scoop_oil_year_scale(raw, cases)
    assert "m" not in chosen
    assert set(chosen) == {"eur_ratio", "eur_ratio_k", "eur_vintage", "eur_vintage_k", "year_scale"}
    assert chosen["year_scale"]["60d"]["scale"] == raw["year_scale"]["60d"]["scale"] == 1.25
    assert chosen["year_scale"]["90d"]["scale"] == raw["year_scale"]["90d"]["scale"] == 1.15
    assert chosen["year_scale"]["180d"]["scale"] == raw["year_scale"]["180d"]["scale"] == 1.25


def test_scoop_oil_year_scale_holds_the_first_year_and_pays_it_back_by_day_730():
    from src.eur_predictor import EURPredictor

    prior = resolve_prior(None, "scoop_stack")
    bare = {key: value for key, value in prior.items() if key != "year_scale"}
    days = np.array([15.0, 45.0, 75.0, 105.0, 135.0, 165.0])
    rates = np.array([400.0, 280.0, 200.0, 150.0, 120.0, 100.0])
    predictor = EURPredictor()
    plain, _method = predictor.forecast_parameters(days, rates, bare, early_days=180.0, first_year=2015)
    scaled, _method = predictor.forecast_parameters(days, rates, prior, early_days=180.0, first_year=2015)
    grid = np.arange(1, 1100, dtype=float)
    plain_rate = np.asarray(predictor.curve(grid, *plain), dtype=float)
    scaled_rate = np.asarray(predictor.curve(grid, *scaled), dtype=float)

    def cumulative(rate, last):
        return float(np.trapezoid(rate[:last], grid[:last]))

    assert cumulative(scaled_rate, 365) > cumulative(plain_rate, 365)
    assert cumulative(scaled_rate, 730) == pytest.approx(cumulative(plain_rate, 730), rel=1e-6)
    assert cumulative(scaled_rate, 1095) == pytest.approx(cumulative(plain_rate, 1095), rel=1e-6)


def test_oil_series_keeps_a_gas_only_month_and_leaves_a_silent_month_out():
    oil = {"201401": 1000.0, "201403": 800.0}
    gas = {"201401": 10.0, "201402": 12.0, "201403": 9.0}
    assert oil_series(oil, gas) == {"201401": 1000.0, "201402": 0.0, "201403": 800.0}
    assert oil_series(oil, {"201401": 10.0, "201403": 9.0}) == {"201401": 1000.0, "201403": 800.0}
