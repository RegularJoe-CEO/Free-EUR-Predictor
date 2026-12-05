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
# First-production year on the EUR ratio. The factor is that year's median
# well ratio divided by the play median, shrunk toward 1 by n/(n+k). A huge
# k is a factor of 1. It is kept unless another k cuts the inner-fold EUR
# median absolute error by more than K_MIN_GAIN, the 108-month training
# subset gets worse at a window, or absolute bias grows by more than 10 points.
VINTAGE_K_GRID = (1.0e12, 0.0, 4.0, 8.0, 16.0, 32.0, 64.0, 128.0, 256.0, 1024.0)
VINTAGE_BIAS = 10.0
VINTAGE_WINDOWS = ("30d", "60d", "90d", "180d")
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


def _year_table(train, k):
    """Per play and first-production year, shrunk toward 1."""
    table = {}
    if train is None or len(train) == 0:
        return table
    weight_cap = float(k) >= 1.0e11
    for play, group in train.groupby("play"):
        base = float(group["ratio"].median())
        if not np.isfinite(base) or base <= 0.0:
            continue
        for year, year_group in group.groupby("year"):
            raw = float(year_group["ratio"].median()) / base
            if not np.isfinite(raw) or raw <= 0.0:
                continue
            count = int(len(year_group))
            weight = 0.0 if weight_cap else count / (count + float(k))
            table[(str(play), int(year))] = 1.0 + weight * (raw - 1.0)
    return table


def _year_factor(table, play, year):
    if year is None or not np.isfinite(year):
        return 1.0
    return float(table.get((str(play), int(year)), 1.0))


