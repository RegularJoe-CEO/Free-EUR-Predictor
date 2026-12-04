"""Decline-curve fitters used by the scoreboard.

The current-app fitter calls ``EURPredictor.forecast_parameters`` so the
parameters are whatever the app fits today. The baselines are the
modified-hyperbolic, Duong, and stretched-exponential (SEPD) curves PHDwin
and ARIES users run.
"""

import warnings

import numpy as np
from scipy.optimize import OptimizeWarning, curve_fit

from src.eur_predictor import EURPredictor

# Modified hyperbolic, as locked in many ARIES / PHDwin shale workflows:
# b is capped at 1.2, and the hyperbolic segment hands off to exponential
# once the nominal decline reaches a 6% effective annual minimum.
B_MIN = 0.01
B_MAX = 1.20
DMIN_EFFECTIVE_ANNUAL = 0.06
# Same limit the app applies when it integrates EUR.
ECONOMIC_LIMIT_BBLPD = 50.0
APP_FORECAST_DAYS = 365 * 30 - 1  # EURPredictor.forecast_days, days 1..365*30-1


def dmin_per_day(effective_annual=DMIN_EFFECTIVE_ANNUAL):
    """Continuous daily decline whose one-year drop equals ``effective_annual``."""
    return -np.log(1.0 - effective_annual) / 365.0


def arps_hyperbolic_rate(t, qi, di, b):
    """q(t) = qi / (1 + b * di * t) ** (1 / b). ``di`` is nominal daily decline."""
    t = np.asarray(t, dtype=float)
    return qi / np.power(1.0 + b * di * t, 1.0 / b)


def modified_arps_rate(t, qi, di, b, dmin=None):
    """Hyperbolic until instantaneous decline hits ``dmin``, then exponential."""
    if dmin is None:
        dmin = dmin_per_day()
    t = np.asarray(t, dtype=float)
    if di <= dmin:
        return qi * np.exp(-dmin * t)
    t_switch = (di / dmin - 1.0) / (b * di)
    q_switch = float(arps_hyperbolic_rate(t_switch, qi, di, b))
    hyperbolic = t <= t_switch
    q = np.empty(t.shape, dtype=float)
    q[hyperbolic] = arps_hyperbolic_rate(t[hyperbolic], qi, di, b)
    q[~hyperbolic] = q_switch * np.exp(-dmin * (t[~hyperbolic] - t_switch))
    return q


def duong_rate(t, q1, a, m):
    """Duong 2011: q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )."""
    t = np.maximum(np.asarray(t, dtype=float), 1e-6)
    return q1 * np.power(t, -m) * np.exp((a / (1.0 - m)) * (np.power(t, 1.0 - m) - 1.0))


def sepd_rate(t, qi, tau, n):
    """Valko stretched exponential: q(t) = qi * exp( -(t/tau)^n )."""
    t = np.maximum(np.asarray(t, dtype=float), 0.0)
    return qi * np.exp(-np.power(t / tau, n))


def _as_arrays(days, rates):
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    mask = np.isfinite(t) & np.isfinite(q) & (q > 0) & (t > 0)
    return t[mask], q[mask]


def _curve_fit(func, t, q, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OptimizeWarning)
        popt, _ = curve_fit(func, t, q, **kwargs)
    return np.asarray(popt, dtype=float)


def fit_current_app(
    days, rates, prior=None, play=None, early_uptime=1.0, early_until=0.0, early_days=None,
    first_year=None, county=None,
):
    """Parameters ``EURPredictor.predict`` uses for this window.

    ``early_days`` is the last day in the series the caller already limited to
    the monthly window, so the ``days <= early_days`` slice inside ``predict``
    keeps those points. Returns twelve numbers: ``p0, p1, p2, early_uptime,
    early_until, kind``, then Duong ``q1, a, m`` and ``blend_weight`` (zeros
    unless the row is a blend), then ``tail_scale`` and ``tail_after``. Kind 0
    is modified Duong and kind 1 is modified hyperbolic. The first three
    numbers are what ``predict`` stores on ``qi``, ``di``, and ``b``.
    """
    from src.eur_predictor import resolve_prior

    t, q = _as_arrays(days, rates)
    if len(t) < 1:
        raise ValueError("no positive rates")
    resolved = resolve_prior(prior, play)
    packed, _method = EURPredictor().forecast_parameters(
        t, q, resolved,
        early_uptime=early_uptime,
        early_until=early_until,
        early_days=early_days,
        first_year=first_year,
        county=county,
    )
    return np.asarray(packed, dtype=float)


def current_app_rate(t, p0, p1, p2, early_uptime=1.0, early_until=0.0, kind=0.0, *blend):
    """Rate the app forecasts with for one packed parameter row.

    Every row carries six numbers after ``kind``: Duong q1, a, m, the Duong
    share, the post-window scale, and the last fitted day. Unused blend
    slots are zero and an unscaled row has scale 1.
    """
    return EURPredictor().curve(
        t, p0, p1, p2, early_uptime, early_until, kind, *blend
    )


