"""Rebuild BACKTEST.md and backtest/results/scoreboard.csv from the cached wells.

    python -m backtest.run_scoreboard

This does not download anything and does not change the forecast model.
"""

import os
import sys

# OpenBLAS picks its kernel when NumPy first loads it. Setting the variables
# after that load does not change the kernel. Restart the process so the pin
# is in the environment before any library is loaded.
# NumPy's own exp/power kernels dispatch on AVX512 when the CPU has it.
# OpenBLAS is already pinned to Haswell, but a runner without AVX512 still
# takes NumPy's X86_V3 path and a curve fit lands on a different b. Drop the
# AVX512 targets so every runner uses the X86_V3 kernels. The names are the
# ones numpy 2.5 lists in __cpu_dispatch__.
NUMPY_DISABLE_CPU = "AVX512_SPR,AVX512_ICL,X86_V4"
if (
    os.environ.get("OPENBLAS_CORETYPE") != "Haswell"
    or os.environ.get("OPENBLAS_NUM_THREADS") != "1"
    or os.environ.get("NPY_DISABLE_CPU_FEATURES") != NUMPY_DISABLE_CPU
):
    os.environ["OPENBLAS_CORETYPE"] = "Haswell"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    os.environ["NPY_DISABLE_CPU_FEATURES"] = NUMPY_DISABLE_CPU
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    prior = os.environ.get("PYTHONPATH", "")
    os.environ["PYTHONPATH"] = root if not prior else root + os.pathsep + prior
    # sys.argv drops the source of a `python -c` import. orig_argv keeps it.
    os.execv(sys.executable, sys.orig_argv)

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.hindcast import (
    WINDOW_MONTHS,
    hindcast_well,
    month_index_frame,
    scoreboard_table,
)
from backtest.models import APP_FORECAST_DAYS, B_MAX, B_MIN, DMIN_EFFECTIVE_ANNUAL, ECONOMIC_LIMIT_BBLPD
from backtest.priors import BONE_SPRING_90_BLEND
from src.eur_predictor import EURPredictor

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "backtest" / "data"
RESULTS_DIR = ROOT / "backtest" / "results"
REPORT_PATH = ROOT / "BACKTEST.md"

WINDOW_ORDER = list(WINDOW_MONTHS)
TARGET_ORDER = ["12m", "24m", "36m", "eur"]
MODEL_LABEL = {
    "current_app": "current app",
    "modified_arps": "modified Arps",
    "duong": "Duong",
    "sepd": "SEPD",
    "flow_regime": "flow regime",
    "flow_blend": "flow blend",
}
TARGET_LABEL = {
    "12m": "12-month cum",
    "24m": "24-month cum",
    "36m": "36-month cum",
    "eur": "late-life EUR",
}


def _fmt(value, digits=1):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "n/a"
    return f"{value:.{digits}f}"


def _markdown_table(frame, columns):
    header = "| " + " | ".join(columns) + " |"
    rule = "| " + " | ".join("---" for _ in columns) + " |"
    lines = [header, rule]
    for _, row in frame.iterrows():
        lines.append("| " + " | ".join(str(row[col]) for col in columns) + " |")
    return "\n".join(lines)


TEXAS_PLAYS = ("wolfcamp", "bone_spring")
EAGLE_FORD_PLAYS = ("eagle_ford",)
RRC_PLAYS = TEXAS_PLAYS + EAGLE_FORD_PLAYS
BAKKEN_PLAYS = ("middle_bakken", "three_forks")
NEW_PLAYS = ("midland", "dj_basin", "scoop_stack")
# Plays the oil flow-regime search was run on. Other plays get no flow rows.
FLOW_SEARCH_PLAYS = ("bone_spring", "wolfcamp", "eagle_ford", "middle_bakken", "three_forks", "midland", "dj_basin")
PLAY_ORDER = TEXAS_PLAYS + EAGLE_FORD_PLAYS + BAKKEN_PLAYS + NEW_PLAYS
PLAY_LABEL = {
    "wolfcamp": "Wolfcamp",
    "bone_spring": "Bone Spring",
    "eagle_ford": "Eagle Ford",
    "middle_bakken": "Middle Bakken",
    "three_forks": "Three Forks",
    "midland": "Midland",
    "dj_basin": "DJ Basin",
    "scoop_stack": "SCOOP/STACK",
    "haynesville": "Haynesville",
}


def load_inputs():
    wells_path = DATA_DIR / "wells.csv"
    prod_path = DATA_DIR / "production.csv"
    source_path = DATA_DIR / "source.json"
    if not wells_path.exists() or not prod_path.exists():
        raise SystemExit(
            "Cached wells are missing. Rebuild them with: python -m backtest.fetch_public"
        )
    wells = pd.read_csv(wells_path, dtype={"well_id": str, "lease_no": str, "first_ym": str})
    production = pd.read_csv(prod_path, dtype={"well_id": str, "ym": str})
    nd_wells_path = DATA_DIR / "ndic_wells.csv"
    nd_prod_path = DATA_DIR / "ndic_production.csv"
    if nd_wells_path.exists() and nd_prod_path.exists():
        nd_wells = pd.read_csv(
            nd_wells_path,
            dtype={"well_id": str, "api10": str, "api14": str, "file_no": str, "first_ym": str},
        )
        nd_production = pd.read_csv(nd_prod_path, dtype={"well_id": str, "ym": str})
        wells = pd.concat([wells, nd_wells], ignore_index=True)
        production = pd.concat([production, nd_production], ignore_index=True)
    for wells_name, prod_name in (
        ("midland_wells.csv", "midland_production.csv"),
        ("dj_wells.csv", "dj_production.csv"),
        ("occ_wells.csv", "occ_production.csv"),
    ):
        extra_wells_path = DATA_DIR / wells_name
        extra_prod_path = DATA_DIR / prod_name
        if not extra_wells_path.exists() or not extra_prod_path.exists():
            continue
        extra_wells = pd.read_csv(
            extra_wells_path,
            dtype={"well_id": str, "api10": str, "first_ym": str, "lease_no": str},
        )
        extra_production = pd.read_csv(extra_prod_path, dtype={"well_id": str, "ym": str})
        wells = pd.concat([wells, extra_wells], ignore_index=True)
        production = pd.concat([production, extra_production], ignore_index=True)
    source = json.loads(source_path.read_text()) if source_path.exists() else {}
    return wells, production, source


def _metadata_year(meta, well_id):
    """Oil first-production year from the well table, or None when it is missing.

    This is the same field ``build_cases`` uses. A gas hindcast that reads the
    first positive gas month instead can land on the other side of a vintage
    cutoff.
    """
    if "first_ym" not in meta.columns or well_id not in meta.index:
        return None
    text = meta.loc[well_id, "first_ym"]
    if isinstance(text, pd.Series):
        text = text.iloc[0]
    text = str(text)
    if len(text) < 4 or not text[:4].isdigit():
        return None
    return int(text[:4])


def run_hindcast(wells, production, app_priors=None):
    app_priors = app_priors or {}
    meta = wells.set_index("well_id")
    rows = []
    references = []
    groups = list(production.groupby("well_id", sort=True))
    for number, (well_id, group) in enumerate(groups, start=1):
        if number == 1 or number % 200 == 0 or number == len(groups):
            print(f"hindcast {number}/{len(groups)}", flush=True)
        frame = month_index_frame(group)
        frame["well_id"] = well_id
        frame["play"] = meta.loc[well_id, "play"]
        if "county_name" in meta.columns:
            frame["county"] = str(meta.loc[well_id, "county_name"]).strip().upper()
        well_rows, reference = hindcast_well(
            frame,
            app_prior=app_priors.get(str(well_id)),
            first_year=_metadata_year(meta, well_id),
        )
        rows.extend(well_rows)
        if reference is not None:
            references.append({
                "well_id": well_id,
                "play": meta.loc[well_id, "play"],
                **reference,
            })
    errors = pd.DataFrame(rows)
    return errors, pd.DataFrame(references)


def current_model_diagnostics(errors):
    """Prior use and the median exponent. One row per well and window (the 36-month target)."""
    current = errors[(errors["model"] == "current_app") & (errors["target"] == "36m")].copy()
    notes = []
    for window in WINDOW_ORDER:
        part = current[current["fit_window"] == window]
        ok = part[part["fit_ok"].astype(bool)]
        n = len(part)
        n_ok = len(ok)
        under = int((ok["n_fit_points"] < 3).sum()) if n_ok and "n_fit_points" in ok.columns else 0
        prior_rows = ok[ok["n_fit_points"] < EURPredictor.min_fit_points] if n_ok and "n_fit_points" in ok.columns else ok.iloc[0:0]
        prior = int(len(prior_rows))
        median_m = float(ok["b"].median()) if n_ok and "b" in ok.columns else np.nan
        notes.append({
            "fit_window": window,
            "n_wells": n,
            "n_fit": n_ok,
            "fit_rate": (n_ok / n) if n else np.nan,
            "n_prior": prior,
            "n_underdetermined": under,
            "median_m": median_m,
        })
    return pd.DataFrame(notes)


def _display_scoreboard(table):
    show = table.copy()
    show["model"] = show["model"].map(MODEL_LABEL)
    show["target"] = show["target"].map(TARGET_LABEL)
    show["fit_window"] = show["fit_window"] + " (" + show["fit_months"].astype(int).astype(str) + " mo)"
    for col in ("median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"):
        show[col] = show[col].map(lambda value: _fmt(value, 1))
    show = show.rename(columns={
        "play": "Play",
        "fit_window": "Fit window",
        "target": "Target",
        "model": "Model",
        "n_wells": "Wells",
        "n_scored": "Scored",
        "median_abs_pct_error": "Median abs %",
        "p10_pct_error": "P10 %",
        "p90_pct_error": "P90 %",
        "bias_signed_median_pct": "Bias %",
    })
    columns = ["Play", "Fit window", "Target", "Model", "Wells", "Scored", "Median abs %", "P10 %", "P90 %", "Bias %"]
    return show, columns


def _reference_sentence(references, group=""):
    if references is None or len(references) == 0:
        return "No late-life EUR reference could be computed."
    frac = references["produced_fraction"]
    floored = float(references["tail_was_floored"].mean())
    at_limit = float((frac >= 0.999).mean())
    who = f"{len(references)} {group} wells" if group else f"{len(references)} wells"
    return (
        f"Across {who} the median share of the late-life EUR reference "
        f"already produced is {_fmt(float(frac.median()) * 100, 1)}% "
        f"(P10 {_fmt(float(np.percentile(frac, 10)) * 100, 1)}%, "
        f"P90 {_fmt(float(np.percentile(frac, 90)) * 100, 1)}%). "
        f"{_fmt(at_limit * 100, 1)}% of the wells are already at or below "
        f"{ECONOMIC_LIMIT_BBLPD:.0f} bbl/d, so for those wells the reference is the measured "
        f"cumulative and the tail adds nothing. "
        f"The 6% tail floor was applied on {_fmt(floored * 100, 1)}% of wells."
    )


