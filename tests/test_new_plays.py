"""Midland and DJ Basin samples, and the caches that were already on main."""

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

# Midland uses the same 108-month rule and fills to 240. DJ Basin stays at 120.
EXPECTED_WELLS = {
    "midland": 240,
    "dj_basin": 120,
}
MAIN_WELL_IDS = Path(__file__).parent / "fixtures" / "main_well_ids.json"
MAIN_SCOREBOARD = Path(__file__).parent / "fixtures" / "scoreboard_main_1bd6d02.csv"
# Modified Arps, Duong, and SEPD rows from the first board built on the pinned
# Haswell OpenBLAS kernel. The SkylakeX kernel rounded a few Arps fits differently.
BASELINE_SCOREBOARD = Path(__file__).parent / "fixtures" / "scoreboard_baselines_haswell.csv"
SCOREBOARD = ROOT / "backtest" / "results" / "scoreboard.csv"
MAX_REGRESSION_POINTS = 2.0


def _stream_frame(frame):
    if "stream" not in frame.columns:
        return frame.assign(stream="oil")
    out = frame.copy()
    out["stream"] = out["stream"].fillna("oil").astype(str).str.strip().replace({"": "oil"})
    return out


def test_no_current_app_cell_is_more_than_two_points_worse_than_main():
    """Oil stays on the previous board. Gas and water were rebuilt and may be worse.

    The gas and water rows in the old fixture were preserved from an earlier
    scorer. The from-scratch board is checked by regenerating it in CI.
    Modified Arps, Duong, and SEPD stay on the pinned-kernel oil numbers.
    """
    main = _stream_frame(pd.read_csv(MAIN_SCOREBOARD))
    current = _stream_frame(pd.read_csv(SCOREBOARD))
    # Gas and water were rebuilt from scratch. Oil on the plays already in
    # the fixture stays put. SCOOP/STACK and Haynesville are newer than that fixture.
    main = main[main["stream"] == "oil"]
    current = current[
        (current["stream"] == "oil")
        & (~current["play"].isin(["scoop_stack", "haynesville"]))
        & current["model"].isin(set(main["model"]))
    ]
    keys = ["stream", "play", "fit_window", "target", "model"]
    merged = main.merge(current, on=keys, suffixes=("_main", "_now"))
    assert len(merged) == len(main) == len(current)
    app = merged[merged["model"] == "current_app"]
    worse = app[
        app["median_abs_pct_error_now"] > app["median_abs_pct_error_main"] + MAX_REGRESSION_POINTS + 1e-9
    ]
    assert worse.empty, worse[
        ["stream", "play", "fit_window", "target", "median_abs_pct_error_main", "median_abs_pct_error_now"]
    ].to_string(index=False)
    pinned = _stream_frame(pd.read_csv(BASELINE_SCOREBOARD))
    pinned = pinned[pinned["stream"] == "oil"]
    baselines = pinned.merge(current, on=keys, suffixes=("_main", "_now"))
    assert len(baselines) == len(pinned) == int((current["model"] != "current_app").sum())
    for column in (
        "n_wells",
        "n_scored",
        "median_abs_pct_error",
        "p10_pct_error",
        "p90_pct_error",
        "bias_signed_median_pct",
    ):
        left = baselines[f"{column}_main"]
        right = baselines[f"{column}_now"]
        assert left.isna().eq(right.isna()).all()
        assert np.allclose(left.to_numpy(dtype=float), right.to_numpy(dtype=float), equal_nan=True)


def test_stream_cache_covers_the_oil_wells_without_a_network_call():
    """Gas and water volumes are cached next to the oil rows. Texas has no water column."""
    streams = pd.read_csv(DATA / "streams.csv", dtype={"well_id": str})
    oil_ids = set()
    for name in ("wells.csv", "ndic_wells.csv", "midland_wells.csv", "dj_wells.csv", "occ_wells.csv"):
        oil_ids.update(pd.read_csv(DATA / name, dtype=str)["well_id"].astype(str))
    assert oil_ids <= set(streams["well_id"].astype(str))
    texas = set(pd.read_csv(DATA / "wells.csv", dtype=str)["well_id"].astype(str))
    texas.update(pd.read_csv(DATA / "midland_wells.csv", dtype=str)["well_id"].astype(str))
    texas_rows = streams[streams["well_id"].isin(texas)]
    assert texas_rows["gas_mcf"].notna().any()
    assert texas_rows["water_bbl"].isna().all()


def test_existing_well_ids_from_main_are_kept():
    """Growing the public sample only adds. Every well id on main stays."""
    import json

    fixture = json.loads(MAIN_WELL_IDS.read_text())
    for name, payload in fixture.items():
        current = set(pd.read_csv(DATA / name, dtype=str)["well_id"].astype(str))
        missing = sorted(set(payload["ids"]) - current)
        assert not missing, (name, missing[:8], len(missing))
    dj = set(pd.read_csv(DATA / "dj_wells.csv", dtype=str)["well_id"].astype(str))
    assert dj == set(fixture["dj_wells.csv"]["ids"])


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


def test_legacy_guess_below_the_qi_bound_uses_the_one_point_prior():
    from backtest.legacy import legacy_params, legacy_prior

    days = [15.5, 45.5, 75.5]
    rates = [0.000967741935483871, 0.0008, 0.0005]
    assert legacy_params(days, rates) == pytest.approx(legacy_prior(days[0], rates[0]))
    # A guess already inside the bounds still takes the curve fit.
    ordinary = legacy_params([15.0, 45.0, 75.0], [800.0, 500.0, 320.0])
    assert ordinary == pytest.approx([1.02180102e03, 1.65417602e-02, 1.13041662e-01])


def test_rising_two_point_window_uses_the_legacy_prior():
    from backtest.legacy import legacy_params, legacy_prior
    from backtest.priors import _fit_params
    from src.eur_predictor import DEFAULT_PRIOR, EURPredictor

    # Midland 17337283, 60-day window. The rate rises, so it is not a
    # decline. The legacy baseline uses the one-point prior. The app does too,
    # so the scoreboard still has a forecast for the well.
    days = [15.5, 46.5]
    rates = [328.3225806451613, 1140.3548387096773]
    params = legacy_params(days, rates)
    assert params == pytest.approx(legacy_prior(days[0], rates[0]))
    prior = dict(DEFAULT_PRIOR)
    prior["multi"] = "legacy"
    packed = _fit_params(
        {"t": days, "q": rates, "early_uptime": 1.0, "early_until": 0.0},
        prior,
    )
    assert packed is not None
    one = EURPredictor().forecast_parameters(
        [days[0]], [rates[0]], prior, early_days=60.0,
    )[0]
    assert packed == pytest.approx(one)
    # Gas keeps both rates. The one-point oil Duong is not the gas forecast.
    gas_prior = dict(prior)
    gas_prior["stream"] = "gas"
    gas_packed = _fit_params(
        {"t": days, "q": rates, "early_uptime": 1.0, "early_until": 0.0},
        gas_prior,
    )
    assert gas_packed is not None
    assert float(gas_packed[5]) == pytest.approx(1.0)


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
