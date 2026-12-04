"""CSV parsing for RRC exports and plain production tables."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ui.parse_production import ProductionError, classify_header, list_wells, load_production

ROOT = Path(__file__).resolve().parents[1]


def test_county_column_is_kept_for_the_30_day_factor():
    parsed = load_production("days,BOPD,County\n15,400,Loving\n")
    assert parsed.frame["county"].tolist() == ["Loving"]
    assert classify_header("county_name") == "county"


def test_sample_well_rates_are_unchanged():
    parsed = load_production((ROOT / "sample_well.csv").read_bytes())
    raw = pd.read_csv(ROOT / "sample_well.csv")
    assert parsed.cadence == "daily"
    assert parsed.oil_basis == "rate"
    assert parsed.n_rows == len(raw)
    assert parsed.last_day == pytest.approx(90)
    assert parsed.n_months == 3
    assert parsed.frame["rate_bblpd"].to_numpy() == pytest.approx(raw["rate_bblpd"].to_numpy())
    assert parsed.frame["rate_mscfd"].to_numpy() == pytest.approx(raw["rate_mscfd"].to_numpy())
    assert parsed.frame["rate_bwpd"].to_numpy() == pytest.approx(raw["rate_bwpd"].to_numpy())
    assert parsed.notes == []


def test_rrc_lease_report_uses_production_not_disposition():
    text = """Search Criteria
District 08

,Gas (MCF),,Oil (BBL),,Water (BBL)
Date,Production,Disposition,Production,Disposition,Production
Jan 2015,"3,100","9,999","6,200","1,111","620"
Feb 2015,"2,800","9,999","5,600","1,111","560"
Total,5900,,11800,,1180
"""
    parsed = load_production(text)
    assert parsed.cadence == "monthly"
    assert parsed.oil_basis == "monthly volume"
    assert parsed.n_rows == 2
    jan, feb = parsed.frame.iloc[0], parsed.frame.iloc[1]
    assert jan["days"] == pytest.approx(15.5)
    assert jan["rate_bblpd"] == pytest.approx(6200 / 31)
    assert jan["rate_mscfd"] == pytest.approx(3100 / 31)
    assert jan["rate_bwpd"] == pytest.approx(620 / 31)
    assert feb["days"] == pytest.approx(31 + 14)
    assert feb["rate_bblpd"] == pytest.approx(5600 / 28)
    assert not any(np.isclose(parsed.frame["rate_bblpd"], 1111 / 31))


def test_monthly_oil_column_with_commas():
    text = """Date,Oil (BBL),Gas (MCF),Water (BBL)
Jan 2015,"6,200","3,100","620"
Feb 2015,"5,600","2,800","560"
"""
    parsed = load_production(text)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(6200 / 31)
    assert parsed.frame.iloc[1]["rate_bblpd"] == pytest.approx(5600 / 28)
    assert "rate_mscfd" in parsed.frame.columns
    assert "rate_bwpd" in parsed.frame.columns
    assert any("divided by the days" in note for note in parsed.notes)


def test_daily_bopd_is_not_divided():
    text = """Date,BOPD,MCFD,BWPD
2016-01-01,1500,4000,800
2016-01-02,1400,3900,790
"""
    parsed = load_production(text)
    assert parsed.cadence == "daily"
    assert parsed.oil_basis == "rate"
    assert parsed.frame["days"].tolist() == [1, 2]
    assert parsed.frame["rate_bblpd"].tolist() == [1500, 1400]
    assert parsed.frame["rate_mscfd"].tolist() == [4000, 3900]


def test_lease_oil_prod_vol_monthly():
    text = "date,LEASE_OIL_PROD_VOL\n2016-03-01,3100\n2016-04-01,3000\n"
    parsed = load_production(text)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)
    assert parsed.frame.iloc[1]["rate_bblpd"] == pytest.approx(3000 / 30)
    assert parsed.frame.iloc[0]["days"] == pytest.approx(15.5)


def test_production_column_wins_over_disposition():
    text = """Date,Oil Production (BBL),Oil Disposition (BBL)
