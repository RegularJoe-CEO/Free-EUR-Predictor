"""NDIC monthly-workbook parser, Bakken bench labels, and days-on rates."""

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backtest.hindcast import month_index_frame, rate_day_count
from backtest.ndic import (
    choose_bakken_sample,
    classify_bakken_well,
    collapse_well,
    index_parsed_months,
    normalize_api,
    operator_key,
    parse_oil_table,
    read_oil_rows,
    select_sample,
    workbook_names_from_index,
)

FIXTURE = Path(__file__).parent / "fixtures" / "ndic_oil_sample.xlsx"


def test_bench_comes_from_the_well_name_designator():
    assert classify_bakken_well("BAKKEN", "AMBER ELIZABETH 36-25H") == "middle_bakken"
    assert classify_bakken_well("BAKKEN", "BILL 14-23 3H") == "middle_bakken"
    assert classify_bakken_well("BAKKEN", "BILL 14-23 2TFH") == "three_forks"
    assert classify_bakken_well("BAKKEN/THREE FORKS", "PAD 24-35MBH") == "middle_bakken"
    assert classify_bakken_well("BAKKEN/THREE FORKS", "PAD 24-35TFH") == "three_forks"
    assert classify_bakken_well("BAKKEN", "HESS 5693 44-27B") == "middle_bakken"
    assert classify_bakken_well("BAKKEN", "HESS 5693 43-35T") == "three_forks"
    assert classify_bakken_well("BAKKEN", "MALLARD 21-20 #10B") == "middle_bakken"
    assert classify_bakken_well("BAKKEN", "MALLARD 21-20 #9T2") == "three_forks"
    assert classify_bakken_well("BAKKEN", "MARVIN 14-34HS") == "middle_bakken"
    assert classify_bakken_well("BAKKEN", "ROSS 6-7 7TFH-R") == "three_forks"
    assert classify_bakken_well("BAKKEN", "CHARLIE 17-8 #1H-R") == "middle_bakken"
    assert classify_bakken_well("BAKKEN", "UNIT 10-2H3") == "middle_bakken"
    assert classify_bakken_well("THREE FORKS", "SOLO 1H") == "three_forks"
    # Vertical names, other pools, and Sanish are outside this study.
    assert classify_bakken_well("BAKKEN", "SMITH 1") is None
    assert classify_bakken_well("BAKKEN", "AVA 5693 43-35T") == "three_forks"
    assert classify_bakken_well("SANISH", "PARSHALL 1-2H") is None
    assert classify_bakken_well("MADISON", "MADISON 1H") is None
    assert classify_bakken_well("BAKKEN", "") is None


def test_operator_key_drops_punctuation_and_entity_suffixes():
    assert operator_key("Continental Resources, Inc.") == operator_key("CONTINENTAL RESOURCES INC")
    assert operator_key("Hess Corporation") == "HESS"
    assert operator_key("Hess Bakken Investments II, LLC") == "HESSBAKKENINVESTMENTSII"
    assert operator_key("EOG RESOURCES, INC.") == "EOGRESOURCES"
    assert operator_key("CONOCO") == "CONOCO"
    assert operator_key("") == "UNKNOWN"


def test_api_accepts_the_14_digit_ndic_number():
    assert normalize_api(33053043310000) == ("3305304331", "33053043310000")
    assert normalize_api("33053043310000") == ("3305304331", "33053043310000")
    assert normalize_api(3305304331) == ("3305304331", "33053043310000")
    assert normalize_api("42000000000000") is None
    assert normalize_api(None) is None


def test_parse_oil_table_keeps_bakken_horizontals_and_their_days():
    header = ["ReportDate", "API_WELLNO", "FileNo", "Company", "WellName", "County", "FieldName", "Pool", "Oil", "Days"]
    rows = [
        header,
        [datetime(2016, 6, 1), 33053000010000, 10001, "Hess Corporation", "ALPHA 1H", "MCK", "Alexander", "BAKKEN", 3000, 10],
        [datetime(2016, 6, 1), 33053000020000, 10002, "Hess Corporation", "BETA 2TFH", "WIL", "Baker", "Bakken", 2500, 30],
        [datetime(2016, 6, 1), 33053000030000, 10003, "Hess Corporation", "GAMMA 1", "MCK", "Alexander", "BAKKEN", 100, 30],
        [datetime(2016, 6, 1), 33105000010000, 20001, "Oasis", "SANISH 1H", "WIL", "Parshall", "SANISH", 4000, 30],
        [datetime(2016, 6, 1), 33053000040000, 10004, "Oasis", "MADISON 1H", "MCK", "Madison", "MADISON", 50, 10],
        [datetime(2016, 7, 1), 33053000050000, 10005, "Hess Corporation", "OTHER 4H", "MCK", "Alexander", "BAKKEN", 10, 5],
        ["not-a-date", 33053000060000, 10006, "Hess Corporation", "BAD 5H", "MCK", "Alexander", "BAKKEN", 10, 5],
    ]
    parsed = parse_oil_table(rows, workbook_ym="201606")
    by_file = {row["file_no"]: row for row in parsed}
    assert set(by_file) == {"10001", "10002"}
    assert by_file["10001"]["play"] == "middle_bakken"
    assert by_file["10001"]["oil_bbl"] == 3000
    assert by_file["10001"]["days_produced"] == 10
    assert by_file["10001"]["api10"] == "3305300001"
    assert by_file["10001"]["county_code"] == "MCK"
    assert by_file["10002"]["play"] == "three_forks"
    assert by_file["10002"]["pool"] == "BAKKEN"


