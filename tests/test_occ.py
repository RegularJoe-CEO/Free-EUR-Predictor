"""SCOOP/STACK filters: one API per PUN, Woodford or Meramec, netted OTC filings."""

from pathlib import Path

import pandas as pd

from backtest.occ import formation_bench, net_filing_rows, normalize_pun, oil_series, single_well_puns
from src.eur_predictor import DEFAULT_PRIOR, resolve_prior

DATA = Path(__file__).resolve().parents[1] / "backtest" / "data"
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
    assert totals[("07321873000000", "202609")]["oil"] == 235
    assert totals[("07321873000000", "202601")]["gas"] == -3298
    assert totals[("07321873000000", "202609")]["gas"] == 0


def test_the_app_uses_the_default_prior_for_this_play():
    prior = resolve_prior(None, "scoop_stack")
    assert prior["m"] == DEFAULT_PRIOR["m"] == 1.35
    assert prior["a_prior"] == 4.0
    assert prior["k"] == 8.0
    assert prior["multi"] == "duong"
    assert "eur_ratio" not in prior
    assert "tail_scales" not in prior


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


def test_oil_score_covers_every_cached_well():
    board = pd.read_csv(Path(__file__).resolve().parents[1] / "backtest" / "results" / "scoreboard.csv")
    oil = board[(board["stream"] == "oil") & (board["play"] == "scoop_stack") & (board["model"] == "current_app")]
    assert len(oil) == 16
    assert (oil["n_wells"] == 240).all()
    assert (oil["n_scored"] == 240).all()


def test_oil_series_keeps_a_gas_only_month_and_leaves_a_silent_month_out():
    oil = {"201401": 1000.0, "201403": 800.0}
    gas = {"201401": 10.0, "201402": 12.0, "201403": 9.0}
    assert oil_series(oil, gas) == {"201401": 1000.0, "201402": 0.0, "201403": 800.0}
    assert oil_series(oil, {"201401": 10.0, "201403": 9.0}) == {"201401": 1000.0, "201403": 800.0}
