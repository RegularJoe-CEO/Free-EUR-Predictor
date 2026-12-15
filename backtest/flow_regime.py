"""Transient linear flow, then a boundary-dominated decline.

The early window sets the rate level and an exponent near one half. The end
of linear flow (``t_elf``) and the decline after it come from other wells of
the play whose full history leaves the half-slope. Folds are the scoreboard's
5-fold by-well split, seed 4860. A forecast does not read its own future.

The candidate EUR is the integral of that rate down to 50 per day (or 30
years). It is not the 36-month forecast times the play ratio. A blend with
the current app uses a weight chosen on the training wells of the fold.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.eur_ratio import play_region, shrink_ratio
from backtest.hindcast import (
    HORIZON_MONTHS,
    WINDOW_MONTHS,
    first_month_uptime,
    fit_rates,
    horizon_day,
    month_index_frame,
)
from backtest.models import APP_FORECAST_DAYS, ECONOMIC_LIMIT_BBLPD, dmin_per_day
from backtest.priors import N_FOLDS, SEED, assign_folds

ROOT = Path(__file__).resolve().parents[1]
ADOPTION_PATH = ROOT / "src" / "flow_adoption.json"

# Exponent of transient linear flow. 0.5 is the half-slope. The fit may move
# a little either way; it does not become a free decline exponent.
N_LO = 0.35
N_HI = 0.65
# 0 is exponential. The other two are low-b hyperbolic.
B_GRID = (0.0, 0.3, 0.5)
MIN_PRE = 4
MIN_POST = 12
T_ELF_MIN = 120.0
T_ELF_MAX = 2800.0
# A detected decline outside this effective-annual band is not a boundary.
D_EFF_MIN = 0.08
D_EFF_MAX = 0.80
# A two-segment fit has to beat a single power law by this much before the
# well is allowed to set the prior. Otherwise it is still in one regime.
SSE_GAIN = 0.10
SHRINK_K = 8.0
MIN_PLAY_WELLS = 5
BLEND_WEIGHTS = tuple(round(0.1 * i, 1) for i in range(11))
BLEND_SLACK = 2.0
TARGETS = ("12m", "24m", "36m", "eur")
# Adopt only when held-out late-life EUR is at least this many points better
# and no horizon is worse by more than ADOPT_SLACK. Both bars are 2 points.
ADOPT_SLACK = 2.0
ADOPT_WIN = 2.0
# A heavier blend that swings the signed EUR bias by more than this is rejected.
# The training search then keeps a lighter weight that still fits the other limits.
BIAS_GROWTH = 10.0
# Plays with wells on both sides of this age have a long-history EUR subset.
LONG_MONTHS = 108.0
DEFAULT_PRIOR = {
    "t_elf": 730.0,
    "d": float(-np.log(1.0 - 0.20) / 365.0),
    "b": 0.3,
    "n_breaks": 0,
}


def flow_rate(t, q1, n, t_elf, decline, b, dmin=None):
    """Linear flow through ``t_elf``, then exponential or low-b hyperbolic.

    The two pieces meet at ``t_elf``. After the boundary, a decline flatter
    than the 6% effective annual floor is replaced by that floor, and a
    hyperbolic hands off to the floor once its nominal decline reaches it.
    """
    if dmin is None:
        dmin = dmin_per_day()
    t = np.asarray(t, dtype=float)
    q1 = float(q1)
    n = float(n)
    t_elf = max(float(t_elf), 1e-6)
    decline = float(decline)
    b = float(b)
    dmin = float(dmin)
    safe = np.maximum(t, 1e-6)
    q_lin = q1 * np.power(safe, -n)
    q_elf = float(q1 * (t_elf ** (-n)))
    dt = np.maximum(t - t_elf, 0.0)
    if b < 1e-8 or decline <= dmin:
        d_use = max(decline, dmin)
        q_bdf = q_elf * np.exp(-d_use * dt)
    else:
        t_switch = t_elf + (decline / dmin - 1.0) / (b * decline)
        q_switch = q_elf / (1.0 + b * decline * (t_switch - t_elf)) ** (1.0 / b)
        hyp = q_elf / np.power(1.0 + b * decline * dt, 1.0 / b)
        q_bdf = np.where(t <= t_switch, hyp, q_switch * np.exp(-dmin * (t - t_switch)))
    return np.where(t <= t_elf, q_lin, q_bdf)


def _fit_exponent(days, rates):
    """``q1`` and ``n`` for ``q = q1 * t ** (-n)``. One point uses n = 0.5."""
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    mask = np.isfinite(t) & np.isfinite(q) & (t > 0) & (q > 0)
    t, q = t[mask], q[mask]
    if len(t) == 0:
        raise ValueError("no positive rates")
    if len(t) == 1:
        n = 0.5
    else:
        x = np.log(t)
        y = np.log(q)
        var = float(np.sum((x - x.mean()) ** 2))
        if var <= 1e-12:
            n = 0.5
        else:
            slope = float(np.sum((x - x.mean()) * (y - y.mean())) / var)
            n = float(np.clip(-slope, N_LO, N_HI))
    q1 = float(np.exp(np.mean(np.log(q) + n * np.log(t))))
    return q1, n


def fit_flow(days, rates, prior):
    """Level and exponent on the early window. ``t_elf`` and the decline stay on the prior.

    Points after ``t_elf`` are left out of the half-slope fit. A window that
    is already past ``t_elf`` scales the boundary-dominated curve instead.
    """
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    mask = np.isfinite(t) & np.isfinite(q) & (t > 0) & (q > 0)
    t, q = t[mask], q[mask]
    if len(t) == 0:
        raise ValueError("no positive rates")
    t_elf = float(prior["t_elf"])
    early = t <= t_elf
    if np.any(early):
        return _fit_exponent(t[early], q[early])
    n = 0.5
    unit_q1 = t_elf ** n
    unit = flow_rate(t, unit_q1, n, t_elf, prior["d"], prior["b"])
    if np.any(unit <= 0) or not np.all(np.isfinite(unit)):
        raise ValueError("boundary curve is not positive")
    scale = float(np.exp(np.mean(np.log(q) - np.log(unit))))
    return scale * unit_q1, n


def _power_sse(t, q):
    q1, n = _fit_exponent(t, q)
    hat = q1 * np.power(t, -n)
    return float(np.sum((np.log(q) - np.log(hat)) ** 2))


def _decline_at(t, q, t_elf, q_elf, b):
    """Nominal daily decline after ``t_elf``, with the rate continuous at ``q_elf``."""
    dt = t - t_elf
    ok = dt > 1.0
    if int(np.sum(ok)) < MIN_POST:
        return None
    dt = dt[ok]
    qq = q[ok]
    if b < 1e-8:
        y = np.log(np.maximum(qq, 1e-12)) - np.log(q_elf)
        denom = float(np.sum(dt ** 2))
        if denom <= 0:
            return None
        decline = float(-np.sum(dt * y) / denom)
    else:
        y = ((q_elf / np.maximum(qq, 1e-12)) ** b - 1.0) / b
        denom = float(np.sum(dt ** 2))
        if denom <= 0:
            return None
        decline = float(np.sum(dt * y) / denom)
    if not np.isfinite(decline) or decline <= 0:
        return None
    return decline


def _effective(decline):
    return float(1.0 - np.exp(-decline * 365.0))


def detect_break(days, rates):
    """End of linear flow on a full history, or None when the history stays in one regime.

    The search tries a break after each producing month. The pre-break piece
    is a half-slope (exponent clamped near 0.5). The post-break piece is an
    exponential. The well enters the prior only when that split beats a
    single power law and the post-break decline is in a shale range.
    """
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    mask = np.isfinite(t) & np.isfinite(q) & (t > 0) & (q > 0)
    t, q = t[mask], q[mask]
    order = np.argsort(t, kind="mergesort")
    t, q = t[order], q[order]
    n = len(t)
    if n < MIN_PRE + MIN_POST:
        return None
    single = _power_sse(t, q)
    best = None
    for i in range(MIN_PRE, n - MIN_POST + 1):
        t_elf = float(t[i])
        if t_elf < T_ELF_MIN or t_elf > T_ELF_MAX:
            continue
        try:
            q1, exponent = _fit_exponent(t[:i], q[:i])
        except ValueError:
            continue
        q_elf = float(q1 * (t_elf ** (-exponent)))
        if q_elf <= 0:
            continue
        decline = _decline_at(t[i:], q[i:], t_elf, q_elf, 0.0)
        if decline is None:
            continue
        eff = _effective(decline)
        if eff < D_EFF_MIN or eff > D_EFF_MAX:
            continue
        hat = flow_rate(t, q1, exponent, t_elf, decline, 0.0, dmin=1e-12)
        if np.any(hat <= 0) or not np.all(np.isfinite(hat)):
            continue
        sse = float(np.sum((np.log(q) - np.log(hat)) ** 2))
        if best is None or sse < best["sse"]:
            best = {
                "t_elf": t_elf,
                "q1": q1,
                "n": exponent,
                "sse": sse,
                "t": t[i:],
                "q": q[i:],
                "q_elf": q_elf,
            }
    if best is None or not np.isfinite(single) or single <= 0:
        return None
    if best["sse"] > single * (1.0 - SSE_GAIN):
        return None
    fits = {}
    post_sse = {}
    for b in B_GRID:
        decline = _decline_at(best["t"], best["q"], best["t_elf"], best["q_elf"], b)
        if decline is None:
            continue
        eff = _effective(decline)
        if eff < D_EFF_MIN or eff > D_EFF_MAX:
            continue
        hat = flow_rate(best["t"], best["q1"], best["n"], best["t_elf"], decline, b, dmin=1e-12)
        if np.any(hat <= 0) or not np.all(np.isfinite(hat)):
            continue
        fits[b] = float(decline)
        post_sse[b] = float(np.sum((np.log(best["q"]) - np.log(hat)) ** 2))
    if not fits:
        return None
    return {"t_elf": best["t_elf"], "fits": fits, "sse": post_sse}


def _median(values):
    values = [float(v) for v in values if v is not None and np.isfinite(v)]
    if not values:
        return None
    return float(np.median(values))


def _choose_b(records):
    """b that wins the most wells, ties broken toward the lower b."""
    votes = {b: 0 for b in B_GRID}
    for record in records:
        sse = record["sse"]
        winner = min(sse, key=lambda b: (sse[b], b))
        votes[winner] += 1
    return min(B_GRID, key=lambda b: (-votes[b], b))


def _summarize(records, b):
    t_elf = _median(record["t_elf"] for record in records if b in record["fits"])
    decline = _median(record["fits"][b] for record in records if b in record["fits"])
    if t_elf is None or decline is None:
        return None
    return {"t_elf": t_elf, "d": decline, "b": float(b), "n_breaks": int(len(records))}


def _group_prior(records):
    if not records:
        return dict(DEFAULT_PRIOR)
    b = _choose_b(records)
    summary = _summarize(records, b)
    if summary is None:
        return dict(DEFAULT_PRIOR)
    return summary


def _shrink_prior(play_records, group_records):
    """Play median when enough wells break, otherwise the group prior.

    Below 5 breaks the play prior is the group prior, unchanged. At 5 or more,
    ``t_elf`` is the play median shrunk toward the group median by ``n/(n+8)``.
    The decline and ``b`` stay the play's own median. They are not shrunk.
    """
    group = _group_prior(group_records)
    if len(play_records) < MIN_PLAY_WELLS:
        out = dict(group)
        out["n_breaks"] = int(len(play_records))
        return out
    b = _choose_b(play_records)
    summary = _summarize(play_records, b)
    if summary is None:
        return group
    summary["t_elf"] = shrink_ratio(summary["t_elf"], group["t_elf"], len(play_records), SHRINK_K)
    return summary


def prior_excluding(breaks, well_plays, folds, play, excluded_folds):
    """Prior fit on wells whose fold is outside ``excluded_folds``.

    The outer test fold is always in that set, so its histories cannot move
    the blend weight. A training well's own fold is included too, so the
    weight is not fit on a prior that was built for a different held-out slice.
    """
    excluded = set(excluded_folds)
    region = play_region(play)
    play_train = [
        breaks[well_id]
        for well_id, other in well_plays.items()
        if other == play and folds.get(well_id) not in excluded and well_id in breaks
    ]
    group_train = [
        breaks[well_id]
        for well_id, other in well_plays.items()
        if play_region(other) == region and folds.get(well_id) not in excluded and well_id in breaks
    ]
    return _shrink_prior(play_train, group_train)


def priors_for_folds(breaks, well_plays, folds):
    """Held-out prior per well, and one full-sample prior per play.

    ``breaks`` maps well id to :func:`detect_break` output. Wells with no
    break are absent. A test well is not in its own prior, and it is not in
    the group pool for its fold.
    """
    by_play = {}
    for well_id, play in well_plays.items():
        by_play.setdefault(play, []).append(well_id)
    held = {}
    for play, ids in by_play.items():
        region = play_region(play)
        for fold in range(N_FOLDS):
            test = [well_id for well_id in ids if folds.get(well_id) == fold]
            if not test:
                continue
            play_train = [
                breaks[well_id]
                for well_id in ids
                if folds.get(well_id) != fold and well_id in breaks
            ]
            group_train = [
                breaks[well_id]
                for well_id, other in well_plays.items()
                if play_region(other) == region
                and folds.get(well_id) != fold
                and well_id in breaks
            ]
            prior = _shrink_prior(play_train, group_train)
            for well_id in test:
                held[well_id] = prior
    full = {}
    for play, ids in by_play.items():
        region = play_region(play)
        play_all = [breaks[well_id] for well_id in ids if well_id in breaks]
        group_all = [
            breaks[well_id]
            for well_id, other in well_plays.items()
            if play_region(other) == region and well_id in breaks
        ]
        full[play] = _shrink_prior(play_all, group_all)
    return held, full


def forecast_curve(
    days,
    rates,
    prior,
    early_uptime=1.0,
    early_until=0.0,
    q_limit=ECONOMIC_LIMIT_BBLPD,
    max_day=APP_FORECAST_DAYS,
):
    """Daily rate and EUR for one well. EUR stops at ``q_limit`` or ``max_day``.

    The returned volume is the raw integral. The page applies the scoreboard
    bias correction once, on top of this number.
    """
    q1, n = fit_flow(days, rates, prior)

    def fn(time, q1=q1, n=n):
        q = flow_rate(time, q1, n, prior["t_elf"], prior["d"], prior["b"])
        if early_until > 0.0 and early_uptime < 0.999:
            q = np.where(np.asarray(time, dtype=float) <= early_until, q * float(early_uptime), q)
        return q

    last = int(max_day)
    grid = np.arange(1, last + 1, dtype=float)
    rate = np.asarray(fn(grid), dtype=float)
    if not np.all(np.isfinite(rate)):
        raise ValueError("flow rate is not finite")
    above = np.flatnonzero(rate >= q_limit)
    if len(above) == 0 or int(above[-1]) + 1 < 2:
        return grid[:1], rate[:1], 0.0, q1, n
    end = int(above[-1]) + 1
    grid = grid[:end]
    rate = rate[:end]
    return grid, rate, float(np.trapezoid(rate, grid)), q1, n


def _volumes(q1, n, prior, frame, uptime, until):
    """One daily curve, then every horizon is a prefix of its trapezoid."""
    last = int(APP_FORECAST_DAYS)
    grid = np.arange(1, last + 1, dtype=float)
    q = flow_rate(grid, q1, n, prior["t_elf"], prior["d"], prior["b"])
    if until > 0.0 and uptime < 0.999:
        q = np.where(grid <= until, q * uptime, q)
    if not np.all(np.isfinite(q)):
        return {target: None for target in TARGETS}
    # Day spacing is 1, so the trapezoid through day d is the sum of the
    # adjacent-pair averages up to that day.
    pair = (q[:-1] + q[1:]) * 0.5
    cumulative = np.cumsum(pair)

    def through(day):
        d = int(np.floor(day))
        if d < 2:
            return 0.0
        return float(cumulative[min(d, last) - 2])

    out = {}
    for name, n_months in HORIZON_MONTHS.items():
        day = horizon_day(frame, n_months)
        out[name] = None if day is None else through(day)
    above = np.flatnonzero(q >= ECONOMIC_LIMIT_BBLPD)
    if len(above) == 0 or int(above[-1]) + 1 < 2:
        out["eur"] = 0.0
    else:
        out["eur"] = through(int(above[-1]) + 1)
    return out


def _percent(forecast, actual):
    if forecast is None or actual is None or not np.isfinite(forecast) or not np.isfinite(actual) or actual <= 0:
        return np.nan
    return (float(forecast) - float(actual)) / float(actual) * 100.0


def _actuals(errors):
    current = errors[errors["model"] == "current_app"]
    table = {}
    for record in current.itertuples(index=False):
        table.setdefault((str(record.well_id), str(record.fit_window)), {})[str(record.target)] = (
            record.actual_bbl,
            record.forecast_bbl,
            record.pct_error,
        )
    return table


def _finite(values):
    arr = np.asarray(list(values), dtype=float)
    return arr[np.isfinite(arr)]


def _median_abs(values):
    arr = _finite(values)
    if len(arr) == 0:
        return None
    return float(np.median(np.abs(arr)))


def _median_signed(values):
    arr = _finite(values)
    if len(arr) == 0:
        return None
    return float(np.median(arr))


def _bias_within_cap(candidate, baseline, growth=None):
    """True when absolute signed-median bias does not grow by more than ``growth`` points."""
    if candidate is None or baseline is None:
        return True
    if growth is None:
        growth = BIAS_GROWTH
    return abs(candidate) <= abs(baseline) + growth + 1e-9


def _blend_errors(train, weight, target):
    errors = []
    for row in train:
        app_err = row["app"][target]
        flow_err = row["flow"][target]
        if not np.isfinite(app_err) or not np.isfinite(flow_err):
            errors.append(np.nan)
        else:
            errors.append((1.0 - weight) * app_err + weight * flow_err)
    return errors


def choose_blend_weight(train):
    """Weight on the flow-regime forecast. 0 leaves the current app.

    ``train`` is a list of ``{"app": {target: error}, "flow": {target: error}}``.
    The caller passes training wells only. Blended percent error is the same
    weighted sum, because both errors share an actual. A weight that raises
    12-, 24-, or 36-month error at all, or grows absolute bias on those
    horizons at all, is dropped. Late-life EUR may rise by 2 points and its
    absolute bias may grow by 10. The lowest EUR median absolute error wins,
    and a lighter weight wins a tie.
    """
    base = {target: _median_abs(row["app"][target] for row in train) for target in TARGETS}
    base_bias = {target: _median_signed(row["app"][target] for row in train) for target in TARGETS}
    best_w = 0.0
    best_rank = None
    for weight in BLEND_WEIGHTS:
        med = {}
        signed = {}
        ok = True
        for target in TARGETS:
            errors = _blend_errors(train, weight, target)
            med[target] = _median_abs(errors)
            signed[target] = _median_signed(errors)
            if med[target] is None and target != "eur":
                ok = False
        if not ok or med["eur"] is None:
            continue
        if any(
            not _bias_within_cap(signed[target], base_bias[target], 0.0 if target != "eur" else BIAS_GROWTH)
            for target in TARGETS
        ):
            continue
        if any(
            med[target] is not None
            and base[target] is not None
            and med[target] > base[target] + (BLEND_SLACK if target == "eur" else 0.0) + 1e-9
            for target in TARGETS
        ):
            continue
        rank = (med["eur"], med["36m"] if med["36m"] is not None else 1e9, weight)
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_w = float(weight)
    return best_w


def _cell_medians(rows, key):
    return {target: _median_abs(row[key][target] for row in rows) for target in TARGETS}


def _long_history_ok(rows, key):
    """A play with wells under 108 months must not get worse on the long ones.

    The subset is the wells with ``long`` true. A play whose wells are all
    long, or whose ages are unknown, has no separate subset.
    """
    if not any(row.get("long") is False for row in rows):
        return True
    long_rows = [row for row in rows if row.get("long") is True]
    if not long_rows:
        return True
    base = _median_abs(row["app"]["eur"] for row in long_rows)
    got = _median_abs(row[key]["eur"] for row in long_rows)
    if base is None or got is None:
        return True
    return got <= base + 1e-9


def winning_model(rows):
    """``flow_regime`` or ``flow_blend`` when held-out EUR falls by at least 2 points.

    No horizon may rise by more than 2 points. Absolute late-life EUR bias may
    not grow by more than 10 points. Where the play has wells under 108 months,
    the 108-month subset's EUR must not get worse. ``rows`` are the test wells
    of one play and window. Each has ``app``, ``flow``, and ``blend`` error maps.
    """
    base = _cell_medians(rows, "app")
    if base["eur"] is None:
        return None
    best = None
    for name in ("flow_regime", "flow_blend"):
        key = "flow" if name == "flow_regime" else "blend"
        got = _cell_medians(rows, key)
        if got["eur"] is None or got["eur"] > base["eur"] - ADOPT_WIN + 1e-9:
            continue
        if any(
            got[target] is not None
            and base[target] is not None
            and got[target] > base[target] + ADOPT_SLACK + 1e-9
            for target in TARGETS
        ):
            continue
        if not _bias_within_cap(_median_signed(row[key]["eur"] for row in rows), _median_signed(row["app"]["eur"] for row in rows)):
            continue
        if not _long_history_ok(rows, key):
            continue
        rank = (got["eur"], 0 if name == "flow_regime" else 1)
        if best is None or rank < best[0]:
            best = (rank, name)
    if best is None:
        return None
    return best[1]


def _well_ages(wells):
    """Months on production, from the frame or the cached well files."""
    months = {}

    def _take(frame):
        if "n_months" not in frame.columns or "well_id" not in frame.columns:
            return
        aged = frame.drop_duplicates("well_id")
        for record in aged.itertuples(index=False):
            value = getattr(record, "n_months", None)
            if value is None or not np.isfinite(value):
                continue
            months[str(record.well_id)] = float(value)

    _take(wells)
    if months:
        return months
    from backtest.run_scoreboard import DATA_DIR

    for name in ("wells.csv", "ndic_wells.csv", "midland_wells.csv", "dj_wells.csv"):
        path = DATA_DIR / name
        if path.exists():
            _take(pd.read_csv(path, dtype={"well_id": str}, usecols=["well_id", "n_months"]))
    return months


def _refit_flow_errors(row, prior, frames, actual, window):
    """Signed percent errors of one well, with ``prior`` instead of its held-out prior."""
    frame = frames[row["well_id"]]
    uptime, until = first_month_uptime(frame)
    days, rates = fit_rates(frame, row["fit_months"])
    try:
        q1, n = fit_flow(days, rates, prior)
        volumes = _volumes(q1, n, prior, frame, uptime, until)
    except (ValueError, FloatingPointError, OverflowError):
        volumes = {target: None for target in TARGETS}
    flow_err = {}
    for target in TARGETS:
        slot = actual.get((row["well_id"], window), {}).get(target)
        actual_bbl = None if slot is None else slot[0]
        flow_err[target] = _percent(volumes.get(target), actual_bbl)
    return flow_err


def score_stream(wells, production, actual_errors):
    """Flow-regime and blend rows for one stream, plus the adoption decision.

    ``actual_errors`` is the existing scoreboard frame. Current-app forecasts
    in it are already the published ones, including the EUR ratio. The blend
    uses those forecasts. This does not refit Arps, Duong, or the app.
    """
    meta = wells.drop_duplicates("well_id").set_index("well_id")["play"].to_dict()
    months = _well_ages(wells)
    actual = _actuals(actual_errors)
    frames = {}
    breaks = {}
    histories = []
    for well_id, group in production.groupby("well_id", sort=True):
        well_id = str(well_id)
        if well_id not in meta:
            continue
        try:
            frame = month_index_frame(group)
        except ValueError:
            continue
        frames[well_id] = frame
        producing = frame[frame["oil_bbl"] > 0]
        found = detect_break(
            producing["days_midpoint"].to_numpy(dtype=float),
            producing["rate_bblpd"].to_numpy(dtype=float),
        )
        if found is not None:
            breaks[well_id] = found
        histories.append(well_id)
    well_plays = {well_id: str(meta[well_id]) for well_id in histories}
    by_play = {}
    for well_id, play in well_plays.items():
        by_play.setdefault(play, []).append(well_id)
    folds = {}
    for ids in by_play.values():
        folds.update(assign_folds(ids, n_folds=N_FOLDS, seed=SEED))
    held, full = priors_for_folds(breaks, well_plays, folds)
    per_well = []
    rows = []
    print(f"  flow regime {len(frames)} wells, {len(breaks)} with a regime change", flush=True)
    for done, (well_id, frame) in enumerate(frames.items(), start=1):
        play = well_plays[well_id]
        prior = held.get(well_id, DEFAULT_PRIOR)
        uptime, until = first_month_uptime(frame)
        fold = int(folds[well_id])
        for window, n_months in WINDOW_MONTHS.items():
            days, rates = fit_rates(frame, n_months)
            base = {
                "well_id": well_id,
                "play": play,
                "fit_window": window,
                "fit_months": n_months,
                "n_fit_points": int(len(days)),
                "fold": fold,
            }
            app = {}
            flow_err = {}
            flow_fc = {}
            try:
                q1, n = fit_flow(days, rates, prior)
                volumes = _volumes(q1, n, prior, frame, uptime, until)
                fit_ok = True
            except (ValueError, FloatingPointError, OverflowError):
                q1, n = np.nan, np.nan
                volumes = {target: None for target in TARGETS}
                fit_ok = False
            for target in TARGETS:
                slot = actual.get((well_id, window), {}).get(target)
                actual_bbl = np.nan if slot is None else slot[0]
                app_fc = np.nan if slot is None else slot[1]
                app_err = np.nan if slot is None else slot[2]
                forecast = volumes.get(target)
                error = _percent(forecast, actual_bbl)
                app[target] = float(app_err) if app_err is not None and np.isfinite(app_err) else np.nan
                flow_err[target] = error
                flow_fc[target] = np.nan if forecast is None else float(forecast)
                rows.append({
                    **base,
                    "model": "flow_regime",
                    "fit_ok": fit_ok,
                    "qi": q1,
                    "di": float(prior["d"]),
                    "b": n,
                    "target": target,
                    "actual_bbl": actual_bbl,
                    "forecast_bbl": flow_fc[target],
                    "pct_error": error,
                })
            age = months.get(well_id)
            per_well.append({
                **base,
                "prior": prior,
                "long": None if age is None else bool(age >= LONG_MONTHS),
                "app": app,
                "flow": flow_err,
                "flow_fc": flow_fc,
                "app_fc": {
                    target: (
                        np.nan
                        if actual.get((well_id, window), {}).get(target) is None
                        else actual[(well_id, window)][target][1]
                    )
                    for target in TARGETS
                },
            })
    weights = {}
    for play in sorted(set(well_plays.values())):
        for window in WINDOW_MONTHS:
            for fold in range(N_FOLDS):
                # Refit flow on the outer training pool only. A training well
                # keeps the prior that excludes this test fold and its own fold,
                # so the held-out wells' full histories are not in the weight.
                train = []
                for row in per_well:
                    if row["play"] != play or row["fit_window"] != window or row["fold"] == fold:
                        continue
                    prior = prior_excluding(
                        breaks, well_plays, folds, play, {fold, row["fold"]}
                    )
                    train.append({
                        "app": row["app"],
                        "flow": _refit_flow_errors(row, prior, frames, actual, window),
                    })
                weights[(play, window, fold)] = choose_blend_weight(train) if train else 0.0
    # The page weight is the same rule on every well, with the full-sample flow
    # prior. That is the file the app ships, the way play_priors.json is the
    # full-sample structural prior. The scoreboard above stays on the fold weights.
    shipped = {}
    for play in sorted(set(well_plays.values())):
        prior = full.get(play, DEFAULT_PRIOR)
        for window in WINDOW_MONTHS:
            train = []
            for row in per_well:
                if row["play"] != play or row["fit_window"] != window:
                    continue
                train.append({
                    "app": row["app"],
                    "flow": _refit_flow_errors(row, prior, frames, actual, window),
                })
            shipped[(play, window)] = choose_blend_weight(train) if train else 0.0
    adopted = {}
    for play in sorted(set(well_plays.values())):
        for window in WINDOW_MONTHS:
            cell = [row for row in per_well if row["play"] == play and row["fit_window"] == window]
            for row in cell:
                weight = weights[(play, window, row["fold"])]
                blend = {}
                for target in TARGETS:
                    app_err = row["app"][target]
                    flow_err = row["flow"][target]
                    if not np.isfinite(app_err) or not np.isfinite(flow_err):
                        blend[target] = np.nan
                    else:
                        blend[target] = (1.0 - weight) * app_err + weight * flow_err
                row["blend"] = blend
                row["weight"] = weight
            winner = winning_model(cell)
            if winner is not None:
                adopted[(play, window)] = winner
    for row in per_well:
        weight = row["weight"]
        for target in TARGETS:
            app_fc = row["app_fc"][target]
            flow_fc = row["flow_fc"][target]
            if not np.isfinite(app_fc) or not np.isfinite(flow_fc):
                forecast = np.nan
            else:
                forecast = (1.0 - weight) * float(app_fc) + weight * float(flow_fc)
            actual_bbl = actual.get((row["well_id"], row["fit_window"]), {}).get(target)
            actual_value = np.nan if actual_bbl is None else actual_bbl[0]
            rows.append({
                "well_id": row["well_id"],
                "play": row["play"],
                "fit_window": row["fit_window"],
                "fit_months": row["fit_months"],
                "model": "flow_blend",
                "n_fit_points": row["n_fit_points"],
                "fit_ok": bool(np.isfinite(flow_fc) and np.isfinite(app_fc)),
                "qi": np.nan,
                "di": np.nan,
                "b": weight,
                "target": target,
                "actual_bbl": actual_value,
                "forecast_bbl": forecast,
                "pct_error": row["blend"][target],
            })
    report = {
        "n_breaks": len(breaks),
        "n_wells": len(frames),
        "held": [
            {"play": play, "fold": fold, "weight": weights[(play, window, fold)], "window": window, **held_prior}
            for (play, window, fold), _weight in weights.items()
            for held_prior in [_one_held_prior(per_well, play, fold)]
        ],
        "full": full,
        "adopted": {f"{play}:{window}": model for (play, window), model in adopted.items()},
        "weights": {f"{play}:{window}:{fold}": weight for (play, window, fold), weight in weights.items()},
        "shipped_weights": {
            f"{play}:{window}": weight for (play, window), weight in shipped.items()
        },
    }
    return pd.DataFrame(rows), adopted, full, report


def _one_held_prior(per_well, play, fold):
    for row in per_well:
        if row["play"] == play and row["fold"] == fold:
            return {
                "t_elf": float(row["prior"]["t_elf"]),
                "d": float(row["prior"]["d"]),
                "b": float(row["prior"]["b"]),
                "n_breaks": int(row["prior"].get("n_breaks", 0)),
            }
    return dict(DEFAULT_PRIOR)


def apply_adoption(errors, adopted_rows, adopted):
    """Replace current-app forecasts on cells the held-out score won.

    The replacement is the candidate forecast. The EUR ratio is not applied
    again: a pure flow EUR is already the integral, and a blend EUR already
    includes the current app's ratio EUR.
    """
    if not adopted:
        return errors
    updated = errors.copy()
    updated["well_id"] = updated["well_id"].astype(str)
    lookup = {}
    for record in adopted_rows.itertuples(index=False):
        if (record.play, record.fit_window) not in adopted:
            continue
        if record.model != adopted[(record.play, record.fit_window)]:
            continue
        lookup[(str(record.well_id), record.fit_window, record.target)] = (
            record.forecast_bbl,
            record.pct_error,
        )
    mask = updated["model"] == "current_app"
    for index in updated.index[mask]:
        key = (
            str(updated.at[index, "well_id"]),
            updated.at[index, "fit_window"],
            updated.at[index, "target"],
        )
        if key not in lookup:
            continue
        forecast, error = lookup[key]
        if forecast is None or not np.isfinite(forecast):
            continue
        updated.at[index, "forecast_bbl"] = float(forecast)
        updated.at[index, "pct_error"] = float(error) if error is not None and np.isfinite(error) else np.nan
    return updated


def window_name(early_days):
    """Scoreboard window for a fit length. 45 days is the 60-day row."""
    day = float(early_days)
    if day <= 30.0:
        return "30d"
    if day <= 60.0:
        return "60d"
    if day <= 120.0:
        return "90d"
    return "180d"


def load_adoption():
    if not ADOPTION_PATH.exists():
        return {}
    try:
        loaded = json.loads(ADOPTION_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def adoption_for(play, early_days, stream="oil"):
    """Shipped full-sample cell, or None when this play and window stays on the app."""
    if not play:
        return None
    table = load_adoption().get(stream) or {}
    play_cells = table.get(str(play)) or {}
    cell = play_cells.get(window_name(early_days))
    if not isinstance(cell, dict):
        return None
    try:
        return {
            "model": str(cell["model"]),
            "weight": float(cell.get("weight", 1.0)),
            "t_elf": float(cell["t_elf"]),
            "d": float(cell["d"]),
            "b": float(cell["b"]),
        }
    except (KeyError, TypeError, ValueError):
        return None


def blend_series(app_days, app_rate, flow_days, flow_rate, weight):
    """Rate blend drawn on the page.

    The reported EUR is not this integral. It is ``(1 - w)`` times the app EUR
    plus ``w`` times the flow EUR, the same volume blend the scoreboard gate
    uses. 12-, 24-, and 36-month scoreboard integrals do not stop at the
    economic limit. The EUR of each piece does. A curve that has already
    stopped contributes zero after its last day on the chart.
    """
    weight = float(weight)
    if weight <= 0.0:
        return np.asarray(app_days, dtype=float), np.asarray(app_rate, dtype=float)
    if weight >= 1.0:
        return np.asarray(flow_days, dtype=float), np.asarray(flow_rate, dtype=float)
    app_days = np.asarray(app_days, dtype=float)
    app_rate = np.asarray(app_rate, dtype=float)
    flow_days = np.asarray(flow_days, dtype=float)
    flow_rate = np.asarray(flow_rate, dtype=float)
    last = int(max(app_days[-1], flow_days[-1]))
    grid = np.arange(1, last + 1, dtype=float)
    app = np.interp(grid, app_days, app_rate, left=0.0, right=0.0)
    flow = np.interp(grid, flow_days, flow_rate, left=0.0, right=0.0)
    app[grid > app_days[-1]] = 0.0
    flow[grid > flow_days[-1]] = 0.0
    return grid, (1.0 - weight) * app + weight * flow


def attach_flow(errors, wells, production):
    """Score the candidate without overwriting the current-app baseline.

    The returned frame keeps the pre-adoption current-app forecasts and adds
    the candidate rows. Call :func:`apply_adoption` on a copy when building the
    published scoreboard. Saving that copy back to the errors file would make
    the next run blend an already blended baseline.
    """
    base = errors[~errors["model"].isin(["flow_regime", "flow_blend"])].copy()
    rows, adopted, full, report = score_stream(wells, production, base)
    keep = [column for column in base.columns if column in rows.columns]
    combined = pd.concat([base, rows[keep]], ignore_index=True)
    return combined, adopted, full, report


def _stream_payload(adopted, full, weights, shipped=None):
    stream_payload = {}
    shipped = shipped or {}
    for (play, window), model in adopted.items():
        prior = full.get(play) or DEFAULT_PRIOR
        if model == "flow_regime":
            weight = 1.0
        elif (play, window) in shipped:
            # Full-sample choice of the same training rule. Not the median of the folds.
            weight = float(shipped[(play, window)])
        else:
            fold_weights = [
                weights[(play, window, fold)]
                for fold in range(N_FOLDS)
                if (play, window, fold) in weights
            ]
            weight = float(np.median(fold_weights or [0.0]))
        if model == "flow_blend" and weight <= 1e-9:
            continue
        stream_payload.setdefault(play, {})[window] = {
            "model": model,
            "weight": weight,
            "t_elf": float(prior["t_elf"]),
            "d": float(prior["d"]),
            "b": float(prior["b"]),
        }
    return stream_payload


def _dump_adoption(payload):
    if payload:
        ADOPTION_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    elif ADOPTION_PATH.exists():
        ADOPTION_PATH.unlink()
    return payload


def write_adoption(full_by_stream, weights_by_stream, adopted_by_stream, shipped_by_stream=None):
    """Replace the adoption file with these streams. Other streams are dropped.

    ``shipped_by_stream`` is the full-sample weight. The fold weights stay in
    the scoreboard. This does not write ``src/play_priors.json``.
    """
    payload = {}
    shipped_by_stream = shipped_by_stream or {}
    for stream, adopted in adopted_by_stream.items():
        stream_payload = _stream_payload(
            adopted,
            full_by_stream.get(stream) or {},
            weights_by_stream.get(stream) or {},
            shipped_by_stream.get(stream),
        )
        if stream_payload:
            payload[stream] = stream_payload
    return _dump_adoption(payload)


def merge_stream_adoption(stream, adopted, full, weights, shipped=None):
    """Write one stream's cells and leave every other stream in the file alone.

    An empty decision removes that stream, including a cell that no longer wins.
    ``shipped`` is the full-sample weight for the page. Fold ``weights`` are the fallback.
    """
    payload = load_adoption()
    stream_payload = _stream_payload(adopted, full, weights, shipped)
    if stream_payload:
        payload[stream] = stream_payload
    else:
        payload.pop(stream, None)
    return _dump_adoption(payload)


def _weights_map(report):
    mapped = {}
    for key, weight in report["weights"].items():
        play, window, fold = key.split(":")
        mapped[(play, window, int(fold))] = float(weight)
    return mapped


def _shipped_map(report):
    mapped = {}
    for key, weight in (report.get("shipped_weights") or {}).items():
        play, window = key.split(":")
        mapped[(play, window)] = float(weight)
    return mapped


def comparison_lines(table):
    """36-month and late-life EUR, flow regime against the current app, Arps, and Duong."""
    from backtest.run_scoreboard import PLAY_LABEL, _fmt, _markdown_table

    models = ("current_app", "flow_regime", "flow_blend", "modified_arps", "duong")
    labels = {
        "current_app": "current app",
        "flow_regime": "flow regime",
        "flow_blend": "flow blend",
        "modified_arps": "modified Arps",
        "duong": "Duong",
        "36m": "36-month cum",
        "eur": "late-life EUR",
    }
    blocks = []
    for target in ("36m", "eur"):
        rows = []
        part = table[table["target"] == target]
        for play in ("bone_spring", "wolfcamp", "eagle_ford", "middle_bakken", "three_forks", "midland", "dj_basin"):
            for window in ("30d", "60d", "90d", "180d"):
                for model in models:
                    hit = part[
                        (part["play"] == play)
                        & (part["fit_window"] == window)
                        & (part["model"] == model)
                    ]
                    if hit.empty:
                        continue
                    record = hit.iloc[0]
                    rows.append({
                        "Play": PLAY_LABEL.get(play, play),
                        "Fit window": window,
                        "Model": labels[model],
                        "Scored": int(record["n_scored"]),
                        "Median abs %": _fmt(record["median_abs_pct_error"], 1),
                        "Bias %": _fmt(record["bias_signed_median_pct"], 1),
                    })
        blocks.append(
            f"**{labels[target]}.** Median absolute percent error and signed-median bias.\n\n"
            + _markdown_table(
                pd.DataFrame(rows),
                ["Play", "Fit window", "Model", "Scored", "Median abs %", "Bias %"],
            )
        )
    return "\n\n".join(blocks)


def prior_lines(report):
    from backtest.run_scoreboard import PLAY_LABEL, _fmt, _markdown_table

    full = report["full"]
    rows = []
    for play, prior in sorted(full.items()):
        decline = float(prior["d"])
        rows.append({
            "Play": PLAY_LABEL.get(play, play),
            "Breaks": int(prior.get("n_breaks", 0)),
            "t_elf days": _fmt(prior["t_elf"], 0),
            "Decline %/yr": _fmt((1.0 - np.exp(-decline * 365.0)) * 100.0, 1),
            "b": _fmt(prior["b"], 1),
        })
    return _markdown_table(
        pd.DataFrame(rows),
        ["Play", "Breaks", "t_elf days", "Decline %/yr", "b"],
    )


def publish():
    """Score oil and gas from the cached wells and write the candidate onto the scoreboard."""
    from backtest.hindcast import scoreboard_table
    from backtest.run_scoreboard import RESULTS_DIR, load_inputs
    from backtest.streams import _splice_report, load_streams, production_for_stream

    wells, production, _source = load_inputs()
    oil_path = RESULTS_DIR / "well_errors.csv"
    oil = pd.read_csv(oil_path, dtype={"well_id": str})
    oil = oil[~oil["model"].isin(["flow_regime", "flow_blend"])]
    print("oil", flush=True)
    oil_combined, oil_adopted, oil_full, oil_report = attach_flow(oil, wells, production)
    oil_combined.to_csv(oil_path, index=False)

    streams = load_streams()
    gas_prod = production_for_stream(production, streams, "gas")
    gas_path = RESULTS_DIR / "gas_errors.csv"
    gas = pd.read_csv(gas_path, dtype={"well_id": str})
    if "stream" in gas.columns:
        gas = gas.drop(columns=["stream"])
    gas = gas[~gas["model"].isin(["flow_regime", "flow_blend"])]
    print("gas", flush=True)
    gas_wells = gas_prod[["well_id", "play"]].drop_duplicates("well_id")
    if "n_months" in wells.columns:
        aged = wells[["well_id", "n_months"]].drop_duplicates("well_id")
        aged["well_id"] = aged["well_id"].astype(str)
        gas_wells = gas_wells.merge(aged, on="well_id", how="left")
    gas_combined, gas_adopted, gas_full, gas_report = attach_flow(gas, gas_wells, gas_prod)
    gas_combined.insert(0, "stream", "gas")
    # The error file already holds each play's pre-adoption baseline. Rewriting
    # it here would replace the other plays. SCOOP is already in the file, so
    # the scoreboard write below keeps those rows.

    payload = write_adoption(
        {"oil": oil_full, "gas": gas_full},
        {"oil": _weights_map(oil_report), "gas": _weights_map(gas_report)},
        {"oil": oil_adopted, "gas": gas_adopted},
        {"oil": _shipped_map(oil_report), "gas": _shipped_map(gas_report)},
    )
    _write_scoreboard(oil_combined, gas_combined, oil_adopted, gas_adopted)
    _write_section(oil_combined, oil_report, oil_adopted, gas_adopted, payload)
    _splice_report()
    print("adopted oil", oil_adopted, flush=True)
    print("adopted gas", gas_adopted, flush=True)


def _write_scoreboard(oil_errors, gas_errors, oil_adopted, gas_adopted):
    from backtest.hindcast import scoreboard_table
    from backtest.run_scoreboard import RESULTS_DIR

    path = RESULTS_DIR / "scoreboard.csv"
    previous = pd.read_csv(path) if path.exists() else None
    percent = ["median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"]

    def _fresh(errors, adopted, stream):
        frame = apply_adoption(errors, errors, adopted)
        frame = frame.drop(columns=["stream"], errors="ignore")
        table = scoreboard_table(frame)
        for column in percent:
            table[column] = table[column].round(2)
        table.insert(0, "stream", stream)
        return table

    # SCOOP gas lives in the error file, so a publish keeps it. Aggregate the
    # saved pre-adoption rows, not a second flow fit: the refit is for the
    # adoption decision, and rewriting every gas play would drop Haynesville
    # and move cells that are not a fresh aggregate of this file.
    gas_path = RESULTS_DIR / "gas_errors.csv"
    saved_scoop = pd.DataFrame()
    if gas_path.exists():
        saved = pd.read_csv(gas_path, dtype={"well_id": str})
        if "play" in saved.columns:
            saved_scoop = saved[saved["play"] == "scoop_stack"]
    if path.exists() and len(saved_scoop) and path.read_text().startswith("stream,"):
        from backtest.streams import replace_scoreboard_play

        replace_scoreboard_play("gas", "scoop_stack", _fresh(saved_scoop, gas_adopted, "gas"))
        print(f"wrote {path}", flush=True)
        return

    gas = _fresh(gas_errors, gas_adopted, "gas")

    # Fresh rows already leave non-winning current-app cells on the unblended
    # baseline. Do not keep a previous scoreboard's current-app: a second
    # publish would otherwise leave a blend that this gate dropped.
    oil = _fresh(oil_errors, oil_adopted, "oil")
    water = previous[previous["stream"] == "water"] if previous is not None and "stream" in previous.columns else pd.DataFrame()
    combined = pd.concat([oil, gas, water], ignore_index=True)
    combined.to_csv(path, index=False)
    print(f"wrote {path}", flush=True)


def _write_section(oil_errors, report, oil_adopted, gas_adopted, payload):
    from backtest.hindcast import scoreboard_table
    from backtest.run_scoreboard import REPORT_PATH

    table = scoreboard_table(apply_adoption(oil_errors, oil_errors, oil_adopted))
    adopted = ", ".join(f"{play} {window} ({model})" for (play, window), model in sorted(oil_adopted.items()))
    if not adopted:
        adopted = "none. The current app is unchanged on every play and window."
    gas_text = ", ".join(
        f"{play} {window} ({model})" for (play, window), model in sorted(gas_adopted.items())
    ) or "none"
    section = f"""## Flow regime