def test_fixture_workbook_reads_the_oil_sheet():
    rows = read_oil_rows(FIXTURE)
    parsed = parse_oil_table(rows, workbook_ym="201606")
    assert [row["file_no"] for row in parsed] == ["10001", "10002"]
    assert parsed[0]["days_produced"] == 10
    assert parsed[0]["play"] == "middle_bakken"
    assert parsed[1]["play"] == "three_forks"


def test_repeated_month_keeps_the_larger_oil_volume():
    header = ["ReportDate", "API_WELLNO", "FileNo", "Company", "WellName", "County", "FieldName", "Pool", "Oil", "Days"]
    rows = [
        header,
        ["2016-06-01", 33053000010000, 10001, "HESS CORPORATION", "ALPHA 1H", "MCK", "ALEXANDER", "BAKKEN", 100, 5],
        ["2016-06-01", 33053000010000, 10001, "HESS CORPORATION", "ALPHA 1H", "MCK", "ALEXANDER", "BAKKEN", 400, 20],
    ]
    index = index_parsed_months(parse_oil_table(rows))
    assert index["10001"]["201606"]["oil_bbl"] == 400
    assert index["10001"]["201606"]["days_produced"] == 20


def _series(oils, start="201506", days=None, play="middle_bakken", name="ALPHA 1H"):
    year = int(start[:4])
    month = int(start[4:])
    out = {}
    for offset, oil in enumerate(oils):
        ym = f"{year}{month:02d}"
        produced = 30 if days is None else days[offset]
        out[ym] = {
            "file_no": "10001",
            "api10": "3305300001",
            "api14": "33053000010000",
            "ym": ym,
            "oil_bbl": float(oil),
            "days_produced": produced,
            "operator_name": "HESS CORPORATION",
            "well_name": name,
            "county_code": "MCK",
            "field_name": "ALEXANDER",
            "pool": "BAKKEN",
            "play": play,
            "name_token": "1H",
        }
        month += 1
        if month == 13:
            month = 1
            year += 1
    return out


def test_collapse_drops_gaps_censoring_and_short_histories_and_keeps_shutins():
    oils = [9000 - 100 * i for i in range(36)]
    well, reason = collapse_well("10001", _series(oils), "201505", min_months=36)
    assert reason is None
    assert well["play"] == "middle_bakken"
    assert well["first_ym"] == "201506"
    assert well["n_months"] == 36
    assert well["county_name"] == "MCKENZIE"
    censored, why = collapse_well("10001", _series(oils, start="201505"), "201505", min_months=36)
    assert censored is None and why == "left_censored"
    gapped = _series(oils)
    missing = "201508"
    del gapped[missing]
    assert collapse_well("10001", gapped, "201505", min_months=36)[1] == "gap"
    shut = _series(oils)
    shut["201508"]["oil_bbl"] = 0
    shut["201508"]["days_produced"] = 0
    kept, why = collapse_well("10001", shut, "201505", min_months=36)
    assert why is None
    assert kept["months"][2]["oil_bbl"] == 0
    assert kept["n_months"] == 36
    short = collapse_well("10001", _series(oils[:10]), "201505", min_months=36)
    assert short[1] == "shorter_than_min"
    conflict = _series(oils)
    conflict["201510"]["play"] = "three_forks"
    assert collapse_well("10001", conflict, "201505", min_months=36)[1] == "bench_conflict"
    weak = [100] * 36
    assert collapse_well("10001", _series(weak), "201505", min_months=36)[1] == "weak_start"


