"""RRC Production Data Query shapes, from the file through a forecast."""

from pathlib import Path

import pytest

from src.eur_predictor import EURPredictor
from ui.forecast import compute_case, make_pdf, parameter_text, scoreboard_line
from ui.hindcast_band import default_fit_window, fit_window_for
from ui.parse_production import ProductionError, list_wells, load_production

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PDQ = FIXTURES / "synthetic_rrc_pdq_lease.csv"
DATED = FIXTURES / "synthetic_rrc_dated_well.csv"


def _rate_near(case, day: float) -> float:
    index = min(range(len(case.forecast_days)), key=lambda i: abs(float(case.forecast_days[i]) - day))
    return float(case.forecast_rate[index])


def _smith_key() -> str:
    wells = list_wells(PDQ.read_bytes())
    return next(well.key for well in wells if "048291" in well.label)


def test_pdq_lease_file_lists_two_leases_and_starts_at_first_oil():
    wells = list_wells(PDQ.read_bytes())
    assert len(wells) == 2
    assert {well.label for well in wells} == {
        "Oil lease 048291, district 08, SMITH UNIT",
        "Oil lease 051002, district 08, JONES",
    }
    with pytest.raises(ProductionError, match="Pick one") as caught:
        load_production(PDQ.read_bytes())
    assert "SMITH UNIT" in str(caught.value)
    assert "048291" in str(caught.value)

    parsed = load_production(PDQ.read_bytes(), well=_smith_key())
    assert parsed.cadence == "monthly"
    assert parsed.oil_basis == "monthly volume"
    assert parsed.n_rows == 4
    assert list(parsed.frame["date"]) == ["2019-01-01", "2019-02-01", "2019-03-01", "2019-04-01"]
    january, february, march, april = (parsed.frame.iloc[i] for i in range(4))
    assert january["days"] == pytest.approx(15.5)
    assert january["rate_bblpd"] == pytest.approx(18600 / 31)
    assert january["rate_mscfd"] == pytest.approx(42000 / 31)
    assert january["oil_bbl_month"] == pytest.approx(18600)
    assert february["days"] == pytest.approx(31 + 14)
    assert february["rate_bblpd"] == pytest.approx(15200 / 28)
    assert march["rate_bblpd"] == pytest.approx(0)
    assert march["days"] == pytest.approx(31 + 28 + 15.5)
    assert april["rate_bblpd"] == pytest.approx(9800 / 30)
    assert not any(abs(value - 25000 / 31) < 1 for value in parsed.frame["rate_bblpd"])
    assert not any(abs(value - 1111 / 31) < 1 for value in parsed.frame["rate_bblpd"])
    assert any("first month with oil" in note for note in parsed.notes)
    assert any("divided by the days" in note for note in parsed.notes)

    jones = next(well.key for well in wells if "051002" in well.label)
    other = load_production(PDQ.read_bytes(), well=jones)
    assert other.n_rows == 2
    assert other.frame.iloc[0]["rate_bblpd"] == pytest.approx(5000 / 31)


def test_pdq_lease_forecasts_end_to_end():
    parsed = load_production(PDQ.read_bytes(), well=_smith_key())
    case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    direct = EURPredictor(economic_limit=50).predict(
        parsed.frame, early_days=90, rate_col="rate_bblpd", play="wolfcamp"
    )
    assert case.ok
    assert case.n_points == 2
    assert direct["vintage_scale"] == pytest.approx(1.22)
    assert case.eur_volume == pytest.approx(direct["eur_volume"])
    assert case.band is not None
    assert case.band.p90 <= case.band.p50 <= case.band.p10
    line = scoreboard_line(case)
    assert "withheld" not in line.lower()
    assert "did not fit" not in line.lower()
    assert "Wolfcamp" in line
    assert case.arps.ok
    assert case.arps.eur_volume is not None
    assert "rate_p90" in case.export_csv and "eur_p50_mbo" in case.export_csv
    assert "rate_modified_arps" in case.export_csv
    pdf = make_pdf(case, "synthetic_rrc_pdq_lease.csv")
    assert pdf.startswith(b"%PDF")