Transient linear flow, `q = q1 * t^(-n)` with `n` fit near 0.5, then exponential (`b = 0`) or low-b hyperbolic decline after `t_elf`. The early window sets `q1` and `n`. `t_elf` and the decline come from training wells whose full history leaves the half-slope. A play with fewer than 5 breaks uses the group prior as-is. A play with 5 or more uses its own decline and `b`, and shrinks only `t_elf` toward the group median by `n/(n+8)`. Folds are the same 5-fold by-well split, seed 4860. The blend weight for a fold is fit on the other folds only: each training well's flow prior excludes that test fold and the training well's own fold. The flow-regime EUR is the integral to 50 per day or 30 years. It does not use the 36-month ratio. 12-, 24-, and 36-month integrals do not stop at that limit, matching the other models. A weight that raises any training horizon by more than 2 points, or grows training late-life EUR absolute bias by more than 10 points, is dropped, and a lighter weight is kept when it still has the lower training EUR error. The page weight is that same rule on every well of the play, with the full-sample flow prior. `src/play_priors.json` is the full-sample structural prior and this score does not rewrite it. A cell is copied into the current app only when the held-out late-life EUR falls by at least 2 points, no held-out horizon is more than 2 points worse, held-out EUR absolute bias does not grow by more than 10 points, and a play with wells under 108 months does not get worse on that 108-month subset. The page EUR of a blend is that same volume blend, `(1 - w)` times the app EUR plus `w` times the flow EUR. P50 stays the scoreboard bias correction applied once. The band still starts on the model rate at the end of the fit.