def test_sample_is_deterministic_and_caps_operator_county_and_year():
    wells = []
    # One large operator and one small one, two counties, two years.
    for index in range(6):
        wells.append({
            "play": "middle_bakken",
            "county_code": "MCK" if index < 4 else "WIL",
            "operator_key": "HESS",
            "operator_name": "HESS CORPORATION",
            "first_year": 2016 if index % 2 == 0 else 2017,
            "api10": f"330530000{index}",
        })
    for index in range(2):
        wells.append({
            "play": "middle_bakken",
            "county_code": "MCK",
            "operator_key": "TINY",
            "operator_name": "TINY OIL LLC",
            "first_year": 2016,
            "api10": f"330530100{index}",
        })
    picked, detail = choose_bakken_sample(wells, n_operators=1, counties=("MCK", "WIL"), per_year=1)
    assert detail["middle_bakken"]["operators"][0]["key"] == "HESS"
    assert all(well["operator_key"] == "HESS" for well in picked)
    # One well per county per year, and it is the lowest API in that cell.
    cells = {(well["county_code"], well["first_year"]) for well in picked}
    assert cells == {("MCK", 2016), ("MCK", 2017), ("WIL", 2016), ("WIL", 2017)}
    mck_2016 = [well for well in picked if well["county_code"] == "MCK" and well["first_year"] == 2016]
    assert [well["api10"] for well in mck_2016] == ["3305300000"]
    again, _ = choose_bakken_sample(list(reversed(wells)), n_operators=1, counties=("MCK", "WIL"), per_year=1)
    assert [well["api10"] for well in again] == [well["api10"] for well in picked]


def test_days_on_sets_the_rate_and_leaves_the_calendar_midpoint():
    assert rate_day_count(10, 30) == 10
    assert rate_day_count(30, 30) == 30
    assert rate_day_count(0, 30) == 30
    assert rate_day_count(None, 30) == 30
    assert rate_day_count(40, 30) == 30
    assert rate_day_count(float("nan"), 31) == 31
    frame = month_index_frame(pd.DataFrame({
        "ym": ["201506", "201507", "201508"],
        "oil_bbl": [3000, 0, 6200],
        "days_in_month": [30, 31, 31],
        "days_produced": [10, 0, 31],
    }))
    assert frame["rate_bblpd"].iloc[0] == pytest.approx(300.0)
    assert frame["rate_bblpd"].iloc[2] == pytest.approx(6200 / 31)
    assert frame["days_midpoint"].iloc[0] == pytest.approx(15.0)
    # The shut-in month stays on the calendar, so month 3 starts after 61 days.
    assert frame["days_midpoint"].iloc[2] == pytest.approx(30 + 31 + 31 / 2)
    bare = month_index_frame(pd.DataFrame({
        "ym": ["201506", "201507"],
        "oil_bbl": [3000, 2800],
        "days_in_month": [30, 31],
    }))
    blank = month_index_frame(pd.DataFrame({
        "ym": ["201506", "201507"],
        "oil_bbl": [3000, 2800],
        "days_in_month": [30, 31],
        "days_produced": [np.nan, 0],
    }))
    assert blank["rate_bblpd"].tolist() == pytest.approx(bare["rate_bblpd"].tolist())
    assert blank["days_midpoint"].tolist() == pytest.approx(bare["days_midpoint"].tolist())


def test_growth_keeps_the_strict_stratum_and_stops_at_the_bench_target():
    wells = []
    for play in ("middle_bakken", "three_forks"):
        for county in ("MCK", "WIL"):
            for year in (2016, 2017):
                for index in range(3):
                    wells.append({
                        "play": play,
                        "county_code": county,
                        "operator_key": "HESS",
                        "operator_name": "HESS CORPORATION",
                        "first_year": year,
                        "api10": f"33{1 if county == 'MCK' else 2}0530{year}{index}{1 if play == 'middle_bakken' else 2}",
                        "file_no": f"{play[:1]}{county}{year}{index}",
                    })
    strict, _ = choose_bakken_sample(wells, n_operators=8, counties=("DUN", "MCK", "MTL", "WIL"), per_year=1)
    strict_ids = {(well["play"], well["api10"]) for well in strict}
    assert len(strict_ids) == 8
    sample, rule = select_sample(wells, keep_ids={well["api10"] for well in strict}, target=6)
    kept = {(well["play"], well["api10"]) for well in sample}
    assert strict_ids <= kept
    assert sum(well["play"] == "middle_bakken" for well in sample) == 6
    assert sum(well["play"] == "three_forks" for well in sample) == 6
    assert rule["target_per_bench"] == 6
    assert rule["short_of_target"] == {"middle_bakken": 0, "three_forks": 0}
    # A previously cached API that the stratum would not have picked still stays.
    extra = wells[-1]
    again, _ = select_sample(wells, keep_ids={extra["api10"]}, target=1)
    assert any(well["api10"] == extra["api10"] for well in again)


def test_index_page_lists_xlsx_names_once():
    html = """
    var reports = [
    { fileName: "2015_05.pdf", fileXtn: "pdf"},
    { fileName: "2015_05.xlsx", fileXtn: "xlsx"},
    { fileName: "2015_06.xlsx", fileXtn: "xlsx"},
    { fileName: "2015_05.xlsx", fileXtn: "xlsx"},
    ];
    """
    assert workbook_names_from_index(html) == ["2015_05.xlsx", "2015_06.xlsx"]