def test_dated_well_export_uses_casinghead_and_forecasts():
    assert list_wells(DATED.read_bytes()) == []
    parsed = load_production(DATED.read_bytes())
    assert parsed.n_rows == 4
    assert parsed.frame.iloc[0]["days"] == pytest.approx(15.5)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(18600 / 31)
    assert parsed.frame.iloc[0]["rate_mscfd"] == pytest.approx(42000 / 31)
    assert parsed.frame.iloc[1]["days"] == pytest.approx(31 + 14)
    case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert case.ok
    assert case.band is not None
    assert case.band.p90 <= case.band.p50 <= case.band.p10
    assert case.arps.ok
    assert EURPredictor().predict(
        parsed.frame, early_days=90, play="wolfcamp"
    )["vintage_scale"] == pytest.approx(1.22)


def test_short_monthly_wolfcamp_does_not_print_a_tiny_duong_q1():
    """Three or four monthly rates leave modified Duong rising with q1 near 0.2.

    The forecast is the modified hyperbolic, with the P10/P50/P90 band.
    The page does not say the fit failed.
    Bone Spring at 180 days still prints a Duong q1 near 1,400.
    """
    dated = load_production(DATED.read_bytes())
    smith = load_production(PDQ.read_bytes(), well=_smith_key())
    for parsed, window in ((dated, 90), (dated, 180), (smith, 90), (smith, 180)):
        case = compute_case(parsed, fit_window=window, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
        assert case.ok
        assert case.method == "modified_hyperbolic"
        text = parameter_text(case)
        assert "did not fit" not in text.lower()
        assert "q1 0.2" not in text
        assert case.qi > 100.0
        assert case.band is not None
        assert case.band.p90 <= case.band.p50 <= case.band.p10
        early = _rate_near(case, 15.0)
        later = _rate_near(case, 45.0)
        assert early > later
    for parsed in (dated, smith):
        bone = compute_case(parsed, fit_window=180, play="bone_spring", rate_col="rate_bblpd", economic_limit=50)
        assert bone.method == "duong_blend"
        assert bone.q1 == pytest.approx(1400, rel=0.05)
        assert "q1 1," in parameter_text(bone)


def test_lowercase_cycle_columns_and_brace_delimiter():
    text = "cycle_year,cycle_month,lease_oil_prod_vol\n2019,1,\"1,550\"\n2019,2,1400\n"
    parsed = load_production(text)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(1550 / 31)
    braced = "CYCLE_YEAR}CYCLE_MONTH}LEASE_OIL_PROD_VOL\n2019}1}3100\n2019}2}2800\n"
    braced_parsed = load_production(braced)
    assert braced_parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)
    assert braced_parsed.frame.iloc[1]["days"] == pytest.approx(31 + 14)


def test_dry_gas_lease_parses_when_condensate_is_zero():
    text = """OIL_GAS_CODE,LEASE_NO,CYCLE_YEAR,CYCLE_MONTH,LEASE_COND_PROD_VOL,LEASE_GAS_PROD_VOL
G,100123,2019,1,0,"60,000"
G,100123,2019,2,0,50000
"""
    parsed = load_production(text)
    assert "rate_bblpd" not in parsed.frame.columns
    assert parsed.frame.iloc[0]["rate_mscfd"] == pytest.approx(60000 / 31)
    assert parsed.frame.iloc[1]["rate_mscfd"] == pytest.approx(50000 / 28)


def test_gas_lease_uses_condensate_and_gas_well_gas():
    text = """OIL_GAS_CODE,LEASE_NO,CYCLE_YEAR,CYCLE_MONTH,LEASE_OIL_PROD_VOL,LEASE_COND_PROD_VOL,LEASE_GAS_PROD_VOL,LEASE_CSGD_PROD_VOL
G,100123,2019,1,0,"8,400","60,000",0
G,100123,2019,2,0,7000,50000,0
"""
    parsed = load_production(text)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(8400 / 31)
    assert parsed.frame.iloc[0]["rate_mscfd"] == pytest.approx(60000 / 31)
    assert parsed.oil_basis == "monthly volume"


