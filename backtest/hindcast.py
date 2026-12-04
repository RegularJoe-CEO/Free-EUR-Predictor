"""Turn a monthly series into hindcast forecasts.

Production is one row per calendar month. A nominal day window maps to the
nearest month count: 30 days -> 1 month, 60 -> 2, 90 -> 3, 180 -> 6.
The month's place on the clock is the calendar midpoint. The rate uses
days on production when that count is present, and the calendar length
otherwise.
"""

import math

import numpy as np
import pandas as pd

from backtest.models import (
    APP_FORECAST_DAYS,
    ECONOMIC_LIMIT_BBLPD,
    EUR_LIMIT,
    FITTERS,
    dmin_per_day,
    fit_current_app,
    rate_function,
    integrate_daily,
)
from backtest.score import percent_error

# Nominal early-life windows the app advertises, in producing months.
WINDOW_MONTHS = {
    "30d": 1,
    "60d": 2,
    "90d": 3,
    "180d": 6,
}
# Nominal last day of each window. The UI passes this as ``early_days``, so a
# shut-in inside the window still uses the window the caller asked for.
WINDOW_DAYS = {
    "30d": 30.0,
    "60d": 60.0,
    "90d": 90.0,
    "180d": 180.0,
}
HORIZON_MONTHS = {
    "12m": 12,
    "24m": 24,
    "36m": 36,
}
NOMINAL_WINDOW_DAYS = {"30d": 30.0, "60d": 60.0, "90d": 90.0, "180d": 180.0}


def _nominal_window_days(window):
    return NOMINAL_WINDOW_DAYS[window]
TAIL_MONTHS = 24
MIN_TAIL_POSITIVE_MONTHS = 12
# A fitted tail flatter than this (or still inclining) is replaced by the
# same 6% effective annual floor the modified-hyperbolic baseline uses.
TAIL_D_FLOOR_EFFECTIVE_ANNUAL = 0.06
MAX_TAIL_YEARS = 40.0
MODELS = ("current_app", "modified_arps", "duong", "sepd", "flow_regime", "flow_blend")
# bone_spring then wolfcamp matches the original Texas scoreboard order.
# Bakken benches follow so a regenerated file appends them. Midland and the
# DJ Basin stay after the plays that were already on main.
PLAY_ORDER = (
    "bone_spring",
    "wolfcamp",
    "eagle_ford",
    "middle_bakken",
    "three_forks",
    "midland",
    "dj_basin",
)


def rate_day_count(days_produced, days_in_month):
    """Days to divide monthly oil by when computing an average daily rate.

    ``days_produced`` is the NDIC days-on figure. It is used when it is a
    finite count from 1 through the calendar length of the month. A missing
    count, a zero, or a count longer than the month uses ``days_in_month``.
    RRC rows have no days-on figure, so they take that calendar path.
    """
    calendar = float(days_in_month)
    if not math.isfinite(calendar) or calendar <= 0:
        raise ValueError("days_in_month must be positive")
    if days_produced is None:
        return calendar
    produced = float(days_produced)
    if not math.isfinite(produced) or produced <= 0 or produced > calendar:
        return calendar
    return produced


def month_index_frame(group):
    """Continuous months starting at the first month with oil > 0.

    ``days_midpoint`` is the middle of the calendar month, counted from the
    first day of that first producing month. Shut-in months stay on that
    calendar. ``rate_bblpd`` divides monthly oil by :func:`rate_day_count`,
    so an NDIC month with a days-on figure uses producing days and an RRC
    month uses the calendar length.
    """
    frame = group.sort_values("ym").copy()
    oil = frame["oil_bbl"].to_numpy(dtype=float)
    positive = np.flatnonzero(oil > 0)
    if len(positive) == 0:
        raise ValueError("series has no oil")
    frame = frame.iloc[int(positive[0]) :].reset_index(drop=True)
    days = frame["days_in_month"].to_numpy(dtype=float)
    if np.any(~np.isfinite(days) | (days <= 0)):
        raise ValueError("days_in_month must be positive")
    if "days_produced" in frame.columns:
        produced = pd.to_numeric(frame["days_produced"], errors="coerce")
    else:
        produced = pd.Series(np.nan, index=frame.index)
    rate_days = np.array(
        [
            rate_day_count(None if pd.isna(value) else float(value), calendar)
            for value, calendar in zip(produced.to_numpy(), days)
        ],
        dtype=float,
    )
    end = np.cumsum(days)
    start = end - days
    frame["days_end"] = end
    frame["days_midpoint"] = start + days / 2.0
    frame["rate_days"] = rate_days
    frame["rate_bblpd"] = frame["oil_bbl"].to_numpy(dtype=float) / rate_days
    frame["month_index"] = np.arange(1, len(frame) + 1)
    return frame


