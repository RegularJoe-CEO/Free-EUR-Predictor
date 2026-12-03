"""Modified-hyperbolic EUR.

Arps hyperbolic with b limited to [0.01, 1.2], switching to exponential once
the nominal decline reaches a 6% effective annual minimum, and stopping at an
economic limit (default 50 bbl/d) or 30 years. This is the modified hyperbolic
PHDwin and ARIES expose.

EUR is the integral of that rate. For an oil rate in bbl/d the integral is
barrels, and MBO is barrels / 1,000. One positive rate cannot identify qi, di,
and b. That case scales a fixed type curve through the observed rate and is
labeled as a prior, not a fit. The prior was not adjusted to the scoreboard:
b is the same 1.2 cap, and the first-year effective decline is a fixed 70%.
"""

import warnings

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeWarning, curve_fit


def dmin_per_day(effective_annual=0.06):
    """Continuous daily decline whose one-year drop equals ``effective_annual``."""
    return -float(np.log(1.0 - effective_annual)) / 365.0


class EURPredictor:
    b_min = 0.01
    b_max = 1.20
    dmin_effective_annual = 0.06
    economic_limit_default = 50.0
    forecast_days = 365 * 30 - 1
    min_fit_points = 2
    prior_b = 1.20
    prior_effective_annual = 0.70

    def __init__(self, economic_limit=None):
        if economic_limit is None:
            economic_limit = self.economic_limit_default
        self.economic_limit = float(economic_limit)

    def arps_hyperbolic(self, t, qi, di, b):
        """q(t) = qi / (1 + b * di * t) ** (1 / b). ``di`` is nominal daily decline."""
        t = np.asarray(t, dtype=float)
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            return qi / np.power(1.0 + b * di * t, 1.0 / b)

    def rate(self, t, qi, di, b, dmin=None):
        """Hyperbolic until instantaneous decline hits ``dmin``, then exponential."""
        if dmin is None:
            dmin = dmin_per_day(self.dmin_effective_annual)
        t = np.asarray(t, dtype=float)
        if di <= dmin:
            return qi * np.exp(-dmin * t)
        t_switch = (di / dmin - 1.0) / (b * di)
        q_switch = float(self.arps_hyperbolic(np.array([t_switch]), qi, di, b)[0])
        hyperbolic = t <= t_switch
        q = np.empty(t.shape, dtype=float)
        q[hyperbolic] = self.arps_hyperbolic(t[hyperbolic], qi, di, b)
        q[~hyperbolic] = q_switch * np.exp(-dmin * (t[~hyperbolic] - t_switch))
        return q

    def fit(self, days, rates):
        """Fit hyperbolic qi, di, b. Terminal decline is applied at forecast time."""
        t = np.asarray(days, dtype=float)
        q = np.asarray(rates, dtype=float)
        if len(t) < self.min_fit_points:
            raise ValueError(f"modified hyperbolic needs at least {self.min_fit_points} rates")
        qi0 = float(q[0])
        b0 = 0.8
        span = float(t[-1] - t[0])
        if span <= 0 or q[-1] <= 0:
            di0 = 0.003
        else:
            ratio = max(qi0 / float(q[-1]), 1.01)
            di0 = (ratio ** b0 - 1.0) / (b0 * span)
            di0 = float(np.clip(di0, 1e-5, 0.05))
        bounds = ([1e-3, 1e-6, self.b_min], [max(qi0 * 5.0, 1.0e4), 0.2, self.b_max])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", OptimizeWarning)
            popt, _ = curve_fit(
                self.arps_hyperbolic,
                t,
                q,
                p0=[qi0, di0, b0],
                bounds=bounds,
                maxfev=8000,
            )
        return np.asarray(popt, dtype=float)

    def prior(self, day, rate):
        """Scale the fixed type curve so it passes through one observed rate."""
        b = float(self.prior_b)
        di = dmin_per_day(self.prior_effective_annual)
        qi = float(rate) * (1.0 + b * di * float(day)) ** (1.0 / b)
        return np.array([qi, di, b], dtype=float)

    def cumulative(self, qi, di, b, t_end=None, q_limit=None):
        """Barrels (rate times days) from day 1 through ``t_end``.

        ``q_limit`` keeps every day the rate is still at the limit. The day
        the rate is below the limit is excluded. Returns (volume, days, rate).
        """
        if t_end is None:
            t_end = self.forecast_days
        last = min(int(np.floor(t_end)), int(self.forecast_days))
        if last < 1:
            return 0.0, np.array([]), np.array([])
        t = np.arange(1, last + 1, dtype=float)
        q = np.asarray(self.rate(t, qi, di, b), dtype=float)
        if not np.all(np.isfinite(q)):
            raise ValueError("rate forecast is not finite")
        if q_limit is not None:
            above = np.flatnonzero(q >= q_limit)
            if len(above) == 0 or int(above[-1]) + 1 < 2:
                return 0.0, np.array([]), np.array([])
            t = t[: int(above[-1]) + 1]
            q = q[: int(above[-1]) + 1]
        if len(t) < 2:
            return 0.0, np.array([]), np.array([])
        total = float(np.trapezoid(q, t))
        if not np.isfinite(total):
            raise ValueError("cumulative is not finite")
        return total, t, q

    def predict(self, df, early_days=45, rate_col="rate_bblpd"):
        """Forecast from ``days`` and ``rate_col`` inside ``early_days``.

        Returns a dict. ``ok`` is false when there is no positive rate or the
        fit fails. ``eur_volume`` is the integral of the rate (barrels when the
        rate is bbl/d). ``eur_thousands`` is that integral divided by 1,000
        (MBO for oil).
        """
        empty = {
            "ok": False,
            "method": "not_enough_data",
            "reason": "",
            "qi": None,
            "di": None,
            "b": None,
            "eur_volume": None,
            "eur_thousands": None,
            "n_points": 0,
            "economic_limit": self.economic_limit,
            "days": np.array([]),
            "rate": np.array([]),
        }
        if "days" not in df.columns or rate_col not in df.columns:
            empty["reason"] = f"Need columns 'days' and {rate_col!r}."
            return empty
        t = pd.to_numeric(df["days"], errors="coerce").to_numpy(dtype=float)
        q = pd.to_numeric(df[rate_col], errors="coerce").to_numpy(dtype=float)
        mask = np.isfinite(t) & np.isfinite(q) & (q > 0) & (t > 0) & (t <= float(early_days))
        t, q = t[mask], q[mask]
        order = np.argsort(t, kind="mergesort")
        t, q = t[order], q[order]
        if len(t) == 0:
            empty["reason"] = "No positive rates in the fit window."
            return empty
        if len(t) < self.min_fit_points:
            qi, di, b = self.prior(t[0], q[0])
            method = "type_curve_prior"
            reason = (
                "One positive rate cannot identify qi, di, and b. "
                f"This is a type curve, not a fit: b={self.prior_b:.1f} and a "
                f"{self.prior_effective_annual:.0%} effective first-year decline, "
                "scaled through the observed rate, then a "
                f"{self.dmin_effective_annual:.0%} effective annual terminal decline."
            )
        else:
            try:
                qi, di, b = self.fit(t, q)
            except Exception as exc:
                empty["n_points"] = int(len(t))
                empty["reason"] = f"Decline fit failed: {exc}"
                return empty
            method = "modified_hyperbolic"
            reason = (
                f"Modified hyperbolic fit. b is limited to {self.b_max:.1f}. "
                f"The curve switches to exponential at a {self.dmin_effective_annual:.0%} "
                "effective annual decline and stops at the economic limit."
            )
        volume, days, rate = self.cumulative(qi, di, b, q_limit=self.economic_limit)
        return {
            "ok": True,
            "method": method,
            "reason": reason,
            "qi": float(qi),
            "di": float(di),
            "b": float(b),
            "eur_volume": float(volume),
            "eur_thousands": float(volume) / 1000.0,
            "n_points": int(len(t)),
            "economic_limit": self.economic_limit,
            "days": days,
            "rate": rate,
        }