def fit_modified_arps(days, rates):
    """Fit hyperbolic qi, di, b on the observed window. Dmin is applied at forecast time."""
    t, q = _as_arrays(days, rates)
    if len(t) < 2:
        raise ValueError("modified Arps needs at least two rates")
    qi0 = float(q[0])
    b0 = 0.8
    span = float(t[-1] - t[0])
    if span <= 0 or q[-1] <= 0:
        di0 = 0.003
    else:
        ratio = max(qi0 / float(q[-1]), 1.01)
        di0 = (ratio ** b0 - 1.0) / (b0 * span)
        di0 = float(np.clip(di0, 1e-5, 0.05))
    bounds = ([1e-3, 1e-6, B_MIN], [max(qi0 * 5.0, 1.0e4), 0.2, B_MAX])
    return _curve_fit(
        arps_hyperbolic_rate,
        t,
        q,
        p0=[qi0, di0, b0],
        bounds=bounds,
        maxfev=8000,
    )


def _duong_declining_after_peak(q):
    """Positive rates strictly after the last month at the peak rate."""
    peak = int(np.flatnonzero(q == np.max(q))[-1])
    return int(len(q) - peak - 1)


def _duong_curve_rises(t, q1, a, m):
    """True when nominal decline is still negative at the first observation."""
    t0 = float(t[0])
    if t0 <= 0.0 or m <= 1.0 or a <= 0.0:
        return False
    return (m / t0 - a * float(t0 ** (-m))) < 0.0


def fit_duong(days, rates):
    """Duong 2011 on the observed rates.

    The parameters are the same curve fit as before when the result is a
    decline. A fit is refused when q1 is under 10% of the peak observed rate,
    the curve is still rising at the first observation, or fewer than two
    rates sit after the peak. The scoreboard leaves a refused fit unscored.
    """
    t, q = _as_arrays(days, rates)
    if len(t) < 3:
        raise ValueError("Duong needs at least three rates")
    if _duong_declining_after_peak(q) < 2:
        raise ValueError("Duong needs at least two rates after the peak")
    q1_0 = float(max(q[0], 1.0))
    bounds = ([1e-3, 1e-4, 1.001], [max(q1_0 * 50.0, 1.0e5), 10.0, 1.70])
    fitted = _curve_fit(
        duong_rate,
        t,
        q,
        p0=[q1_0, 0.5, 1.15],
        bounds=bounds,
        maxfev=12000,
    )
    q1, a, m = (float(x) for x in fitted)
    if q1 < 0.1 * float(np.max(q)) or _duong_curve_rises(t, q1, a, m):
        raise ValueError("Duong fit is not a decline")
    return fitted


def fit_sepd(days, rates):
    t, q = _as_arrays(days, rates)
    if len(t) < 3:
        raise ValueError("SEPD needs at least three rates")
    qi0 = float(np.max(q))
    bounds = ([qi0 * 0.5, 20.0, 0.05], [max(qi0 * 5.0, 1.0e4), 30000.0, 1.0])
    return _curve_fit(
        sepd_rate,
        t,
        q,
        p0=[qi0, 400.0, 0.4],
        bounds=bounds,
        maxfev=12000,
    )


def integrate_daily(rate_fn, t_end, q_limit=None, max_day=None):
    """Barrels from day 1 through ``t_end`` using the same trapezoid the app uses.

    ``q_limit`` stops the integral on the first day the rate is below the limit
    (the day itself is excluded). ``max_day`` caps the calendar length.
    """
    last = int(np.floor(t_end))
    if max_day is not None:
        last = min(last, int(max_day))
    if last < 1:
        return 0.0
    t = np.arange(1, last + 1, dtype=float)
    q = np.asarray(rate_fn(t), dtype=float)
    if not np.all(np.isfinite(q)):
        raise ValueError("rate forecast is not finite")
    if q_limit is not None:
        # Stop after the last day the rate is still at the economic limit.
        # Arps declines smoothly, so this is the first crossing. Duong and
        # SEPD are not monotone, and an early day below the limit must not
        # throw away the rest of the forecast.
        above = np.flatnonzero(q >= q_limit)
        if len(above) == 0:
            return 0.0
        last = int(above[-1]) + 1
        if last < 2:
            return 0.0
        t = t[:last]
        q = q[:last]
    if len(t) < 2:
        return float(max(q[0], 0.0))
    total = float(np.trapezoid(q, t))
    if not np.isfinite(total):
        raise ValueError("cumulative is not finite")
    return total


def rate_function(model, params):
    if model == "current_app":
        values = tuple(float(x) for x in params)
        return lambda t, values=values: current_app_rate(t, *values)
    if model == "modified_arps":
        qi, di, b = params
        return lambda t: modified_arps_rate(t, qi, di, b)
    if model == "duong":
        q1, a, m = params
        return lambda t: duong_rate(t, q1, a, m)
    if model == "sepd":
        qi, tau, n = params
        return lambda t: sepd_rate(t, qi, tau, n)
    raise KeyError(model)


FITTERS = {
    "current_app": fit_current_app,
    "modified_arps": fit_modified_arps,
    "duong": fit_duong,
    "sepd": fit_sepd,
}

# Late-life EUR stops at this rate. 12/24/36-month cumulatives do not.
EUR_LIMIT = {
    "current_app": ECONOMIC_LIMIT_BBLPD,
    "modified_arps": ECONOMIC_LIMIT_BBLPD,
    "duong": ECONOMIC_LIMIT_BBLPD,
    "sepd": ECONOMIC_LIMIT_BBLPD,
}
