"""Early-life oil EUR. The fit is EURPredictor.predict; this file only presents it."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import streamlit as st

from src.eur_predictor import EURPredictor
from ui.accuracy import comparison_36m, losses
from ui.forecast import (
    SPAN_DAYS,
    ForecastCase,
    arps_text,
    chart_note,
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
    fit_window_for,
    format_edge,
    format_volume,
    play_label,
    scored_plays,
)
from ui.parse_production import ProductionError, ParseResult, WellChoice, list_wells, load_production

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "sample_well.csv"
GITHUB_URL = "https://github.com/RegularJoe-CEO/Free-EUR-Predictor"
WINDOW_LABELS = {
    30: "30 days (1 month)",
    60: "60 days (2 months)",
    90: "90 days (3 months)",
    180: "180 days (6 months)",
}

st.set_page_config(
    page_title="Early-life oil EUR",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(
    """
    <style>
      [data-testid="stMainBlockContainer"], .block-container {
        padding-top: 1rem;
        padding-bottom: 5rem;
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
      .st-key-try_sample button {
        min-height: 3.3rem;
        font-size: 1.2rem !important;
        font-weight: 650;
      }
      .st-key-try_sample button p {
        font-size: 1.2rem !important;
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
      .footer-link { margin: 1.6rem 0 0.2rem 0; }
      .footer-link,
      .footer-link a {
        font-size: 14px !important;
        line-height: 1.3 !important;
        color: #5e584e !important;
      }
      @media (max-width: 720px) {
        [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
        [data-testid="stColumn"] {
          min-width: 10.5rem;
          flex: 1 1 10.5rem !important;
        }
      }
    </style>
    """,
    unsafe_allow_html=True,
)


def _load_source() -> None:
    run_sample = st.button(
        "Try the sample well",
        type="primary",
        width="stretch",
        key="try_sample",
    )
    uploaded = st.file_uploader(
        "Upload production CSV (Texas RRC or daily/monthly oil)",
        type=["csv"],
        key="production_csv",
        help=(
            "Monthly barrels or daily rates. Oil is required. Gas and water are optional. "
            "A file with several leases or API numbers asks you to pick one."
        ),
    )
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


def _pick_well(wells: list[WellChoice]) -> str:
    labels = {well.key: well.label for well in wells}
    keys = [well.key for well in wells]
    identity = st.session_state.get("source_identity")
    if st.session_state.get("well_for") != identity or st.session_state.get("production_well") not in labels:
        st.session_state.production_well = keys[0]
        st.session_state.well_for = identity
    selected = st.selectbox(
        "Lease or well",
        options=keys,
        format_func=lambda key: labels[key],
        key="production_well",
        help="This file has more than one lease or well. The forecast uses the one you select.",
    )
    st.session_state.production_well_label = labels.get(selected, selected)
    return selected


def _main_picks(parsed: ParseResult | None, well_key: str | None) -> dict:
    if "play" not in st.session_state:
        st.session_state.play = "wolfcamp"
    if "fit_window" not in st.session_state:
        st.session_state.fit_window = 180
    forecast_identity = f"{st.session_state.get('source_identity')}:{well_key or ''}"
    if parsed is not None and st.session_state.get("window_for") != forecast_identity:
        st.session_state.fit_window = fit_window_for(parsed)
        st.session_state.window_for = forecast_identity
    play_col, window_col = st.columns(2)
    with play_col:
        play = st.selectbox(
            "Analogue play",
            options=[key for key, _label in PLAYS],
            format_func=play_label,
            key="play",
            help="Sets the play prior on the fit and which held-out row the band uses.",
        )
    with window_col:
        fit_window = st.selectbox(
            "Fit window",
            options=list(FIT_WINDOWS),
            format_func=lambda days: WINDOW_LABELS[days],
            key="fit_window",
            help="Rates after this day are left out of the fit.",
        )
    stream = _stream_picker(parsed, play)
    return {"play": play, "fit_window": int(fit_window), "stream": stream}


def _stream_choices(parsed: ParseResult | None, play: str) -> list[str]:
    """Oil, plus gas or water when the file has that column and the play was backtested."""
    choices = ["oil"]
    if parsed is None:
        return choices
    frame = parsed.frame
    if _column_present(frame, "rate_mscfd") and play in scored_plays("gas"):
        choices.append("gas")
    if _column_present(frame, "rate_bwpd") and play in scored_plays("water"):
        choices.append("water")
    return choices


def _column_present(frame, column: str) -> bool:
    if column not in frame.columns:
        return False
    values = pd.to_numeric(frame[column], errors="coerce")
    return bool(values.notna().any())


def _stream_picker(parsed: ParseResult | None, play: str) -> str:
    choices = _stream_choices(parsed, play)
    labels = {"oil": "Oil (BOPD)", "gas": "Gas (Mscf/d)", "water": "Water (BWPD)"}
    if choices == ["oil"]:
        return "oil"
    if st.session_state.get("stream") not in choices:
        st.session_state.stream = "oil"
    return st.selectbox(
        "Stream",
        options=choices,
        format_func=lambda name: labels[name],
        key="stream",
    )


def _sidebar(unit: str) -> dict:
    with st.sidebar:
        st.markdown("**Chart and limit**")
        st.caption("The forecast runs with these defaults.")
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
        log_scale = st.checkbox(
            "Log rate",
            value=True,
            key="log_rate",
            help="Log scale on the rate chart. Cumulative oil stays on a linear scale.",
        )
        if "chart_span" not in st.session_state:
            st.session_state.chart_span = "36 months"
        span = st.selectbox("Chart range", options=list(SPAN_DAYS), key="chart_span")
    return {"limit": float(limit), "log_scale": bool(log_scale), "span": str(span)}


def _empty() -> None:
    st.markdown("**No well loaded.**")
    st.markdown(
        "Press **Try the sample well**, or upload a production CSV above. "
        "Use a Texas RRC lease export, or a CSV with a date (or a days column) and oil. "
        "Monthly barrels or daily rates. Gas and water columns are optional. "
        "A file with more than one lease or API number asks you to pick one."
    )


def _amount(value: float | None, unit: str, *, high: bool = False, low: bool = False) -> str:
    if high or low:
        text = format_edge(value if value is not None else float("nan"), capped_high=high, capped_low=low)
        if text == "Not bounded":
            return text
        return f"{text} {unit}"
    return format_volume(value, unit)


def _show_forecast(case: ForecastCase, *, log_scale: bool, span: str) -> None:
    eur = displayed_eur(case)
    arps_value = "Not fit" if eur["arps"] is None else _amount(eur["arps"], case.unit)
    with st.container(border=True):
        if case.band is not None:
            model, p90, p50, p10, arps = st.columns(5)
            model.metric(
                "Model EUR",
                _amount(eur["model"], case.unit),
                help="Integral of the model rate, before the hindcast correction.",
            )
            p90.metric(
                "P90",
                _amount(eur["p90"], case.unit, low=case.band.p90_capped),
                help="Low case from the held-out error on this play and window.",
            )
            p50.metric(
                "P50",
                _amount(eur["p50"], case.unit),
                help="Model EUR corrected for the median signed error on that row.",
            )
            p10.metric(
                "P10",
                _amount(eur["p10"], case.unit, high=case.band.p10_capped),
                help="High case from the held-out error. Wider than 5 times P50 is shown as above that cap.",
            )
            arps.metric(
                "Arps EUR",
                arps_value,
                help="Modified hyperbolic on the same fit window, without the play prior.",
            )
            st.markdown("P50 is the model EUR bias-corrected from the scoreboard.")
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
    st.markdown(chart_note(case, span, log_scale))
    fit = parameter_text(case)
    if fit:
        st.markdown(fit)
    baseline = arps_text(case)
    if baseline:
        st.markdown(baseline)

    well_name = st.session_state.source_name or "well"
    stem = Path(well_name).stem or "eur"
    csv_col, pdf_col = st.columns(2)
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


def _accuracy() -> None:
    st.markdown(
        "Median absolute percent error on 36-month cumulative oil, from the published scoreboard. "
        "Lower is closer to the oil the wells actually made. "
        "n/a means that model was not scored. "
        "Duong needs three rates, so the 30-day and 60-day Duong cells are blank. "
        "A fit with q1 under 10% of the peak rate, a curve that is still rising, "
        "or fewer than two rates after the peak is blank too. "
        "Modified Arps needs two rates, so its 30-day cells are blank."
    )
    st.dataframe(comparison_36m(), hide_index=True, width="stretch")
    _behind(losses(), "oil")
    if scored_plays("gas"):
        st.markdown(
            "**Gas.** The same model on casinghead or wellhead gas, for plays whose public file reports it. "
            "Median absolute percent error on 36-month cumulative gas."
        )
        st.dataframe(comparison_36m(stream="gas"), hide_index=True, width="stretch")
        _behind(losses(stream="gas"), "gas")
    if scored_plays("water"):
        st.markdown(
            "**Water.** The same model on produced water for North Dakota and the DJ Basin, "
            "the caches that report it. Median absolute percent error on 36-month cumulative water."
        )
        st.dataframe(comparison_36m(stream="water"), hide_index=True, width="stretch")
        _behind(losses(stream="water"), "water")


def _behind(behind, stream: str) -> None:
    title = {"oil": "**Where the app is behind**", "gas": "**Where the gas forecast is behind**", "water": "**Where the water forecast is behind**"}
    st.markdown(title[stream])
    if behind.empty:
        st.markdown(
            "On every scored cell, the app's median absolute error is at or below "
            "modified Arps, Duong, and SEPD."
        )
        return
    st.markdown(
        "Median absolute percent error is higher than modified Arps, Duong, or SEPD in these cells. "
        "A baseline counts only when it was scored."
    )
    st.dataframe(behind, hide_index=True, width="stretch")


def _how() -> None:
    st.markdown(
        "**Method.** Two or more rates are fit with modified Duong. "
        "m comes from the play you select. The curve is fit to the whole window. "
        "Bone Spring at 60 days stays modified hyperbolic. "
        "A rising pair uses the play type curve through the second rate, "
        "which drops about 72.9% in its first year. "
        "A declining pair is re-anchored to the last observed rate through day 365, "
        "and the barrels that adds are given back by day 730. "
        "One rate cannot identify a decline, so that case is a type curve through the rate you have, "
        "and the page says so. "
        "The forecast stops at the economic limit (50 BOPD unless you change it) or at 30 years."
    )
    st.markdown(
        "**P10, P50, and P90.** These are not a reserves category. "
        "P50 is the model EUR corrected for the median error on held-out wells in this play and window. "
        "P90 is the low case and P10 is the high case, from that same error history. "
        "On the chart, P50 starts at the model rate at the end of the fit. "
        "The correction ramps in over the next 12 months, "
        "and the integral to the economic limit is still the P50 on the page."
    )
    st.markdown(
        "**Data.** The oil scoreboard is single-well oil from the Texas Railroad Commission "
        "(Wolfcamp, Bone Spring, Eagle Ford, and Midland) and from North Dakota and Colorado. "
        "Gas uses the same decline on the wells whose public file reports gas. "
        "Water is Middle Bakken, Three Forks, and the DJ Basin. "
        "Each well is scored on folds that did not include it. "
        "Modified Arps on the chart uses the same fit window and no play prior."
    )


def _footer() -> None:
    st.markdown(
        f'<p class="footer-link"><a href="{GITHUB_URL}" target="_blank" rel="noopener noreferrer">'
        "Source code and full backtest on GitHub</a></p>",
        unsafe_allow_html=True,
    )


st.markdown('<p class="eyebrow">Free EUR Predictor</p>', unsafe_allow_html=True)
st.title("Early-life oil EUR")
st.markdown(
    "Forecasts oil EUR from the first 30 to 180 days of production. "
    "Upload a Texas RRC lease CSV, or a CSV with a date or days column and oil, "
    "monthly barrels or daily rates. Gas and water are optional. "
    "If the file has more than one lease or well, pick the one to forecast."
)

_load_source()

_parsed: ParseResult | None = None
_error: str | None = None
_well: str | None = None
if st.session_state.get("source_bytes"):
    _wells: list[WellChoice] = []
    try:
        _wells = list_wells(st.session_state.source_bytes)
    except ProductionError:
        _wells = []
    if len(_wells) > 1:
        _well = _pick_well(_wells)
    else:
        st.session_state.production_well_label = None
    try:
        _parsed = load_production(st.session_state.source_bytes, well=_well)
    except ProductionError as exc:
        _error = str(exc)
    except FileNotFoundError:
        _error = f"{SAMPLE_PATH.name} is not in this install."

_picks = _main_picks(_parsed, _well)
_unit = {"oil": "BOPD", "gas": "Mscf/d", "water": "BWPD"}[_picks["stream"]]
_side = _sidebar(_unit)

if _error:
    st.error(_error)

forecast_tab, accuracy_tab, how_tab = st.tabs(["Forecast", "Accuracy", "How it works"])

with forecast_tab:
    if _parsed is None or _error:
        _empty()
    else:
        with st.spinner("Fitting the decline..."):
            _rate_col = {"oil": "rate_bblpd", "gas": "rate_mscfd", "water": "rate_bwpd"}[_picks["stream"]]
            _case: ForecastCase = compute_case(
                _parsed,
                fit_window=_picks["fit_window"],
                play=_picks["play"],
                rate_col=_rate_col,
                economic_limit=_side["limit"],
            )
        _bits = [st.session_state.source_name or "upload", f"{_parsed.n_rows} {_parsed.cadence} rows"]
        if st.session_state.get("production_well_label"):
            _bits.insert(1, st.session_state.production_well_label)
        if _parsed.oil_basis == "rate":
            _bits.append("oil as a rate")
        else:
            _bits.append("oil from monthly volume")
        if "rate_bwpd" in _parsed.frame.columns and _picks["play"] not in scored_plays("water"):
            _bits.append("water loaded, not forecast")
        st.markdown(" | ".join(_bits))
        for _note in _parsed.notes:
            st.caption(_note)
        if not _case.ok:
            st.error(_case.reason)
        else:
            if _case.method == "type_curve_prior":
                st.warning(_case.reason)
            _short = short_history_text(_case)
            if _short:
                st.warning(_short)
            _show_forecast(_case, log_scale=_side["log_scale"], span=_side["span"])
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

with accuracy_tab:
    _accuracy()

with how_tab:
    _how()

_footer()
