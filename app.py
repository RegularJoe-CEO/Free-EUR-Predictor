"""EUR from the first 30 to 180 days. The fit is EURPredictor.predict; this file only presents it."""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from src.eur_predictor import EURPredictor
from ui.accuracy import arps_comparison_line, comparison_36m, proof_line, median_36m_miss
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
    stream_name,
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
from ui.workstation import interactive_forecast, mature_forecast, mature_figure
from ui.parse_production import ProductionError, ParseResult, WellChoice, list_wells, load_production

LOGGER = logging.getLogger(__name__)
ENABLE_MATURE_PREVIEW = os.environ.get("EUR_ENABLE_MATURE_PREVIEW") == "1"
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
    page_title="EUR from the first 30 to 180 days",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.markdown(
    """
    <style>
      [data-testid="stMainBlockContainer"], .block-container {
        padding-top: 1rem;
        padding-bottom: 5rem;
        max-width: 1480px;
      }
      [data-testid="stToolbar"], footer, [data-testid="stDecoration"] { display: none; }
      header[data-testid="stHeader"] { background: transparent; }
      h1 { margin-bottom: 0.2rem; }
      .eur-hero {
        background: linear-gradient(115deg, #11283c 0%, #17475a 100%);
        color: #f8fafc; border-radius: 16px; padding: 26px 30px 28px;
        margin: 0 0 16px; box-shadow: 0 8px 24px rgba(16,41,58,.12);
      }
      .eur-hero .hero-brand { font-size: 13px; letter-spacing: .13em; font-weight: 700; color: #9ce5db; margin-bottom: 12px; }
      .eur-hero h1 { color: #fff !important; font-size: clamp(28px, 4vw, 46px); line-height: 1.08; margin: 0 0 12px; padding: 0; }
      .eur-hero .hero-sub { font-size: 18px; line-height: 1.5; color: #e1edf3; max-width: 850px; }
      .eur-proof { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 12px; margin-top: 22px; }
      .eur-proof > div { background: rgba(255,255,255,.08); border: 1px solid rgba(255,255,255,.17); border-radius: 10px; padding: 12px 15px; }
      .eur-proof strong { display: block; font-size: clamp(23px, 3vw, 34px); color: #fff; line-height: 1.2; }
      .eur-proof span { display: block; font-size: 13px; color: #cde2eb; margin-top: 4px; line-height: 1.3; }
      .eur-proof .lead strong { color: #99ebd9; }
      .eur-hero .proof-caption { font-size: 13px; color: #cde2eb; margin-top: 10px; }
      .eur-steps { display: flex; flex-wrap: wrap; gap: 10px; font-size: 14px; color: #526579; margin-bottom: 8px; }
      .eur-steps strong { color: #17475a; }
      @media (max-width: 600px) {
        .eur-hero { padding: 19px 16px; }
        .eur-proof { gap: 6px; }
        .eur-proof > div { padding: 9px 8px; }
        .eur-proof span { font-size: 11px; }
      }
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
        background: #f1f6f8;
        border: 1px solid #d8e4ea;
        border-radius: 10px;
        padding: 0.8rem 0.8rem 0.65rem;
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
        st.session_state.source_bytes = SAMPLE_PATH.read_bytes()
        st.session_state.source_name = SAMPLE_PATH.name
        st.session_state.source_identity = "sample"
        st.session_state.upload_identity = None
    if uploaded is not None:
        raw = uploaded.getvalue()
        identity = f"upload:{uploaded.name}:{len(raw)}:{hashlib.sha1(raw[:4000]).hexdigest()}"
        if identity != st.session_state.upload_identity:
            st.session_state.upload_identity = identity
            st.session_state.source_identity = identity
            st.session_state.source_name = uploaded.name
            st.session_state.source_bytes = raw
    with st.expander("Paste production from Excel or a spreadsheet"):
        pasted = st.text_area(
            "Paste a table with headers, such as Date and Oil (BBL)",
            key="paste_production",
            placeholder="Date\tOil (BBL)\nJan 2025\t31000\nFeb 2025\t24000",
        )
        if st.button("Analyze pasted data", key="analyze_paste"):
            if not pasted.strip():
                st.error("Paste production data including the header row.")
            else:
                raw = pasted.strip()
                if "\t" in raw.splitlines()[0]:
                    output = io.StringIO()
                    csv.writer(output).writerows(csv.reader(io.StringIO(raw), delimiter="\t"))
                    raw = output.getvalue()
                data = raw.encode("utf-8")
                st.session_state.source_identity = "paste:" + hashlib.sha256(data).hexdigest()
                st.session_state.source_name = "pasted_production.csv"
                st.session_state.source_bytes = data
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
            options=[key for key, _label in PLAYS] + ["haynesville"],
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
    """Oil when the file has oil. Gas or water when that column is positive and the play was backtested."""
    if parsed is None:
        return ["oil"]
    frame = parsed.frame
    choices = []
    if _column_present(frame, "rate_bblpd"):
        choices.append("oil")
    if _column_present(frame, "rate_mscfd") and play in scored_plays("gas"):
        choices.append("gas")
    if _column_present(frame, "rate_bwpd") and play in scored_plays("water"):
        choices.append("water")
    return choices or ["oil"]


def _column_present(frame, column: str) -> bool:
    if column not in frame.columns:
        return False
    values = pd.to_numeric(frame[column], errors="coerce")
    return bool((values.fillna(0) > 0).any())


def _stream_picker(parsed: ParseResult | None, play: str) -> str:
    choices = _stream_choices(parsed, play)
    labels = {"oil": "Oil (BOPD)", "gas": "Gas (Mscf/d)", "water": "Water (BWPD)"}
    if choices == ["oil"]:
        return "oil"
    if st.session_state.get("stream") not in choices:
        st.session_state.stream = choices[0]
    return st.selectbox(
        "Stream",
        options=choices,
        format_func=lambda name: labels[name],
        key="stream",
    )


def _sidebar(unit: str) -> dict:
    with st.expander("Forecast settings | economic cutoff, rate scale and chart range"):
        st.caption("Adjust assumptions and chart display. Published accuracy uses the benchmark defaults.")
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


def _metric_row(specs: list[tuple[str, str, str]]) -> None:
    columns = st.columns(len(specs))
    for column, (label, value, help_text) in zip(columns, specs):
        column.metric(label, value, help=help_text)


def _show_forecast(case: ForecastCase, *, log_scale: bool, span: str) -> None:
    eur = displayed_eur(case)
    with st.container(border=True):
        specs: list[tuple[str, str, str]] = [
            (
                "Model EUR",
                _amount(eur["model"], case.unit),
                "Integral of the model rate, before the hindcast correction.",
            )
        ]
        if case.band is not None:
            specs.extend(
                [
                    (
                        "P90",
                        _amount(eur["p90"], case.unit, low=case.band.p90_capped),
                        "Low case from the held-out error on this play and window.",
                    ),
                    (
                        "P50",
                        _amount(eur["p50"], case.unit),
                        "Model EUR corrected for the median signed error on that row.",
                    ),
                    (
                        "P10",
                        _amount(eur["p10"], case.unit, high=case.band.p10_capped),
                        "High case from the held-out error.",
                    ),
                ]
            )
        if eur["arps"] is not None:
            specs.append(
                (
                    "Arps EUR",
                    _amount(eur["arps"], case.unit),
                    "Modified hyperbolic on the same fit window, without the play prior.",
                )
            )
        _metric_row(specs)
        if case.band is not None:
            st.markdown("P50 is the model EUR bias-corrected from the scoreboard.")
        if not case.arps.ok:
            LOGGER.info("Modified Arps omitted: %s", case.arps.reason)
        comparison = arps_comparison_line(case.play, case.fit_window, stream_name(case.rate_col)) if case.arps.ok else ""
        if comparison:
            st.markdown(comparison)
        line = scoreboard_line(case)
        if line:
            st.markdown(line)

    st.plotly_chart(
        interactive_forecast(case, log_scale=log_scale, span=span),
        width="stretch", key="early_forecast_chart",
        config={"displaylogo": False, "scrollZoom": True},
    )
    if case.arps.ok or case.band is not None:
        st.markdown(chart_note(case, span, log_scale))
    else:
        st.caption("Points are measured rates. Lines show the model fit and forecast.")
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
        f"The full board is in [BACKTEST.md]({GITHUB_URL}/blob/main/BACKTEST.md)."
    )
    st.dataframe(comparison_36m(), hide_index=True, width="stretch")
    if scored_plays("gas"):
        st.markdown(
            "**Gas.** The same model on casinghead or wellhead gas, for plays whose public file reports it. "
            "Haynesville is wellhead gas from single-well East Texas gas leases. "
            "Median absolute percent error on 36-month cumulative gas."
        )
        st.dataframe(comparison_36m(stream="gas"), hide_index=True, width="stretch")
    if scored_plays("water"):
        st.markdown(
            "**Water.** The same model on produced water for North Dakota and the DJ Basin, "
            "the caches that report it. Median absolute percent error on 36-month cumulative water."
        )
        st.dataframe(comparison_36m(stream="water"), hide_index=True, width="stretch")


def _how() -> None:
    st.markdown(
        "**Method.** Two or more rates are fit with modified Duong. "
        "m comes from the play you select. The curve is fit to the whole window. "
        "Bone Spring at 60 days stays modified hyperbolic. "
        "SCOOP/STACK gas uses one prior for wells from 2015 or earlier and another for later wells, and a 60-day window stays modified hyperbolic. "
        "On Bone Spring oil, a rising pair uses the play type curve through the second rate, "
        "which drops about 72.9% in its first year. "
        "On Midland gas, a rising pair declines from the second month, b = 1.2. "
        "That decline is the exponential conversion of a 70% year, so the tail drops about 52.5% in the following year. "
        "On DJ Basin gas, a rising pair scales the play type curve to the gas produced in those two months. "
        "A declining pair is re-anchored to the last observed rate through day 365, "
        "and the barrels that adds are given back by day 730. "
        "With a single rate, the forecast uses the play's calibrated type curve, anchored to your rate. "
        "The forecast stops at the economic limit (50 BOPD unless you change it) or at 30 years."
    )
    st.markdown(
        "**P10, P50, and P90.** "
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
        "Each score uses a prior fit on the other wells and that well's own production. "
        "Modified Arps on the chart uses the same fit window."
    )


def _footer() -> None:
    st.markdown(
        f'<p class="footer-link"><a href="{GITHUB_URL}" target="_blank" rel="noopener noreferrer">'
        "Source code and full backtest on GitHub</a></p>",
        unsafe_allow_html=True,
    )


def _hero() -> None:
    app_error, arps_error = median_36m_miss()
    proof = ""
    if app_error is not None and arps_error is not None:
        proof = f"""
        <div class="eur-proof">
          <div><strong>30 days</strong><span>Earliest forecast from production data</span></div>
          <div class="lead"><strong>{app_error:.1f}%</strong><span>Predictor error at 90 days</span></div>
          <div><strong>{arps_error:.1f}%</strong><span>Modified Arps error at 90 days</span></div>
        </div>
        <div class="proof-caption">36-month cumulative oil: median absolute error across scored play medians. Lower is closer to actual production.</div>
        """
    st.markdown(
        '<section class="eur-hero"><div class="hero-brand">FREE EUR PREDICTOR | EARLY-LIFE DECLINE ANALYSIS</div>'
        '<h1>Forecast the decline before the decline is established.</h1>'
        '<div class="hero-sub">Estimate ultimate recovery (EUR) and long-term oil, gas and water production '
        'using as little as 30 days of production history. Select 30, 60, 90 or 180 days and compare '
        'your forecast with conventional modified Arps decline analysis.</div>'
        + proof + '</section>', unsafe_allow_html=True,
    )


_hero()
_proof = proof_line(f"{GITHUB_URL}/blob/main/BACKTEST.md")
if _proof:
    st.markdown(_proof)
st.subheader("1. Choose your production data")
st.markdown("A historical sample is loaded automatically. Upload your own well or paste data from Excel to compare.")

_load_source()

_parsed: ParseResult | None = None
_error: str | None = None
_well: str | None = None
if st.session_state.get("source_bytes"):
    _wells: list[WellChoice] = []
    try:
        _wells = list_wells(st.session_state.source_bytes)
    except Exception:
        LOGGER.exception("Could not identify wells in production file")
        _wells = []
    if len(_wells) > 1:
        _well = _pick_well(_wells)
    else:
        st.session_state.production_well_label = None
    try:
        _parsed = load_production(st.session_state.source_bytes, well=_well)
    except Exception:
        LOGGER.exception("Could not read production file")
        _error = "This file could not be read."

st.subheader("2. Choose the early production window")
st.caption("The forecast uses only production inside this window, even when later history is available.")
_picks = _main_picks(_parsed, _well)
_unit = {"oil": "BOPD", "gas": "Mscf/d", "water": "BWPD"}[_picks["stream"]]
_side = _sidebar(_unit)

if _error:
    st.error(_error)

_tabs = ["Forecast", "Accuracy", "How it works"]
if ENABLE_MATURE_PREVIEW:
    _tabs.append("Mature well (preview)")
forecast_tab, accuracy_tab, how_tab, *preview_tabs = st.tabs(_tabs)

with forecast_tab:
    if _error:
        pass
    elif _parsed is None:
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
        if st.session_state.source_identity == "sample":
            st.caption("Historical demonstration well. Later actual production is shown for comparison but excluded from the fit.")
        st.markdown(" | ".join(_bits))
        if not _case.ok:
            LOGGER.warning("Forecast did not run: %s", _case.reason)
            st.error("This forecast did not run.")
        else:
            st.subheader("3. Forecast ultimate recovery and production")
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
            st.caption("Early-life hindcast: the selected fit window defines the forecast origin. Later actuals are not used to update EUR.")

with accuracy_tab:
    _accuracy()

with how_tab:
    _how()

if preview_tabs:
    with preview_tabs[0]:
        st.subheader("Remaining recovery from existing production")
        st.caption("Experimental screening mode. Separate exponential fit to recent history; not covered by the early-life scoreboard or its P10/P50/P90 bands.")
        if _parsed is None or _error:
            st.info("Load a well with at least one year of production history.")
        else:
            _recent = st.selectbox("Recent fit period", [12, 24, 36, 60], index=1, key="mature_months")
            _mature_limit = st.number_input(f"Mature-well cutoff ({_unit})", min_value=0.01, value=5.0 if _picks["stream"] == "oil" else 50.0, key=f"mature_cutoff_{_picks['stream']}")
            _mature_rate = {"oil": "rate_bblpd", "gas": "rate_mscfd", "water": "rate_bwpd"}[_picks["stream"]]
            try:
                _mature = mature_forecast(_parsed, _mature_rate, _recent, _mature_limit)
            except Exception:
                LOGGER.exception("Mature-well screening did not run")
                st.error("This forecast did not run.")
            else:
                _vol = {"oil": "MBO", "gas": "MMcf", "water": "Mbbl"}[_picks["stream"]]
                _metric_row([
                    ("Produced to date", f"{_mature.produced/1000:,.1f} {_vol}", "Reported volume where available; otherwise estimated from rate and reporting period."),
                    ("Remaining recovery", f"{_mature.remaining/1000:,.1f} {_vol}", "Forecast volume after the latest reporting period."),
                    ("Total EUR", f"{(_mature.produced+_mature.remaining)/1000:,.1f} {_vol}", "Produced plus forecast remaining."),
                    ("Annual decline", f"{_mature.annual_decline:.1%}", "Robust exponential fit on the selected recent period."),
                ])
                st.caption(f"Fit uses {_mature.n_points} positive observations; forecast starts after the latest reporting period. Maximum forecast horizon: 30 additional years. No economic or reserves certification.")
                st.plotly_chart(mature_figure(_mature, _unit, _side["log_scale"]), width="stretch", key="mature_chart", config={"displaylogo": False, "scrollZoom": True})

_footer()
