"""The app forecast path on the sample well, and the copy it shows."""

import re
from pathlib import Path

import pandas as pd
import pytest

from src.eur_predictor import EURPredictor
from ui.forecast import compute_case, make_pdf, parameter_text
from ui.hindcast_band import display_band, format_volume
from ui.parse_production import load_production

ROOT = Path(__file__).resolve().parents[1]


def _sample_case(window=90, play="wolfcamp"):
    parsed = load_production((ROOT / "sample_well.csv").read_bytes())
    return compute_case(
        parsed,
        fit_window=window,
        play=play,
        rate_col="rate_bblpd",
        economic_limit=50,
    )


def test_sample_well_matches_predict_and_the_scoreboard_band():
    case = _sample_case()
    direct = EURPredictor(economic_limit=50).predict(
        pd.read_csv(ROOT / "sample_well.csv"), early_days=90, rate_col="rate_bblpd", play="wolfcamp"
    )
    assert case.ok
    assert case.method == "modified_duong"
    assert case.n_points == 90
    assert case.eur_thousands == pytest.approx(direct["eur_thousands"])
    assert case.q1 == pytest.approx(direct["q1"])
    assert case.a == pytest.approx(direct["a"])
    assert case.m == pytest.approx(direct["m"])
    shown = parameter_text(case)
    assert shown.startswith("q1 ")
    assert "qi " not in shown
    expected = display_band(direct["eur_thousands"], "wolfcamp", 90)
    assert case.band.p50 == pytest.approx(expected.p50)
    assert case.band.p90 <= case.band.p50 <= case.band.p10
    assert case.band.target_label == "late-life EUR"
    assert case.arps.ok
    assert case.arps.matches_model is False
    assert "rate_p50" in case.export_csv
    assert "rate_p10" in case.export_csv
    assert "rate_p90" in case.export_csv
    assert "rate_modified_arps" in case.export_csv
    pdf = make_pdf(case, "sample_well.csv")
    assert pdf.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page(?!s)", pdf)) == 1
    assert b"2,850" not in pdf
    assert "bias-corrected" in _summary(case)


def _summary(case):
    from ui.forecast import band_summary

    return band_summary(case)