def test_missing_columns_are_named():
    with pytest.raises(ProductionError, match="oil column") as oil_error:
        load_production("CYCLE_YEAR,CYCLE_MONTH,LEASE_GAS_PROD_VOL\n2019,1,100\n2019,2,90\n")
    assert "LEASE_GAS_PROD_VOL" in str(oil_error.value)
    with pytest.raises(ProductionError, match="CYCLE_MONTH") as month_error:
        load_production("CYCLE_YEAR,LEASE_OIL_PROD_VOL\n2019,1000\n")
    assert "month column" in str(month_error.value)
    with pytest.raises(ProductionError, match="Missing a date column") as date_error:
        load_production("LEASE_OIL_PROD_VOL,OPERATOR_NAME\n1000,ACME\n")
    assert "OPERATOR_NAME" in str(date_error.value)
    assert "CYCLE_YEAR" in str(date_error.value)


def test_same_lease_number_in_two_districts_stays_separate():
    text = """DISTRICT_NO,LEASE_NO,CYCLE_YEAR,CYCLE_MONTH,LEASE_OIL_PROD_VOL
08,048291,2019,1,3100
7C,048291,2019,1,2800
"""
    wells = list_wells(text)
    assert len(wells) == 2
    assert {well.label for well in wells} == {
        "Lease 048291, district 08",
        "Lease 048291, district 7C",
    }


def test_district_zero_padding_is_one_lease():
    text = """DISTRICT_NO,LEASE_NO,CYCLE_YEAR,CYCLE_MONTH,LEASE_OIL_PROD_VOL
8,48291,2019,1,3100
08,048291,2019,2,2800
"""
    assert list_wells(text) == []
    parsed = load_production(text)
    assert parsed.n_rows == 2
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)


def test_repeated_cycle_keeps_the_larger_oil():
    text = """CYCLE_YEAR,CYCLE_MONTH,LEASE_OIL_PROD_VOL,LEASE_CSGD_PROD_VOL
2019,1,1000,10
2019,1,3000,30
2019,2,2000,20
"""
    parsed = load_production(text)
    assert parsed.n_rows == 2
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3000 / 31)
    assert parsed.frame.iloc[0]["rate_mscfd"] == pytest.approx(30 / 31)


def test_leading_zero_months_do_not_shift_the_clock():
    parsed = load_production("Date,Oil (BBL)\nDec 2017,0\nJan 2018,12000\nFeb 2018,9000\n")
    assert parsed.n_rows == 2
    assert list(parsed.frame["date"]) == ["2018-01-01", "2018-02-01"]
    assert parsed.frame.iloc[0]["days"] == pytest.approx(15.5)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(12000 / 31)
    assert any("first month with oil" in note for note in parsed.notes)


def test_trailing_zero_month_is_left_out_and_a_shut_in_stays():
    trailing = load_production("Date,Oil (BBL)\nJan 2019,3100\nFeb 2019,2800\nMar 2019,0\n")
    assert trailing.n_rows == 2
    assert trailing.last_day == pytest.approx(31 + 14)
    shut = load_production("Date,Oil (BBL)\nJan 2019,3100\nFeb 2019,0\nMar 2019,2500\n")
    assert shut.n_rows == 3
    assert shut.frame.iloc[1]["rate_bblpd"] == pytest.approx(0)
    assert shut.frame.iloc[2]["days"] == pytest.approx(31 + 28 + 15.5)


def test_days_only_leading_zero_month_restarts_the_clock():
    parsed = load_production("days,Oil\n15,0\n45,3100\n75,2800\n")
    assert parsed.frame["days"].tolist() == pytest.approx([45, 75])
    assert parsed.frame["rate_bblpd"].tolist() == pytest.approx([3100 / 30, 2800 / 30])


def test_api_state_code_is_not_the_well_id():
    text = """API_STATE_CODE,API_NUMBER,Date,Oil
42,4232911111,2019-01-01,3100
42,4232911111,2019-02-01,2800
42,4232922222,2019-01-01,1500
42,4232922222,2019-02-01,1400
"""
    wells = list_wells(text)
    assert len(wells) == 2
    chosen = load_production(text, well=next(well.key for well in wells if "4232911111" in well.key))
    assert chosen.n_rows == 2
    assert chosen.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)


def test_production_beats_a_larger_cumulative_column():
    text = """Date,Oil Production (BBL),Oil Cumulative (BBL)
Jan 2019,3100,3100
Feb 2019,2800,5900
"""
    parsed = load_production(text)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(100)
    assert parsed.frame.iloc[1]["rate_bblpd"] == pytest.approx(100)
    assert parsed.frame.iloc[1]["oil_bbl_month"] == pytest.approx(2800)
    assert parsed.frame.iloc[1]["rate_bblpd"] != pytest.approx(5900 / 28)


