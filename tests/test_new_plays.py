"""Midland and DJ Basin samples, and the caches that were already on main."""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.ecmc import ACCEPT_FORMATIONS, formation_bench
from backtest.fetch_public import _pick_play
from backtest.midland import classify_midland_field
from backtest.qualify import qualify_history

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "backtest" / "data"
SCOREBOARD = ROOT / "backtest" / "results" / "scoreboard.csv"
MAIN_SCOREBOARD = Path(__file__).parent / "fixtures" / "scoreboard_main_0ccb025.csv"

EXISTING_PLAYS = ("bone_spring", "wolfcamp", "eagle_ford", "middle_bakken", "three_forks")
# A new basin may not make an existing play's median absolute error worse than this.
MAX_REGRESSION_POINTS = 2.0
# Filled in once the public files are sampled. The test fails if a rebuild
# changes the committed well list.
EXPECTED_WELLS = {
    "midland": 120,
    "dj_basin": 120,
}

MAIN_FILE_SHA256 = {
    "backtest/data/wells.csv": "80c3e23a755caec9a0baac41a6614a996867ed88629e7f02f2770c18fe80be6f",
    "backtest/data/production.csv": "62f6c199e88f641ba5a3006c1f6a61c9f0f3519b5275e36432eed92a2c8027d6",
    "backtest/data/ndic_wells.csv": "2d56b6f99baa9666f165ff83a5b21eafd3e39afc091af3d74e00e2d554214f9a",
    "backtest/data/ndic_production.csv": "50b479b0a5b9131a93a2a14a44438945de4b13d05515a91d41e6d4781ddf214d",
}


def _sha256(path):
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def test_existing_play_files_match_main():
    for relative, expected in MAIN_FILE_SHA256.items():
        assert _sha256(ROOT / relative) == expected


def _oil_scoreboard(frame):
    if "stream" not in frame.columns:
        return frame
    stream = frame["stream"].fillna("oil").astype(str).str.strip().replace({"": "oil"})
    return frame.loc[stream.eq("oil")].drop(columns=["stream"])


def test_oil_cells_match_main():
    """Gas and water rows must not move an oil cell. Compared to main 3f954e2."""
    main = pd.read_csv(Path(__file__).parent / "fixtures" / "scoreboard_main_3f954e2.csv")
    current = _oil_scoreboard(pd.read_csv(SCOREBOARD))
    keys = ["play", "fit_window", "target", "model"]
    merged = main.merge(current, on=keys, suffixes=("_main", "_now"))
    assert len(merged) == len(main) == len(current)
    for column in (
        "n_wells",
        "n_scored",
        "median_abs_pct_error",
        "p10_pct_error",
        "p90_pct_error",
        "bias_signed_median_pct",
    ):
        left = merged[f"{column}_main"]
        right = merged[f"{column}_now"]
        assert left.isna().eq(right.isna()).all()
        assert np.allclose(left.to_numpy(dtype=float), right.to_numpy(dtype=float), equal_nan=True)


def test_existing_plays_stay_within_two_points_of_main():
    """Adding Midland and the DJ Basin must not worsen an existing current-app cell by more than 2 points."""
    main = pd.read_csv(MAIN_SCOREBOARD)
    current = _oil_scoreboard(pd.read_csv(SCOREBOARD))
    main = main[(main["model"] == "current_app") & (main["play"].isin(EXISTING_PLAYS))]
    current = current[(current["model"] == "current_app") & (current["play"].isin(EXISTING_PLAYS))]
    merged = main.merge(current, on=["play", "fit_window", "target"], suffixes=("_main", "_now"))
    assert len(merged) == len(main)
    worse = merged[
        merged["median_abs_pct_error_now"] > merged["median_abs_pct_error_main"] + MAX_REGRESSION_POINTS + 1e-9
    ]
    assert worse.empty, worse[
        ["play", "fit_window", "target", "median_abs_pct_error_main", "median_abs_pct_error_now"]
    ].to_string(index=False)


def test_unclassified_production_field_does_not_match_a_spraberry_permit():
    from backtest.midland import _formations_match

    assert _formations_match("spraberry", "spraberry") is True
    assert _formations_match("spraberry", "spraberry_wolfcamp") is True
    assert classify_midland_field("SPRABERRY (TREND AREA CL. FK.)") is None
    assert _formations_match("spraberry", classify_midland_field("SPRABERRY (TREND AREA CL. FK.)")) is False
    assert _formations_match("spraberry", classify_midland_field("SANDBAR (BONE SPRING)")) is False


