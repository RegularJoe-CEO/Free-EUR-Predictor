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
    assert case.band.target_label == "36-month cumulative oil"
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
    case = compute_case(parsed, fit_window=180, play="bone_spring", rate_col="rate_bblpd", economic_limit=50)
    assert case.ok
    assert case.method == "modified_duong"
    assert case.q1 is not None and case.m is not None
    assert case.qi == pytest.approx(case.q1)
    shown = parameter_text(case)
    assert shown.startswith("q1 ")
    short = compute_case(
        load_production("days,rate_bblpd\n30,800\n60,500\n"),
        fit_window=60,
        play="bone_spring",
        rate_col="rate_bblpd",
        economic_limit=50,
    )
    assert short.method == "modified_hyperbolic"
    assert parameter_text(short).startswith("qi ")


def test_gas_has_no_oil_band():
    parsed = load_production((ROOT / "sample_well.csv").read_bytes())
    case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_mscfd", economic_limit=50)
    assert case.ok
    assert case.is_oil is False
    assert case.band is None
    assert case.unit == "MMscf"
    assert "rate_p10" not in case.export_csv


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
    assert "divided by the days" in captions


def test_forecast_lines_start_where_the_fit_window_ends():
    import matplotlib.pyplot as plt

    from ui.forecast import MONTH_DAYS, make_figure

    case = _sample_case()
    fig = make_figure(case, log_scale=True, span="36 months")
    ax = fig.axes[0]
    start = case.fit_window / MONTH_DAYS
    for line in ax.lines:
        label = line.get_label()
        if label.startswith("_"):
            continue
        xs = line.get_xdata()
        if len(xs) == 0:
            continue
        if len(xs) <= 2 and abs(float(min(xs)) - start) < 0.05 and abs(float(max(xs)) - start) < 0.05:
            continue
        assert float(min(xs)) >= start - 0.02, label
    bands = [coll for coll in ax.collections if coll.get_label() == "P10 to P90"]
    assert bands
    assert float(bands[0].get_paths()[0].vertices[:, 0].min()) >= start - 0.02
    actuals = [coll for coll in ax.collections if coll.get_label() == "Actuals"]
    assert actuals
    assert float(actuals[0].get_offsets()[:, 0].min()) < start
    plt.close(fig)


def test_displayed_p50_is_not_the_raw_model_eur():
    case = _sample_case()
    assert format_volume(case.eur_thousands) != format_volume(case.band.p50)
    assert case.band.raw_forecast == pytest.approx(case.eur_thousands)