def _vintage_score(panel, one, k, play_k):
    """Inner-fold EUR errors of one shrinkage k. ``panel`` is already the training rows.

    The play ratio on an inner fold is refit on the other training wells only.
    A ratio fit for a different split can include wells this score is not
    allowed to see.
    """
    folds = sorted(int(fold) for fold in one["fold"].unique())
    chunks = []
    long_chunks = {window: [] for window in VINTAGE_WINDOWS}
    for fold in folds:
        inner = one[one["fold"] != fold]
        if inner.empty:
            continue
        ratios, pool = _play_ratios(inner, play_k)
        table = _year_table(inner, k)
        held = panel[panel["fold"] == fold]
        if held.empty:
            continue
        factor = np.array(
            [_year_factor(table, play, year) for play, year in zip(held["play"], held["year"])],
            dtype=float,
        )
        play_ratio = np.array(
            [float(ratios.get(play, pool)) for play in held["play"]],
            dtype=float,
        )
        pred = (
            held["forecast_36"].to_numpy(dtype=float)
            * play_ratio
            * factor
            * held["county_scale"].to_numpy(dtype=float)
        )
        actual = held["actual_eur"].to_numpy(dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            err = (pred - actual) / actual * 100.0
        ok = np.isfinite(err) & np.isfinite(actual) & (actual > 0.0)
        if not ok.any():
            continue
        chunks.append(err[ok])
        windows = held["fit_window"].to_numpy()
        months = held["n_months"].to_numpy(dtype=float)
        for window in VINTAGE_WINDOWS:
            mask = ok & (windows == window) & np.isfinite(months) & (months >= 108.0)
            long_chunks[window].append(err[mask])
    if not chunks:
        return None
    values = np.concatenate(chunks)
    long_meds = []
    for window in VINTAGE_WINDOWS:
        parts = [part for part in long_chunks[window] if len(part)]
        if not parts:
            long_meds.append(np.nan)
            continue
        long_meds.append(float(np.median(np.abs(np.concatenate(parts)))))
    return float(np.median(np.abs(values))), abs(float(np.median(values))), long_meds


def _choose_vintage_k(panel, one, play_k):
    """Shrinkage for the year factor. A factor of 1 wins unless the bar is cleared."""
    if one is None or len(one) == 0 or panel is None or len(panel) == 0:
        return 1.0e12
    best = None
    best_rank = None
    base = None
    for k in VINTAGE_K_GRID:
        scored = _vintage_score(panel, one, k, play_k)
        if scored is None:
            continue
        med, bias, long_meds = scored
        if float(k) >= 1.0e11:
            base = (med, bias, long_meds)
        rank = (med, bias, abs(float(k)))
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best = (float(k), med, bias, long_meds)
    if best is None or base is None:
        return 1.0e12
    k, med, bias, long_meds = best
    base_med, base_bias, base_long = base
    if med > base_med - K_MIN_GAIN:
        return 1.0e12
    if bias > base_bias + VINTAGE_BIAS:
        return 1.0e12
    if any(
        np.isfinite(candidate) and np.isfinite(reference) and candidate > reference + 1e-6
        for candidate, reference in zip(long_meds, base_long)
    ):
        return 1.0e12
    return float(k)


def _vintage_panel(rows, wells, years, months):
    """Well-window rows plus the year and history length used to choose the factor."""
    if not years:
        return None, None
    year_map = {str(key): value for key, value in years.items()}
    month_map = {str(key): value for key, value in (months or {}).items()}
    base = wells.copy()
    base["well_id"] = base["well_id"].astype(str)
    base["year"] = base["well_id"].map(year_map)
    base["n_months"] = pd.to_numeric(base["well_id"].map(month_map), errors="coerce")
    base = base[base["year"].notna()].copy()
    if base.empty:
        return None, None
    base["year"] = base["year"].astype(int)
    panel = rows.merge(
        base[["well_id", "year", "n_months"]],
        on="well_id",
        how="inner",
    )
    panel["county_scale"] = pd.to_numeric(panel["county_scale"], errors="coerce").fillna(1.0)
    panel = panel[np.isfinite(panel["forecast_36"]) & np.isfinite(panel["actual_eur"])]
    if panel.empty:
        return None, None
    return panel, base


def held_out_vintage(rows, wells, years, months, play_k):
    """Year multiplier per well. Choices for a fold use the other folds only.

    ``play_k`` maps ``(region, fold)`` to the play-ratio shrinkage already
    chosen on that fold's training wells. Inner scores refit the play ratio
    on the inner training wells with that k. Returns ``{well_id: factor}``
    and one record per play and fold. A missing year is 1.
    """
    factors = {str(well_id): 1.0 for well_id in wells["well_id"]}
    notes = []
    panel, one = _vintage_panel(rows, wells, years, months)
    if panel is None:
        return factors, notes
    for region, region_one in one.groupby("region"):
        region_panel = panel[panel["region"] == region]
        for fold in range(5):
            train_one = region_one[region_one["fold"] != fold]
            train_panel = region_panel[region_panel["fold"] != fold]
            if train_one.empty or train_panel.empty:
                continue
            k = _choose_vintage_k(train_panel, train_one, play_k.get((str(region), int(fold)), 0.0))
            table = _year_table(train_one, k)
            test = region_one[region_one["fold"] == fold]
            for record in test.itertuples(index=False):
                factors[str(record.well_id)] = _year_factor(table, record.play, record.year)
            for play in sorted(set(test["play"].astype(str))):
                notes.append({
                    "play": play,
                    "fold": int(fold),
                    "vintage_k": None if k >= 1.0e11 else float(k),
                })
    return factors, notes


def apply_eur_ratios(errors, incumbents=None, ratio_plays=(), years=None, months=None):
    """Replace current-app EUR forecasts with forecast_36 times the held-out ratio.

    Returns the updated frame and one record per play and outer fold. Each
    basin chooses its own k and its own pool, using only that basin's wells.
    ``incumbents`` maps a region to ``{fold: k}``. A stored k is kept when no
    other k cuts the inner-fold EUR error by more than ``K_MIN_GAIN``.
    A play in ``UNTUNED_PLAYS`` is left on the curve EUR unless it is named in
    ``ratio_plays``. Oil passes ``OIL_RATIO_PLAYS``. Gas does not. Either way
    the play is its own region, so its wells do not move another play's ratio.
    ``years`` maps a well id to its first-production year. When it is passed,
    a shrunk per-year factor multiplies the play ratio. The factor is chosen
    on the other folds only. Without ``years`` the factor is 1, which is the
    gas path.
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
    play_k = {}
    for row in report:
        play_k[(play_region(row["play"]), int(row["fold"]))] = float(row["k"])
    vintage, vintage_notes = held_out_vintage(rows, wells, years, months, play_k)
    note_key = {(row["play"], int(row["fold"])): row["vintage_k"] for row in vintage_notes}
    for row in report:
        row["vintage_k"] = note_key.get((row["play"], int(row["fold"])))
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
        # A factor of 1 has to leave the product bit for bit, so wells with no
        # vintage term match a run that never multiplied.
        factor = float(vintage.get(well_id, 1.0))
        if factor != 1.0:
            predicted *= factor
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


def shipped_vintage(errors, years, months=None, ratio_plays=()):
    """Full-sample year factors. The same inner-fold rule, with no well held out.

    Each inner score refits the play ratio on that inner split's training
    wells. A play whose rule keeps a factor of 1 is omitted.
    """
    if not years:
        return {}
    rows, wells = _well_frame(errors)
    rows, wells = _without_untuned(rows, wells, ratio_plays=ratio_plays)
    wells["region"] = wells["play"].map(play_region)
    rows["region"] = rows["play"].map(play_region)
    play_k = {}
    for region, region_wells in wells.groupby("region"):
        region_rows = rows[rows["region"] == region]
        play_k[str(region)] = _choose_k(region_rows, region_wells)
    panel, one = _vintage_panel(rows, wells, years, months)
    if panel is None:
        return {}
    shipped = {}
    for region, region_one in one.groupby("region"):
        region_panel = panel[panel["region"] == region]
        k = _choose_vintage_k(region_panel, region_one, play_k.get(str(region), 0.0))
        if k >= 1.0e11:
            continue
        table = _year_table(region_one, k)
        for play in sorted(set(region_one["play"].astype(str))):
            years_out = {
                str(year): float(factor)
                for (table_play, year), factor in sorted(table.items())
                if table_play == play
            }
            if not years_out:
                continue
            if all(abs(factor - 1.0) <= 1e-12 for factor in years_out.values()):
                continue
            shipped[play] = {"k": float(k), "years": years_out}
    return shipped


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