def test_classify_midland_field_keeps_spraberry_and_drops_clearfork():
    assert classify_midland_field("SPRABERRY (TREND AREA)") == "spraberry"
    assert classify_midland_field("LIN (WOLFCAMP)") == "wolfcamp"
    assert classify_midland_field("SALLIE ANN (SPRABERRY-WOLFCAMP)") == "spraberry_wolfcamp"
    assert classify_midland_field("SPRABERRY (TREND AREA CL. FK.)") is None
    assert classify_midland_field("SANDBAR (BONE SPRING)") is None
    assert classify_midland_field("PHANTOM (WOLFCAMP)") == "wolfcamp"


def test_formation_bench_rejects_j_sand_and_sussex():
    assert formation_bench("NBRR") == "niobrara"
    assert formation_bench("CODL") == "codell"
    assert formation_bench("NBFHC") == "niobrara_codell"
    assert formation_bench("JSND") is None
    assert formation_bench("SUSX") is None
    assert "JSND" not in ACCEPT_FORMATIONS
    assert "NBRR" in ACCEPT_FORMATIONS


def test_new_play_sample_target_caps_a_vintage_at_the_120_well_floor():
    pool = []
    for index in range(300):
        pool.append({
            "api8": f"{index:08d}",
            "first_year": 2012 + (index % 6),
            "n_months": 108 + (index % 17),
        })
    picked = _pick_play(pool, per_year=20, year_min=2012, year_max=2017, target=120)
    assert len(picked) == 120
    by_year = {}
    for well in picked:
        by_year[well["first_year"]] = by_year.get(well["first_year"], 0) + 1
    assert by_year == {year: 20 for year in range(2012, 2018)}


def test_rising_two_point_window_uses_the_legacy_prior():
    from backtest.legacy import legacy_params, legacy_prior
    from backtest.priors import _fit_params
    from src.eur_predictor import DEFAULT_PRIOR

    # Midland 17337283, 60-day window. The rate rises and the hyperbolic
    # solver does not converge. The legacy baseline falls back to the
    # one-point prior; the held-out search leaves that training row unscored.
    days = [15.5, 46.5]
    rates = [328.3225806451613, 1140.3548387096773]
    params = legacy_params(days, rates)
    assert params == pytest.approx(legacy_prior(days[0], rates[0]))
    prior = dict(DEFAULT_PRIOR)
    prior["multi"] = "legacy"
    assert _fit_params(
        {"t": days, "q": rates, "early_uptime": 1.0, "early_until": 0.0},
        prior,
    ) is None


def test_qualify_history_drops_a_gap_and_keeps_a_shut_in():
    months = {f"2014{month:02d}": 3000.0 - month * 10 for month in range(1, 13)}
    for year in range(2015, 2024):
        for month in range(1, 13):
            months[f"{year}{month:02d}"] = 2000.0
    gappy = dict(months)
    gappy.pop("201606")
    assert qualify_history(gappy)[1] == "gap"
    shut = dict(months)
    shut["201606"] = 0.0
    record, reason = qualify_history(shut)
    assert reason is None
    assert record["n_months"] >= 108
    assert record["first_ym"] == "201401"


def _load(name):
    path = DATA / name
    assert path.exists(), name
    return pd.read_csv(path, dtype={"well_id": str, "first_ym": str})


def test_each_new_play_has_its_expected_well_count():
    midland = _load("midland_wells.csv")
    dj = _load("dj_wells.csv")
    assert set(midland["play"]) == {"midland"}
    assert set(dj["play"]) == {"dj_basin"}
    assert len(midland) == EXPECTED_WELLS["midland"]
    assert len(dj) == EXPECTED_WELLS["dj_basin"]
    assert int(midland["n_months"].min()) >= 108
    assert int(dj["n_months"].min()) >= 108
    assert midland["first_ym"].str[:4].astype(int).between(2012, 2017).all()
    assert dj["first_ym"].str[:4].astype(int).between(2012, 2017).all()
    assert set(midland["county_name"]) <= {"MIDLAND", "MARTIN", "HOWARD", "GLASSCOCK", "UPTON", "REAGAN"}
    assert set(midland["formation"]) <= {"spraberry", "wolfcamp", "spraberry_wolfcamp"}
    assert set(dj["formation"]) <= {"niobrara", "codell", "niobrara_codell"}
    assert set(dj["formation_code"]) <= set(ACCEPT_FORMATIONS)
    delaware = _load("wells.csv")
    assert set(midland["well_id"]).isdisjoint(set(delaware["well_id"]))
    production = _load("midland_production.csv")
    dj_production = _load("dj_production.csv")
    assert set(production["well_id"]) == set(midland["well_id"])
    assert set(dj_production["well_id"]) == set(dj["well_id"])
    assert production.groupby("well_id").size().min() >= 108
    assert dj_production.groupby("well_id").size().min() >= 108