def _diag_table(diagnostics):
    diag_show = diagnostics.copy()
    diag_show["fit_rate"] = diag_show["fit_rate"].map(lambda value: _fmt(100 * value, 1) if np.isfinite(value) else "n/a")
    if "median_m" in diag_show.columns:
        diag_show["median_m"] = diag_show["median_m"].map(lambda value: _fmt(value, 2))
    diag_show = diag_show.rename(columns={
        "sample": "Sample",
        "fit_window": "Fit window",
        "n_wells": "Wells",
        "n_fit": "Fits",
        "fit_rate": "Fit rate %",
        "n_prior": "Prior",
        "n_underdetermined": "Underdetermined",
        "median_m": "Median m or b",
    })
    return _markdown_table(diag_show, list(diag_show.columns))


def _county_label(name):
    special = {"MCKENZIE": "McKenzie"}
    text = str(name or "").upper()
    if text in special:
        return special[text]
    return text.title()


def _bakken_markdown(source, show, columns, bakken_diagnostics, bakken_references):
    ndic = source.get("ndic") or {}
    if not ndic:
        return "Not scored. Next data source: North Dakota DMR monthly production reports, well-level oil from the free workbooks linked at https://www.dmr.nd.gov/oilgas/mprindex.asp ."
    rule = ndic.get("sample_rule") or {}
    filters = ndic.get("filters") or {}
    days = ndic.get("days_on") or {}
    counties = ", ".join(_county_label(name) for name in rule.get("counties") or [])
    benches = rule.get("benches") or {}
    operator_lines = []
    for play in BAKKEN_PLAYS:
        info = benches.get(play) or {}
        names = ", ".join(item.get("name") or item.get("key") for item in info.get("operators") or [])
        operator_lines.append(
            f"* {play.replace('_', ' ').title()}: {info.get('eligible', 'n/a')} eligible, "
            f"{info.get('sampled', 'n/a')} sampled. Operators: {names or 'n/a'}."
        )
    year_bits = []
    county_bits = []
    for play in BAKKEN_PLAYS:
        years = rule.get("by_play_year", {}).get(play) or {}
        year_bits.append(
            play.replace("_", " ").title()
            + " "
            + ", ".join(f"{year}: {count}" for year, count in years.items())
        )
        counties_found = rule.get("by_play_county", {}).get(play) or {}
        county_bits.append(
            play.replace("_", " ").title()
            + " "
            + ", ".join(f"{_county_label(name)} {count}" for name, count in counties_found.items())
        )
    fraction = days.get("fraction_shorter")
    fraction_text = "n/a" if fraction is None else _fmt(100 * float(fraction), 1)

    def _plain(value):
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return "n/a" if value is None else str(value)

    per_year = rule.get("per_year", "n/a")
    slot = "well" if per_year == 1 else "wells"
    target_bench = rule.get("target_per_bench")
    from backtest.ndic import CORE_COUNTY_CODES, SAMPLE_LADDER, county_name

    ladder_bits = []
    grouped = []
    for step in SAMPLE_LADDER:
        step_counties = tuple(step["counties"])
        if grouped and grouped[-1][0] == step_counties:
            grouped[-1][1].append(step["n_operators"])
        else:
            grouped.append((step_counties, [step["n_operators"]]))
    for step_counties, operator_counts in grouped:
        extra = [code for code in step_counties if code not in CORE_COUNTY_CODES]
        if extra:
            where = "the four core counties plus " + " and ".join(_county_label(county_name(code)) for code in extra)
        else:
            where = "the four core counties"
        ladder_bits.append(f"{', '.join(str(count) for count in operator_counts)} operators in {where}")
    ladder_text = "; ".join(ladder_bits)
    if target_bench:
        published_slot = "well" if rule.get("published_per_year", 1) == 1 else "wells"
        short = rule.get("short_of_target") or {}
        short_bits = [
            f"{play.replace('_', ' ')} is short by {count}"
            for play, count in short.items()
            if count
        ]
        short_text = (" " + " ".join(short_bits) + ".") if short_bits else ""
        selection_rule = (
            f"The sample keeps {counties}. Each bench keeps the published stratum, then adds wells "
            f"until it has {target_bench} or the qualified pool in those counties runs out. "
            f"The stratum is the {rule.get('published_n_operators', 8)} operators with the most eligible "
            f"wells in the four core counties, and {rule.get('published_per_year', 1)} {published_slot} "
            f"per operator, per county, per first-production year, the lowest API10. Widening adds "
            f"operators, then more wells in a cell, then Burke and Divide. The ladder those first steps "
            f"come from is {ladder_text}.{short_text}"
        )
    else:
        selection_rule = (
            f"The sample keeps {counties}. Within each bench it keeps the {rule.get('n_operators', 'n/a')} "
            f"operators with the most eligible wells in those counties, and at most {per_year} {slot} per "
            f"operator, per county, per first-production year, taking the lowest API10 in that cell. "
            f"The operator count is the first step of a fixed ladder that reaches at least "
            f"{rule.get('min_wells', 100)} wells: {ladder_text}."
        )
    bakken_36 = show[(show["Play"].isin(list(BAKKEN_PLAYS))) & (show["Target"] == "36-month cum")]
    diag = ""
    if bakken_diagnostics is not None and len(bakken_diagnostics):
        diag = "\n\n### Bakken fit coverage\n\n" + _diag_table(bakken_diagnostics)
    return f"""Middle Bakken and Three Forks, from the free NDIC monthly production workbooks.

Oil and days on production come from the Oil sheet of one workbook per month. The index that names the files is {ndic.get("index_url", "")}. Each file is `https://www.dmr.nd.gov/oilgas/mpr/YYYY_MM.xlsx`. This cache uses {ndic.get("n_workbooks", "n/a")} workbooks, {ndic.get("first_workbook", "n/a")} through {ndic.get("last_workbook", "n/a")}, {ndic.get("workbook_bytes", "n/a")} bytes in total. Per-file byte counts and SHA-256 are `ndic.workbooks` in `backtest/data/source.json`. The PDF on the same index is the typeset copy of the month. The xlsx is the public workbook. No subscription well-search is used.

The Oil sheet is one row per NDIC file number, which is one well. `Oil` is barrels. `Days` is the number of days the well produced. There is no lease allocation.

Rate. Monthly oil is divided by `Days` when that count is from 1 through the calendar length of the month, inclusive. A missing count, a zero, or a count longer than the month uses the calendar length. RRC rows have no `Days` column, so every RRC rate uses the calendar length. The fit point stays at the calendar midpoint either way. A shut-in month (oil = 0) keeps its place on that calendar and stays out of the rate fit. Cumulative oil, including the 12-, 24-, and 36-month targets, is the sum of monthly barrels. Modified Arps, Duong, and SEPD integrate that producing-day rate across every calendar day, including a partial first month. The app's one-point forecast multiplies the first month by days on production over the calendar length when that ratio is below one, and leaves later months at full uptime.

On this sample the first producing month has a median of {_fmt(days.get("month1_median_days_produced"), 1)} days on production and a median calendar length of {_fmt(days.get("month1_median_calendar_days"), 1)} days ({days.get("month1_n", "n/a")} wells). Across {days.get("producing_months", "n/a")} producing months, {fraction_text}% have fewer days on than calendar days.

Selection. The pool is BAKKEN, BAKKEN/THREE FORKS, or THREE FORKS. Sanish is a separate NDIC pool and is not included. The bench comes from the last token of the well name. Three Forks tokens are TFH, HTF, TF, and the Hess-style T or T2 (`43-35T`, `11T2`). Middle Bakken tokens are MBH, MB, the Hess-style B or B2, and a horizontal H, H2, or HS. One trailing `-R` or `R` is a re-entry marker and is ignored (`1H-R`, `7TFH-R`). A generic H in the THREE FORKS pool is labeled Three Forks. A name with no horizontal designator is dropped. A well whose months disagree on the bench is dropped.

First oil in the first workbook month is dropped. That month is the start of the xlsx record ({ndic.get("first_workbook", "n/a")}), so a well already producing then may have started earlier. From the first oil month through the last oil month, every calendar month has to be present in the workbooks. A zero between two oil months is a shut-in and stays. Months after the last oil month are not history. The well needs at least {_plain(filters.get("min_months", rule.get("min_months")))} of those months, at least {_plain(filters.get("min_first_6_months_oil_bbl"))} bbl in the first six, and no month above {_plain(filters.get("max_single_month_oil_bbl"))} bbl. {ndic.get("qualified", "n/a")} wells pass those gates. Drop counts are `ndic.drop_reasons` in `source.json`.

{selection_rule} Cache built at {ndic.get("built_at", "n/a")}.

{chr(10).join(operator_lines)}

First-production years: {"; ".join(year_bits) if year_bits else "n/a"}.

Counties: {"; ".join(county_bits) if county_bits else "n/a"}.

{_reference_sentence(bakken_references, "Bakken")}

### 36-month cumulative oil

All four models. Median absolute percent error, signed P10 and P90, and signed-median bias.

{_markdown_table(bakken_36, columns)}
{diag}"""


def _blank(value, digits=2):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "n/a"
    return _fmt(float(value), digits)


def _blend90_clause(fold_rows):
    """Describe the 90-day Bone Spring cell the held-out search actually picked."""
    rows = [
        row for row in (fold_rows or [])
        if row.get("play") == "bone_spring" and row.get("w_90") is not None
    ]
    spec = BONE_SPRING_90_BLEND

    def _one(weight, m, a_prior, k):
        if weight <= 0:
            return "the 90-day window stays on the modified hyperbolic"
        return (
            f"the rate is {weight:.2f} times a modified Duong "
            f"(m = {m:.2f}, a shrunk toward {a_prior:.0f} with strength {k:.0f}) "
            f"plus {1.0 - weight:.2f} times the modified hyperbolic"
        )

    if not rows:
        return (
            _one(spec["weight"], spec["m"], spec["a_prior"], spec["k"])
            + ". That is the prior shipped for the app."
        )
    cells = []
    seen = set()
    for row in rows:
        cell = (
            round(float(row["w_90"]), 2),
            round(float(row["m_90"]), 2),
            round(float(row["a_90"]), 1),
            round(float(row["k_90"]), 0),
        )
        if cell not in seen:
            seen.add(cell)
            cells.append(cell)
    if len(cells) == 1:
        weight, m, a_prior, k = cells[0]
        return _one(weight, m, a_prior, k) + ". That is the 90-day cell on every fold."
    bits = ", ".join(
        f"{weight:.2f} (m = {m:.2f}, a toward {a_prior:.0f}, strength {k:.0f})"
        for weight, m, a_prior, k in cells
    )
    return (
        "training folds do not share one 90-day cell. "
        f"The Duong shares picked on those folds are {bits}."
    )


