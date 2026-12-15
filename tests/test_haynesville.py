"""East Texas Haynesville gas leases from the free RRC dump."""

from pathlib import Path

import pandas as pd

from backtest.fetch_public import _pick_play
from backtest.haynesville import (
    COUNTIES,
    PLAY,
    classify_haynesville_field,
    county_name,
    sole_completion_api,
)
from backtest.streams import preserved_scoreboard_lines
from src.eur_predictor import DEFAULT_PRIOR


def test_field_name_keeps_haynesville_shale_and_drops_cotton_valley():
    assert classify_haynesville_field("CARTHAGE (HAYNESVILLE SHALE)") == "haynesville"
    assert classify_haynesville_field("CARTHAGE, NORTH (BOSSIER SHALE)") == "haynesville"
    assert classify_haynesville_field("WASKOM (HAYNESVILLE)") == "haynesville"
    assert classify_haynesville_field("CARTHAGE, E. (BOSSIER)") == "haynesville"
    assert classify_haynesville_field("DELROSE (BOSSIER SAND)") is None
    assert classify_haynesville_field("CARTHAGE (COTTON VALLEY)") is None
    assert classify_haynesville_field("HAYNESVILLE (COTTON VALLEY)") is None
    assert classify_haynesville_field("TRAWICK (PETTIT-TP CONS.)") is None
    assert classify_haynesville_field("WILDCAT") is None


def test_a_second_api_keeps_the_lease_out_even_outside_the_fairway():
    assert sole_completion_api(["36500001"], COUNTIES) == "36500001"
    assert sole_completion_api(["36500001", "00100002"], COUNTIES) is None
    assert sole_completion_api(["00100002"], COUNTIES) is None
    assert sole_completion_api(["36500001", "unparsed-4"], COUNTIES) is None


def test_a_gas_rebuild_keeps_haynesville_rows():
    lines = [
        "oil,wolfcamp,30d,1,36m,current_app,240,240,1,2,3,4",
        "gas,wolfcamp,30d,1,36m,current_app,240,240,1,2,3,4",
        "gas,haynesville,60d,2,12m,current_app,240,240,30.31,-30.22,7.72,-30.22",
    ]
    kept = preserved_scoreboard_lines(lines, {"wolfcamp", "bone_spring"})
    assert kept == [lines[2]]


def test_named_counties_are_in_the_fairway():
    for name in ("HARRISON", "PANOLA", "SHELBY", "SAN AUGUSTINE", "NACOGDOCHES"):
        assert name in COUNTIES.values()
    assert county_name("365") == "PANOLA"
    assert county_name("203") == "HARRISON"


def test_sample_uses_the_same_per_year_then_longest_rule():
    pool = []
    for index in range(400):
        pool.append({
            "api8": f"{index:08d}",
            "first_year": 2008 + (index % 10),
            "n_months": 36 + (index % 80),
        })
    picked = _pick_play(pool, per_year=20, year_min=2008, year_max=2017, target=240)
    assert len(picked) == 240
    by_year = {}
    for well in picked:
        by_year[well["first_year"]] = by_year.get(well["first_year"], 0) + 1
    # Twenty per year, then the longest histories. Every vintage is present.
    assert set(by_year) == set(range(2008, 2018))
    assert sum(by_year.values()) == 240


def test_haynesville_stays_on_duong_and_scales_only_newer_wells():
    """60-day stays Duong. The only Haynesville choice is the newer-well factor."""
    import json

    assert PLAY == "haynesville"
    assert DEFAULT_PRIOR["multi"] == "duong"
    assert "hyperbolic_60" not in DEFAULT_PRIOR
    gas = json.loads((Path(__file__).resolve().parents[1] / "src" / "play_priors_gas.json").read_text())
    prior = gas["haynesville"]
    assert prior["multi"] == "duong"
    assert "hyperbolic_60" not in prior
    assert "eur_ratio" not in prior
    assert prior["vintage_scales"] == {"60d": 2.75, "min_year": 2016}


def test_cached_leases_are_single_well_carthage_haynesville():
    root = Path(__file__).resolve().parents[1]
    wells = pd.read_csv(root / "backtest/data/haynesville_wells.csv", dtype=str)
    production = pd.read_csv(
        root / "backtest/data/haynesville_production.csv",
        dtype={"well_id": str, "ym": str},
    )
    assert set(wells["play"]) == {"haynesville"}
    assert len(wells) == 240
    assert wells["lease_no"].is_unique
    assert set(wells["county_name"]) <= {
        "HARRISON", "PANOLA", "SHELBY", "SAN AUGUSTINE", "NACOGDOCHES",
        "RUSK", "GREGG", "MARION", "CASS", "SABINE", "ANGELINA",
        "CHEROKEE", "SMITH", "UPSHUR",
    }
    assert set(wells["field_name"]) == {"CARTHAGE (HAYNESVILLE SHALE)"}
    assert wells["first_ym"].str[:4].astype(int).between(2008, 2017).all()
    assert wells["n_months"].astype(int).min() >= 36
    assert (wells["n_months"].astype(int) >= 108).sum() == 227
    assert set(production["well_id"]) == set(wells["well_id"])
    assert production.groupby("well_id").size().min() >= 36
    board = pd.read_csv(root / "backtest/results/scoreboard.csv")
    gas = board[
        (board["stream"] == "gas")
        & (board["play"] == "haynesville")
        & (board["model"] == "current_app")
    ]
    assert len(gas) == 16
    assert set(gas["n_scored"]) == {240}
    assert set(gas["n_wells"]) == {240}
    cell = gas[(gas["fit_window"] == "60d") & (gas["target"] == "12m")].iloc[0]
    assert float(cell["median_abs_pct_error"]) == 27.38
    assert float(cell["bias_signed_median_pct"]) == -21.45
