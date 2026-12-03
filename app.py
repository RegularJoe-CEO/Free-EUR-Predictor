"""Early-life oil EUR. The fit is EURPredictor.predict; this file only presents it."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from src.eur_predictor import EURPredictor
from ui.forecast import (
    SPAN_DAYS,
    ForecastCase,
    compute_case,
    make_figure,
    make_pdf,
    parameter_text,
    arps_text,
    band_detail,
    band_summary,
    short_history_text,
)
from ui.hindcast_band import (
    FIT_WINDOWS,
    PLAYS,
    default_fit_window,
    format_edge,
    format_number,
    format_volume,
    headline_180,
    markdown_36m,
    play_label,
)
from ui.parse_production import ProductionError, ParseResult, load_production

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "sample_well.csv"
BACKTEST_URL = "https://github.com/RegularJoe-CEO/Free-EUR-Predictor/blob/main/BACKTEST.md"
WINDOW_LABELS = {
    30: "30 days (1 month)",
    60: "60 days (2 months)",
    90: "90 days (3 months)",
    180: "180 days (6 months)",
}

st.set_page_config(page_title="Early-life oil EUR", layout="wide", initial_sidebar_state="expanded")
st.markdown(
    """
    <style>
      [data-testid="stMainBlockContainer"], .block-container {
        padding-top: 0.7rem;
        padding-bottom: 1rem;
        max-width: 1080px;
      }
      [data-testid="stToolbar"], footer, [data-testid="stDecoration"] { display: none; }
      header[data-testid="stHeader"] { background: transparent; }
      h1 { margin-bottom: 0.15rem; }
      .eyebrow {
        font-size: 0.72rem;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #1f1c18;
        font-weight: 600;
        margin: 0 0 0.1rem 0;
      }
      .side-label {
        font-size: 0.72rem;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        color: #1f1c18;
        font-weight: 600;
        margin: 0.7rem 0 0.2rem 0;
      }
      div[data-testid="stMetric"] {
        background: #faf9f6;
        border: 1px solid #d4cfc3;
        border-top: 3px solid #1e3a4c;
        padding: 0.35rem 0.7rem 0.25rem;
      }
      [data-testid="stCaptionContainer"],
      [data-testid="stCaptionContainer"] p,
      [data-testid="stCaptionContainer"] span,
      .stCaption,
      .stCaption p {
        color: #1f1c18 !important;
        font-size: 15px !important;
        line-height: 1.45 !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


def _source_controls():
    with st.sidebar:
        st.markdown('<p class="side-label">Well</p>', unsafe_allow_html=True)
        run_sample = st.button("Run sample well", type="primary", width="stretch", key="run_sample")
        uploaded = st.file_uploader(
            "Production CSV",
            type=["csv"],
            key="production_csv",
            help="Texas RRC lease production export, or a CSV with a date or days column and oil. Monthly or daily. Gas and water are optional.",
        )
        st.caption("Oil is required. Gas and water are kept when the columns are there, and water is not forecast.")
    if "source_bytes" not in st.session_state:
        st.session_state.source_bytes = None
        st.session_state.source_name = None
        st.session_state.source_identity = None
        st.session_state.upload_identity = None
    if uploaded is not None:
        raw = uploaded.getvalue()
        identity = f"upload:{uploaded.name}:{len(raw)}:{hashlib.sha1(raw[:4000]).hexdigest()}"
        if identity != st.session_state.upload_identity:
            st.session_state.upload_identity = identity
            st.session_state.source_identity = identity
            st.session_state.source_name = uploaded.name
            st.session_state.source_bytes = raw
    if run_sample:
        raw = SAMPLE_PATH.read_bytes()
        st.session_state.source_identity = "sample"
        st.session_state.source_name = SAMPLE_PATH.name
        st.session_state.source_bytes = raw


def _settings(parsed: ParseResult | None):
    with st.sidebar:
        st.markdown('<p class="side-label">Forecast</p>', unsafe_allow_html=True)
        if "play" not in st.session_state:
            st.session_state.play = "wolfcamp"
        play = st.selectbox(
            "Analogue play",
            options=[key for key, _label in PLAYS],
            format_func=play_label,
            key="play",
            help="Sets the play prior on the fit and which held-out hindcast row the band uses.",
        )
        if "fit_window" not in st.session_state:
            st.session_state.fit_window = 180
        if parsed is not None and st.session_state.get("window_for") != st.session_state.get("source_identity"):
            st.session_state.fit_window = default_fit_window(parsed.last_day)
            st.session_state.window_for = st.session_state.get("source_identity")
        fit_window = st.selectbox(
            "Fit window",
            options=list(FIT_WINDOWS),
            format_func=lambda days: WINDOW_LABELS[days],
            key="fit_window",
            help="Rates after this day are left out of the fit. The band uses the scoreboard row for this window.",
        )
        stream = "oil"
        if parsed is not None and "rate_mscfd" in parsed.frame.columns:
            gas = pd.to_numeric(parsed.frame["rate_mscfd"], errors="coerce")
            if gas.notna().any():
                if "stream" not in st.session_state:
                    st.session_state.stream = "oil"
                stream = st.selectbox(
                    "Stream",
                    options=["oil", "gas"],
                    format_func=lambda name: "Oil (bbl/d)" if name == "oil" else "Gas (Mscf/d)",
                    key="stream",
                )
        unit = "bbl/d" if stream == "oil" else "Mscf/d"
        if "econ_limit" not in st.session_state:
            st.session_state.econ_limit = float(EURPredictor.economic_limit_default)
        limit = st.number_input(
            f"Economic limit ({unit})",
            min_value=1.0,
            max_value=5000.0,
            step=1.0,
            key="econ_limit",
            help=(
                "The forecast stops when the rate falls below this. "
                f"The model default is {EURPredictor.economic_limit_default:.0f}."
            ),
        )
        st.markdown('<p class="side-label">Chart</p>', unsafe_allow_html=True)
        if "log_rate" not in st.session_state:
            st.session_state.log_rate = True
        if "chart_span" not in st.session_state:
            st.session_state.chart_span = "36 months"
        log_scale = st.checkbox("Log rate", key="log_rate")
        span = st.selectbox("Chart range", options=list(SPAN_DAYS), key="chart_span")
    return {
        "play": play,
        "fit_window": int(fit_window),
        "stream": stream,
        "limit": float(limit),
        "log_scale": bool(log_scale),
        "span": str(span),
    }


def _header(compact: bool):
    st.markdown('<p class="eyebrow">Free EUR Predictor</p>', unsafe_allow_html=True)
    st.title("Early-life oil EUR")
    if compact:
        st.markdown(
            "Modified Duong from the first 30 to 180 days. Bone Spring stays modified hyperbolic. "
            f"[BACKTEST.md]({BACKTEST_URL})."
        )
        return
    st.markdown(
        "Early-life oil EUR from the first 30 to 180 days. "
        "Two or more rates use modified Duong, with m from the play you select. "
        "Bone Spring stays modified hyperbolic. "
        "Hindcast on RRC Districts 08 and 8A and NDIC Bakken, 5-fold by well. "
        f"[BACKTEST.md]({BACKTEST_URL})."
    )
    st.caption(headline_180())
    st.caption(
        "Median absolute percent error on 36-month cumulative oil, read from the scoreboard. "
        "The 30-day column is one month, so it is the type-curve prior. "
        "Late-life EUR errors are wider than these."
    )
    st.markdown(markdown_36m())


def _empty():
    with st.container(border=True):
        st.markdown("**No well loaded**")
        st.markdown(
            "Upload a Texas RRC lease production CSV, or any CSV with a date (or a days column) and oil. "
            "Monthly volumes or daily rates. Gas and water columns are optional. "
            "The sample well is 90 days of daily oil, gas, and water."
        )
        st.markdown(
            "You get the model EUR, the modified Arps baseline on the same rates, "
            "and a P10/P90 band taken from the published hindcast errors for the play and fit window you pick. "
            "P50 is the model integral. It is not a reserves category."
        )


_source_controls()
_parsed: ParseResult | None = None
_error: str | None = None
if st.session_state.get("source_bytes"):
    try:
        _parsed = load_production(st.session_state.source_bytes)
    except ProductionError as exc:
        _error = str(exc)
    except FileNotFoundError:
        _error = f"{SAMPLE_PATH.name} is not in this install."
_settings_now = _settings(_parsed)
_header(compact=_parsed is not None and _error is None)

if _error:
    st.error(_error)
    _empty()
    st.stop()
if _parsed is None:
    _empty()
    st.stop()

_rate_col = "rate_bblpd" if _settings_now["stream"] == "oil" else "rate_mscfd"
_case: ForecastCase = compute_case(
    _parsed,
    fit_window=_settings_now["fit_window"],
    play=_settings_now["play"],
    rate_col=_rate_col,
    economic_limit=_settings_now["limit"],
)

_bits = [st.session_state.source_name or "upload", f"{_parsed.n_rows} {_parsed.cadence} rows"]
if _parsed.oil_basis == "rate":
    _bits.append("oil as a rate")
else:
    _bits.append("oil from monthly volume")
if "rate_bwpd" in _parsed.frame.columns:
    _bits.append("water loaded, not forecast")
st.caption(" | ".join(_bits))
for _note in _parsed.notes:
    st.caption(_note)

if not _case.ok:
    st.error(_case.reason)
    st.stop()

if _case.method == "type_curve_prior":
    st.warning(_case.reason)
_short = short_history_text(_case)
if _short:
    st.warning(_short)

if _case.is_oil and _case.band is not None:
    _p90, _p50, _p10 = st.columns(3)
    _p90.metric(
        f"P90 low ({_case.unit})",
        format_edge(_case.band.p90, capped_low=_case.band.p90_capped),
        help="Low case from the 90th percentile of signed hindcast error, capped at one fifth of P50.",
        border=True,
    )
    _p50.metric(
        f"P50 ({_case.unit})",
        format_number(_case.band.p50),
        help="Bias-corrected median outcome: model EUR / (1 + median signed error / 100).",
        border=True,
    )
    _p10.metric(
        f"P10 high ({_case.unit})",
        format_edge(_case.band.p10, capped_high=_case.band.p10_capped),
        help="High case from the 10th percentile of signed hindcast error. Wider than 5 times P50 is shown as above that cap.",
        border=True,
    )
    st.caption(f"Model EUR {format_volume(_case.eur_thousands, _case.unit)}, before the hindcast bias correction.")
else:
    st.metric(f"EUR ({_case.unit})", format_number(_case.eur_thousands), border=True)

_log_scale = _settings_now["log_scale"]
_span = _settings_now["span"]
_figure = make_figure(_case, log_scale=_log_scale, span=_span)
st.pyplot(_figure, clear_figure=True, width="stretch")
_chart_note = (
    "Inside the fit window the chart shows the actual rates only. "
    "Forecast lines start at the dashed line, where that window ends."
)
if _log_scale:
    _chart_note += " Zero rates are omitted on the log scale."
if _span != "Economic limit" and _case.life_days is not None:
    _chart_note += (
        f" Chart shows {_span}. EUR is the integral out to "
        f"{_case.life_days / 365.25:.1f} years."
    )
st.caption(_chart_note)
st.caption(parameter_text(_case))
st.caption(arps_text(_case))
st.caption(band_summary(_case))

_csv_col, _pdf_col = st.columns(2)
with _csv_col:
    st.download_button(
        "Download forecast CSV",
        data=_case.export_csv,
        file_name="eur_forecast.csv",
        mime="text/csv",
        width="stretch",
    )
with _pdf_col:
    st.download_button(
        "Download one-page PDF",
        data=make_pdf(_case, st.session_state.source_name or "well"),
        file_name="eur_summary.pdf",
        mime="application/pdf",
        width="stretch",
    )

with st.expander("How P10 and P90 are calculated"):
    st.markdown(band_detail(_case))
    st.markdown(f"[BACKTEST.md]({BACKTEST_URL})")

with st.expander("Parsed production"):
    _preview = _parsed.frame.rename(
        columns={
            "rate_bblpd": "oil_bbl_d",
            "rate_mscfd": "gas_mscf_d",
            "rate_bwpd": "water_bbl_d",
        }
    )
    st.dataframe(_preview.head(24), width="stretch", hide_index=True)
    if len(_preview) > 24:
        st.caption(f"First 24 of {len(_preview)} rows.")

st.caption(
    "A decline-curve estimate from the rates in the file. "
    "No pressure, no well model, no reserves category."
)
