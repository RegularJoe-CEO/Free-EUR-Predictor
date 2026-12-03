"""Rebuild BACKTEST.md and backtest/results/scoreboard.csv from the cached wells.

    python -m backtest.run_scoreboard

This does not download anything and does not change the forecast model.
"""

import json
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
    source = json.loads(source_path.read_text()) if source_path.exists() else {}
    return wells, production, source


def run_hindcast(wells, production):
    meta = wells.set_index("well_id")
    rows = []
    references = []
    for well_id, group in production.groupby("well_id", sort=True):
        frame = month_index_frame(group)
        frame["well_id"] = well_id
        frame["play"] = meta.loc[well_id, "play"]
        well_rows, reference = hindcast_well(frame)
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
    """Prior use and b-cap hits. One row per well and window (the 36-month target)."""
    current = errors[(errors["model"] == "current_app") & (errors["target"] == "36m")].copy()
    cap = EURPredictor.b_max
    notes = []
    for window in WINDOW_ORDER:
        part = current[current["fit_window"] == window]
        ok = part[part["fit_ok"].astype(bool)]
        n = len(part)
        n_ok = len(ok)
        under = int((ok["n_fit_points"] < 3).sum()) if n_ok and "n_fit_points" in ok.columns else 0
        prior_rows = ok[ok["n_fit_points"] < EURPredictor.min_fit_points] if n_ok and "n_fit_points" in ok.columns else ok.iloc[0:0]
        prior = int(len(prior_rows))
        # The prior's b is the cap by construction. Count pins on real fits only.
        fitted = ok.drop(index=prior_rows.index) if n_ok and "b" in ok.columns else ok.iloc[0:0]
        hit_b = int((fitted["b"] >= cap - 0.01).sum()) if len(fitted) else 0
        notes.append({
            "fit_window": window,
            "n_wells": n,
            "n_fit": n_ok,
            "fit_rate": (n_ok / n) if n else np.nan,
            "n_prior": prior,
            "n_underdetermined": under,
            "n_b_at_cap": hit_b,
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


def render_report(source, wells, table, diagnostics, references):
    counts = wells.groupby("play").size().to_dict()
    count_text = ", ".join(f"{play} {counts.get(play, 0)}" for play in ("wolfcamp", "bone_spring"))
    rule = source.get("sample_rule") or {}
    show, columns = _display_scoreboard(table)
    headline = show[(show["Target"] == "36-month cum") & (show["Model"].isin(["current app", "modified Arps"]))]
    sections = []
    for play in ("wolfcamp", "bone_spring"):
        part = show[show["Play"] == play]
        sections.append(f"### {play.replace('_', ' ').title()}\n\n" + _markdown_table(part, columns))

    if len(references):
        frac = references["produced_fraction"]
        floored = float(references["tail_was_floored"].mean())
        at_limit = float((frac >= 0.999).mean())
        ref_line = (
            f"Across {len(references)} wells the median share of the late-life EUR reference "
            f"already produced is {_fmt(float(frac.median()) * 100, 1)}% "
            f"(P10 {_fmt(float(np.percentile(frac, 10)) * 100, 1)}%, "
            f"P90 {_fmt(float(np.percentile(frac, 90)) * 100, 1)}%). "
            f"{_fmt(at_limit * 100, 1)}% of the wells are already at or below "
            f"{ECONOMIC_LIMIT_BBLPD:.0f} bbl/d, so for those wells the reference is the measured "
            f"cumulative and the tail adds nothing. "
            f"The 6% tail floor was applied on {_fmt(floored * 100, 1)}% of wells."
        )
    else:
        ref_line = "No late-life EUR reference could be computed."

    diag_show = diagnostics.copy()
    diag_show["fit_rate"] = diag_show["fit_rate"].map(lambda value: _fmt(100 * value, 1) if np.isfinite(value) else "n/a")
    diag_show = diag_show.rename(columns={
        "fit_window": "Fit window",
        "n_wells": "Wells",
        "n_fit": "Fits",
        "fit_rate": "Fit rate %",
        "n_prior": "Prior",
        "n_underdetermined": "Underdetermined",
        "n_b_at_cap": "b at cap",
    })
    diag_cols = list(diag_show.columns)

    pdq_url = source.get("pdq_url", "")
    permit_url = source.get("horizontal_permits_url", "")
    return f"""# Backtest scoreboard

Regenerate this file and `backtest/results/scoreboard.csv` from the cached wells with:

```bash
python -m backtest.run_scoreboard
```

Rebuild the cache from the Texas Railroad Commission public files with:

```bash
python -m backtest.fetch_public
```

The fetch downloads the PDQ dump and the horizontal-permit file into `$BACKTEST_RAW` (default `/tmp/rrc`). Those archives are not committed. The scoreboard command reads only `backtest/data/`.

## Sample

{count_text} single-well oil leases. Sample rule: at least {rule.get("min_months", "n/a")} continuous months from first oil, first production year {rule.get("first_year_min", "n/a")}-{rule.get("first_year_max", "n/a")}, up to {rule.get("per_year", "n/a")} wells per year by API, then the longest remaining histories until each play has {40 if counts else "n/a"} wells or the pool runs out.

| Play | Wells |
| --- | --- |
| Wolfcamp | {counts.get("wolfcamp", 0)} |
| Bone Spring | {counts.get("bone_spring", 0)} |

## Where the data comes from

Oil volumes are lease-month `LEASE_OIL_PROD_VOL` from the RRC Production Data Query dump (`PDQ_DSV.zip`, table `OG_LEASE_CYCLE_DATA_TABLE`).

* Dump: {pdq_url}
* Layout manual: {source.get("pdq_manual_url", "")}
* File bytes: {source.get("pdq_bytes", "n/a")}
* SHA-256: `{source.get("pdq_sha256", "n/a")}`

A lease is kept only when `OG_WELL_COMPLETION` lists exactly one API and the RRC horizontal drilling permit file (`daf318`) validates that same API, on that same lease, as an oil well in a Wolfcamp or Bone Spring field. There is no allocation of multi-well leases. Spraberry field names, and field names that cite both Wolfcamp and Bone Spring, are excluded. Gas-well condensate is not in this scoreboard.

* Permits: {permit_url}
* Layout manual: {source.get("horizontal_permits_manual_url", "")}
* File bytes: {source.get("horizontal_permits_bytes", "n/a")}
* SHA-256: `{source.get("horizontal_permits_sha256", "n/a")}`

Districts are RRC District 08 and 8A (internal district numbers 10 and 11). Cache built at {source.get("built_at", "n/a")}.

The PDQ lease cycle does not report days on production. Average daily rate is monthly oil divided by the number of calendar days in that month. A well that produced for part of the month is treated as if it produced all month, which pulls the rate down. Months of zero oil after the last month with oil are dropped: the dump writes the still-open reporting cycle as zero on essentially every lease. A zero month between two producing months is kept as a shut-in.

Keeping only single-well leases drops the multi-well allocation leases that hold most modern pad wells. The sample is the population RRC lets you score without inventing an allocation, and it tilts toward leases that stayed one well.

North Dakota NDIC / DMR Bakken production is not in this cache. The free public series is one monthly workbook at a time ([monthly production report index](https://www.dmr.nd.gov/oilgas/mprindex.asp)), not a single well-history file. A Bakken set is the next play to add, not part of this scoreboard.

## Hindcast

Months are counted from the first month with oil greater than zero. Nominal day windows use the nearest month count, because the source is monthly:

| Nominal window | Months fit | Why |
| --- | --- | --- |
| 30 days | 1 | one calendar month is the closest bin RRC reports |
| 60 days | 2 | two calendar months |
| 90 days | 3 | three calendar months |
| 180 days | 6 | six calendar months |

Each producing month is placed at its calendar midpoint, in days since the start of the first producing month. Shut-in months (oil = 0) stay on that calendar so later midpoints keep the gap, and they are left out of the rate fit. Actual cumulative oil is the sum of reported monthly oil, including zeros.

Targets are actual cumulative oil at 12, 24, and 36 months, and a late-life EUR reference. The reference is cumulative oil through the last reported month plus the remaining oil from an exponential decline fit to the last 24 months (at least 12 of them producing). The exponential stops at {ECONOMIC_LIMIT_BBLPD:.0f} bbl/d or 40 years. If the fitted tail is flatter than a {DMIN_EFFECTIVE_ANNUAL:.0%} effective annual decline, or is still rising, the tail is replaced by that 6% floor. {ref_line} This reference is not measured ultimate recovery. On a shale well that is still in transient flow, the floor cuts the tail and the exponential ignores a hyperbolic b, so the reference can sit below a real EUR.

## Models

* **current app** — `EURPredictor.predict` in `src/eur_predictor.py`. Modified hyperbolic fit of qi, di, and b, with b in [{EURPredictor.b_min}, {EURPredictor.b_max}]. The rate switches to exponential once instantaneous nominal decline reaches a {EURPredictor.dmin_effective_annual:.0%} effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Fewer than {EURPredictor.min_fit_points} positive rates do not identify that curve. The app then scales a fixed type curve through the observed rate and labels it as a prior: b = {EURPredictor.prior_b}, first-year effective decline = {EURPredictor.prior_effective_annual:.0%}, then the same terminal decline. The prior was not adjusted to this sample. The 12-, 24-, and 36-month forecasts are the integral of the rate, in barrels, through the last day of the target month, using `numpy.trapezoid` on days 1..T. Those horizons do not stop at the economic limit. The app EUR is that integral out to {EURPredictor.forecast_days} days or until the rate falls below {EURPredictor.economic_limit_default:.0f} bbl/d, whichever comes first. MBO is the barrel total divided by 1,000.
* **modified Arps** — hyperbolic with b limited to [{B_MIN}, {B_MAX}], then exponential once instantaneous nominal decline reaches a {DMIN_EFFECTIVE_ANNUAL:.0%} effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Integral stops at {ECONOMIC_LIMIT_BBLPD:.0f} bbl/d or {APP_FORECAST_DAYS} days. This is the modified hyperbolic PHDwin and ARIES expose. It does not use the app's one-point prior, so a window with one positive rate is unscored.
* **Duong** — `q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )`, with m in (1.001, 1.70] and a in (0, 10]. Needs at least three positive rates.
* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.

Percent error is `(forecast - actual) / actual * 100`. Positive means the forecast is high. Median percent error in the tables is the median of the absolute percent errors. Bias is the median of the signed percent errors. P10 and P90 are the 10th and 90th percentiles of the signed errors. A well counts as scored only when that model returned a finite forecast and the actual is positive. `Wells` is every cached well in the play. `Scored` is the subset with a forecast.

## Headline: 36-month cumulative oil

Current app against modified Arps. Median absolute percent error, signed P10 and P90, and signed-median bias.

{_markdown_table(headline, columns)}

## Full scoreboard

{"\n\n".join(sections)}

## Current app fit coverage

The app fits qi, di, and b when it has at least {EURPredictor.min_fit_points} positive rates. One positive rate is the type-curve prior described above. Those rows are scored, because that is what the app produces, and they are counted below as prior and as underdetermined (`n_fit_points` < 3). b is capped at {EURPredictor.b_max}, and short fits can pin on that cap. Duong and SEPD are not fit on fewer than three positive rates. Modified Arps is not fit on fewer than two and does not use the prior.

{_markdown_table(diag_show, diag_cols)}

## Bakken

Not scored. Next data source: North Dakota DMR monthly production reports, well-level oil from the free workbooks linked at https://www.dmr.nd.gov/oilgas/mprindex.asp .
"""


def main():
    wells, production, source = load_inputs()
    errors, references = run_hindcast(wells, production)
    table = scoreboard_table(errors)
    diagnostics = current_model_diagnostics(errors)
    percent_cols = ["median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"]
    written = table.copy()
    for col in percent_cols:
        written[col] = written[col].round(2)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    scoreboard_path = RESULTS_DIR / "scoreboard.csv"
    errors_path = RESULTS_DIR / "well_errors.csv"
    diag_path = RESULTS_DIR / "fit_diagnostics.csv"
    written.to_csv(scoreboard_path, index=False)
    errors.to_csv(errors_path, index=False)
    diagnostics.to_csv(diag_path, index=False)
    REPORT_PATH.write_text(render_report(source, wells, written, diagnostics, references))
    print(f"wrote {REPORT_PATH}")
    print(f"wrote {scoreboard_path}")
    headline = written[(written["target"] == "36m") & (written["model"].isin(["current_app", "modified_arps"]))]
    print(headline.to_string(index=False))


if __name__ == "__main__":
    main()
