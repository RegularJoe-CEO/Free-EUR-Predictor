"""The published oil board has to come back out of the held-out scorer.

Bone Spring at 60 days is the path that drifted: the committed forecasts were
the full-sample anchor share, and a re-run of the fold search selects a
different share. This rebuilds that fold path and checks it against the
checked-in well errors and scoreboard.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")

from pathlib import Path

import numpy as np
import pandas as pd

from backtest.hindcast import WINDOW_DAYS, first_month_uptime, fit_rates, horizon_day, integrate_daily, month_index_frame
from backtest.models import fit_current_app, rate_function
from backtest.priors import build_cases, held_out_priors, load_shipped_priors
from backtest.run_scoreboard import RESULTS_DIR, load_inputs

ROOT = Path(__file__).resolve().parents[1]


def test_blend_tie_keeps_the_smaller_share():
    from backtest.priors import _best_blend_weight

    grid = np.arange(1, 120, dtype=float)
    rate = np.full(grid.shape, 100.0)
    case = {
        "well_id": "tie",
        "hday": {"12m": 40.0, "24m": 70.0, "36m": 100.0},
        "actual": {"12m": 4000.0, "24m": 7000.0, "36m": 10000.0, "eur": 10000.0},
    }
    # Identical curves: every share has the same error. The smaller share wins.
    prepared = [(case, grid, rate, rate)]
    assert _best_blend_weight(prepared, 1.0, "equal") == 0.0


def test_bone_spring_60_day_fold_matches_the_published_forecasts():
    wells, production, _source = load_inputs()
    bone = wells[wells["play"] == "bone_spring"]
    cases = [case for case in build_cases(wells, production) if case["play"] == "bone_spring"]
    shipped = load_shipped_priors()["bone_spring"]
    priors, report = held_out_priors(
        cases,
        frozen_plays={"bone_spring"},
        frozen_priors={"bone_spring": shipped},
        blend_objective="equal",
    )
    shares = {int(row["fold"]): float(row["w_60"]) for row in report if row["play"] == "bone_spring"}
    # Locked after the honest regeneration. Fold 0 is 0 because every positive
    # share raises that fold's training 12-month error by more than 2 points.
    assert shares == {0: 0.0, 1: 0.1, 2: 0.2, 3: 0.2, 4: 0.2}

    published = pd.read_csv(RESULTS_DIR / "well_errors.csv", dtype={"well_id": str})
    published = published[
        (published["play"] == "bone_spring")
        & (published["fit_window"] == "60d")
        & (published["model"] == "current_app")
        & (published["target"] == "36m")
    ].set_index("well_id")
    groups = {well_id: group for well_id, group in production.groupby("well_id", sort=True)}
    fresh = []
    saved = []
    compared = 0
    for well_id in bone["well_id"]:
        if well_id not in published.index or well_id not in groups or well_id not in priors:
            continue
        frame = month_index_frame(groups[well_id])
        days, rates = fit_rates(frame, 2)
        uptime, until = first_month_uptime(frame)
        packed = fit_current_app(
            days, rates,
            prior=priors[well_id],
            play="bone_spring",
            early_uptime=uptime,
            early_until=until,
            early_days=WINDOW_DAYS["60d"],
        )
        day = horizon_day(frame, 36)
        forecast = integrate_daily(rate_function("current_app", packed), day)
        actual = float(published.loc[well_id, "actual_bbl"])
        stored = float(published.loc[well_id, "pct_error"])
        if actual > 0 and np.isfinite(forecast) and np.isfinite(stored):
            fresh.append(abs((forecast - actual) / actual * 100.0))
            saved.append(abs(stored))
        compared += 1
    # One BLAS kernel can move a single well by a few thousand barrels while the
    # fold shares stay put. The published check is the median, which is what
    # scoreboard.csv rounds to two decimals.
    assert compared == 222
    assert abs(float(np.median(fresh)) - float(np.median(saved))) < 0.02

    # The published cell is the flow blend when that window is adopted. The
    # fold path above is the current-app forecast before that blend.
    board = pd.read_csv(ROOT / "backtest" / "results" / "scoreboard.csv")
    cell = board[
        (board["stream"] == "oil")
        & (board["play"] == "bone_spring")
        & (board["fit_window"] == "60d")
        & (board["target"] == "36m")
        & (board["model"] == "current_app")
    ].iloc[0]
    saved = pd.read_csv(RESULTS_DIR / "well_errors.csv", dtype={"well_id": str})
    adopted = saved[
        (saved["play"] == "bone_spring")
        & (saved["fit_window"] == "60d")
        & (saved["target"] == "36m")
        & (saved["model"] == "flow_blend")
    ]
    series = adopted if len(adopted) == compared else saved[
        (saved["play"] == "bone_spring")
        & (saved["fit_window"] == "60d")
        & (saved["target"] == "36m")
        & (saved["model"] == "current_app")
    ]
    values = series["pct_error"].to_numpy(dtype=float)
    values = values[np.isfinite(values)]
    assert abs(float(np.median(np.abs(values))) - float(cell["median_abs_pct_error"])) < 0.02
    assert int(cell["n_scored"]) == len(values)