def _fold_markdown(fold_rows):
    if not fold_rows:
        return "No held-out priors were recorded."
    frame = pd.DataFrame(fold_rows)
    show = pd.DataFrame({
        "Play": frame["play"],
        "Fold": frame["fold"].astype(int),
        "Test wells": frame["n_test"].astype(int),
        "Multi": frame["multi"],
        "m": frame["m"].map(lambda value: _fmt(float(value), 2)),
        "a prior": frame["a_prior"].map(lambda value: _fmt(float(value), 1)),
        "k": frame["k"].map(lambda value: _fmt(float(value), 0)),
        "b one": frame["b_one"].map(lambda value: _fmt(float(value), 1)),
        "De one": frame["de_one"].map(lambda value: _fmt(float(value), 2)),
        "180d m": frame["m_180"].map(_blank) if "m_180" in frame.columns else "n/a",
        "180d a prior": frame["a_180"].map(_blank) if "a_180" in frame.columns else "n/a",
        "180d k": frame["k_180"].map(lambda value: _blank(value, 0)) if "k_180" in frame.columns else "n/a",
        "60d+ a": frame["one_a"].map(_blank) if "one_a" in frame.columns else "n/a",
        "60d+ m": frame["one_m"].map(_blank) if "one_m" in frame.columns else "n/a",
        "60d scale": frame["scale_60"].map(lambda value: _blank(value, 3)) if "scale_60" in frame.columns else "n/a",
        "90d scale": frame["scale_90"].map(lambda value: _blank(value, 3)) if "scale_90" in frame.columns else "n/a",
        "180d scale": frame["scale_180"].map(lambda value: _blank(value, 3)) if "scale_180" in frame.columns else "n/a",
        "30d s": frame["anchor_s"].map(lambda value: _blank(value, 2)) if "anchor_s" in frame.columns else "n/a",
        "30d w": frame["anchor_w"].map(lambda value: _blank(value, 2)) if "anchor_w" in frame.columns else "n/a",
        "30d q med": frame["anchor_q"].map(lambda value: _blank(value, 1)) if "anchor_q" in frame.columns else "n/a",
        "60d anchor w": frame["w_60"].map(lambda value: _blank(value, 2)) if "w_60" in frame.columns else "n/a",
        "90d duong w": frame["w_90"].map(lambda value: _blank(value, 2)) if "w_90" in frame.columns else "n/a",
        "90d m": frame["m_90"].map(lambda value: _blank(value, 2)) if "m_90" in frame.columns else "n/a",
        "90d a prior": frame["a_90"].map(lambda value: _blank(value, 1)) if "a_90" in frame.columns else "n/a",
        "90d k": frame["k_90"].map(lambda value: _blank(value, 0)) if "k_90" in frame.columns else "n/a",
        "180d duong w": frame["w_180"].map(lambda value: _blank(value, 2)) if "w_180" in frame.columns else "n/a",
        "peak b": frame["peak_b"].map(lambda value: _blank(value, 1)) if "peak_b" in frame.columns else "n/a",
        "peak de": frame["peak_de"].map(lambda value: _blank(value, 2)) if "peak_de" in frame.columns else "n/a",
    })
    return _markdown_table(show, list(show.columns))



def _eur_ratio_section(rows):
    if not rows:
        return ""
    frame = pd.DataFrame(rows).sort_values(["play", "fold"])
    show = pd.DataFrame({
        "Play": frame["play"],
        "Fold": frame["fold"].astype(int),
        "k": frame["k"].map(lambda value: _fmt(float(value), 0)),
        "Ratio": frame["ratio"].map(lambda value: _fmt(float(value), 3)),
        "Test wells": frame["n_test"].astype(int),
    })
    table = _markdown_table(show, list(show.columns))
    return f"""## Late-life EUR

The 12-, 24-, and 36-month rows are the integral of the forecast rate. They do not use this ratio. The current-app late-life EUR is that 36-month forecast times a held-out per-play ratio. On the other wells of the fold, the ratio is reference EUR divided by actual 36-month oil. The play median is shrunk toward the median of the training wells in a fixed group by n/(n+k), where n is the number of training wells in the play. Wolfcamp, Bone Spring, Eagle Ford, Middle Bakken, and Three Forks share one group. Midland, the DJ Basin, and SCOOP/STACK oil each use only their own wells. SCOOP/STACK stays on the default curve. Oil holds a first-year scale through day 365 and gives that volume back by day 730. The scale is chosen on the other wells of the fold. Gas for that play is not in this ratio. k is chosen on the inner folds of that group's training wells (seed 4860), by the lowest EUR median absolute error. A k already stored for that region and fold is kept when no other k cuts that inner error by more than 0.5 points. A well outside the group is not in the pool and does not choose k. The page keeps the forecast through month 36 and extends the tail after that, starting at the month-36 rate, so the drawn integral matches this EUR.

{table}

"""



def _sample_paragraph(rule):
    core = rule.get("core") or {}
    return (
        f"Core sample, and those wells are kept: at least {core.get('min_months', 'n/a')} continuous months "
        f"from first oil, first production year {core.get('first_year_min', 'n/a')}-{core.get('first_year_max', 'n/a')}, "
        f"up to {core.get('per_year', 'n/a')} wells per year by API, then the longest remaining histories until "
        f"Wolfcamp and Bone Spring each have 40 wells or that pool runs out. Eagle Ford is cut with that same step. "
        f"Expansion adds single-well horizontal oil leases from the same gates with at least "
        f"{rule.get('min_months', 'n/a')} continuous months, first production year "
        f"{rule.get('first_year_min', 'n/a')}-{rule.get('first_year_max', 'n/a')}, up to "
        f"{rule.get('per_year', 'n/a')} wells per year by API, then the longest remaining histories, until each play "
        f"has {rule.get('target_per_play', 'n/a')} wells or the 36-month pool runs out."
    )



def _losing_cells_paragraph(table):
    """Plain-English list of current-app cells that lose to Arps or Duong."""
    app = table[table["model"] == "current_app"]
    lines = []
    for other, label in (("modified_arps", "modified Arps"), ("duong", "Duong"), ("sepd", "SEPD")):
        right = table[table["model"] == other]
        merged = app.merge(right, on=["play", "fit_window", "target"], suffixes=("_app", "_other"))
        lose = merged[
            (merged["n_scored_other"].fillna(0) > 0)
            & merged["median_abs_pct_error_other"].notna()
            & (merged["median_abs_pct_error_app"] > merged["median_abs_pct_error_other"] + 1e-9)
        ]
        for _, row in lose.sort_values(["play", "fit_window", "target"]).iterrows():
            target = TARGET_LABEL.get(row["target"], row["target"])
            play = PLAY_LABEL.get(row["play"], str(row["play"]).replace("_", " ").title())
            lines.append(
                f"{play} at the {row['fit_window']} window on {target} loses to {label}: "
                f"the app is {_fmt(row['median_abs_pct_error_app'], 1)}% against "
                f"{_fmt(row['median_abs_pct_error_other'], 1)}%."
            )
    if not lines:
        return (
            "On this scoreboard the current app does not lose to modified Arps, "
            "Duong, or SEPD in any scored cell.\n\n"
        )
    return (
        "The current app does not beat every baseline in every cell. "
        + " ".join(lines)
        + "\n\n"
    )


def _history_gate_sentence(wells):
    """How many wells in each play have the 108-month history the core sample asked for."""
    if wells is None or "n_months" not in getattr(wells, "columns", []):
        return ""
    frame = wells.copy()
    frame["n_months"] = pd.to_numeric(frame["n_months"], errors="coerce")
    bits = []
    for play in PLAY_ORDER:
        group = frame[frame["play"] == play]
        if group.empty:
            continue
        long = int((group["n_months"] >= 108).sum())
        label = PLAY_LABEL.get(play, str(play).replace("_", " ").title())
        bits.append(f"{label} {long} of {len(group)}")
    if not bits:
        return ""
    return (
        "The published late-life EUR rows score every well that has a reference, "
        "including wells with fewer than 108 months. The reference on a short well is still "
        "measured cumulative plus that exponential tail, not 108 months of measured oil. "
        "Wells with at least 108 months: " + "; ".join(bits) + "."
    )


