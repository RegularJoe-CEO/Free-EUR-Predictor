"""Decline-curve fitters used by the scoreboard.

The current-app fitter calls ``EURPredictor.predict`` so the parameters are
whatever the app fits today. The baselines are the modified-hyperbolic,
Duong, and stretched-exponential (SEPD) curves PHDwin and ARIES users run.
"""

import io
import contextlib
import warnings

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeWarning, curve_fit

from src.eur_predictor import EURPredictor

# Modified hyperbolic, as locked in many ARIES / PHDwin shale workflows:
# b is capped at 1.2, and the hyperbolic segment hands off to exponential
# once the nominal decline reaches a 6% effective annual minimum.
B_MIN = 0.01
B_MAX = 1.20
DMIN_EFFECTIVE_ANNUAL = 0.06
# The app stores this limit and never applies it. Baselines do.
ECONOMIC_LIMIT_BBLPD = 50.0
APP_FORECAST_DAYS = 365 * 30 - 1  # np.arange(1, 365 * 30) in EURPredictor.predict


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


def fit_current_app(days, rates):
    """Fit by calling ``EURPredictor.predict`` and capturing its curve_fit result.

    ``early_days`` is the last day in the series the caller already limited to
    the monthly window, so the ``days <= early_days`` slice inside ``predict``
    keeps those points. Returns (qi, di, b) in the app's parameterization.
    """
    import src.eur_predictor as model_module

    t, q = _as_arrays(days, rates)
    if len(t) < 1:
        raise ValueError("no positive rates")
    frame = pd.DataFrame({"days": t, "rate_bblpd": q})
    captured = {}
    original = model_module.curve_fit

    def _spy(func, xdata, ydata, *args, **kwargs):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", OptimizeWarning)
            popt, pcov = original(func, xdata, ydata, *args, **kwargs)
        captured["popt"] = np.asarray(popt, dtype=float)
        return popt, pcov

    model_module.curve_fit = _spy
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            EURPredictor().predict(frame, early_days=float(np.max(t)))
    finally:
        model_module.curve_fit = original
    if "popt" not in captured:
        raise RuntimeError("EURPredictor.predict did not fit")
    return captured["popt"]


def current_app_rate(t, qi, di, b):
    """Rate function object the app uses (``EURPredictor.arps_hyperbolic``)."""
    return EURPredictor().arps_hyperbolic(t, qi, di, b)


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


def fit_duong(days, rates):
    t, q = _as_arrays(days, rates)
    if len(t) < 3:
        raise ValueError("Duong needs at least three rates")
    q1_0 = float(max(q[0], 1.0))
    bounds = ([1e-3, 1e-4, 1.001], [max(q1_0 * 50.0, 1.0e5), 10.0, 1.70])
    return _curve_fit(
        duong_rate,
        t,
        q,
        p0=[q1_0, 0.5, 1.15],
        bounds=bounds,
        maxfev=12000,
    )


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
        qi, di, b = params
        return lambda t: current_app_rate(t, qi, di, b)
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

# How each model's EUR integral is limited. The app integrates a fixed
# 30-year hyperbolic path and does not apply its stored 50 bbl/d limit.
EUR_LIMIT = {
    "current_app": None,
    "modified_arps": ECONOMIC_LIMIT_BBLPD,
    "duong": ECONOMIC_LIMIT_BBLPD,
    "sepd": ECONOMIC_LIMIT_BBLPD,
}
