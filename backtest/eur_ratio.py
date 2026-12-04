"""Held-out EUR as the 36-month forecast times a play ratio.

The ratio is the median, on other wells of the play, of reference EUR divided
by actual 36-month oil. It is shrunk toward the median of the training wells
in a fixed group. The plays that were already on the scoreboard share one
group, so their published EUR does not move when a new basin is added.
Midland and the DJ Basin each shrink only toward their own wells. k is chosen
on that group's training wells. The 12-, 24-, and 36-month forecasts are not changed.
A Wolfcamp county factor is left out of the forecast this shrinkage sees.
The published EUR still multiplies the county-scaled 36-month integral.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.priors import SEED, UNTUNED_PLAYS, assign_folds

# Oil late-life EUR for a play that stays on the default curve. Gas scoring
# does not pass these plays, so gas EUR stays the curve integral. SCOOP/STACK
# is its own region: the ratio is the training-fold median, and k does not
# shrink it toward another play.
OIL_RATIO_PLAYS = frozenset({"scoop_stack"})

EUR_K_PATH = Path(__file__).resolve().parent / "eur_k.json"

# Inner-fold search. A large k stays near the group median.
K_GRID = (0.0, 4.0, 8.0, 16.0, 32.0, 64.0, 128.0, 256.0, 1024.0)
# A stored k is replaced only when another k cuts the inner-fold EUR median
# absolute error by more than this. The grid is close: on the current oil
# board the runner-up is within a tenth of a point, so a smaller bar would
# let a Bone Spring 60-day forecast change move every core play's ratio.
K_MIN_GAIN = 0.5
# Fixed groups. Membership does not depend on which other plays happen to be
# loaded. The five plays already on main share one group: splitting them moves
# Wolfcamp's 90-day late-life EUR by more than 2 points. A play that is not
# listed, including Midland and the DJ Basin, is its own group.
REGION = {
    "wolfcamp": "core",
    "bone_spring": "core",
    "eagle_ford": "core",
    "middle_bakken": "core",
    "three_forks": "core",
}


def play_region(play):
    return REGION.get(str(play), str(play))


def shrink_ratio(play_median, pool_median, n, k):
    """Pull ``play_median`` toward ``pool_median`` by n / (n + k)."""
    weight = float(n) / (float(n) + float(k))
    return float(pool_median) + weight * (float(play_median) - float(pool_median))


def _well_frame(errors):
    """One row per well: play, fold, and reference EUR / actual 36-month oil."""
    current = errors[errors["model"] == "current_app"].copy()
    current["well_id"] = current["well_id"].astype(str)
    columns = ["well_id", "play", "fit_window", "actual_bbl", "forecast_bbl"]
    if "forecast_basis_bbl" in current.columns:
        columns.append("forecast_basis_bbl")
    if "county_scale" in current.columns:
        columns.append("county_scale")
    month = current[current["target"] == "36m"][columns].rename(
        columns={"actual_bbl": "actual_36", "forecast_bbl": "forecast_36"}
    )
    if "forecast_basis_bbl" in month.columns:
        # County level is not part of the shrinkage search. A blank basis
        # means this row had no county factor.
        basis = pd.to_numeric(month["forecast_basis_bbl"], errors="coerce")
        month["forecast_basis"] = basis.where(basis.notna(), month["forecast_36"])
        month = month.drop(columns=["forecast_basis_bbl"])
    else:
        month["forecast_basis"] = month["forecast_36"]
    if "county_scale" in month.columns:
        month["county_scale"] = pd.to_numeric(month["county_scale"], errors="coerce").fillna(1.0)
    else:
        month["county_scale"] = 1.0
    late = current[current["target"] == "eur"][
        ["well_id", "play", "fit_window", "actual_bbl"]
    ].rename(columns={"actual_bbl": "actual_eur"})
    rows = month.merge(late, on=["well_id", "play", "fit_window"])
    folds = {}
    for play, group in rows.groupby("play"):
        folds.update(assign_folds(group["well_id"].unique(), seed=SEED))
    rows["fold"] = rows["well_id"].map(folds).astype(int)
    wells = rows.drop_duplicates("well_id")[["well_id", "play", "fold", "actual_36", "actual_eur"]].copy()
    wells["ratio"] = wells["actual_eur"] / wells["actual_36"]
    wells = wells[np.isfinite(wells["ratio"]) & (wells["actual_36"] > 0)]
    return rows, wells


def _play_ratios(train_wells, k):
    pool = float(train_wells["ratio"].median())
    ratios = {}
    counts = {}
    for play, group in train_wells.groupby("play"):
        counts[play] = int(len(group))
        ratios[play] = shrink_ratio(float(group["ratio"].median()), pool, len(group), k)
    return ratios, pool


def _inner_errors(rows, wells, k):
    errors = []
    for fold in sorted(wells["fold"].unique()):
        train = wells[wells["fold"] != fold]
        if train.empty:
            continue
        ratios, pool = _play_ratios(train, k)
        held = rows[rows["fold"] == fold]
        for record in held.itertuples(index=False):
            ratio = ratios.get(record.play, pool)
            forecast = record.forecast_basis
            actual = record.actual_eur
            if forecast is None or actual is None or actual <= 0 or not np.isfinite(forecast):
                continue
            errors.append((forecast * ratio - actual) / actual * 100.0)
    return errors


def _k_score(rows, wells, k):
    values = np.asarray(_inner_errors(rows, wells, k), dtype=float)
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return None
    return float(np.median(np.abs(values))), abs(float(np.median(values)))


def _choose_k(rows, wells, incumbent=None):
    best = None
    best_rank = None
    for k in K_GRID:
        rank = _k_score(rows, wells, k)
        if rank is None:
            continue
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best = float(k)
    if best is None:
        return float(K_GRID[-1])
    if incumbent is None:
        return best
    try:
        incumbent = float(incumbent)
    except (TypeError, ValueError):
        return best
    held = _k_score(rows, wells, incumbent)
    if held is not None and best_rank[0] > held[0] - K_MIN_GAIN:
        return incumbent
    return best


def _without_untuned(rows, wells, ratio_plays=()):
    """Plays with no shipped curve stay out of the search.

    ``ratio_plays`` is the oil exception: those plays keep the default curve
    and still get a late-life ratio. Gas does not pass them.
    """
    skip = set(UNTUNED_PLAYS) - {str(play) for play in ratio_plays}
    if not skip:
        return rows, wells
    keep = ~wells["play"].astype(str).isin(skip)
    wells = wells.loc[keep].copy()
    rows = rows.loc[~rows["play"].astype(str).isin(skip)].copy()
    return rows, wells


def apply_eur_ratios(errors, incumbents=None, ratio_plays=()):
    """Replace current-app EUR forecasts with forecast_36 times the held-out ratio.

    Returns the updated frame and one record per play and outer fold. Each
    basin chooses its own k and its own pool, using only that basin's wells.
    ``incumbents`` maps a region to ``{fold: k}``. A stored k is kept when no
    other k cuts the inner-fold EUR error by more than ``K_MIN_GAIN``.
    A play in ``UNTUNED_PLAYS`` is left on the curve EUR unless it is named in
    ``ratio_plays``. Oil passes ``OIL_RATIO_PLAYS``. Gas does not. Either way
    the play is its own region, so its wells do not move another play's ratio.
    """
    incumbents = incumbents or {}
    rows, wells = _well_frame(errors)
    rows, wells = _without_untuned(rows, wells, ratio_plays=ratio_plays)
    wells["region"] = wells["play"].map(play_region)
    rows["region"] = rows["play"].map(play_region)
    assignments = {}
    report = []
    for region, region_wells in wells.groupby("region"):
        region_rows = rows[rows["region"] == region]
        for fold in range(5):
            train = region_wells[region_wells["fold"] != fold]
            if train.empty:
                continue
            stored = (incumbents.get(str(region)) or {}).get(str(fold))
            if stored is None:
                stored = (incumbents.get(str(region)) or {}).get(fold)
            k = _choose_k(region_rows[region_rows["fold"] != fold], train, incumbent=stored)
            ratios, pool = _play_ratios(train, k)
            test_wells = region_wells[region_wells["fold"] == fold]
            for play, group in test_wells.groupby("play"):
                ratio = float(ratios.get(play, pool))
                report.append({
                    "play": play,
                    "fold": int(fold),
                    "k": k,
                    "ratio": ratio,
                    "n_test": int(len(group)),
                })
                for well_id in group["well_id"]:
                    assignments[str(well_id)] = ratio
    updated = errors.copy()
    updated["well_id"] = updated["well_id"].astype(str)
    indexed = rows.set_index(["well_id", "fit_window"])
    forecast_36 = indexed["forecast_36"]
    county_scale = indexed["county_scale"] if "county_scale" in indexed.columns else None
    mask = (updated["model"] == "current_app") & (updated["target"] == "eur")
    for index in updated.index[mask]:
        well_id = str(updated.at[index, "well_id"])
        window = updated.at[index, "fit_window"]
        ratio = assignments.get(well_id)
        key = (well_id, window)
        if ratio is None or key not in forecast_36.index:
            continue
        forecast = forecast_36.loc[key]
        actual = updated.at[index, "actual_bbl"]
        if not np.isfinite(forecast) or actual is None or not np.isfinite(actual) or actual <= 0:
            continue
        # A well can have duplicate index labels if the merge was not unique.
        value = float(forecast.iloc[0] if isinstance(forecast, pd.Series) else forecast)
        level = 1.0
        if county_scale is not None and key in county_scale.index:
            raw_level = county_scale.loc[key]
            raw_level = raw_level.iloc[0] if isinstance(raw_level, pd.Series) else raw_level
            if raw_level is not None and np.isfinite(raw_level) and float(raw_level) > 0.0:
                level = float(raw_level)
        predicted = value * float(ratio) * level
        updated.at[index, "forecast_bbl"] = predicted
        updated.at[index, "pct_error"] = (predicted - float(actual)) / float(actual) * 100.0
    drop = [name for name in ("forecast_basis_bbl", "county_scale") if name in updated.columns]
    if drop:
        updated = updated.drop(columns=drop)
    return updated, report


def load_eur_k(path=EUR_K_PATH):
    """Stored shrinkage per region and fold. Missing file means choose freely."""
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def write_eur_k(report, path=EUR_K_PATH):
    """Write the k each region actually used, one value per fold."""
    stored = {}
    for row in report:
        region = play_region(row["play"])
        stored.setdefault(region, {})[str(int(row["fold"]))] = float(row["k"])
    path.write_text(json.dumps(stored, indent=2, sort_keys=True) + "\n")
    return path


def shipped_ratios(errors, ratio_plays=()):
    """One ratio and one k per play, each chosen inside that play's basin."""
    rows, wells = _well_frame(errors)
    rows, wells = _without_untuned(rows, wells, ratio_plays=ratio_plays)
    wells["region"] = wells["play"].map(play_region)
    rows["region"] = rows["play"].map(play_region)
    ratios = {}
    ks = {}
    for region, region_wells in wells.groupby("region"):
        region_rows = rows[rows["region"] == region]
        k = _choose_k(region_rows, region_wells)
        region_ratios, _pool = _play_ratios(region_wells, k)
        for play, ratio in region_ratios.items():
            ratios[str(play)] = float(ratio)
            ks[str(play)] = float(k)
    return ratios, ks