def first_month_uptime(frame):
    """Days-on / calendar length for the first producing month, and that month's last day.

    A ratio of 1 leaves the forecast unchanged. RRC rows have no days-on
    count, so ``rate_days`` is the calendar length and the ratio is 1.
    """
    row = frame.iloc[0]
    calendar = float(row["days_in_month"])
    rate_days = float(row["rate_days"])
    if calendar <= 0:
        return 1.0, 0.0
    uptime = rate_days / calendar
    if not np.isfinite(uptime) or uptime <= 0 or uptime > 1:
        uptime = 1.0
    return float(uptime), float(row["days_end"])


def fit_rates(frame, n_months):
    """Positive-rate points inside the first ``n_months`` calendar months.

    Shut-in months (oil == 0) stay on the calendar, so the next month's
    midpoint still includes the gap, but a zero is not treated as a reservoir
    rate. Returns (days, rates) or empty arrays.
    """
    window = frame[frame["month_index"] <= n_months]
    producing = window[window["oil_bbl"] > 0]
    return (
        producing["days_midpoint"].to_numpy(dtype=float),
        producing["rate_bblpd"].to_numpy(dtype=float),
    )


def actual_cumulative(frame, n_months):
    """Sum of reported oil through month ``n_months``. None if that month is missing."""
    if int(frame["month_index"].max()) < n_months:
        return None
    return float(frame.loc[frame["month_index"] <= n_months, "oil_bbl"].sum())


def horizon_day(frame, n_months):
    """Last calendar day of month ``n_months``."""
    row = frame.loc[frame["month_index"] == n_months, "days_end"]
    if row.empty:
        return None
    return float(row.iloc[0])


def exponential_remaining(q_last, d_daily, q_limit=ECONOMIC_LIMIT_BBLPD, max_years=MAX_TAIL_YEARS):
    """Future barrels of an exponential decline from ``q_last`` down to ``q_limit``."""
    if q_last <= q_limit or d_daily <= 0:
        return 0.0
    t_limit = math.log(q_last / q_limit) / d_daily
    t_cap = max_years * 365.0
    if t_limit <= t_cap:
        return (q_last - q_limit) / d_daily
    return q_last / d_daily * (1.0 - math.exp(-d_daily * t_cap))


def late_life_eur(frame, tail_months=TAIL_MONTHS):
    """Cum-to-date plus an exponential tail fit on the last ``tail_months``.

    Returns a dict, or None when the tail does not have enough producing
    months to support a decline. The tail decline is not allowed to be
    flatter than 6% effective annual: a flat or rising end would otherwise
    invent a very large remaining volume. That floor makes the reference
    conservative on wells that are still in transient flow.
    """
    if len(frame) < tail_months:
        return None
    tail = frame.iloc[-tail_months:]
    producing = tail[tail["oil_bbl"] > 0]
    if len(producing) < MIN_TAIL_POSITIVE_MONTHS:
        return None
    t = producing["days_midpoint"].to_numpy(dtype=float)
    q = producing["rate_bblpd"].to_numpy(dtype=float)
    if np.any(q <= 0) or float(t[-1] - t[0]) <= 0:
        return None
    slope = float(np.polyfit(t, np.log(q), 1)[0])
    d_daily = -slope
    floor = float(dmin_per_day(TAIL_D_FLOOR_EFFECTIVE_ANNUAL))
    d_used = d_daily if d_daily > floor else floor
    q_last = float(q[-1])
    remaining = exponential_remaining(q_last, d_used)
    cum = float(frame["oil_bbl"].sum())
    eur = cum + remaining
    if not math.isfinite(eur) or eur <= 0:
        return None
    effective = 1.0 - math.exp(-d_used * 365.0)
    return {
        "eur_bbl": eur,
        "cum_bbl": cum,
        "remaining_bbl": remaining,
        "produced_fraction": cum / eur,
        "tail_effective_annual": effective,
        "tail_was_floored": bool(d_daily <= floor),
    }