Jan 2015,6200,1111
Feb 2015,5600,1111
"""
    parsed = load_production(text)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(6200 / 31)


def test_rate_column_wins_over_a_volume_column():
    text = """Date,Oil (bbl/d),Oil (BBL)
2016-01-01,1500,99999
2016-01-02,1400,99999
"""
    parsed = load_production(text)
    assert parsed.oil_basis == "rate"
    assert parsed.frame["rate_bblpd"].tolist() == [1500, 1400]


def test_year_and_month_columns():
    text = "Year,Month,Oil\n2016,1,3100\n2016,2,2800\n"
    parsed = load_production(text)
    assert parsed.n_months == 2
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)
    assert parsed.frame.iloc[1]["rate_bblpd"] == pytest.approx(2800 / 29)


def test_bom_and_day_zero_shift():
    parsed = load_production("\ufeffdays,rate_bblpd\n0,100\n1,90\n")
    assert parsed.frame["days"].tolist() == [1, 2]
    assert any("shifted" in note for note in parsed.notes)


def test_missing_oil_names_the_columns():
    with pytest.raises(ProductionError, match="oil column") as caught:
        load_production("days,pressure\n1,100\n2,90\n")
    message = str(caught.value)
    assert "pressure" in message
    assert "LEASE_OIL_PROD_VOL" in message


def test_empty_file():
    with pytest.raises(ProductionError, match="empty"):
        load_production("   \n")


def test_unreadable_dates():
    with pytest.raises(ProductionError, match="date column"):
        load_production("Date,Oil\nhello,10\nthere,12\n")


def test_two_apis_ask_for_a_choice():
    text = "api,date,oil\n42-001-12345,2019-01-01,3100\n42-001-99999,2019-01-01,2800\n"
    wells = list_wells(text)
    assert len(wells) == 2
    with pytest.raises(ProductionError, match="Pick one"):
        load_production(text)
    chosen = next(well for well in wells if well.key.endswith("4200112345"))
    parsed = load_production(text, well=chosen.key)
    assert parsed.n_rows == 1
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)


def test_negative_days():
    with pytest.raises(ProductionError, match="negative"):
        load_production("days,rate_bblpd\n-5,100\n10,90\n")


def test_header_roles():
    assert classify_header("rate_bblpd") == "oil_rate"
    assert classify_header("BOPD") == "oil_rate"
    assert classify_header("Oil (BBL)") == "oil_volume"
    assert classify_header("Oil (bbl/d)") == "oil_rate"
    assert classify_header("LEASE_OIL_PROD_VOL") == "oil_volume"
    assert classify_header("rate_mscfd") == "gas_rate"
    assert classify_header("Gas (MCF)") == "gas_volume"
    assert classify_header("rate_bwpd") == "water_rate"
    assert classify_header("Water (BBL)") == "water_volume"
    assert classify_header("days") == "days"
    assert classify_header("Date") == "date"
    assert classify_header("API") == "api"
    assert classify_header("API_NUMBER") == "api"
    assert classify_header("API_COUNTY_CODE") is None
    assert classify_header("API_STATE_CODE") is None
    assert classify_header("CYCLE_YEAR") == "year"
    assert classify_header("CYCLE_MONTH") == "month"
    assert classify_header("CYCLE_YEAR_MONTH") == "date"
    assert classify_header("LEASE_NO") == "lease"
    assert classify_header("DISTRICT_NO") == "district"
    assert classify_header("OIL_GAS_CODE") == "schedule"
    assert classify_header("LEASE_CSGD_PROD_VOL") == "gas_volume"
    assert classify_header("LEASE_COND_PROD_VOL") == "oil_volume"
    assert classify_header("CASINGHEAD") == "gas_volume"
    assert classify_header("CONDENSATE") == "oil_volume"
    assert classify_header("LEASE_OIL_ALLOW") is None
    assert classify_header("LEASE_OIL_TOT_DISP") is None
    assert classify_header("LEASE_CSGD_GAS_LIFT") is None
    assert classify_header("water cut") is None
    assert classify_header("pressure_psi") is None
