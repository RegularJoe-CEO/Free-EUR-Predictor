"""Frozen modified-hyperbolic app, used only to keep the new model honest.

This is the forecast the app produced before the modified Duong change:
b in [0.01, 1.2], a 6% terminal decline, and a one-point type curve at
b = 1.2 and a 70% effective first-year decline. The scoreboard does not
publish these rows. Calibration uses them as the regression baseline, on
the same wells and the same integrator as the candidate it is judging.
"""

import warnings

import numpy as np
from scipy.optimize import OptimizeWarning, curve_fit

from backtest.models import arps_hyperbolic_rate, dmin_per_day, modified_arps_rate

B_MIN = 0.01
B_MAX = 1.20
PRIOR_B = 1.20
PRIOR_EFFECTIVE_ANNUAL = 0.70


def legacy_prior(day, rate):
    b = PRIOR_B
    di = float(dmin_per_day(PRIOR_EFFECTIVE_ANNUAL))
    qi = float(rate) * (1.0 + b * di * float(day)) ** (1.0 / b)
    return np.array([qi, di, b], dtype=float)


def legacy_params(days, rates):
    """Parameters the previous app would have forecast from."""
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    mask = np.isfinite(t) & np.isfinite(q) & (q > 0) & (t > 0)
    t, q = t[mask], q[mask]
    if len(t) < 1:
        raise ValueError("no positive rates")
    if len(t) < 2:
        return legacy_prior(t[0], q[0])
    qi0 = float(q[0])
    b0 = 0.8
    span = float(t[-1] - t[0])
    if span <= 0 or q[-1] <= 0:
        di0 = 0.003
    else:
        ratio = max(qi0 / float(q[-1]), 1.01)
        di0 = (ratio ** b0 - 1.0) / (b0 * span)
        di0 = float(np.clip(di0, 1e-5, 0.05))
    # Two rising rates are not a decline. A newer solver can return a fit
    # pinned to the minimum decline instead of failing, which is still not
    # the previous app's one-point prior.
    if len(t) == 2 and q[-1] > q[0]:
        return legacy_prior(t[0], q[0])
    bounds = ([1e-3, 1e-6, B_MIN], [max(qi0 * 5.0, 1.0e4), 0.2, B_MAX])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OptimizeWarning)
        try:
            popt, _ = curve_fit(
                arps_hyperbolic_rate,
                t,
                q,
                p0=[qi0, di0, b0],
                bounds=bounds,
                maxfev=8000,
            )
        except (RuntimeError, ValueError):
            # A start below the bound (a first rate under 0.001 bbl/d) never
            # begins the fit. Same fallback as a solver that does not converge.
            return legacy_prior(t[0], q[0])
    return np.asarray(popt, dtype=float)


def legacy_rate(t, qi, di, b):
    return modified_arps_rate(t, qi, di, b)
