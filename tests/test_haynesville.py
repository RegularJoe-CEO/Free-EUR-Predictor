"""East Texas Haynesville gas leases from the free RRC dump."""

from pathlib import Path

import pandas as pd

from backtest.fetch_public import _pick_play
from backtest.haynesville import (
    COUNTIES,
    PLAY,
    classify_haynesville_field,
    county_name,
)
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


def test_haynesville_score_uses_the_default_prior_and_does_not_search():
    """The shipped default. Nothing in it was fit on Haynesville wells."""
    assert PLAY == "haynesville"
    assert DEFAULT_PRIOR == {
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "multi": "duong",
    }
    assert "tail_scales" not in DEFAULT_PRIOR
    assert "eur_ratio" not in DEFAULT_PRIOR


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
