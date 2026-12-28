"""The DJ Basin water upload path has to score the same wells as the board."""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

import json
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.hindcast import (
    WINDOW_DAYS,
    first_month_uptime,
    fit_rates,
    horizon_day,
    late_life_eur,
    month_index_frame,
)
from backtest.models import fit_current_app, integrate_daily, rate_function
from backtest.streams import load_oil_tables, load_streams, production_for_stream
from ui.forecast import compute_case
from ui.parse_production import classify_header, load_production

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = (("30d", 30, 1), ("60d", 60, 2), ("90d", 90, 3), ("180d", 180, 6))


def _well_csv(well_id, oil, streams):
    oil_rows = oil[oil["well_id"] == well_id].sort_values("ym")
    stream_rows = streams[streams["well_id"] == well_id]
    merged = oil_rows.merge(stream_rows, on=["well_id", "ym"], how="left")
    lines = ["Date,Oil (BBL),Gas (MCF),Water (BBL),Days Produced"]
    for row in merged.itertuples(index=False):
        ym = str(row.ym)
        gas = "" if pd.isna(row.gas_mcf) else row.gas_mcf
        water = "" if pd.isna(row.water_bbl) else row.water_bbl
        days = "" if pd.isna(row.days_produced) else int(row.days_produced)
        oil_bbl = 0 if pd.isna(row.oil_bbl) else row.oil_bbl
        lines.append(f"{ym[:4]}-{ym[4:]}-01,{oil_bbl},{gas},{water},{days}")
    return "\n".join(lines).encode()


def _cell(pred, actual):
    pred = np.asarray(pred, dtype=float)
    actual = np.asarray(actual, dtype=float)
    ok = np.isfinite(pred) & np.isfinite(actual) & (actual > 0)
    err = (pred[ok] - actual[ok]) / actual[ok] * 100.0
    return round(float(np.median(np.abs(err))), 2), round(float(np.median(err)), 2), int(ok.sum())


def test_days_produced_is_not_the_fit_clock():
    assert classify_header("Days Produced") == "days_on"
    assert classify_header("days_produced") == "days_on"
    assert classify_header("days") == "days"


def test_live_dj_water_matches_the_board():
    """Upload each board well and score the app forecast against the published cell.

    Each upload forecast has to match the hindcast that scores the board,
    using the shipped prior the page uses. The published cell is held out, so
    its median can sit a few points off that full-sample score. A different
    rate basis, a clock that starts at first oil, or a missing partial-month
    flag moves the cell by tens of points.
    """
    _wells, production = load_oil_tables()
    streams = load_streams()
    frame = production_for_stream(production, streams, "water")
    frame = frame[frame["play"] == "dj_basin"].copy()
    oil = production[production["play"] == "dj_basin"]
    board = pd.read_csv(ROOT / "backtest" / "results" / "scoreboard.csv")
    ratio = float(json.loads((ROOT / "src" / "play_priors_water.json").read_text())["dj_basin"]["eur_ratio"])

    prior = json.loads((ROOT / "src" / "play_priors_water.json").read_text())["dj_basin"]
    rows = []
    for well_id, group in frame.groupby("well_id"):
        indexed = month_index_frame(group)
        parsed = load_production(_well_csv(well_id, oil, streams))
        reference = late_life_eur(indexed)
        uptime, until = first_month_uptime(indexed)
        for window, days, n_fit in WINDOWS:
            case = compute_case(
                parsed,
                fit_window=days,
                play="dj_basin",
                rate_col="rate_bwpd",
                economic_limit=50,
            )
            fit_days, fit_rates_ = fit_rates(indexed, n_fit)
            packed = fit_current_app(
                fit_days,
                fit_rates_,
                prior=prior,
                play="dj_basin",
                early_uptime=uptime,
                early_until=until,
                early_days=WINDOW_DAYS[window],
            )
            record = {"window": window, "ok": bool(case.ok)}
            for target, n_months in (("12m", 12), ("24m", 24), ("36m", 36)):
                day = horizon_day(indexed, n_months)
                actual = (
                    float(indexed.loc[indexed["month_index"] <= n_months, "oil_bbl"].sum())
                    if indexed["month_index"].max() >= n_months
                    else np.nan
                )
                pred = np.nan
                if case.ok and day is not None and len(case.forecast_days):
                    mask = case.forecast_days <= float(day) + 1e-9
                    if int(mask.sum()) >= 2:
                        pred = float(np.trapezoid(case.forecast_rate[mask], case.forecast_days[mask]))
                hind = integrate_daily(rate_function("current_app", packed), day) if day is not None else np.nan
                if np.isfinite(pred) and np.isfinite(hind) and hind != 0:
                    assert abs(pred - hind) / abs(hind) < 1e-6
                record[f"pred_{target}"] = pred
                record[f"actual_{target}"] = actual
            pred_36 = record["pred_36m"]
            record["pred_eur"] = pred_36 * ratio if np.isfinite(pred_36) else np.nan
            record["actual_eur"] = np.nan if reference is None else reference["eur_bbl"]
            rows.append(record)

    scored = pd.DataFrame(rows)
    assert bool(scored["ok"].all())
    assert int(frame["well_id"].nunique()) == 120

    for window, _days, _months in WINDOWS:
        part = scored[scored["window"] == window]
        for target in ("12m", "24m", "36m", "eur"):
            live = _cell(part[f"pred_{target}"], part[f"actual_{target}"])
            cell = board[
                (board["stream"] == "water")
                & (board["play"] == "dj_basin")
                & (board["fit_window"] == window)
                & (board["target"] == target)
                & (board["model"] == "current_app")
            ].iloc[0]
            assert live[2] == int(cell["n_scored"])
            # Fold medians still move the 30-day cell. The finer DJ water s
            # grid brings the live upload inside 3.5 points of the board.
            assert abs(live[0] - float(cell["median_abs_pct_error"])) <= 3.5
            assert abs(live[1] - float(cell["bias_signed_median_pct"])) <= 3.5