def test_one_dated_day_keeps_the_supplied_daily_clock():
    parsed = load_production("days,Date,Oil (BBL)\n1,2019-01-15,3100\n")
    assert parsed.cadence == "daily"
    assert parsed.oil_basis == "daily volume"
    assert parsed.frame.iloc[0]["days"] == pytest.approx(1)
    assert parsed.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100)
    lone_month = load_production("Date,Oil (BBL)\nJan 2019,3100\n")
    assert lone_month.cadence == "monthly"
    assert lone_month.frame.iloc[0]["rate_bblpd"] == pytest.approx(3100 / 31)
    assert lone_month.frame.iloc[0]["days"] == pytest.approx(15.5)


def test_supplied_day_clock_keeps_its_spacing_after_a_leading_zero():
    parsed = load_production(
        "days,Date,BOPD\n15,2019-01-15,0\n50,2019-02-15,600\n85,2019-03-15,420\n"
    )
    # The zero month is left out. The day numbers the file supplied stay put.
    # Rewriting them to calendar midpoints would put March at day 43.5 and
    # pull that rate into a 45-day fit.
    assert parsed.frame["days"].tolist() == pytest.approx([50, 85])
    assert parsed.frame["rate_bblpd"].tolist() == pytest.approx([600, 420])
    assert list(parsed.frame["date"]) == ["2019-02-15", "2019-03-15"]


