import calendar
import csv
import io
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from src.eur_predictor import EURPredictor

st.set_page_config(page_title="Free EUR Predictor", layout="wide", page_icon="🛢️")

ROOT = Path(__file__).resolve().parent
SAMPLE_PATH = ROOT / "sample_well.csv"

st.title("Free EUR Predictor")
st.markdown(
    "Modified-hyperbolic decline for an oil or gas rate. "
    "b is capped at 1.2, the curve switches to a 6% effective annual terminal decline, "
    "and the forecast stops at an economic limit. "
    "EUR is the integral of that rate. For oil, MBO is barrels / 1,000."
)

_MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}


def _to_number(value):
    if value is None:
        return np.nan
    s = str(value).strip().strip('"').strip().replace(",", "")
    if s in ("", "-", "N/A", "NA"):
        return np.nan
    try:
        return float(s)
    except ValueError:
        return np.nan


def _parse_month(value):
    s = str(value).strip().strip('"').strip()
    parts = s.split()
    if len(parts) == 2:
        mon = _MONTHS.get(parts[0][:3].title())
        if mon is not None:
            try:
                return datetime(int(parts[1]), mon, 1)
            except ValueError:
                return None
    for fmt in ("%b %Y", "%B %Y", "%m/%Y", "%Y-%m", "%m-%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def is_rrc_format(raw_text):
    head = raw_text[:3000].lower()
    if "lease production and disposition" in head or "search criteria" in head:
        return True
    return ("(mcf)" in head and "(bbl)" in head and "production" in head and "disposition" in head)


def parse_rrc_csv(raw_text):
    """Turn a Texas RRC lease production export into days and daily rates.

    Monthly volume divided by the days in that month is the average daily rate.
    Each month is placed at its midpoint. The decline model is not involved.
    """
    rows = list(csv.reader(io.StringIO(raw_text)))
    group_idx = None
    header_idx = None
    for i, r in enumerate(rows):
        joined = ",".join(r)
        first = (r[0].strip().strip('"').strip() if r else "")
        if group_idx is None and (("(MCF)" in joined) or ("(BBL)" in joined)) and first.lower() != "date":
            group_idx = i
        if first.lower() == "date":
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("Could not find the RRC data table (expected a row that begins with 'Date').")

    gas_col, liq_col = None, None
    if group_idx is not None:
        for j, label in enumerate(rows[group_idx]):
            lab = label.strip().lower()
            if not lab:
                continue
            if "gas" in lab and gas_col is None:
                gas_col = j
            if ("oil" in lab or "condensate" in lab) and liq_col is None:
                liq_col = j
    else:
        gas_col, liq_col = 1, 3

    records = []
    for r in rows[header_idx + 1:]:
        if not r or all(c.strip() == "" for c in r):
            continue
        first = r[0].strip().strip('"').strip()
        if first.lower().startswith("total"):
            break
        dt = _parse_month(first)
        if dt is None:
            continue
        gas = _to_number(r[gas_col]) if (gas_col is not None and gas_col < len(r)) else np.nan
        liq = _to_number(r[liq_col]) if (liq_col is not None and liq_col < len(r)) else np.nan
        records.append((dt, gas, liq))
    if not records:
        raise ValueError("No monthly production rows were found in the RRC file.")

    records.sort(key=lambda x: x[0])
    first_dt = records[0][0]
    out = []
    for dt, gas, liq in records:
        days_in_month = calendar.monthrange(dt.year, dt.month)[1]
        days = (dt - first_dt).days + days_in_month / 2.0
        out.append({
            "date": dt.strftime("%Y-%m-%d"),
            "days": days,
            "rate_mscfd": (gas / days_in_month) if not np.isnan(gas) else np.nan,
            "rate_bblpd": (liq / days_in_month) if not np.isnan(liq) else np.nan,
            "gas_mcf_month": gas,
            "oil_bbl_month": liq,
        })
    return pd.DataFrame(out)


def load_uploaded(uploaded_file):
    raw_bytes = uploaded_file.getvalue()
    try:
        raw = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw = raw_bytes.decode("latin-1")
    if is_rrc_format(raw):
        return parse_rrc_csv(raw), "rrc"
    return pd.read_csv(io.StringIO(raw)), "standard"


def detect_cadence(df):
    if df is None or "days" not in df.columns or len(df) < 2:
        return "daily", 1.0
    d = pd.to_numeric(df["days"], errors="coerce").dropna().sort_values().to_numpy()
    if len(d) < 2:
        return "daily", 1.0
    step = float(np.median(np.diff(d)))
    return ("monthly", step) if step > 20 else ("daily", step)


def scoreboard_note():
    path = ROOT / "backtest" / "results" / "scoreboard.csv"
    if not path.exists():
        return None
    table = pd.read_csv(path)
    parts = []
    for play, label in (("wolfcamp", "Wolfcamp"), ("bone_spring", "Bone Spring")):
        row = table[
            (table["play"] == play)
            & (table["fit_window"] == "180d")
            & (table["target"] == "36m")
            & (table["model"] == "current_app")
        ]
        if row.empty or not np.isfinite(row["median_abs_pct_error"].iloc[0]):
            continue
        parts.append(f"{label} {row['median_abs_pct_error'].iloc[0]:.1f}%")
    if not parts:
        return None
    return (
        "Public RRC hindcast, 180-day fit, median absolute error on 36-month cumulative oil: "
        + ", ".join(parts)
        + ". One month of data is a type curve, not a fit. See BACKTEST.md."
    )


def volume_labels(rate_col):
    if rate_col == "rate_bblpd":
        return "MBO", "bbl"
    if rate_col == "rate_mscfd":
        return "MMscf", "Mscf"
    return "thousand rate-days", "rate-days"


with st.sidebar:
    st.header("Data")
    use_sample = st.checkbox("Use built-in sample well", value=False)
    st.caption("Sample columns: days, rate_bblpd, rate_mscfd.")
    note = scoreboard_note()
    if note:
        st.caption(note)

df = None
source_kind = "standard"
load_error = None

if use_sample:
    try:
        df = pd.read_csv(SAMPLE_PATH)
    except FileNotFoundError:
        load_error = f"{SAMPLE_PATH.name} not found."
else:
    uploaded_file = st.file_uploader(
        "Upload production CSV",
        type=["csv"],
        help="Texas RRC lease production export, or a CSV with days and rate_bblpd.",
    )
    if uploaded_file is not None:
        try:
            df, source_kind = load_uploaded(uploaded_file)
        except Exception as exc:
            load_error = str(exc)

if load_error:
    st.error(load_error)

if df is not None and use_sample:
    st.success(f"Loaded {SAMPLE_PATH.name} ({len(df)} rows).")
elif df is not None and source_kind == "rrc":
    st.success(f"Texas RRC report converted to daily rates ({len(df)} months).")

cadence, median_step = detect_cadence(df)

with st.sidebar:
    st.header("Settings")
    if df is not None and "days" in df.columns and len(df):
        max_day = int(np.nanmax(pd.to_numeric(df["days"], errors="coerce")))
        if cadence == "monthly":
            recommended = int(min(max(median_step * 12, 240), max_day))
            early_days = st.slider(
                "Fit window (days)",
                min_value=30,
                max_value=max(360, max_day),
                value=recommended,
                step=30,
                help="Monthly data. Two rates are the minimum for a fit. About 12 months is a steadier decline.",
            )
        else:
            early_days = st.slider(
                "Fit window (days)",
                min_value=15,
                max_value=max(120, max_day),
                value=min(45, max_day),
                step=5,
            )
    else:
        early_days = 45
    economic_limit = st.number_input(
        "Economic limit (rate/day)",
        min_value=1.0,
        max_value=1000.0,
        value=float(EURPredictor.economic_limit_default),
        help="The forecast stops when the rate falls below this. Default 50.",
    )

if df is None:
    st.info("Load the sample well or upload a CSV.")
    st.stop()

with st.expander("Data preview", expanded=False):
    st.dataframe(df.head(20), use_container_width=True)

rate_options = [
    c for c in ["rate_bblpd", "rate_mscfd"]
    if c in df.columns and pd.to_numeric(df[c], errors="coerce").notna().any()
]
if "days" not in df.columns:
    st.error("CSV must contain a 'days' column.")
    st.stop()
if not rate_options:
    st.error("CSV must contain rate_bblpd or rate_mscfd with at least one number.")
    st.stop()

rate_col = st.selectbox(
    "Rate to forecast",
    options=rate_options,
    format_func=lambda name: "Oil (bbl/d)" if name == "rate_bblpd" else "Gas (Mscf/d)",
)
thousands_name, volume_name = volume_labels(rate_col)

if st.button("Run forecast", type="primary", use_container_width=True):
    result = EURPredictor(economic_limit=economic_limit).predict(
        df, early_days=early_days, rate_col=rate_col
    )
    if not result["ok"]:
        st.error(result["reason"])
        st.stop()

    if result["method"] == "type_curve_prior":
        st.warning(result["reason"])
    else:
        st.caption(result["reason"])

    st.metric(
        "EUR",
        f"{result['eur_thousands']:,.1f} {thousands_name}",
    )
    st.caption(
        f"{result['eur_volume']:,.0f} {volume_name}. "
        f"qi={result['qi']:,.1f}, di={result['di']:.5f} /day, b={result['b']:.3f}. "
        f"{result['n_points']} rates in the fit window. "
        "One decline curve, not a P10/P50/P90."
    )

    history = df.copy()
    history["days"] = pd.to_numeric(history["days"], errors="coerce")
    history[rate_col] = pd.to_numeric(history[rate_col], errors="coerce")
    history = history.dropna(subset=["days", rate_col])
    fitted = history[(history["days"] > 0) & (history["days"] <= early_days) & (history[rate_col] > 0)]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.scatter(history["days"], history[rate_col], color="0.6", s=16, label="History")
    ax.scatter(fitted["days"], fitted[rate_col], color="black", s=18, label="Fit window", zorder=5)
    if len(result["days"]):
        ax.plot(result["days"], result["rate"], color="#2ca02c", linewidth=1.8, label="Forecast")
    ax.set_xlabel("Days")
    ax.set_ylabel("Oil (bbl/d)" if rate_col == "rate_bblpd" else "Gas (Mscf/d)")
    ax.set_ylim(bottom=0)
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

    if len(result["days"]) >= 2:
        cumulative = np.concatenate([
            [0.0],
            np.cumsum(np.diff(result["days"]) * (result["rate"][:-1] + result["rate"][1:]) / 2.0),
        ])
        export = pd.DataFrame({
            "days": result["days"].astype(int),
            "rate": np.round(result["rate"], 2),
            f"cumulative_{volume_name}": np.round(cumulative, 2),
        })
        st.download_button(
            "Download forecast CSV",
            data=export.to_csv(index=False).encode("utf-8"),
            file_name="eur_forecast.csv",
            mime="text/csv",
            use_container_width=True,
        )

st.caption(
    "A decline-curve estimate from the rates you supply. "
    "It does not use pressure, a well model, or a reserves category. "
    "Measured errors are in BACKTEST.md."
)