Full-sample priors, the ones the page uses on an adopted cell. `Breaks` is how many wells in the play showed the regime change.

{prior_lines(report)}

Oil cells adopted: {adopted}

Gas cells adopted: {gas_text}.

{comparison_lines(table)}
"""
    text = REPORT_PATH.read_text()
    marker = "\n## Flow regime\n"
    gas_marker = "\n## Gas and water\n"
    if marker in text:
        text = text[: text.index(marker)] + text[text.index(gas_marker):] if gas_marker in text[text.index(marker):] else text[: text.index(marker)]
    if gas_marker in text:
        text = text[: text.index(gas_marker)] + "\n" + section + text[text.index(gas_marker):]
    else:
        text = text.rstrip() + "\n\n" + section
    bullet = (
        "* **flow regime** — transient linear flow `q(t) = q1 * t^(-n)` with n near 0.5, "
        "then exponential or low-b hyperbolic decline after `t_elf`. The early window sets q1 and n. "
        "`t_elf` and the post-boundary decline are a held-out per-play prior from training wells whose "
        "full history shows the regime change (5-fold by well, seed 4860). EUR is the integral to 50 per day "
        "or 30 years, not the 36-month ratio.\n"
        "* **flow blend** — `(1 - w)` times the current app plus `w` times the flow regime. "
        "`w` for a fold is fit on the other folds only. A weight that raises any training horizon by "
        "more than 2 points, or grows training late-life EUR absolute bias by more than 10 points, is dropped. "
        "The page ships that same rule on every well. The current app keeps a play and window only when the held-out "
        "late-life EUR falls by at least 2 points, no horizon is more than 2 points worse, held-out EUR absolute "
        "bias does not grow by more than 10 points, and a play with wells under 108 months does not get worse "
        "on that subset.\n"
    )
    needle = "* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.\n"
    if "* **flow regime**" not in text:
        text = text.replace(needle, needle + bullet, 1)
    else:
        start = text.find("* **flow regime**")
        end = text.find("\nPercent error is", start)
        if start != -1 and end != -1:
            text = text[:start] + bullet + "\n" + text[end + 1:]
    REPORT_PATH.write_text(text)
    _refresh_oil_tables(oil_errors, oil_adopted)
    print(f"updated {REPORT_PATH}", flush=True)
    if payload:
        print("shipped adoption", json.dumps(payload), flush=True)


def _refresh_oil_tables(oil_errors, oil_adopted):
    """Put the adopted oil numbers into the scoreboard tables already in BACKTEST.md."""
    from backtest.hindcast import scoreboard_table
    from backtest.run_scoreboard import (
        REPORT_PATH,
        _display_scoreboard,
        _eur_subset_note,
        _losing_cells_paragraph,
        load_inputs,
    )

    table = scoreboard_table(apply_adoption(oil_errors, oil_errors, oil_adopted))
    primary = table[table["model"].isin(["current_app", "modified_arps", "duong", "sepd"])].copy()
    for column in ("median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"):
        primary[column] = primary[column].round(2)
    show, columns = _display_scoreboard(primary)
    main_path = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "scoreboard_main_1bd6d02.csv"
    main_show = None
    if main_path.exists():
        main_board = pd.read_csv(main_path)
        main_oil = main_board[(main_board["stream"] == "oil") & (main_board["model"] == "current_app")]
        main_show, _main_columns = _display_scoreboard(main_oil)
    text = REPORT_PATH.read_text()
    adopted_windows = {f"{play} | {window}" for play, window in oil_adopted}
    replacements = {}
    for _, row in show[show["Model"] == "current app"].iterrows():
        window = str(row["Fit window"]).split(" ", 1)[0]
        if f"{row['Play']} | {window}" not in adopted_windows:
            continue
        prefix = f"| {row['Play']} | {row['Fit window']} | {row['Target']} | current app |"
        replacements[prefix] = "| " + " | ".join(str(row[col]) for col in columns) + " |"
    if main_show is not None:
        for _, row in main_show.iterrows():
            window = str(row["Fit window"]).split(" ", 1)[0]
            if f"{row['Play']} | {window}" in adopted_windows:
                continue
            prefix = f"| {row['Play']} | {row['Fit window']} | {row['Target']} | current app |"
            replacements.setdefault(prefix, "| " + " | ".join(str(row[col]) for col in columns) + " |")
    lines = []
    for line in text.splitlines():
        prefix = ""
        if line.startswith("| ") and "| current app |" in line and " mo)" in line:
            prefix = "|".join(line.split("|")[:5]) + "|"
        lines.append(replacements.get(prefix, line) if prefix else line)
    text = "\n".join(lines) + "\n"
    paragraph = _losing_cells_paragraph(primary).strip()
    text = "\n".join(
        paragraph if line.startswith("The current app does not beat every baseline") else line
        for line in text.splitlines()
    ) + "\n"
    wells, _, _ = load_inputs()
    note = _eur_subset_note(apply_adoption(oil_errors, oil_errors, oil_adopted), wells).strip()
    start = text.find("The late-life EUR rows in the scoreboard include every well")
    if start != -1 and note:
        end = text.find("\n## Full scoreboard", start)
        if end != -1:
            text = text[:start] + note + "\n" + text[end:]
    REPORT_PATH.write_text(text)


if __name__ == "__main__":
    publish()