def _wolfcamp_vintage_section(errors, wells, fold_rows=None):
    """2018+ Wolfcamp against older Wolfcamp, current app, every scored well."""
    if errors is None or wells is None or "first_ym" not in wells.columns:
        return ""
    years = wells.set_index("well_id")["first_ym"].astype(str).str[:4]
    frame = errors[(errors["model"] == "current_app") & (errors["play"] == "wolfcamp")].copy()
    if frame.empty:
        return ""
    frame["well_id"] = frame["well_id"].astype(str)
    frame["first_year"] = frame["well_id"].map(years)
    frame = frame[frame["first_year"].str.fullmatch(r"\d{4}", na=False)]
    if frame.empty:
        return ""
    frame["first_year"] = frame["first_year"].astype(int)
    frame["vintage"] = np.where(frame["first_year"] >= 2018, "2018 or later", "before 2018")
    lines = [
        "## Wolfcamp by first-production year",
        "",
        "Wolfcamp wells with first production in 2018 or later, against wells with first production before 2018. Current app, held out by well. Median absolute percent error and signed-median bias. The newer bucket is the only one multiplied by the vintage factor.",
        "",
        "| Vintage | Wells | Window | Target | Median abs % | Bias % |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    counts = frame.drop_duplicates("well_id").groupby("vintage")["well_id"].nunique().to_dict()
    for vintage in ("before 2018", "2018 or later"):
        part = frame[frame["vintage"] == vintage]
        n_wells = int(counts.get(vintage, 0))
        for window in ("30d", "60d", "90d", "180d"):
            for target in ("12m", "24m", "36m", "eur"):
                cell = part[(part["fit_window"] == window) & (part["target"] == target)]
                values = pd.to_numeric(cell["pct_error"], errors="coerce").to_numpy(dtype=float)
                values = values[np.isfinite(values)]
                if len(values) == 0:
                    continue
                lines.append(
                    f"| {vintage} | {n_wells} | {window} | {TARGET_LABEL.get(target, target)} | "
                    f"{float(np.median(np.abs(values))):.1f} | {float(np.median(values)):.1f} |"
                )
    folds = [
        row for row in (fold_rows or [])
        if row.get("play") == "wolfcamp" and row.get("v_90") is not None
    ]
    if folds:
        bits = []
        for window, key in (("30d", "v_30"), ("60d", "v_60"), ("90d", "v_90"), ("180d", "v_180")):
            values = [row.get(key) for row in sorted(folds, key=lambda row: int(row["fold"]))]
            shown = ", ".join(_fmt(float(value), 2) if value is not None else "n/a" for value in values)
            bits.append(f"{window} {shown}")
        lines.extend([
            "",
            "The factor chosen on each training fold, in fold order, is " + "; ".join(bits) + ". The shipped prior uses the same rule on every Wolfcamp well.",
        ])
    lines.extend(["", _wolfcamp_county_section(fold_rows)])
    return "\n".join(lines) + "\n"


def _wolfcamp_county_section(fold_rows):
    """Fold county factors for the 30-day Wolfcamp curve, and the full-sample choice."""
    folds = [
        row for row in (fold_rows or [])
        if row.get("play") == "wolfcamp"
    ]
    shipped = {}
    path = Path(__file__).resolve().parents[1] / "src" / "play_priors.json"
    if path.exists():
        try:
            table = json.loads(path.read_text()).get("wolfcamp", {})
            county = table.get("county_scales") if isinstance(table, dict) else None
            if isinstance(county, dict) and isinstance(county.get("30d"), dict):
                shipped = county["30d"]
        except (OSError, json.JSONDecodeError):
            shipped = {}
    if not folds and not shipped:
        return ""
    lines = [
        "A Wolfcamp 30-day forecast takes a county factor after the fitted day. "
        "The factor holds through day 365 and those barrels are given back by day 730, so the 24-month and "
        "36-month integrals match the curve without it. Late-life EUR keeps the factor in the tail after month 36. "
        "It is chosen on the other wells of that county. A county needs at least 12 training wells. "
        "A grid point is shrunk toward 1 by n/(n+8), and that shrunk factor is what has to pass. "
        "It has to move that county's training 12-month absolute bias toward zero by more than 2 points, "
        "without raising any training horizon's median absolute error by more than 0.5 points at 12 months "
        "or 1 point otherwise, on the county wells or on every 30-day training well. "
        "Wells with at least 108 months must not get worse at any horizon. "
        "A well with no county stays at 1 and is still in that play check and in the ratio. Absolute bias "
        "on either set cannot grow by more than 10 points. Among the factors that pass, the one closest to 1 "
        "whose 12-month absolute bias is within 1 point of the best factor is kept. The counties are applied "
        "together, and the smallest move is dropped until every chosen county, the whole play, and the "
        "108-month wells still pass. Other plays stay at 1. "
        "The late-life ratio's shrinkage is chosen on the 36-month integral, which no longer carries the county "
        "factor. The published EUR multiplies that integral by the ratio and then by the county factor. "
        "Gas and water priors do not carry the factor.",
    ]
    if shipped:
        shown = ", ".join(f"{name} {float(value):.3f}" for name, value in sorted(shipped.items()))
        lines.append(f"The shipped prior, fit on every Wolfcamp well, is {shown}.")
    if folds:
        lines.append("The factor chosen on each training fold, in fold order:")
        for row in sorted(folds, key=lambda item: int(item["fold"])):
            text = row.get("county_30") or "1"
            lines.append(f"* Fold {int(row['fold'])}: {text or '1'}.")
    return "\n".join(lines)


def render_report(
    source, wells, table, diagnostics, references, bakken_diagnostics=None,
    fold_rows=None, eur_ratio_rows=None, eur_subset_note="", insample_note="",
    vintage_note="",
):
    counts = wells.groupby("play").size().to_dict()
    count_text = ", ".join(f"{play} {counts.get(play, 0)}" for play in RRC_PLAYS)
    rule = source.get("sample_rule") or {}
    rrc_counts = "\n".join(
        f"| {PLAY_LABEL[play]} | {counts.get(play, 0)} |"
        for play in RRC_PLAYS
    )
    show, columns = _display_scoreboard(table)
    headline = show[
        (show["Target"] == "36-month cum")
        & (show["Model"].isin(["current app", "modified Arps", "Duong"]))
    ]
    sections = []
    for play in RRC_PLAYS + BAKKEN_PLAYS + NEW_PLAYS:
        part = show[show["Play"] == play]
        if part.empty:
            continue
        sections.append(f"### {PLAY_LABEL.get(play, play.replace('_', ' ').title())}\n\n" + _markdown_table(part, columns))

    if len(references):
        texas_refs = references[references["play"].isin(list(RRC_PLAYS))]
        bakken_refs = references[references["play"].isin(list(BAKKEN_PLAYS))]
    else:
        texas_refs = references
        bakken_refs = references
    ref_line = _reference_sentence(texas_refs, "Texas")
    diag_md = _diag_table(diagnostics)
    bakken_section = _bakken_markdown(source, show, columns, bakken_diagnostics, bakken_refs)
    ndic = source.get("ndic") or {}
    if ndic:
        bakken_counts = "\n".join(
            f"| {play.replace('_', ' ').title()} | {counts.get(play, 0)} |"
            for play in BAKKEN_PLAYS
        )
        bakken_sample = (
            "\n"
            + ", ".join(f"{play.replace('_', ' ').title()} {counts.get(play, 0)}" for play in BAKKEN_PLAYS)
            + " horizontal wells from NDIC file numbers. The Bakken section records the operator, county, and vintage cut.\n\n"
            + "| Play | Wells |\n| --- | --- |\n"
            + bakken_counts
        )
        bakken_pointer = (
            "North Dakota Bakken wells are in this cache as Middle Bakken and Three Forks. "
            "The workbook URLs, the days-on rate, and the sample rule are in the Bakken section."
        )
    else:
        bakken_sample = ""
        bakken_pointer = (
            "North Dakota NDIC / DMR Bakken production is not in this cache. The free public series is one monthly "
            "workbook at a time ([monthly production report index](https://www.dmr.nd.gov/oilgas/mprindex.asp)), "
            "not a single well-history file."
        )
    extra_rows = []
    if source.get("midland"):
        extra_rows.append(f"| Midland | {counts.get('midland', 0)} |")
    if source.get("dj"):
        extra_rows.append(f"| DJ Basin | {counts.get('dj_basin', 0)} |")
    if extra_rows:
        mid_rule = (source.get("midland") or {}).get("sample_rule") or {}
        dj_rule = (source.get("dj") or {}).get("sample_rule") or {}
        new_sample = (
            f"\nMidland is {counts.get('midland', 0)} Spraberry and Wolfcamp single-well leases in six "
            f"Midland Basin counties. DJ Basin is {counts.get('dj_basin', 0)} horizontal Niobrara and "
            f"Codell wells from the free Colorado ECMC downloads. "
            f"Midland keeps at least {mid_rule.get('min_months', 108)} continuous months from first oil in "
            f"{mid_rule.get('first_year_min', 2012)}-{mid_rule.get('first_year_max', 2017)}, up to "
            f"{mid_rule.get('per_year', 20)} wells per year, then the longest histories, until "
            f"{mid_rule.get('target', counts.get('midland', 0))} wells or that pool runs out. "
            f"DJ Basin keeps at least {dj_rule.get('min_months', 108)} continuous months from first oil in "
            f"{dj_rule.get('first_year_min', 2012)}-{dj_rule.get('first_year_max', 2017)}. "
            "The file hashes are `midland` and `dj` in `backtest/data/source.json`.\n\n"
            + "| Play | Wells |\n| --- | --- |\n"
            + "\n".join(extra_rows)
        )
    else:
        new_sample = ""
    scoop_n = counts.get("scoop_stack", 0)
    scoop_sample = ""
    if scoop_n:
        scoop_sample = (
            f"\nSCOOP/STACK is {scoop_n} horizontal Woodford and Meramec wells. "
            "The section at the end records the single-well PUN rule, the county round-robin, "
            "and the score against modified Arps.\n\n"
            "| Play | Wells |\n| --- | --- |\n"
            f"| SCOOP/STACK | {scoop_n} |\n"
        )
    haynesville_n = int((source.get("haynesville") or {}).get("n_wells") or 0)
    haynesville_sample = ""
    if haynesville_n:
        haynesville_sample = (
            f"Haynesville is {haynesville_n} single-well horizontal gas leases in East Texas, "
            "from the same free RRC PDQ dump. The Haynesville section records the county and field rules "
            "and the score against modified Arps.\n\n"
            "| Play | Wells |\n| --- | --- |\n"
            f"| Haynesville | {haynesville_n} |\n"
        )

    pdq_url = source.get("pdq_url", "")
    permit_url = source.get("horizontal_permits_url", "")
    from backtest.streams import stream_markdown

    stream_note = stream_markdown()
    blend90_clause = _blend90_clause(fold_rows)
    return f"""# Backtest scoreboard

Regenerate this file and `backtest/results/scoreboard.csv` from the cached wells with:

```bash
python -m backtest.run_scoreboard
```

Rebuild the cache from the public RRC and NDIC files with:

```bash
python -m backtest.fetch_public
```

The fetch downloads the PDQ dump and the horizontal-permit file into `$BACKTEST_RAW` (default `/tmp/rrc`), and the NDIC monthly workbooks into `$BACKTEST_RAW/ndic`. Those archives are not committed. The scoreboard command reads only `backtest/data/`. `python -m backtest.fetch_public --only ndic` rebuilds the Bakken files and leaves the Texas CSVs in place. `python -m backtest.fetch_public --only midland` rebuilds the Midland files from that same PDQ dump. `python -m backtest.fetch_public --only dj` rebuilds the DJ Basin files from the ECMC downloads in `$BACKTEST_RAW/ecmc`.

## Sample

{count_text} single-well oil leases. {_sample_paragraph(rule)}

| Play | Wells |
| --- | --- |
{rrc_counts}
{bakken_sample}
{new_sample}
{scoop_sample}
{haynesville_sample}
## Where the data comes from

Oil volumes are lease-month `LEASE_OIL_PROD_VOL` from the RRC Production Data Query dump (`PDQ_DSV.zip`, table `OG_LEASE_CYCLE_DATA_TABLE`).

* Dump: {pdq_url}
* Layout manual: {source.get("pdq_manual_url", "")}
* File bytes: {source.get("pdq_bytes", "n/a")}
* SHA-256: `{source.get("pdq_sha256", "n/a")}`

A lease is kept only when `OG_WELL_COMPLETION` lists exactly one API and the RRC horizontal drilling permit file (`daf318`) validates that same API, on that same lease, as an oil well in a Wolfcamp, Bone Spring, or Eagle Ford field. There is no allocation of multi-well leases. Spraberry field names, and field names that cite more than one of those plays, are excluded. Gas-well condensate is not in this scoreboard. Eagle Ford uses the same single-well rule as the Permian plays. The field name has to contain Eagle Ford (`EAGLE FORD` or `EAGLEFORD`) and no other scored play.

* Permits: {permit_url}
* Layout manual: {source.get("horizontal_permits_manual_url", "")}
* File bytes: {source.get("horizontal_permits_bytes", "n/a")}
* SHA-256: `{source.get("horizontal_permits_sha256", "n/a")}`

Wolfcamp and Bone Spring are RRC District 08 and 8A (internal district numbers 10 and 11). Eagle Ford is Districts 1, 2, 3, 4, and 5 (internal 01, 02, 03, 04, and 05), which is where the oil horizontal permits in `daf318` sit. Cache built at {source.get("built_at", "n/a")}.

The PDQ lease cycle does not report days on production. Average daily rate is monthly oil divided by the number of calendar days in that month. A well that produced for part of the month is treated as if it produced all month, which pulls the rate down. Months of zero oil after the last month with oil are dropped: the dump writes the still-open reporting cycle as zero on essentially every lease. A zero month between two producing months is kept as a shut-in.

Keeping only single-well leases drops the multi-well allocation leases that hold most modern pad wells. The sample is the population RRC lets you score without inventing an allocation, and it tilts toward leases that stayed one well.

{bakken_pointer}

## Hindcast

Months are counted from the first month with oil greater than zero. Nominal day windows use the nearest month count, because the source is monthly:

| Nominal window | Months fit | Why |
| --- | --- | --- |
| 30 days | 1 | one calendar month is the closest bin RRC reports |
| 60 days | 2 | two calendar months |
| 90 days | 3 | three calendar months |
| 180 days | 6 | six calendar months |

Each producing month is placed at its calendar midpoint, in days since the start of the first producing month. Shut-in months (oil = 0) stay on that calendar so later midpoints keep the gap, and they are left out of the rate fit. Actual cumulative oil is the sum of reported monthly oil, including zeros. When a month reports days on production between 1 and the calendar length, the rate is monthly oil divided by that count. A missing count, a zero, or a longer count uses the calendar length. NDIC and the Colorado ECMC production reports supply that count. RRC does not, so RRC and Midland rates use the calendar length.

Targets are actual cumulative oil at 12, 24, and 36 months, and a late-life EUR reference. The reference is cumulative oil through the last reported month plus the remaining oil from an exponential decline fit to the last 24 months (at least 12 of them producing). It does not require 108 months of measured cumulative. A well under 108 months still gets a reference when the 24-month tail has 12 producing months. The exponential stops at {ECONOMIC_LIMIT_BBLPD:.0f} bbl/d or 40 years. If the fitted tail is flatter than a {DMIN_EFFECTIVE_ANNUAL:.0%} effective annual decline, or is still rising, the tail is replaced by that 6% floor. {ref_line} This reference is not measured ultimate recovery. {_history_gate_sentence(wells)} On a shale well that is still in transient flow, the floor cuts the tail and the exponential ignores a hyperbolic b, so the reference can sit below a real EUR.

Historical audit of the 227-well cache (Wolfcamp, Bone Spring, Middle Bakken, and Three Forks) that this scoreboard expands, checked once against the model EUR and left unchanged. These counts are not recomputed from whatever files the scoreboard loads, so a Texas-only cache still prints this paragraph and does not drop the Three Forks figures. The model uses the same 50 bbl/d limit and the same 6% terminal decline. Its time cap is {APP_FORECAST_DAYS} days from first production. The reference cap is 40 years from the last producing month. Rebuilding the tail with only the days left until day {APP_FORECAST_DAYS} changes 1 of those 227 wells, by 2.6% of that well's reference. Median remaining oil is zero: 89.4% of those wells are already at or below 50 bbl/d, so the reference is the measured cumulative, not an Arps tail. Oil reported after the last month still at or above 50 bbl/d is a median 8.5% of cumulative. The forecast does not count barrels below that limit. Dropping that oil and using the model's time cap would shrink the reference by about 9% and move current-app EUR bias by about 5 to 13 points (Wolfcamp 90-day -60.7 to -50.7, Bone Spring 90-day -84.1 to -73.0, Three Forks 180-day -35.3 to -26.1). The same change pushes high baselines further high (Wolfcamp 90-day modified Arps +284.5 to +301.4). The low bias would remain, and the dropped barrels were reported, so the reference stays the measured cumulative plus the exponential tail.

## Models


* **current app** — `EURPredictor.predict` in `src/eur_predictor.py`. With two or more rates this is a modified Duong curve, `q(t) = q1 * t^(-m) * exp(a/(1-m) * (t^(1-m) - 1))`, unless the held-out search keeps the legacy modified hyperbolic for that play. m, the shrinkage target for a, and the shrinkage strength are a play prior. They are not fit on the well being forecast. Bone Spring at the 90-day window is the exception that is neither curve alone: {blend90_clause} The 60-day Bone Spring window stays on the modified hyperbolic even when the play prior is Duong. SCOOP/STACK gas uses one structural prior for wells with first production in 2015 or earlier and another for later wells, each chosen on the other wells of the fold. A 60-day window on that play stays on the modified hyperbolic. A failed fit on that window is left unscored. A 60-day forecast can also be re-leveled through the last observed rate. The factor is that rate over the app's rate at the last fitted day, and it fades to 1 by a day chosen on the other wells (365 or 730). Bone Spring oil does not use that fade. Its 60-day prior holds the same last-rate factor through day 365, then gives those barrels back by day 730, so the integral there matches the unreanchored curve. When the second month is above the first, that pair is not a decline. The forecast is then the modified-hyperbolic type curve through the second rate. b and the decline are chosen on the other wells from the one-point grids. The decline is ``dmin_per_day`` of that grid value, which is the exponential conversion, so the shipped b = 0.8 and de = 0.90 hyperbola drops about 72.9% in its first year. The anchor blend and the year re-anchor are not applied to that pair. The rate stays at least 5% of the unreanchored rate. Gas and water do not use it. A candidate has to keep every training horizon within 2 points and cut the training 12-month error by more than 0.5 points. A partial first month makes the second month look like a rise, and a two-point Duong fit on that pair runs high. The hyperbolic is then blended with the 30-day anchored type curve, which uses only the first rate. The anchor share is chosen on the other wells of the fold. A share has to stay within 2 points of the unblended hyperbolic on every horizon, including late-life EUR. The lowest equal-weight sum of the 12-, 24-, 36-month, and EUR median absolute errors wins. At 180 days the same grid is scored on that window alone. Modified Duong replaces the hyperbolic there when the training 36-month error falls by more than 2 points without raising another horizon on that window by more than 2. A fold that fails the gate stays on the hyperbolic. That prior is not the 90-day blend. The modified Duong is then blended with an unconstrained Duong fit on the same window, the curve the Duong baseline fits. The unconstrained share is chosen on the other wells by the lowest training 12-month median absolute error, without raising any training horizon by more than 2 points. The tail scale stays on the modified piece. The unconstrained piece has no terminal decline. `blend_weight` on the result is the Duong share. On a blend, qi, di, and b stay the hyperbolic parameters, and q1, a, and m are the Duong parameters. The rate switches to exponential once its nominal decline flattens through a {EURPredictor.dmin_effective_annual:.0%} effective annual minimum. On these wells that handoff is after the rate has already fallen through 50 bbl/d, so it does not move 36-month oil. After the last fitted day a multi-point forecast is multiplied by a play-and-window scale. The scale is chosen on the other folds. It is the training value that moves 36-month signed bias toward zero without raising any training horizon's median absolute error by more than 1 point. Oil and water then shrink that scale toward 1 by n/(n+8), where n is the number of months in the window. That is the weight an n-month Duong fit already gives its own a against a strength-8 prior. When the gas search pins a window to the top of the grid, that scale stays shrunk through day 365 and ramps to a late scale, chosen on the training wells, by day 730. Casinghead gas/oil rises after the fit window, and applying the capped scale from the fit day lifts month 12 on wells that are already high. An interior gas scale still shrinks from the fit day. Bone Spring gas can hold a further scale through day 365 and give that volume back by day 730. The scale and the first-production year are chosen on the training wells. It has to cut the training 12-month error by more than 2 points, and the 108-month subset cannot get worse. Wolfcamp wells with first production in 2018 or later take one more factor after the fitted day, on top of that scale. It is chosen on the other wells of that vintage and window. A candidate has to move those wells' training 36-month signed bias toward zero by more than 2 points. It cannot raise the training 12-month median absolute error by more than 0.5 points, or any other training horizon by more than 1 point, on those wells or on every training well of the window. Absolute bias on either set cannot grow by more than 10 points. Among the factors that pass, the smallest one whose 36-month absolute bias is within 1 point of the best factor is kept. The factor is not shrunk toward 1. On a 90-day window the n/(n+8) weight would keep about a quarter of it, which does not move this bias. One positive rate takes the vintage factor. The play tail scale still leaves a one-rate fit alone. An older Wolfcamp well, a well with no first-production year, and every other play stay at 1. One positive rate on a window of 60 days or longer is not given that tail scale. One positive rate on the 30-day window is a modified-hyperbolic type curve (b and a first-year effective decline from the same prior). Before the curve is anchored, the observed rate is multiplied by `s * (q_median / q) ** w`. `q_median` is the median first-month rate of the other wells. `s` and `w` are chosen on those wells from a fixed grid. DJ Basin water uses a 0.05 step for `s` from 0.80 to 1.20. Every other play uses a 0.10 step. A cell has to keep every training horizon's median absolute error within 1 point of the unanchored type curve, and the lowest 36-month median absolute error wins. The factor is clipped to 20. At `w = 0` this is a uniform play scale. That uniform scale does not survive the 1-point gate at a size that moves 36-month oil, because the same factor that lifts the low rates also lifts the high ones. Positive `w` pulls a low rate up and a high rate down. On Wolfcamp the rate after the fitted day is then multiplied by a county factor through day 365. Those barrels are given back by day 730, so months 24 and 36 match the curve without the factor. Late-life EUR keeps the factor in the tail after month 36. The factor is chosen on the other wells of that county, shrunk toward 1 by n/(n+8), and the shrunk factor has to pass on every training horizon and on the wells with at least 108 months. Other plays stay at 1. A missing county stays at 1. One positive rate on a window of 60 days or longer is a modified Duong type curve. m and a are the median rate profile of the other wells in the play, fit through month 36, and only q1 is scaled through the observed rate. The same profile was scored on the 30-day window and rejected; that comparison is below. When that month has fewer days on production than calendar days, the forecast rate during the month is multiplied by that ratio. The 12-, 24-, and 36-month forecasts are the integral of the rate, in barrels, through the last day of the target month, using `numpy.trapezoid` on days 1..T. Those horizons do not stop at the economic limit. The app EUR is the 36-month integral times a held-out per-play ratio of reference EUR to actual 36-month oil. The curve through month 36 is that integral's rate. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches the EUR. See Late-life EUR below. MBO is the barrel total divided by 1,000. The rows below are 5-fold held out by well inside each play (hash order, seed 4860). A test well's prior is chosen on the other wells of that fold only. The Bone Spring 60-day share has to stay within 2 points of the unblended curve on every horizon, and the lowest equal-weight sum of the 12-, 24-, 36-month, and late-life EUR errors wins. Baselines are not held out. `src/play_priors.json` is the full-sample prior for the interactive app. Wolfcamp and Eagle Ford in that file are the retune fit on this well set. Every other play, and the gas and water files, are the priors shipped on main. This table does not read that file.* **modified Arps** — hyperbolic with b limited to [{B_MIN}, {B_MAX}], then exponential once instantaneous nominal decline reaches a {DMIN_EFFECTIVE_ANNUAL:.0%} effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Integral stops at {ECONOMIC_LIMIT_BBLPD:.0f} bbl/d or {APP_FORECAST_DAYS} days. This is the modified hyperbolic PHDwin and ARIES expose. It does not use the app's one-point prior, so a window with one positive rate is unscored.* **Duong** — `q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )`, with m in (1.001, 1.70] and a in (0, 10]. Needs at least three positive rates.
* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.
* **flow regime** — transient linear flow `q(t) = q1 * t^(-n)` with n near 0.5, then exponential or low-b hyperbolic decline after `t_elf`. The early window sets q1 and n. `t_elf` and the post-boundary decline are a held-out per-play prior from training wells whose full history shows the regime change (5-fold by well, seed 4860). EUR is the integral to 50 per day or 30 years, not the 36-month ratio.
* **flow blend** — `(1 - w)` times the current app plus `w` times the flow regime. `w` for a fold is fit on the other folds only, and each training well's flow prior also excludes that well's own fold. A weight that raises 12-, 24-, or 36-month error at all, or grows absolute bias on those horizons at all, is dropped. Late-life EUR may rise by 2 points and its absolute bias may grow by 10. The page ships the same rule on every well of the play. `src/play_priors.json` is not that file and is left as the full-sample structural prior. The current app keeps a play and window only when the held-out late-life EUR falls by at least 2 points, no horizon is more than 2 points worse, held-out EUR absolute bias does not grow by more than 10 points, and a play that has wells under 108 months does not get worse on the 108-month subset. The reported blend EUR is that volume blend, not a second integral of the drawn curve.

Percent error is `(forecast - actual) / actual * 100`. Positive means the forecast is high. Median percent error in the tables is the median of the absolute percent errors. Bias is the median of the signed percent errors. P10 and P90 are the 10th and 90th percentiles of the signed errors. A well counts as scored only when that model returned a finite forecast and the actual is positive. `Wells` is every cached well in the play. `Scored` is the subset with a forecast.

The Duong cells above are not filtered. Separately, some of those scored fits are still rising at the last observation: nominal decline is negative there, or the fitted rate at the first observation is under 10% of that observed rate. q1 is the rate at day 1 and is not that comparison. Of the wells with at least three rates, that count is Bone Spring 93 of 211 at 90 days and 27 of 222 at 180 days, Wolfcamp 85 of 218 and 34 of 238, Eagle Ford 69 of 235 and 12 of 240, Middle Bakken 24 of 108 and 13 of 120, Three Forks 16 of 107 and 13 of 120, Midland 63 of 238 and 5 of 240, DJ Basin 51 of 120 and 3 of 120, and SCOOP/STACK 82 of 236 and 13 of 240.

{_eur_ratio_section(eur_ratio_rows)}
## Headline: 36-month cumulative oil

Current app, held out by well, against modified Arps and Duong. Median absolute percent error, signed P10 and P90, and signed-median bias.

{_markdown_table(headline, columns)}

{_losing_cells_paragraph(table)}
{vintage_note}
{eur_subset_note}
## Full scoreboard

{"\n\n".join(sections)}

## Current app fit coverage

The app returns a forecast for every well with a positive rate. One positive rate is the type-curve prior and is counted below as prior and as underdetermined (`n_fit_points` < 3). `Median m or b` is the median of the value stored as `b`: Duong m on a multi-point fit or on a 60-day-and-longer one-point profile, or the hyperbolic b on a 30-day one-point prior. Duong and SEPD are not fit on fewer than three positive rates. Modified Arps is not fit on fewer than two and does not use the prior.

{diag_md}

## Held-out priors

Each row is the prior fit on the other folds and then applied to the test wells. Bone Spring's 30-day anchor is re-chosen on that fold. Keeping the anchor from the original wells (s = 1.3, w = 0.5, median first-month rate 118 bbl/d) is why Bone Spring 30-day 36-month error moved from 48.0 to 53.5 with bias −46: the 102 added wells have a median first-month rate of 159, and that old anchor under-forecasts them. Re-choosing the anchor (s = 2.4, w = 0.8) brings the cell to 44.7 with bias −15.6. The 60-day share shipped for the app is 0.20, the equal-weight choice on every Bone Spring well once that anchor is in place. `Multi` is `duong` or `legacy`. `De one` is the 30-day one-point first-year effective decline. `60d+ a` and `60d+ m` are the modified Duong profile for a single rate on a window of 60 days or longer. `60d anchor w` is the 30-day anchor share in the Bone Spring 60-day blend, chosen on the training wells by the equal-weight sum of 12-, 24-, 36-month, and late-life EUR error. This file is a re-run of that search. An earlier board tracked the full-sample 0.20 share on every Bone Spring 60-day well. The folds are 0, 0.10, 0.20, 0.20, and 0.20. Fold 0 stays at 0 because every positive share raises its training 12-month error by more than 2 points. Oil cells that moved by more than 0.5 points on the re-run: Bone Spring 60-day 36-month 48.62 to 38.23 and EUR 49.22 to 43.99, Bone Spring 60-day 12-month 31.54 to 32.54, Middle Bakken 30-day 36-month 27.06 to 27.99, 60-day 12-month 21.31 to 23.12, 60-day 24-month 26.78 to 25.92, 60-day 36-month 29.88 to 29.31, 60-day EUR 37.09 to 38.66, 90-day 12-month 18.91 to 19.60, 90-day 36-month 25.47 to 23.89, 90-day EUR 34.76 to 33.77, 180-day 24-month 19.44 to 18.25, 180-day 36-month 23.57 to 20.20, and 180-day EUR 32.30 to 30.39. The last-rate re-level is on top of that board. It moves Wolfcamp 60-day 36-month oil from 38.56 to 36.53, Eagle Ford from 25.83 to 24.87, and the DJ Basin from 30.18 to 26.07. The largest step the other way is Middle Bakken 180-day EUR, 30.39 to 31.28.

{_fold_markdown(fold_rows or [])}

The same Duong profile was applied to the 30-day window on the previous sample (120 wells in each Texas play, 68 Middle Bakken, 47 Three Forks), held out on that split, and rejected. 36-month median absolute error and bias moved from 38.0 / -3.4 to 70.7 / -0.5 on Wolfcamp, from 48.7 / -31.6 to 74.1 / -3.8 on Bone Spring, from 41.9 / -17.8 to 77.1 / +6.3 on Eagle Ford, from 33.2 / -4.3 to 59.0 / +0.7 on Middle Bakken, and from 26.7 / -9.1 to 59.2 / +1.1 on Three Forks. Twelve- and 24-month median absolute errors rose by more than 2 points on every play. The 30-day window keeps the anchored hyperbolic type curve.

On the 227-well cache, before this expansion, a uniform multiplicative scale on that same unanchored type curve was also rejected. Chosen on the other folds to cut 36-month bias without raising any training horizon's median absolute error by more than 1 point, then shrunk by 1/(1+8), it left 36-month median absolute error at 58.4 on Wolfcamp, moved Bone Spring from 55.8 to 57.4, Middle Bakken from 53.2 to 53.0, and left Three Forks at 47.7. The largest move was Wolfcamp 24-month, from 56.6 to 58.5. Dropping the shrinkage made it worse: Wolfcamp 36-month went to 68.6 and Wolfcamp 24-month rose by 11.9 points. The raw scale the slack would allow is too small to matter, and a scale large enough to center the bias widens the spread.

On that same 227-well cache, refitting b and the first-year decline on a wider grid, held out, with the same 1-point slack, missed the bar. The largest regression was Middle Bakken late-life EUR, 70.8 to 75.2. Wolfcamp 36-month went from 58.4 to 59.6. Subtracting a held-out cleanup allowance from Bakken days-on (and leaving a full month alone) improved Middle Bakken 36-month from 53.2 to 44.4 and did not move the other plays, because Texas has no days-on column and Three Forks' folds kept an allowance of zero. That is smaller than the rate anchor, and the anchor already lifts the short months, which are the low-rate months. Shifting the Bakken clock so production starts at the end of a partial month changed Middle Bakken 36-month from 53.2 to 53.2 and raised the 12-month error by 0.6. A median analog proportional to the first-month rate, with no damping, centered the bias and raised every play's 36-month error: Wolfcamp 58.4 to 65.8, Bone Spring 55.8 to 60.2, Middle Bakken 53.2 to 58.5, Three Forks 47.7 to 52.4. Wolfcamp 24-month rose by 12.2 points. The anchor keeps the type curve and damps the first-month rate toward that median, so one noisy month does not set the whole forecast.

## Bakken

{bakken_section}

{insample_note}
{stream_note}
"""


def _well_years(wells):
    """First-production year and history length, keyed by well id."""
    years = {}
    months = {}
    if wells is None or "well_id" not in wells.columns:
        return years, months
    first = wells["first_ym"] if "first_ym" in wells.columns else pd.Series("", index=wells.index)
    history = wells["n_months"] if "n_months" in wells.columns else pd.Series(np.nan, index=wells.index)
    for well_id, text, count in zip(wells["well_id"], first, history):
        key = str(well_id)
        text = str(text)
        if len(text) >= 4 and text[:4].isdigit():
            years[key] = int(text[:4])
        months[key] = pd.to_numeric(count, errors="coerce")
    return years, months


def _write_eur_vintage(priors, errors, years, months):
    """Store the full-sample year factors the page multiplies into the EUR ratio."""
    from backtest.eur_ratio import OIL_RATIO_PLAYS, shipped_vintage
    from backtest.priors import write_shipped_priors

    chosen = shipped_vintage(errors, years, months, ratio_plays=OIL_RATIO_PLAYS)
    for play, prior in list(priors.items()):
        if not isinstance(prior, dict):
            continue
        spec = chosen.get(play)
        if spec is None:
            prior.pop("eur_vintage", None)
            prior.pop("eur_vintage_k", None)
            continue
        prior["eur_vintage"] = spec["years"]
        prior["eur_vintage_k"] = float(spec["k"])
    write_shipped_priors(priors)


def _apply_shipped_eur(errors, priors):
    """Replace current-app EUR with the 36-month forecast times the ratio in the prior file."""
    month = errors[(errors["model"] == "current_app") & (errors["target"] == "36m")][
        ["well_id", "fit_window", "forecast_bbl"]
    ].rename(columns={"forecast_bbl": "forecast_36"})
    eur = errors[(errors["model"] == "current_app") & (errors["target"] == "eur")].copy()
    eur = eur.merge(month, on=["well_id", "fit_window"], how="left")
    eur["ratio"] = eur["play"].map(lambda name: (priors.get(str(name)) or {}).get("eur_ratio"))
    ok = eur["forecast_36"].notna() & eur["ratio"].notna() & (eur["actual_bbl"] > 0)
    eur.loc[ok, "forecast_bbl"] = eur.loc[ok, "forecast_36"] * eur.loc[ok, "ratio"].astype(float)
    eur.loc[ok, "pct_error"] = (
        (eur.loc[ok, "forecast_bbl"] - eur.loc[ok, "actual_bbl"]) / eur.loc[ok, "actual_bbl"] * 100.0
    )
    kept = errors[~((errors["model"] == "current_app") & (errors["target"] == "eur"))]
    return pd.concat([kept, eur.drop(columns=["forecast_36", "ratio"])], ignore_index=True)


def _eur_subset_note(errors, wells):
    """EUR on every well, and again on wells with at least 108 months, for plays that have both."""
    if errors is None or wells is None or "n_months" not in wells.columns or errors.empty:
        return ""
    months = pd.to_numeric(wells.set_index("well_id")["n_months"], errors="coerce")
    long_ids = set(months[months >= 108].index.astype(str))
    app = errors[(errors["model"] == "current_app") & (errors["target"] == "eur")].copy()
    app["well_id"] = app["well_id"].astype(str)
    lines = [
        "The late-life EUR rows in the scoreboard include every well with a reference. Where a play also has wells under 108 months, the same EUR restricted to wells with at least 108 months is:",
        "",
        "| Play | Window | All wells | Abs % | 108+ wells | Abs % |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    wrote = False
    for play in ("wolfcamp", "bone_spring", "eagle_ford"):
        if play not in set(app["play"]):
            continue
        for window in ("30d", "60d", "90d", "180d"):
            cell = app[(app["play"] == play) & (app["fit_window"] == window)]
            values = pd.to_numeric(cell["pct_error"], errors="coerce").to_numpy(dtype=float)
            values = values[np.isfinite(values)]
            long = cell[cell["well_id"].isin(long_ids)]
            long_values = pd.to_numeric(long["pct_error"], errors="coerce").to_numpy(dtype=float)
            long_values = long_values[np.isfinite(long_values)]
            if len(values) == 0 or len(long_values) == 0 or len(long_values) == len(values):
                continue
            label = PLAY_LABEL.get(play, play)
            lines.append(
                f"| {label} | {window} | {len(values)} | {float(np.median(np.abs(values))):.1f} "
                f"| {len(long_values)} | {float(np.median(np.abs(long_values))):.1f} |"
            )
            wrote = True
    if not wrote:
        return ""
    return "\n".join(lines) + "\n"


FLOW_HOLD_PATH = RESULTS_DIR / "flow_hold.csv"


def _load_flow_hold():
    """Fold weights and flow-regime forecasts, kept outside ``well_errors.csv``.

    ``main`` replaces that file on every run. The hold file is the copy the
    blend is reapplied from, so a second run still has the candidate rows.
    """
    if not FLOW_HOLD_PATH.exists():
        return None
    frame = pd.read_csv(FLOW_HOLD_PATH, dtype={"well_id": str})
    needed = {"well_id", "play", "fit_window", "target", "weight", "flow_bbl"}
    if not needed.issubset(frame.columns):
        return None
    return frame


def _keep_shipped_flow_blends(errors):
    """Reapply the frozen oil flow weights to the new current-app forecasts.

    A new regime search on a moved 60-day baseline would adopt a different cell.
    """
    from backtest.flow_regime import load_adoption

    hold = _load_flow_hold()
    adopted = load_adoption().get("oil") or {}
    if hold is None or not adopted:
        return errors
    updated = errors.copy()
    updated["well_id"] = updated["well_id"].astype(str)
    for play, windows in adopted.items():
        if not isinstance(windows, dict):
            continue
        for window, cell in windows.items():
            if not isinstance(cell, dict) or cell.get("model") != "flow_blend":
                continue
            saved = hold[(hold["play"] == play) & (hold["fit_window"] == window)]
            if saved.empty:
                continue
            flow = saved.set_index(["well_id", "target"])
            mask = (
                (updated["model"] == "current_app")
                & (updated["play"] == play)
                & (updated["fit_window"] == window)
            )
            for index in updated.index[mask]:
                well_id = str(updated.at[index, "well_id"])
                key = (well_id, updated.at[index, "target"])
                if key not in flow.index:
                    continue
                row = flow.loc[key]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[0]
                share = float(row["weight"])
                flow_forecast = float(row["flow_bbl"])
                app_forecast = updated.at[index, "forecast_bbl"]
                actual = updated.at[index, "actual_bbl"]
                if share <= 0.0 or not np.isfinite(share) or not np.isfinite(flow_forecast) or not np.isfinite(app_forecast):
                    continue
                forecast = (1.0 - share) * float(app_forecast) + share * flow_forecast
                updated.at[index, "forecast_bbl"] = forecast
                if actual is not None and np.isfinite(actual) and float(actual) > 0:
                    updated.at[index, "pct_error"] = (forecast - float(actual)) / float(actual) * 100.0
    return updated


def _with_flow_candidate_rows(errors):
    """Drop the hindcast's empty flow rows and put the held file's rows back.

    ``current_app`` stays the pre-blend forecast. ``flow_blend`` is that
    forecast mixed with the saved flow-regime forecast at the saved weight.
    """
    hold = _load_flow_hold()
    base = errors[~errors["model"].isin(["flow_regime", "flow_blend"])].copy()
    if hold is None or hold.empty:
        return base
    base["well_id"] = base["well_id"].astype(str)
    app = base[base["model"] == "current_app"].set_index(["well_id", "play", "fit_window", "target"])
    regime_rows = []
    blend_rows = []
    for record in hold.itertuples(index=False):
        key = (str(record.well_id), str(record.play), str(record.fit_window), str(record.target))
        regime_rows.append({
            "well_id": key[0],
            "play": key[1],
            "fit_window": key[2],
            "fit_months": np.nan,
            "model": "flow_regime",
            "n_fit_points": np.nan,
            "fit_ok": True,
            "qi": np.nan,
            "di": np.nan,
            "b": np.nan,
            "target": key[3],
            "actual_bbl": np.nan,
            "forecast_bbl": float(record.flow_bbl),
            "pct_error": np.nan,
        })
        if key not in app.index:
            continue
        app_row = app.loc[key]
        if isinstance(app_row, pd.DataFrame):
            app_row = app_row.iloc[0]
        actual = app_row["actual_bbl"]
        app_forecast = app_row["forecast_bbl"]
        share = float(record.weight)
        flow_forecast = float(record.flow_bbl)
        if not np.isfinite(app_forecast) or not np.isfinite(flow_forecast):
            continue
        forecast = (1.0 - share) * float(app_forecast) + share * flow_forecast
        error = np.nan
        if actual is not None and np.isfinite(actual) and float(actual) > 0:
            error = (forecast - float(actual)) / float(actual) * 100.0
        blend_rows.append({
            "well_id": key[0],
            "play": key[1],
            "fit_window": key[2],
            "fit_months": app_row["fit_months"],
            "model": "flow_blend",
            "n_fit_points": app_row["n_fit_points"],
            "fit_ok": True,
            "qi": np.nan,
            "di": np.nan,
            "b": np.nan,
            "target": key[3],
            "actual_bbl": actual,
            "forecast_bbl": forecast,
            "pct_error": error,
        })
    frames = [base]
    if regime_rows:
        frames.append(pd.DataFrame(regime_rows))
    if blend_rows:
        frames.append(pd.DataFrame(blend_rows))
    return pd.concat(frames, ignore_index=True)


def refresh_midland_first_year():
    """Lift the first year of 2016+ Midland gas, then give that volume back.

    The factor and the payback day are chosen on the other wells of the fold.
    Month 24, month 36, and late-life EUR stay on the stored forecast.
    """
    from backtest.hindcast import fit_rates, horizon_day, month_index_frame
    from backtest.priors import N_FOLDS, SEED, assign_folds
    from backtest.score import summarize_percent_errors
    from backtest.streams import load_oil_tables, load_streams, production_for_stream
    from src.eur_predictor import EURPredictor, _apply_year_level

    errors_path = RESULTS_DIR / "gas_errors.csv"
    wells_path = DATA_DIR / "midland_wells.csv"
    scoreboard_path = RESULTS_DIR / "scoreboard.csv"
    if not errors_path.exists() or not wells_path.exists() or not scoreboard_path.exists():
        return None
    gas = pd.read_csv(errors_path, dtype={"well_id": str})
    base = gas[
        (gas["play"] == "midland")
        & (gas["model"] == "current_app")
        & (gas["fit_window"] == "60d")
    ].copy()
    if base.empty:
        return None
    wells = pd.read_csv(wells_path, dtype={"well_id": str})
    wells["year"] = pd.to_numeric(wells["first_ym"].astype(str).str.slice(0, 4), errors="coerce")
    year = wells.set_index("well_id")["year"].to_dict()
    streams = load_streams()
    _oil_wells, production = load_oil_tables()
    frame = production_for_stream(production, streams, "gas")
    frame = frame[frame["play"] == "midland"]
    groups = {well_id: month_index_frame(group) for well_id, group in frame.groupby("well_id")}
    predictor = EURPredictor()
    holds = (365.0,)
    pays = (540.0, 730.0, 910.0)
    scales = tuple(round(1.05 + 0.05 * i, 2) for i in range(10))
    floor = 0.05
    months = {"12m": 12, "24m": 24, "36m": 36}
    curves = {}
    stored = {name: {} for name in ("12m", "24m", "36m", "eur")}
    for well_id, sub in base.groupby("well_id"):
        if well_id not in groups or well_id not in year:
            continue
        record = sub[sub["target"] == "12m"].iloc[0]
        mf = groups[well_id]
        days = {name: float(horizon_day(mf, count)) for name, count in months.items()}
        grid = np.arange(1, int(np.floor(max(days.values()))) + 2, dtype=float)
        if float(record["di"]) > 0.5:
            rate = np.asarray(predictor.forecast_rate(grid, record["qi"], record["di"], record["b"]), dtype=float)
        else:
            rate = np.asarray(predictor.rate(grid, record["qi"], record["di"], record["b"]), dtype=float)
        fit_days, _fit_rates = fit_rates(mf, 2)
        # Same handoff as ``_with_year_scale``: the last positive fitted midpoint.
        # A one-point window is not scaled.
        start = float(np.max(fit_days)) if len(fit_days) else 0.0
        curves[well_id] = {
            "grid": grid,
            "rate": rate,
            "days": days,
            "year": float(year[well_id]),
            "start": start,
            "n_points": int(len(fit_days)),
        }
        for name in stored:
            row = sub[sub["target"] == name]
            if len(row):
                stored[name][well_id] = (
                    float(row["forecast_bbl"].iloc[0]),
                    float(row["actual_bbl"].iloc[0]),
                )

    def _volumes(well_id, scale, hold, pay):
        item = curves[well_id]
        rate = item["rate"]
        grid = item["grid"]
        if (
            scale != 1.0
            and item["year"] >= 2016.0
            and item["n_points"] >= EURPredictor.min_fit_points
            and item["start"] < hold
        ):
            rate = _apply_year_level(grid, rate, rate, scale, item["start"], hold, pay, floor)
        out = {}
        for name, day in item["days"].items():
            last = int(np.floor(day))
            out[name] = float(np.trapezoid(rate[:last], grid[:last]))
        return out

    base_vol = {well_id: _volumes(well_id, 1.0, 365.0, 730.0) for well_id in curves}

    def _errors(scale, hold, pay, well_ids):
        buckets = {name: [] for name in ("12m", "24m", "36m", "eur")}
        for well_id in well_ids:
            if well_id not in curves:
                continue
            vols = base_vol[well_id] if scale == 1.0 or curves[well_id]["year"] < 2016.0 else _volumes(well_id, scale, hold, pay)
            origin = base_vol[well_id]
            for name in ("12m", "24m", "36m"):
                forecast, actual = stored[name].get(well_id, (None, None))
                if forecast is None or not np.isfinite(actual) or actual <= 0 or origin[name] <= 0:
                    continue
                forecast = forecast + (vols[name] - origin[name])
                buckets[name].append((forecast - actual) / actual * 100.0)
            forecast, actual = stored["eur"].get(well_id, (None, None))
            f36, _a36 = stored["36m"].get(well_id, (None, None))
            if forecast and actual and actual > 0 and f36 and f36 > 0 and origin["36m"] > 0:
                new36 = stored["36m"][well_id][0] + (vols["36m"] - origin["36m"])
                buckets["eur"].append((new36 * (forecast / f36) - actual) / actual * 100.0)
        return buckets

    def _ok(scored, base_stats):
        if any(name not in scored or scored[name] is None for name in scored):
            return False
        for name in ("12m", "24m", "36m", "eur"):
            if scored[name]["med"] > base_stats[name]["med"] + 1e-6:
                return False
        for name in ("12m", "24m", "36m"):
            if abs(scored[name]["bias"]) > abs(base_stats[name]["bias"]) + 1e-6:
                return False
        return True

    def _stats(buckets):
        from backtest.priors import _cell_stats

        return {name: _cell_stats(values) for name, values in buckets.items()}

    def _choose(train_ids):
        base_stats = _stats(_errors(1.0, 365.0, 730.0, train_ids))
        if any(base_stats[name] is None for name in base_stats):
            return (1.0, 365.0, 730.0)
        best = (1.0, 365.0, 730.0)
        best_rank = (base_stats["12m"]["med"], 0.0, 365.0, 730.0)
        for hold in holds:
            for pay in pays:
                for scale in scales:
                    scored = _stats(_errors(scale, hold, pay, train_ids))
                    if not _ok(scored, base_stats):
                        continue
                    rank = (scored["12m"]["med"], float(scale), float(hold), float(pay))
                    if rank < best_rank:
                        best_rank = rank
                        best = (float(scale), float(hold), float(pay))
        return best

    ids = list(curves)
    fold_of = assign_folds(ids, n_folds=N_FOLDS, seed=SEED)
    chosen = {}
    for fold in range(N_FOLDS):
        train = [well_id for well_id, assigned in fold_of.items() if assigned != fold]
        spec = _choose(train)
        print(f"  fold {fold} midland first-year scale {spec[0]} pay {spec[2]}", flush=True)
        for well_id, assigned in fold_of.items():
            if assigned == fold:
                chosen[well_id] = spec
    full = _choose(ids)
    print(f"  full-sample midland first-year scale {full[0]} pay {full[2]}", flush=True)
    _write_midland_year_scale(full)
    pooled = []
    for well_id in ids:
        scale, hold, pay = chosen[well_id]
        vols = _volumes(well_id, scale, hold, pay)
        origin = base_vol[well_id]
        forecast, actual = stored["12m"][well_id]
        if origin["12m"] > 0 and np.isfinite(actual) and actual > 0:
            forecast = forecast + (vols["12m"] - origin["12m"])
            pooled.append((forecast - actual) / actual * 100.0)
    summary = summarize_percent_errors(pooled)
    for key in ("median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"):
        summary[key] = round(float(summary[key]), 2)
    print(
        f"  midland 60d 12m {summary['median_abs_pct_error']} bias {summary['bias_signed_median_pct']}",
        flush=True,
    )
    _replace_midland_12m(summary, n_wells=len(ids))
    return summary


def _write_midland_year_scale(spec):
    """Full-sample first-year factor. The scoreboard uses the held-out factors."""
    path = ROOT / "src" / "play_priors_gas.json"
    table = json.loads(path.read_text())
    block = dict(table.get("midland") or {})
    scale, hold, pay = spec
    if abs(float(scale) - 1.0) <= 1e-12:
        block.pop("year_scale", None)
    else:
        block["year_scale"] = {
            "60d": {
                "floor": 0.05,
                "hold_day": float(hold),
                "min_year": 2016,
                "pay_day": float(pay),
                "scale": float(scale),
            }
        }
    table["midland"] = block
    path.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n")


def _replace_midland_12m(summary, n_wells):
    """Replace the 60-day 12-month app and flow-blend lines. The rest stay put."""
    path = RESULTS_DIR / "scoreboard.csv"
    original = path.read_text()
    lines = original.splitlines()
    header = lines[0].split(",")
    fresh = {
        "median_abs_pct_error": f"{summary['median_abs_pct_error']:.2f}",
        "p10_pct_error": f"{summary['p10_pct_error']:.2f}",
        "p90_pct_error": f"{summary['p90_pct_error']:.2f}",
        "bias_signed_median_pct": f"{summary['bias_signed_median_pct']:.2f}",
        "n_wells": str(int(n_wells)),
        "n_scored": str(int(summary["n_scored"])),
    }
    targets = {"current_app", "flow_blend"}
    out = []
    for line in lines:
        parts = line.split(",")
        if (
            len(parts) == len(header)
            and parts[0] == "gas"
            and parts[1] == "midland"
            and parts[2] == "60d"
            and parts[4] == "12m"
            and parts[5] in targets
        ):
            row = dict(zip(header, parts))
            row.update(fresh)
            out.append(",".join(row[name] for name in header))
            continue
        out.append(line)
    text = "\n".join(out)
    if original.endswith("\n"):
        text += "\n"
    path.write_text(text)


def _preserved_gas_and_water(scoreboard_path):
    """Gas and water rows a rebuild copies instead of rescoring.

    The working file is the copy. When it has been deleted, the committed
    board still holds those plays. Oil is rebuilt either way, and it is
    written with a stream column before SCOOP gas is inserted.
    """
    if scoreboard_path.exists():
        previous = pd.read_csv(scoreboard_path)
    else:
        try:
            raw = subprocess.check_output(
                ["git", "show", "HEAD:backtest/results/scoreboard.csv"],
                cwd=ROOT,
                stderr=subprocess.DEVNULL,
            )
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None
        if not raw:
            return None
        previous = pd.read_csv(io.BytesIO(raw))
    if "stream" not in previous.columns:
        return None
    kept = previous[previous["stream"].isin(["gas", "water"])]
    return kept if len(kept) else None


def main():
    from backtest.eur_ratio import OIL_RATIO_PLAYS, apply_eur_ratios, load_eur_k, write_eur_k
    from backtest.priors import (
        RETUNE_PLAYS, _with_county_scales, _with_peak_60, _with_relevel, _with_scoop_oil_year_scale,
        _with_vintage_scales, build_cases,
        held_out_priors, load_shipped_priors, write_shipped_priors,
    )

    wells, production, source = load_inputs()
    cases = build_cases(wells, production)
    shipped = load_shipped_priors()
    by_play = {}
    for case in cases:
        by_play.setdefault(case["play"], []).append(case)
    for play, prior in list(shipped.items()):
        play_cases = by_play.get(play)
        if not play_cases:
            continue
        updated = _with_county_scales(
            play,
            _with_peak_60(
                play,
                _with_vintage_scales(play, _with_relevel(play, prior, play_cases), play_cases),
                play_cases,
                stream="oil",
            ),
            play_cases,
        )
        if play == "scoop_stack":
            updated = _with_scoop_oil_year_scale(updated, play_cases)
        shipped[play] = updated
    write_shipped_priors(shipped)
    frozen_plays = [play for play in shipped if play not in RETUNE_PLAYS]
    app_priors, fold_rows = held_out_priors(
        cases,
        frozen_plays=frozen_plays,
        frozen_priors=shipped,
        blend_objective="equal",
        with_relevel=True,
        with_vintage=True,
        with_county=True,
        stream="oil",
    )
    errors, references = run_hindcast(wells, production, app_priors=app_priors)
    years, history_months = _well_years(wells)
    ratio_inputs = errors
    errors, eur_ratio_rows = apply_eur_ratios(
        ratio_inputs, incumbents=load_eur_k(), ratio_plays=OIL_RATIO_PLAYS,
        years=years, months=history_months,
    )
    _write_eur_vintage(shipped, ratio_inputs, years, history_months)
    write_eur_k(eur_ratio_rows)
    score_errors = _keep_shipped_flow_blends(errors)
    table = scoreboard_table(score_errors)
    flow_models = table["model"].isin(["flow_regime", "flow_blend"])
    table = table[~flow_models | table["play"].isin(FLOW_SEARCH_PLAYS)].reset_index(drop=True)
    texas_errors = errors[errors["play"].isin(list(TEXAS_PLAYS))]
    eagle_errors = errors[errors["play"].isin(list(EAGLE_FORD_PLAYS))]
    bakken_errors = errors[errors["play"].isin(list(BAKKEN_PLAYS))]
    diagnostics = current_model_diagnostics(texas_errors)
    eagle_diagnostics = current_model_diagnostics(eagle_errors) if len(eagle_errors) else pd.DataFrame()
    bakken_diagnostics = current_model_diagnostics(bakken_errors) if len(bakken_errors) else pd.DataFrame()
    play_diagnostics = {}
    for play in NEW_PLAYS:
        part = errors[errors["play"] == play]
        if len(part):
            play_diagnostics[play] = current_model_diagnostics(part)
    percent_cols = ["median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"]
    written = table.copy()
    for col in percent_cols:
        written[col] = written[col].round(2)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    scoreboard_path = RESULTS_DIR / "scoreboard.csv"
    preserved_streams = _preserved_gas_and_water(scoreboard_path)
    errors_path = RESULTS_DIR / "well_errors.csv"
    diag_path = RESULTS_DIR / "fit_diagnostics.csv"
    _with_flow_candidate_rows(errors).to_csv(errors_path, index=False)
    diag_out = diagnostics.copy()
    diag_out.insert(0, "sample", "texas")
    report_diag = diag_out
    if len(eagle_diagnostics):
        eagle_out = eagle_diagnostics.copy()
        eagle_out.insert(0, "sample", "eagle_ford")
        report_diag = pd.concat([diag_out, eagle_out], ignore_index=True)
        diag_out = report_diag
    if len(bakken_diagnostics):
        bakken_out = bakken_diagnostics.copy()
        bakken_out.insert(0, "sample", "bakken")
        diag_out = pd.concat([diag_out, bakken_out], ignore_index=True)
    for play, frame in play_diagnostics.items():
        extra = frame.copy()
        sample_name = {"midland": "midland", "dj_basin": "dj", "scoop_stack": "scoop_stack"}.get(play, play)
        extra.insert(0, "sample", sample_name)
        diag_out = pd.concat([diag_out, extra], ignore_index=True)
    diag_out.to_csv(diag_path, index=False)
    oil_written = written
    # Oil rows carry the stream column before SCOOP gas is inserted. A missing
    # scoreboard used to be written as oil-only, and the gas rows then lost
    # their stream and were appended as oil.
    oil_rows = written.copy()
    oil_rows.insert(0, "stream", "oil")
    pieces = [oil_rows]
    if preserved_streams is not None and len(preserved_streams):
        pieces.append(preserved_streams)
    pd.concat(pieces, ignore_index=True).to_csv(scoreboard_path, index=False)
    # SCOOP gas is rescored. The other gas and water rows stay copied.
    from backtest.streams import replace_scoreboard_play, score_plays

    replace_scoreboard_play("gas", "scoop_stack", score_plays("gas", {"scoop_stack"}))
    # DJ Basin water is rescored on the same days-on path the upload uses.
    # Baseline rows stay on the pinned board. Only the current-app rows move.
    water_table = score_plays("water", {"dj_basin"})
    board_now = pd.read_csv(scoreboard_path)
    kept = board_now[
        (board_now["stream"] == "water")
        & (board_now["play"] == "dj_basin")
        & (board_now["model"] != "current_app")
    ]
    fresh = water_table[water_table["model"] == "current_app"]
    merged = pd.concat([fresh, kept], ignore_index=True)
    window_order = {"30d": 0, "60d": 1, "90d": 2, "180d": 3}
    target_order = {"12m": 0, "24m": 1, "36m": 2, "eur": 3}
    model_order = {"current_app": 0, "modified_arps": 1, "duong": 2, "sepd": 3}
    merged = merged.assign(
        _w=merged["fit_window"].map(window_order),
        _t=merged["target"].map(target_order),
        _m=merged["model"].map(model_order),
    ).sort_values(["_w", "_t", "_m"]).drop(columns=["_w", "_t", "_m"])
    replace_scoreboard_play("water", "dj_basin", merged)
    # Haynesville gas is rescored on its own leases. The 60-day window stays Duong.
    from backtest.haynesville import rescore_gas

    replace_scoreboard_play("gas", "haynesville", rescore_gas())
    # Newer Midland wells are low in the first year and fine after it. A
    # first-year factor, paid back before month 24, is chosen on the other
    # wells of each fold. The stored curve is kept.
    refresh_midland_first_year()
    report = render_report(
        source, wells, oil_written, report_diag, references, bakken_diagnostics,
        fold_rows, eur_ratio_rows, _eur_subset_note(errors, wells),
        vintage_note=_wolfcamp_vintage_section(score_errors, wells, fold_rows),
    )
    # The basin notes after the generated scoreboard are maintained with the
    # fetch write-up. A rebuild keeps that tail so the file stays reproducible.
    if REPORT_PATH.exists():
        previous = REPORT_PATH.read_text()
        marker = "\n## SCOOP/STACK\n"
        if marker in previous and marker not in report:
            report = report.rstrip("\n") + previous[previous.find(marker):]
            if not report.endswith("\n"):
                report += "\n"
    REPORT_PATH.write_text(report)
    print(f"wrote {REPORT_PATH}")
    print(f"wrote {scoreboard_path}")
    headline = written[
        (written["target"] == "36m")
        & (written["model"].isin(["current_app", "modified_arps", "duong"]))
    ]
    print(headline.to_string(index=False))


if __name__ == "__main__":
    main()