def _forecast_volumes(model, params, frame):
    """Map a fitted model to cumulative targets and an EUR."""
    fn = rate_function(model, params)
    out = {}
    for name, n_months in HORIZON_MONTHS.items():
        day = horizon_day(frame, n_months)
        actual = actual_cumulative(frame, n_months)
        if day is None or actual is None:
            out[name] = (None, None)
            continue
        try:
            forecast = integrate_daily(fn, day)
        except (ValueError, FloatingPointError, OverflowError):
            forecast = None
        out[name] = (forecast, actual)
    try:
        eur_forecast = integrate_daily(
            fn,
            APP_FORECAST_DAYS,
            q_limit=EUR_LIMIT[model],
            max_day=APP_FORECAST_DAYS,
        )
    except (ValueError, FloatingPointError, OverflowError):
        eur_forecast = None
    out["eur"] = eur_forecast
    return out


def _county_basis(params, frame, prior, window, county, volumes):
    """36-month integral with the county factor divided back out.

    The factor is a level on one county's 30-day curve. It must not move the
    shrinkage of the late-life ratio, which is shared with other plays. The
    published 36-month volume keeps the factor. Returns that published volume
    when this fit has no county factor.
    """
    forecast, _actual = volumes.get("36m", (None, None))
    if forecast is None or not isinstance(prior, dict) or len(params) < 12:
        return forecast
    from src.eur_predictor import county_factor

    name = "30d" if window == "30d" else window
    factor = county_factor(prior, name, county)
    if abs(factor - 1.0) < 1e-12:
        return forecast
    after = float(params[11])
    fn = rate_function("current_app", params)

    def unscaled(time, fn=fn, factor=factor, after=after):
        rate = np.asarray(fn(time), dtype=float)
        time = np.asarray(time, dtype=float)
        return np.where(time > after, rate / factor, rate)

    day = horizon_day(frame, 36)
    if day is None:
        return forecast
    try:
        return integrate_daily(unscaled, day)
    except (ValueError, FloatingPointError, OverflowError):
        return forecast