def test_one_rate_is_a_prior_and_arps_is_not_drawn():
    parsed = load_production("Date,Oil (BBL)\nJan 2015,6200\n")
    case = compute_case(parsed, fit_window=30, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert case.ok
    assert case.method == "type_curve_prior"
    assert case.n_points == 1
    assert case.arps.ok is False
    assert case.band is not None
    assert case.band.p90 <= case.band.p50 <= case.band.p10


def test_bone_spring_180_day_uses_duong_names():
    parsed = load_production("days,rate_bblpd\n30,800\n60,500\n90,350\n120,280\n")
    prior = {
        "multi": "legacy",
        "m": 1.35,
        "a_prior": 4.0,
        "k": 8.0,
        "b_one": 1.2,
        "de_one": 0.70,
        "hyperbolic_60": True,
        "duong_180": {"m": 1.15, "a_prior": 1.0, "k": 8.0},
    }
    case = compute_case(
        parsed, fit_window=180, play="bone_spring", rate_col="rate_bblpd",
        economic_limit=50, priors=prior,
    )
    assert case.ok
    assert case.method == "modified_duong"
    assert case.q1 is not None and case.m is not None
    assert case.qi == pytest.approx(case.q1)
    shown = parameter_text(case)
    assert shown.startswith("q1 ")
    blended = compute_case(
        parsed, fit_window=180, play="bone_spring", rate_col="rate_bblpd",
        economic_limit=50, priors={**prior, "blend_180": {"weight": 0.4}},
    )
    assert blended.method == "duong_blend"
    assert parameter_text(blended).startswith("q1 ")
    assert "Unconstrained share 40%" in parameter_text(blended)
    # A declining Bone Spring pair stays on the hyperbolic. The 60-day flow
    # blend is not shipped for this cell. A rising pair uses the type curve.
    short = compute_case(
        load_production("days,rate_bblpd\n30,800\n60,500\n"),
        fit_window=60,
        play="bone_spring",
        rate_col="rate_bblpd",
        economic_limit=50,
        priors=prior,
    )
    assert short.method == "modified_hyperbolic"
    rising = compute_case(
        load_production("days,rate_bblpd\n30,200\n60,800\n"),
        fit_window=60,
        play="bone_spring",
        rate_col="rate_bblpd",
        economic_limit=50,
        priors={**prior, "peak_60": {"b": 1.0, "de": 0.9}},
    )
    assert rising.method == "peak_type_curve"
    assert parameter_text(rising).startswith("qi ")
    plain = compute_case(
        load_production("days,rate_bblpd\n30,800\n60,500\n"),
        fit_window=60,
        play="midland",
        rate_col="rate_bblpd",
        economic_limit=50,
        priors=prior,
    )
    assert plain.method == "modified_hyperbolic"
    assert parameter_text(plain).startswith("qi ")
    anchored = compute_case(
        load_production("days,rate_bblpd\n30,800\n60,500\n"),
        fit_window=60,
        play="midland",
        rate_col="rate_bblpd",
        economic_limit=50,
        priors={**prior, "blend_60": {"weight": 0.5}, "one_anchor": {"q_med": 200.0, "s": 1.0, "w": 0.0}},
    )
    assert anchored.method == "anchor_blend"
    assert parameter_text(anchored).startswith("60-day blend")


def test_gas_band_comes_from_the_gas_scoreboard():
    from ui.hindcast_band import error_row

    parsed = load_production((ROOT / "sample_well.csv").read_bytes())
    case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_mscfd", economic_limit=50)
    oil = error_row("wolfcamp", 90, "36m")
    gas = error_row("wolfcamp", 90, "36m", stream="gas")
    assert case.ok
    assert case.is_oil is False
    assert case.unit == "MMscf"
    assert case.band is not None
    assert case.band.row.n_wells == gas.n_wells == 238
    assert gas.median_abs_pct != oil.median_abs_pct
    assert "rate_p10" in case.export_csv
    assert "eur_p50_mmscf" in case.export_csv
    water = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bwpd", economic_limit=50)
    assert water.band is None
    assert water.unit == "Mbbl"
    bakken = compute_case(parsed, fit_window=90, play="middle_bakken", rate_col="rate_bwpd", economic_limit=50)
    assert bakken.band is not None
    assert bakken.band.row.n_wells == 120


def test_ui_copy_has_no_em_dash():
    files = [ROOT / "app.py", ROOT / "README.md", * (ROOT / "ui").rglob("*.py")]
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "\u2014" not in text, path.name
        assert "\u2013" not in text, path.name


def test_streamlit_upload_runs_a_monthly_lease():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    app.run()
    assert not app.exception
    csv = b"Date,Oil (BBL)\nJan 2015,3100\nFeb 2015,2800\nMar 2015,2500\n"
    app.file_uploader[0].upload("lease.csv", csv, "text/csv").run()
    assert not app.exception
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    assert "MBO" in shown
    captions = " ".join(caption.value for caption in app.caption)
    assert "divided by the days" not in captions
    assert len(app.warning) == 0


def _assert_forecast_panel(ax, start: float, *, expect_fit: bool) -> None:
    saw_fit = False
    for line in ax.lines:
        label = line.get_label()
        if label.startswith("_"):
            continue
        xs = line.get_xdata()
        if len(xs) == 0:
            continue
        if len(xs) <= 2 and abs(float(min(xs)) - start) < 0.05 and abs(float(max(xs)) - start) < 0.05:
            continue
        if label == "Model fit":
            saw_fit = True
            assert float(min(xs)) < start - 0.5, label
            assert abs(float(max(xs)) - start) < 0.05, label
            continue
        assert float(min(xs)) >= start - 0.02, label
    assert saw_fit is expect_fit
    bands = [coll for coll in ax.collections if coll.get_label() == "P90 to P10"]
    assert bands
    assert float(bands[0].get_paths()[0].vertices[:, 0].min()) >= start - 0.02
    actuals = [coll for coll in ax.collections if coll.get_label() == "Actuals"]
    assert actuals
    assert float(actuals[0].get_offsets()[:, 0].min()) < start
    assert any(label == "P50" for label in (line.get_label() for line in ax.lines))
    assert any("Arps" in line.get_label() and line.get_linestyle() == "--" for line in ax.lines)
    assert any(line.get_label() == "_end_of_fit" for line in ax.lines)


def test_forecast_lines_start_where_the_fit_window_ends():
    import matplotlib.pyplot as plt

    from ui.forecast import MONTH_DAYS, make_figure

    case = _sample_case()
    fig = make_figure(case, log_scale=True, span="36 months")
    start = case.fit_window / MONTH_DAYS
    assert len(fig.axes) == 2
    rate, cumulative = fig.axes
    _assert_forecast_panel(rate, start, expect_fit=True)
    _assert_forecast_panel(cumulative, start, expect_fit=False)
    fit = next(line for line in rate.lines if line.get_label() == "Model fit")
    p50 = next(line for line in rate.lines if line.get_label() == "P50")
    assert float(fit.get_ydata()[-1]) == pytest.approx(float(p50.get_ydata()[0]), rel=0.01)
    assert rate.yaxis.label.get_text() == "Oil rate (BOPD)"
    assert rate.yaxis.label.get_size() >= 14
    assert cumulative.yaxis.label.get_text() == "Cumulative oil (MBO)"
    assert cumulative.yaxis.label.get_size() >= 14
    assert cumulative.xaxis.label.get_size() >= 14
    plt.close(fig)


def test_band_ties_to_the_fit_and_keeps_the_displayed_eur():
    import matplotlib.pyplot as plt
    import numpy as np

    from ui.forecast import make_figure, tied_band

    case = _sample_case()
    tied = tied_band(case)
    assert tied is not None
    model_end = float(np.interp(case.fit_window, case.forecast_days, case.forecast_rate))
    produced = np.cumsum(case.history_rate)
    at_end = case.history_days <= case.fit_window
    actual = float(produced[at_end][-1])
    assert tied["p90"].rate[0] == pytest.approx(tied["p10"].rate[0])
    for name, eur in (("p90", case.band.p90), ("p50", case.band.p50), ("p10", case.band.p10)):
        curve = tied[name]
        assert curve.days[0] == pytest.approx(case.fit_window)
        assert curve.rate[0] == pytest.approx(model_end, rel=0.01)
        assert curve.cumulative[0] == pytest.approx(actual, rel=0.01)
        rest = float(np.sum(np.diff(curve.days) * (curve.rate[:-1] + curve.rate[1:]) / 2.0))
        assert (curve.cumulative[0] + rest) / 1000.0 == pytest.approx(eur, rel=0.01)

    fig = make_figure(case, log_scale=True, span="36 months")
    rate_line = next(line for line in fig.axes[0].lines if line.get_label() == "P50")
    cum_line = next(line for line in fig.axes[1].lines if line.get_label() == "P50")
    assert float(rate_line.get_ydata()[0]) == pytest.approx(model_end, rel=0.01)
    assert float(cum_line.get_ydata()[0]) == pytest.approx(actual / 1000.0, rel=0.01)
    plt.close(fig)


def test_monthly_cumulative_uses_reported_volumes_not_midpoint_gaps():
    parsed = load_production("Date,Oil (BBL)\nJan 2015,3100\nFeb 2015,2800\nMar 2015,2500\n")
    case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert case.history_volume.sum() == pytest.approx(8400)
    skipped = load_production("Date,Oil (BBL)\nJan 2015,3100\nMar 2015,2500\n")
    skipped_case = compute_case(
        skipped, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50
    )
    assert skipped_case.history_volume.sum() == pytest.approx(5600)


def test_monthly_rate_uses_the_calendar_month():
    parsed = load_production("Date,Oil (bbl/d)\nJan 2015,100\nFeb 2015,100\n")
    case = compute_case(parsed, fit_window=60, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    assert case.history_volume.sum() == pytest.approx(100 * 31 + 100 * 28)


def test_cumulative_axis_includes_an_arps_line_above_the_band():
    import matplotlib.pyplot as plt
    import numpy as np

    from ui.forecast import make_figure

    case = _sample_case()
    case.arps.rate = np.full(case.arps.rate.shape, 8000.0)
    fig = make_figure(case, log_scale=False, span="36 months")
    for ax in fig.axes:
        arps = next(line for line in ax.lines if "Arps" in line.get_label())
        assert ax.get_ylim()[1] >= float(np.nanmax(arps.get_ydata()))
    plt.close(fig)


def _app_text(app) -> str:
    parts = [str(block.value) for block in list(app.markdown) + list(app.caption) + list(app.warning)]
    parts.extend(frame.value.to_csv(index=False) for frame in app.dataframe)
    return "\n".join(parts)


def test_streamlit_sample_well_runs_from_the_main_page():
    from streamlit.testing.v1 import AppTest

    from ui.forecast import scoreboard_line

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    app.run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Forecast", "Accuracy", "How it works"]
    assert any(button.label == "Try the sample well" and button.key == "try_sample" for button in app.button)
    assert not any(getattr(button, "key", None) == "try_sample" for button in app.sidebar.button)
    assert len(app.file_uploader) == 1
    assert app.file_uploader[0].label == "Upload production CSV (Texas RRC or daily/monthly oil)"
    assert len(app.sidebar.file_uploader) == 0
    assert "Analogue play" in [box.label for box in app.selectbox]
    assert "Fit window" in [box.label for box in app.selectbox]
    assert "Analogue play" not in [box.label for box in app.sidebar.selectbox]
    assert "Chart range" in [box.label for box in app.selectbox]
    assert "Chart range" not in [box.label for box in app.sidebar.selectbox]
    text = _app_text(app)
    from ui.accuracy import proof_sentence

    assert "Forecast the decline before the decline is established." in text
    assert "using as little as 30 days of production history" in text
    assert "Predictor error at 90 days" in text
    assert "Modified Arps error at 90 days" in text
    assert proof_sentence()[:-1] in text
    assert "PHDwin" in text and "ARIES" in text
    assert "better than" not in text.lower()
    assert "Historical demonstration well" in text
    assert any(metric.label == "P50" for metric in app.metric)
    assert "fix is in progress" not in text.lower()
    assert "about 60% low" not in text.lower()
    assert text.lower().count("github.com") == 3
    assert "Source code and full backtest on GitHub" in text
    assert 'target="_blank"' in text
    assert "Three Forks" in text
    assert "SCOOP/STACK" in text
    assert "15.7%" in text
    assert "BACKTEST.md" in text
    assert "behind" not in text.lower()
    assert "Modified Arps" in text
    assert "Duong" in text

    app.button(key="try_sample").click().run()
    assert not app.exception
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    assert "Model EUR" in shown
    assert "P90" in shown
    assert "P50" in shown
    assert "P10" in shown
    assert "Arps EUR" in shown
    assert "MBO" in shown
    text = _app_text(app)
    assert "sample_well.csv" in text
    assert "P50 is the model EUR bias-corrected from the scoreboard." in text
    assert "ramps in over 12 months" in text
    assert "870" in text
    assert "1,172" in text
    assert "fit to the whole window" in text
    assert "not pinned" not in text.lower()
    assert "fix is in progress" not in text.lower()
    assert text.lower().count("github.com") == 3
    assert scoreboard_line(_sample_case()) in text
    from ui.accuracy import arps_comparison_line

    sample_line = arps_comparison_line("wolfcamp", 90, "oil")
    assert sample_line in text
    assert "29.7%" in sample_line and "68.0%" in sample_line
    downloads = [button.label for button in app.download_button]
    assert "Download forecast CSV" in downloads
    assert "Download one-page PDF" in downloads


def test_streamlit_gas_stream_shows_the_measured_band():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    app.run()
    app.button(key="try_sample").click().run()
    stream = next(box for box in app.selectbox if box.label == "Stream")
    assert stream.options == ["Oil (BOPD)", "Gas (Mscf/d)"]
    stream.set_value("gas").run()
    assert not app.exception
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    assert "MMscf" in shown
    assert "P90" in shown and "P50" in shown and "P10" in shown
    text = _app_text(app)
    assert "238 wells" in text
    assert "3,966 Mscf/d" in text
    assert "5,613 Mscf/d" in text
    assert "cumulative gas (MMscf)" in text
    assert "949 BOPD" not in text
    assert "cumulative oil (MBO)" not in text
    app.selectbox(key="play").set_value("middle_bakken").run()
    water = next(box for box in app.selectbox if box.label == "Stream")
    assert water.options == ["Oil (BOPD)", "Gas (Mscf/d)", "Water (BWPD)"]
    water.set_value("water").run()
    assert not app.exception
    shown = " ".join(f"{metric.label} {metric.value}" for metric in app.metric)
    assert "Mbbl" in shown
    water_text = _app_text(app)
    assert "120 wells" in water_text
    assert "bbl/d" in water_text
    assert "cumulative water (Mbbl)" in water_text
    assert "949 BOPD" not in water_text
    assert "cumulative oil (MBO)" not in water_text
    app.selectbox(key="play").set_value("dj_basin").run()
    app.selectbox(key="fit_window").set_value(60).run()
    dj = next(box for box in app.selectbox if box.label == "Stream")
    assert "Water (BWPD)" in dj.options
    dj.set_value("water").run()
    assert not app.exception
    shown_water = _app_text(app)
    assert "this model misses 36-month water by a median 44.8%" in shown_water
    assert "modified Arps misses by 63.5%" in shown_water
    assert "behind" not in shown_water.lower()
    assert "warning" not in shown_water.lower()
    assert "caveat" not in shown_water.lower()


def test_scoreboard_line_names_the_band_row():
    from ui.forecast import scoreboard_line
    from ui.hindcast_band import format_pct

    case = _sample_case()
    text = scoreboard_line(case)
    assert "Wolfcamp" in text
    assert "90-day window" in text
    assert f"{case.band.row.n_wells} wells" in text
    assert format_pct(case.band.row.median_abs_pct) in text
    assert case.band.target_label in text


def test_csv_and_pdf_use_the_eur_shown_on_the_page():
    import io

    from ui.forecast import displayed_eur, forecast_csv, model_version, scoreboard_line
    from ui.hindcast_band import format_number, format_pct

    case = _sample_case()
    eur = displayed_eur(case)
    assert format_number(eur["model"]) == "508.9"
    assert format_number(eur["p90"]) == "312.2"
    assert format_number(eur["p50"]) == "593.5"
    assert format_number(eur["p10"]) == "1,415.4"
    assert format_number(eur["arps"]) == "1,307.8"
    assert format_pct(case.band.row.median_abs_pct) == "36.5%"
    assert "36.5%" in scoreboard_line(case)
    text = forecast_csv(case, "sample_well.csv")
    header = {}
    for line in text.splitlines():
        if not line.startswith("# "):
            break
        key, value = line[2:].split(",", 1)
        header[key] = value
    assert header["well_name"] == "sample_well.csv"
    assert header["play"] == "Wolfcamp"
    assert header["fit_window_days"] == "90"
    assert float(header["eur_model_mbo"]) == pytest.approx(eur["model"])
    assert float(header["eur_p90_mbo"]) == pytest.approx(eur["p90"])
    assert float(header["eur_p50_mbo"]) == pytest.approx(eur["p50"])
    assert float(header["eur_p10_mbo"]) == pytest.approx(eur["p10"])
    assert float(header["arps_eur_mbo"]) == pytest.approx(eur["arps"])
    assert format_number(float(header["eur_p50_mbo"])) == format_number(eur["p50"])
    assert header["model_version"] == model_version()
    table = pd.read_csv(io.StringIO(text), comment="#")
    assert list(table.columns) == [
        "month",
        "date",
        "actual_oil_rate_bbl_d",
        "actual_oil_cum_bbl",
        "rate_p90",
        "cum_p90_bbl",
        "rate_p50",
        "cum_p50_bbl",
        "rate_p10",
        "cum_p10_bbl",
        "rate_modified_arps",
        "cum_modified_arps_bbl",
    ]
    assert table.loc[0, "actual_oil_cum_bbl"] == pytest.approx(52112.0, abs=0.2)
    assert table.loc[table["month"] == 4, "actual_oil_cum_bbl"].isna().all()
    assert table["cum_p90_bbl"].iloc[-1] / 1000.0 == pytest.approx(eur["p90"], rel=0.01)
    assert table["cum_p50_bbl"].iloc[-1] / 1000.0 == pytest.approx(eur["p50"], rel=0.01)
    assert table["cum_p10_bbl"].iloc[-1] / 1000.0 == pytest.approx(eur["p10"], rel=0.01)
    pdf = make_pdf(case, "sample_well.csv")
    assert len(pdf) > 1000
    assert pdf.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page(?!s)", pdf)) == 1


def test_monthly_csv_keeps_reported_oil_volumes():
    import io

    from ui.forecast import forecast_csv

    parsed = load_production("Date,Oil (BBL)\nJan 2015,3100\nFeb 2015,2800\nMar 2015,2500\n")
    case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    table = pd.read_csv(io.StringIO(forecast_csv(case, "lease.csv")), comment="#")
    assert list(table["date"].head(3)) == ["2015-01", "2015-02", "2015-03"]
    assert table.loc[0, "actual_oil_cum_bbl"] == pytest.approx(3100)
    assert table.loc[1, "actual_oil_cum_bbl"] == pytest.approx(5900)
    assert table.loc[2, "actual_oil_cum_bbl"] == pytest.approx(8400)
    assert pd.isna(table.loc[3, "actual_oil_cum_bbl"])


def test_dated_months_follow_the_calendar():
    import io

    from ui.forecast import forecast_csv

    rates = load_production("Date,Oil (bbl/d)\nJan 2015,100\nFeb 2015,100\nMar 2015,100\n")
    case = compute_case(rates, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
    table = pd.read_csv(io.StringIO(forecast_csv(case, "rates.csv")), comment="#")
    assert list(table["date"].head(3)) == ["2015-01", "2015-02", "2015-03"]
    assert table.loc[0, "actual_oil_cum_bbl"] == pytest.approx(3100)
    assert table.loc[1, "actual_oil_cum_bbl"] == pytest.approx(5900)
    assert table.loc[2, "actual_oil_cum_bbl"] == pytest.approx(9000)

    daily_rows = "\n".join(
        f"{stamp.strftime('%Y-%m-%d')},100" for stamp in pd.date_range("2015-01-15", periods=40, freq="D")
    )
    daily = load_production("Date,Oil (bbl/d)\n" + daily_rows)
    exported = pd.read_csv(
        io.StringIO(
            forecast_csv(
                compute_case(daily, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50),
                "daily.csv",
            )
        ),
        comment="#",
    )
    assert exported.loc[0, "date"] == "2015-01"
    assert exported.loc[0, "actual_oil_cum_bbl"] == pytest.approx(1700)
    assert exported.loc[1, "date"] == "2015-02"
    assert exported.loc[1, "actual_oil_cum_bbl"] == pytest.approx(4000)


def test_chart_note_uses_the_selected_stream():
    from ui.forecast import chart_note, endpoint_rates

    parsed = load_production((ROOT / "sample_well.csv").read_bytes())
    gas = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_mscfd", economic_limit=50)
    note = chart_note(gas, "36 months", True)
    model, actual = endpoint_rates(gas)
    assert f"{model:,.0f} Mscf/d" in note
    assert f"{actual:,.0f} Mscf/d" in note
    assert "cumulative gas (MMscf)" in note
    assert "949" not in note
    assert "1,172" not in note
    assert "BOPD" not in note
    assert "cumulative oil" not in note

    water = compute_case(
        parsed, fit_window=90, play="middle_bakken", rate_col="rate_bwpd", economic_limit=50
    )
    note = chart_note(water, "36 months", True)
    model, actual = endpoint_rates(water)
    assert f"{model:,.0f} bbl/d" in note
    assert f"{actual:,.0f} bbl/d" in note
    assert "cumulative water (Mbbl)" in note
    assert "BOPD" not in note
    assert "cumulative oil" not in note
    assert "Mscf" not in note


def test_chart_note_states_the_sample_well_gap():
    from ui.forecast import chart_note, endpoint_rates

    case = _sample_case()
    model, actual = endpoint_rates(case)
    assert model == pytest.approx(870, abs=1)
    assert actual == pytest.approx(1172, abs=1)
    assert model < actual
    note = chart_note(case, "36 months", True)
    assert "870" in note
    assert "1,172" in note
    assert "fit to the whole window" in note
    assert "not pinned" not in note.lower()
    assert "ramps in over 12 months" in note
    assert "fix" not in note.lower()


def test_fit_line_stops_when_the_forecast_ends_before_the_window():
    import matplotlib.pyplot as plt

    from ui.forecast import MONTH_DAYS, chart_note, endpoint_rates, make_figure

    case = _sample_case()
    case.band = None
    case.is_oil = False
    case.unit = "MMscf"
    keep = case.forecast_days <= 40
    case.forecast_days = case.forecast_days[keep]
    case.forecast_rate = case.forecast_rate[keep]
    last_rate = f"{float(case.forecast_rate[-1]):,.0f}"
    model, actual = endpoint_rates(case)
    assert model is None
    assert actual == pytest.approx(1172, abs=1)
    note = chart_note(case, "36 months", True)
    assert "Points are the measured rates." in note
    assert "stops on day" not in note
    assert "no model rate" not in note
    assert "did not fit" not in note.lower()
    assert last_rate not in note
    fig = make_figure(case, log_scale=True, span="36 months")
    fit = next(line for line in fig.axes[0].lines if line.get_label() == "Model fit")
    assert float(max(fit.get_xdata())) == pytest.approx(40 / MONTH_DAYS, abs=0.02)
    assert float(max(fit.get_xdata())) < case.fit_window / MONTH_DAYS - 1
    plt.close(fig)


def test_displayed_p50_is_not_the_raw_model_eur():
    case = _sample_case()
    assert format_volume(case.eur_thousands) != format_volume(case.band.p50)
    assert case.band.raw_forecast == pytest.approx(case.eur_thousands)

def test_spreadsheet_paste_replaces_demo():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    app.text_area(key="paste_production").set_value("Date\tOil (BBL)\nJan 2025\t31000\nFeb 2025\t24000\nMar 2025\t18000")
    app.button(key="analyze_paste").click().run()
    assert not app.exception
    assert "pasted_production.csv" in _app_text(app)

def test_bad_file_has_only_clean_error(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("EUR_ENABLE_MATURE_PREVIEW", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    app.file_uploader[0].upload("bad.csv", b"SECRET_DIAGNOSTIC,other\nabc,def\n", "text/csv").run()
    assert not app.exception
    assert not app.warning
    assert [e.value for e in app.error] == ["This file could not be read."]
    assert "SECRET_DIAGNOSTIC" not in _app_text(app)
    assert "Mature well (preview)" not in [tab.label for tab in app.tabs]


def test_mature_preview_requires_explicit_flag(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("EUR_ENABLE_MATURE_PREVIEW", "1")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert not app.exception
    assert "Mature well (preview)" in [tab.label for tab in app.tabs]
