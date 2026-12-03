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
    arps_text,
    band_detail,
    compute_case,
    displayed_eur,
    forecast_csv,
    make_figure,
    make_pdf,
    parameter_text,
    scoreboard_line,
    short_history_text,
)
from ui.hindcast_band import (
    FIT_WINDOWS,
    PLAYS,
    default_fit_window,
    format_edge,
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
        padding-top: 1rem;
        padding-bottom: 7rem;
        max-width: 1120px;
      }
      [data-testid="stToolbar"], footer, [data-testid="stDecoration"] { display: none; }
      header[data-testid="stHeader"] { background: transparent; }
      h1 { margin-bottom: 0.2rem; }
      .eyebrow {
        font-size: 0.8rem;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #1f1c18;
        font-weight: 650;
        margin: 0 0 0.15rem 0;
      }
      .side-label {
        font-size: 0.82rem;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        color: #1f1c18;
        font-weight: 650;
        margin: 0.85rem 0 0.25rem 0;
      }
      [data-testid="stWidgetLabel"] p {
        font-size: 1.02rem !important;
        color: #1f1c18 !important;
      }
      [data-testid="stMain"] [data-testid="stMarkdownContainer"] p {
        font-size: 18px;
        line-height: 1.45;
        color: #1f1c18;
      }
      button [data-testid="stMarkdownContainer"] p {
        color: inherit !important;
        font-size: 1rem !important;
        line-height: 1.2 !important;
      }
      [data-testid="stCaptionContainer"] p {
        color: #1f1c18 !important;
        font-size: 17px !important;
        line-height: 1.45 !important;
      }
      div[data-testid="stMetric"] {
        background: transparent;
        border: none;
        padding: 0.15rem 0.15rem 0.05rem 0;
      }
      [data-testid="stMetricLabel"] p,
      [data-testid="stMetricLabel"] {
        font-size: 1rem !important;
        font-weight: 650 !important;
        color: #1f1c18 !important;
      }
      [data-testid="stMetricValue"] {
        font-size: 1.45rem !important;
        line-height: 1.2 !important;
        color: #1e3a4c !important;
      }
      [data-testid="stImageContainer"] { margin: 0.35rem 0 0.15rem 0; }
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
                    format_func=lambda name: "Oil (BOPD)" if name == "oil" else "Gas (Mscf/d)",
                    key="stream",
                )
        unit = "BOPD" if stream == "oil" else "Mscf/d"
        limit = st.number_input(
            f"Economic limit ({unit})",
            min_value=1.0,
            max_value=5000.0,
            value=float(EURPredictor.economic_limit_default),
            step=1.0,
            key="econ_limit",
            help=(
                "The forecast stops when the rate falls below this. "
                f"The model default is {EURPredictor.economic_limit_default:.0f}."
            ),
        )
        st.markdown('<p class="side-label">Chart</p>', unsafe_allow_html=True)
        if "chart_span" not in st.session_state:
            st.session_state.chart_span = "36 months"
        log_scale = st.checkbox(
            "Log rate",
            value=True,
            key="log_rate",
            help="Log scale on the rate chart. Cumulative oil stays on a linear scale.",
        )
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
        "Hindcast on RRC Permian, Eagle Ford, and NDIC Bakken, 5-fold by well. "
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
            "You get the model EUR, a P90, P50, and P10 from the held-out scoreboard, "
            "and the modified Arps EUR on the same rates. "
            "P50 is the model EUR bias-corrected from that scoreboard. It is not a reserves category."
        )


def _amount(value: float | None, unit: str, *, high: bool = False, low: bool = False) -> str:
    if high or low:
        text = format_edge(value if value is not None else float("nan"), capped_high=high, capped_low=low)
        if text == "Not bounded":
            return text
        return f"{text} {unit}"
    return format_volume(value, unit)


def _chart_note(case: ForecastCase, span: str, log_scale: bool) -> str:
    if case.is_oil:
        cumulative = "The lower panel is cumulative oil (MBO)."
    else:
        cumulative = f"The lower panel is cumulative gas ({case.unit})."
    if case.band is None:
        lead = (
            "Points are the actual rates. The forecast and the dashed modified Arps line "
            "start at the end of the fit window."
        )
    else:
        lead = (
            "P90, P50, and P10 start at the model rate at the end of the fit, "
            "and their cumulative starts at the oil already produced. "
            "The bias correction applies only after that day and ramps in over 12 months, "
            "so the integral to the economic limit is still the displayed EUR."
        )
    parts = [lead, cumulative]
    if log_scale:
        parts.append("Zero rates are omitted on the log scale.")
    if span != "Economic limit" and case.life_days is not None:
        parts.append(f"Charts show {span}. EUR is the integral out to {case.life_days / 365.25:.1f} years.")
    return " ".join(parts)


def _show_forecast(case: ForecastCase, *, log_scale: bool, span: str) -> None:
    eur = displayed_eur(case)
    arps_value = "Not fit" if eur["arps"] is None else _amount(eur["arps"], case.unit)
    with st.container(border=True):
        if case.is_oil and case.band is not None:
            model, p90, p50, p10, arps = st.columns(5)
            model.metric(
                "Model EUR",
                _amount(eur["model"], case.unit),
                help=f"Integral of the model rate, before the hindcast correction. {format_volume(eur['model'], case.unit)}.",
            )
            p90.metric(
                "P90",
                _amount(eur["p90"], case.unit, low=case.band.p90_capped),
                help="Low case from the 90th percentile of signed hindcast error, capped at one fifth of P50.",
            )
            p50.metric(
                "P50",
                _amount(eur["p50"], case.unit),
                help="Bias-corrected median: model EUR / (1 + median signed error / 100).",
            )
            p10.metric(
                "P10",
                _amount(eur["p10"], case.unit, high=case.band.p10_capped),
                help="High case from the 10th percentile of signed hindcast error. Wider than 5 times P50 is shown as above that cap.",
            )
            arps.metric(
                "Arps EUR",
                arps_value,
                help="Modified hyperbolic on the same fit window, without the play prior.",
            )
            st.markdown("P50 is the model EUR bias-corrected from the held-out scoreboard.")
        else:
            model, arps = st.columns(2)
            model.metric("Model EUR", _amount(eur["model"], case.unit))
            arps.metric(
                "Arps EUR",
                arps_value,
                help="Modified hyperbolic on the same fit window, without the play prior.",
            )
        st.markdown(scoreboard_line(case))

    figure = make_figure(case, log_scale=log_scale, span=span)
    st.pyplot(figure, clear_figure=True, width="stretch")
    st.markdown(_chart_note(case, span, log_scale))
    fit = parameter_text(case)
    if fit:
        st.markdown(fit)
    baseline = arps_text(case)
    if baseline:
        st.markdown(baseline)

    well_name = st.session_state.source_name or "well"
    stem = Path(well_name).stem or "eur"
    csv_col, pdf_col, _clear = st.columns([1, 1, 0.42])
    with csv_col:
        st.download_button(
            "Download forecast CSV",
            data=forecast_csv(case, well_name),
            file_name=f"{stem}_forecast.csv",
            mime="text/csv",
            width="stretch",
            key="download_forecast_csv",
        )
    with pdf_col:
        st.download_button(
            "Download one-page PDF",
            data=make_pdf(case, well_name, log_scale=log_scale, span=span),
            file_name=f"{stem}_eur.pdf",
            mime="application/pdf",
            width="stretch",
            key="download_forecast_pdf",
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
st.markdown(" | ".join(_bits))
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

_show_forecast(_case, log_scale=_settings_now["log_scale"], span=_settings_now["span"])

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