def hindcast_well(frame, app_prior=None):
    """Fit every model at every window. Yields row dicts for one well.

    ``frame`` is the output of ``month_index_frame`` and must already carry
    ``well_id`` and ``play`` columns (constant). ``app_prior`` is the
    modified-Duong prior for this well. Baselines ignore it.
    """
    well_id = str(frame["well_id"].iloc[0])
    play = str(frame["play"].iloc[0])
    early_uptime, early_until = first_month_uptime(frame)
    first_text = str(frame["ym"].iloc[0]) if "ym" in frame.columns else ""
    first_year = int(first_text[:4]) if len(first_text) >= 4 and first_text[:4].isdigit() else None
    county = None
    if "county" in frame.columns:
        text = str(frame["county"].iloc[0]).strip().upper()
        if text and text != "NAN":
            county = text
    reference = late_life_eur(frame)
    rows = []
    for window, n_months in WINDOW_MONTHS.items():
        days, rates = fit_rates(frame, n_months)
        for model in MODELS:
            base = {
                "well_id": well_id,
                "play": play,
                "fit_window": window,
                "fit_months": n_months,
                "model": model,
                "n_fit_points": int(len(days)),
                "fit_ok": False,
            }
            try:
                if model == "current_app":
                    params = fit_current_app(
                        days,
                        rates,
                        prior=app_prior,
                        play=play,
                        early_uptime=early_uptime,
                        early_until=early_until,
                        early_days=WINDOW_DAYS[window],
                        first_year=first_year,
                        county=county,
                    )
                else:
                    params = FITTERS[model](days, rates)
                volumes = _forecast_volumes(model, params, frame)
                if model == "current_app":
                    volumes["basis_36"] = _county_basis(params, frame, app_prior, window, county, volumes)
            except Exception:
                params = None
                volumes = None
            if params is None or volumes is None:
                for target in ("12m", "24m", "36m", "eur"):
                    rows.append({**base, "target": target, "actual_bbl": np.nan, "forecast_bbl": np.nan, "pct_error": np.nan})
                continue
            base["fit_ok"] = True
            if model == "current_app":
                base["qi"], base["di"], base["b"] = (float(params[0]), float(params[1]), float(params[2]))
            for target in ("12m", "24m", "36m"):
                forecast, actual = volumes[target]
                error = np.nan
                if forecast is not None and actual is not None and actual > 0 and math.isfinite(forecast):
                    error = float(percent_error(forecast, actual))
                else:
                    forecast = np.nan if forecast is None else forecast
                row = {
                    **base,
                    "target": target,
                    "actual_bbl": actual if actual is not None else np.nan,
                    "forecast_bbl": forecast if forecast is not None else np.nan,
                    "pct_error": error,
                }
                if target == "36m" and model == "current_app":
                    # The EUR-ratio shrinkage is chosen on this integral, before
                    # the county factor. The published 36-month volume above
                    # keeps the factor.
                    row["forecast_basis_bbl"] = volumes.get("basis_36", forecast)
                rows.append(row)
            actual_eur = reference["eur_bbl"] if reference else np.nan
            forecast_eur = volumes["eur"]
            error = np.nan
            if (
                forecast_eur is not None
                and reference is not None
                and actual_eur > 0
                and math.isfinite(forecast_eur)
            ):
                error = float(percent_error(forecast_eur, actual_eur))
            else:
                forecast_eur = np.nan if forecast_eur is None else forecast_eur
            rows.append({
                **base,
                "target": "eur",
                "actual_bbl": actual_eur,
                "forecast_bbl": forecast_eur if isinstance(forecast_eur, float) else np.nan,
                "pct_error": error,
            })
    return rows, reference


def scoreboard_table(errors):
    """Aggregate well-level percent errors to the scoreboard grain."""
    frame = errors.copy()
    frame["scored"] = np.isfinite(frame["pct_error"].to_numpy(dtype=float))
    rows = []
    group_cols = ["play", "fit_window", "fit_months", "target", "model"]
    for key, group in frame.groupby(group_cols, sort=False):
        from backtest.score import summarize_percent_errors

        stats = summarize_percent_errors(group.loc[group["scored"], "pct_error"])
        record = dict(zip(group_cols, key))
        record["n_wells"] = int(group["well_id"].nunique())
        record.update(stats)
        rows.append(record)
    table = pd.DataFrame(rows)
    window_order = {name: i for i, name in enumerate(WINDOW_MONTHS)}
    target_order = {"12m": 0, "24m": 1, "36m": 2, "eur": 3}
    model_order = {name: i for i, name in enumerate(MODELS)}
    play_order = {name: i for i, name in enumerate(PLAY_ORDER)}
    table["_p"] = table["play"].map(play_order).fillna(len(play_order))
    table["_w"] = table["fit_window"].map(window_order)
    table["_t"] = table["target"].map(target_order)
    table["_m"] = table["model"].map(model_order)
    table = table.sort_values(["_p", "_w", "_t", "_m"]).drop(columns=["_p", "_w", "_t", "_m"])
    return table.reset_index(drop=True)