def test_default_window_includes_the_only_positive_rate():
    text = "days,BOPD\n15,0\n45,600\n"
    parsed = load_production(text)
    window = default_fit_window(parsed.last_day, parsed.frame["days"], parsed.frame["rate_bblpd"])
    assert window == 60
    case = compute_case(parsed, fit_window=window, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert case.ok
    assert case.n_points >= 1
    assert "No positive rates" not in case.reason


def _monthly(months: int) -> str:
    lines = ["Date,Oil (BBL)"]
    oils = (6200, 5600, 5000, 4400, 4000, 3600)
    names = ("Jan", "Feb", "Mar", "Apr", "May", "Jun")
    for index in range(months):
        lines.append(f"{names[index]} 2019,{oils[index]}")
    return "\n".join(lines) + "\n"


def test_monthly_files_default_to_the_window_their_months_cover():
    # Midpoints sit ~15 days before month-end. The window is the largest
    # standard one at or under N*30.4 days, and every month is inside it.
    expected = {2: 60, 3: 90, 6: 180}
    for months, window in expected.items():
        parsed = load_production(_monthly(months))
        assert parsed.n_months == months
        assert fit_window_for(parsed) == window
        assert float(parsed.frame["days"].max()) <= window


def test_smith_unit_keeps_the_last_month_in_the_fit():
    parsed = load_production(PDQ.read_bytes(), well=_smith_key())
    window = fit_window_for(parsed)
    assert parsed.n_rows == 4
    assert window == 180
    positive = parsed.frame.loc[parsed.frame["rate_bblpd"] > 0, "days"]
    assert float(positive.max()) <= window
    case = compute_case(parsed, fit_window=window, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert case.ok
    assert case.n_points == 3
    # Day 90 stops before April and keeps only the first two rates.
    short = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert short.n_points == 2


def test_first_year_decline_caption_stays_inside_0_to_100_percent():
    parsed = load_production(PDQ.read_bytes(), well=_smith_key())
    case = compute_case(
        parsed,
        fit_window=fit_window_for(parsed),
        play="wolfcamp",
        rate_col="rate_bblpd",
        economic_limit=50,
    )
    shown = parameter_text(case)
    assert "-91390%" not in shown
    assert "First-year decline -" not in shown

    case.first_year_decline = -913.9
    assert "First-year decline" not in parameter_text(case)
    case.first_year_decline = -0.13
    assert "First-year decline" not in parameter_text(case)
    case.first_year_decline = 1.5
    assert "First-year decline" not in parameter_text(case)
    case.first_year_decline = float("nan")
    assert "First-year decline" not in parameter_text(case)

    case.first_year_decline = 0.0
    assert "First-year decline 0%" in parameter_text(case)
    case.first_year_decline = 0.4
    assert "First-year decline 40%" in parameter_text(case)
    case.first_year_decline = 1.0
    assert "First-year decline 100%" in parameter_text(case)


def test_streamlit_picks_one_lease_and_shows_a_forecast():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    app.run()
    app.file_uploader[0].upload("rrc.csv", PDQ.read_bytes(), "text/csv").run()
    assert not app.exception
    box = next(item for item in app.selectbox if item.label == "Lease or well")
    assert len(box.options) == 2
    assert any("SMITH" in str(option) or "048291" in str(option) for option in box.options)
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    assert "Model EUR" in shown
    assert "P90" in shown and "P50" in shown and "P10" in shown
    assert "Arps EUR" in shown
    text = " ".join(block.value for block in list(app.caption) + list(app.markdown) + list(app.warning))
    assert "did not fit" not in text.lower()
    assert "withheld" not in text.lower()
    assert len(app.warning) == 0
    assert "SMITH UNIT" in text
    assert "divided by the days" not in text
    assert "first month with oil" not in text
    downloads = [button.label for button in app.download_button]
    assert "Download forecast CSV" in downloads
    assert "Download one-page PDF" in downloads
    jones = next(option for option in box.options if "JONES" in str(option) or "051002" in str(option))
    box.set_value(jones).run()
    assert not app.exception
    switched = " ".join(block.value for block in list(app.caption) + list(app.markdown))
    assert "JONES" in switched
    assert "SMITH UNIT" not in switched


def _assert_quiet(text: str) -> None:
    lowered = text.lower()
    assert "did not fit" not in lowered
    assert "withheld" not in lowered
    assert "not a fit" not in lowered
    assert "low confidence" not in lowered


def test_fixture_pages_show_the_band_without_fit_warnings():
    """Dated well and SMITH UNIT, Wolfcamp at 90 and 180 days.

    The page shows P10, P50, and P90. It does not say a fit failed.
    """
    import matplotlib.pyplot as plt
    from streamlit.testing.v1 import AppTest

    from ui.forecast import arps_text, chart_note, make_figure

    dated = load_production(DATED.read_bytes())
    smith = load_production(PDQ.read_bytes(), well=_smith_key())
    for parsed in (dated, smith):
        for window in (90, 180):
            case = compute_case(
                parsed,
                fit_window=window,
                play="wolfcamp",
                rate_col="rate_bblpd",
                economic_limit=50,
            )
            assert case.ok
            assert case.band is not None
            assert case.band.p90 <= case.band.p50 <= case.band.p10
            shown = " ".join(
                (
                    parameter_text(case),
                    scoreboard_line(case),
                    chart_note(case, "36 months", True),
                    arps_text(case),
                )
            )
            _assert_quiet(shown)
            fig = make_figure(case, log_scale=True, span="36 months")
            labels = [line.get_label() for line in fig.axes[0].lines]
            assert "P50" in labels
            assert any(coll.get_label() == "P90 to P10" for coll in fig.axes[0].collections)
            plt.close(fig)

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    app.run()

    def page_text() -> str:
        blocks = []
        for name in ("markdown", "caption", "warning", "error", "info"):
            blocks.extend(getattr(app, name, []))
        parts = [str(block.value) for block in blocks]
        parts.extend(f"{metric.label} {metric.value}" for metric in app.metric)
        return "\n".join(parts)

    def assert_page() -> None:
        assert not app.exception
        assert len(app.warning) == 0
        _assert_quiet(page_text())
        labels = [metric.label for metric in app.metric]
        assert labels[:4] == ["Model EUR", "P90", "P50", "P10"]

    app.file_uploader[0].upload("dated.csv", DATED.read_bytes(), "text/csv").run()
    assert app.selectbox(key="play").value == "wolfcamp"
    for window in (90, 180):
        app.selectbox(key="fit_window").set_value(window).run()
        assert app.selectbox(key="fit_window").value == window
        assert_page()

    app.file_uploader[0].upload("rrc.csv", PDQ.read_bytes(), "text/csv").run()
    assert "SMITH UNIT" in page_text()
    for window in (90, 180):
        app.selectbox(key="fit_window").set_value(window).run()
        assert app.selectbox(key="fit_window").value == window
        assert_page()
        assert "SMITH UNIT" in page_text()
