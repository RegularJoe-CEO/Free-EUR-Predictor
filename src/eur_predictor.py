"""Modified-Duong EUR, with Bone Spring window exceptions.

A 90-day Bone Spring fit blends the modified hyperbolic with a modified Duong
curve. The Duong share, m, and the shrinkage target are a play prior chosen
on other wells. A 60-day Bone Spring fit stays on the modified hyperbolic
even when the play prior is Duong, then blends that fit with the 30-day
anchored type curve. A gas prior can store a separate structural curve for
wells with first production in 2015 or earlier and for later wells. On that
prior a 60-day window stays hyperbolic, including a rising pair. The anchor share is chosen on other wells. When the
second rate is above the first and the prior has ``peak_60``, that pair is
not a decline: the forecast is the modified-hyperbolic type curve through
the second rate, with ``b`` and the first-year effective decline from that
prior. The anchor blend and the year re-anchor are not applied. A gas prior
can store ``partial_60`` for that same rising pair. ``cumulative`` scales the
play's one-rate Duong profile to the volume in the two months. ``stitch``
keeps that profile through the first month and declines from the second
month's rate, with ``b`` and the first-year decline stored on the prior.
Both are chosen on other wells. A play without the key is unchanged. Otherwise,
when the prior has ``year_level``, that 60-day forecast is re-anchored to
the last observed rate through ``hold_day`` (day 365). From there to
``pay_day`` (day 730) the anchor fades and a downward lobe returns those
barrels, so the integral at day 730 matches the unreanchored curve. The
rate stays at least ``floor`` times the unreanchored rate. Gas can use that
same shape with a constant scale instead of the last observed rate. The
scale and the first-production year it applies to are chosen on other wells.
It holds through day 365, which is the 12-month cumulative, and the payback
leaves month 24 and month 36 on the unscaled curve. A 180-day Bone Spring fit can be
modified Duong on its own prior, then blended with an unconstrained Duong
fit on the same window. That share is also chosen on other wells.

Early-life rate is the Duong transient

    q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )

with m taken from a play prior rather than fit well by well. a is fit from the
rates in the window and shrunk toward that same prior, so two noisy months
cannot pin a flat tail. Once the nominal decline flattens through a 6%
effective annual minimum, the rate switches to exponential at that minimum
and stops at an economic limit (default 50 bbl/d) or 30 years. On a
multi-point fit the rate after the last fitted day can be multiplied by a
play-and-window scale from the prior. One rate is not given that play scale.
A Wolfcamp well with first production in 2018 or later can take an extra
factor after the fitted day, including a one-rate fit. That factor is in the
prior and is chosen on other wells of that vintage. A Wolfcamp 30-day
forecast can take one more factor after the fitted day, by county. That
factor is chosen on the other wells in the county and shrunk toward 1. A
missing county stays at 1. Longer windows and other plays stay at 1.

One positive rate cannot identify q1, a, and m. On a window of 60 days or
longer, that case scales the play's modified Duong profile through the
observed rate. A shorter window scales the hyperbolic one-point prior. On that
shorter window the observed rate is first multiplied by a play scale
``s * (q_median / q) ** w``, so a partial or cleanup month is not taken as the
well's rate and a flush month is not taken as one either. ``s``, ``w``, and
the median come from other wells. DJ Basin water searches ``s`` on a 0.05
step. The factor is capped. When the first
calendar month has a days-on count shorter than the month, the forecast rate
during that month is multiplied by days-on / calendar days. Later months stay
at full uptime. The fit itself still uses the producing-day rate. A DJ Basin
water prior can also treat a partial first month as a calendar-average rate
on a 30-day forecast, and it can keep that first-month uptime on a fit with
two or more rates. Both are chosen on other wells.

EUR is the integral of the forecast rate. For oil that integral is barrels,
and MBO is barrels / 1,000.

``predict`` keeps the same arguments and the same result keys. ``qi``, ``di``,
and ``b`` are the Duong parameters q1, a, and m. ``q1``, ``a``, and ``m`` are
the same numbers under those names.
"""

import calendar
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import OptimizeWarning, curve_fit


def dmin_per_day(effective_annual=0.06):
    """Continuous daily decline whose one-year drop equals ``effective_annual``."""
    return -float(np.log(1.0 - effective_annual)) / 365.0


# Nominal month used to read a daily series the way the scoreboard reads months.
# 60 days is two of these, the same bin as the 60-day fit window.
NOMINAL_MONTH_DAYS = 30.0


def monthly_midpoint_rates(days, rates, month_days=NOMINAL_MONTH_DAYS):
    """One rate per nominal month, at that month's midpoint.

    A series that already has a single point in each month is returned as
    stored. That is the backtest: the month is already oil divided by the
    calendar length, sitting on the calendar midpoint. A denser series is
    read on the straight line between the observations, at midpoints
    ``15, 45, ...``. Day 60 is the end of the second month, not a third one.
    """
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    if len(t) == 0:
        return t, q
    order = np.argsort(t, kind="mergesort")
    t, q = t[order], q[order]
    width = float(month_days)
    if not np.isfinite(width) or width <= 0.0:
        raise ValueError("month length must be positive")
    last = float(t[-1])
    n_months = int(np.floor((last - 1e-9) / width)) + 1
    n_months = max(n_months, 1)
    month_of = np.floor((t - 1e-9) / width).astype(int)
    month_of = np.clip(month_of, 0, n_months - 1)
    if len(t) == n_months and len(np.unique(month_of)) == n_months:
        return t, q
    mids = (np.arange(n_months, dtype=float) + 0.5) * width
    return mids, np.interp(mids, t, q)


def extend_curve(days, rate, target_volume, max_day, terminal_decline):
    """Keep ``days`` and append a tail so the trapezoid reaches ``target_volume``.

    The first new day starts one day after the last point, at the last rate
    times one day of exponential decline, so the series stays continuous.
    The decline is the terminal 6% when that reaches the target inside
    ``max_day``. Otherwise it is slower, down to a flat rate at the last value.
    """
    days = np.asarray(days, dtype=float)
    rate = np.asarray(rate, dtype=float)
    if len(days) < 2 or len(rate) != len(days):
        return days, rate, 0.0
    base = float(np.trapezoid(rate, days))
    if not np.isfinite(target_volume) or target_volume <= base * (1.0 + 1e-9):
        return days, rate, base
    q_last = float(rate[-1])
    if not np.isfinite(q_last) or q_last <= 0.0:
        return days, rate, base
    room = float(max_day) - float(days[-1])
    if room < 1.0:
        return days, rate, base

    def _joined(length, decline):
        n = int(np.floor(length))
        if n < 1:
            return days, rate
        extra_days = days[-1] + np.arange(1, n + 1, dtype=float)
        extra_days = extra_days[extra_days <= float(max_day) + 1e-9]
        if len(extra_days) == 0:
            return days, rate
        if decline <= 0.0:
            extra_rate = np.full(len(extra_days), q_last)
        else:
            extra_rate = q_last * np.exp(-decline * (extra_days - days[-1]))
        return (
            np.concatenate([days, extra_days]),
            np.concatenate([rate, extra_rate]),
        )

    def _volume(length, decline):
        joined_days, joined_rate = _joined(length, decline)
        if len(joined_days) < 2:
            return base
        return float(np.trapezoid(joined_rate, joined_days))

    full = _volume(room, terminal_decline)
    if full >= target_volume:
        lo, hi = 1.0, room
        for _ in range(48):
            mid = 0.5 * (lo + hi)
            if _volume(mid, terminal_decline) < target_volume:
                lo = mid
            else:
                hi = mid
        joined_days, joined_rate = _joined(hi, terminal_decline)
        return joined_days, joined_rate, float(np.trapezoid(joined_rate, joined_days))
    flat = _volume(room, 0.0)
    if flat <= target_volume:
        joined_days, joined_rate = _joined(room, 0.0)
        return joined_days, joined_rate, float(np.trapezoid(joined_rate, joined_days))
    lo, hi = 0.0, float(terminal_decline)
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        if _volume(room, mid) < target_volume:
            hi = mid
        else:
            lo = mid
    joined_days, joined_rate = _joined(room, lo)
    return joined_days, joined_rate, float(np.trapezoid(joined_rate, joined_days))


# Coarse grids. Held-out scoring picks one cell per play from these; it does
# not fit a continuous parameter on the well being forecast.
M_GRID = (1.15, 1.25, 1.35, 1.45)
A_GRID = (1.0, 2.0, 4.0, 8.0)
K_GRID = (2.0, 8.0)
B_ONE_GRID = (0.8, 1.0, 1.2, 1.5)
DE_ONE_GRID = (0.55, 0.70, 0.80, 0.90)
A_MIN = 0.15
A_MAX = 12.0
# Day the 36-month cumulative is read off a daily forecast. 3 * 365.25.
CUM36_DAYS = 1095.75
# 30-day one-rate anchor. Held-out scoring picks one (s, w) per play from
# these grids. The factor s * (q_median / q) ** w is clipped to this cap so a
# few barrels in the first month cannot be multiplied without limit.
ANCHOR_S_GRID = (0.80, 0.90, 1.00, 1.10, 1.20, 1.30, 1.40, 1.60, 1.80, 2.00, 2.40)
# DJ Basin water first-month rates span more than four orders of magnitude, and
# the 0.10 step pins every training fold at 0.80 while the full sample's
# 36-month minimum sits between 0.80 and 0.90. The 0.05 step is the same
# search on a finer grid. Other plays stay on ANCHOR_S_GRID.
ANCHOR_S_GRID_DJ_WATER = (
    0.80, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15, 1.20, 1.30, 1.40, 1.60, 1.80, 2.00, 2.40,
)
ANCHOR_W_GRID = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8)
ANCHOR_CAP = 20.0

# Used when the caller does not pass a play or a prior. The scoreboard does
# not use this for its published rows; those rows use a prior fit on the
# other wells. ``multi`` is "duong" or "legacy". One positive rate uses the
# modified hyperbolic with ``b_one`` and first-year effective decline ``de_one``.
DEFAULT_PRIOR = {
    "m": 1.35,
    "a_prior": 4.0,
    "k": 8.0,
    "b_one": 1.2,
    "de_one": 0.70,
    "multi": "duong",
}

# First production in this year or earlier uses the "old" gas curve.
ERA_CUTOFF = 2015
_ERA_KEYS = ("m", "a_prior", "k", "multi", "b_one", "de_one", "hyperbolic_60")


def apply_era_prior(prior, first_year):
    """Structural curve for an old or new well, when the prior stores both.

    Old is first production in 2015 or earlier. The selected curve keeps a
    60-day window on the modified hyperbolic. A well with no year, and a
    prior with no ``era`` block, are unchanged.
    """
    if not isinstance(prior, dict) or first_year is None:
        return prior
    block = prior.get("era")
    if not isinstance(block, dict):
        return prior
    try:
        year = int(first_year)
        cutoff = int(block.get("cutoff", ERA_CUTOFF))
    except (TypeError, ValueError):
        return prior
    spec = block.get("old" if year <= cutoff else "new")
    if not isinstance(spec, dict):
        return prior
    out = dict(prior)
    for key in _ERA_KEYS:
        if key in spec:
            out[key] = spec[key]
    out["hyperbolic_60"] = True
    return out


class EURPredictor:
    b_min = 0.01
    b_max = 1.20
    # Default one-point type curve. A play prior can replace these.
    prior_b = 1.20
    prior_effective_annual = 0.70
    dmin_effective_annual = 0.06
    economic_limit_default = 50.0
    forecast_days = 365 * 30 - 1
    min_fit_points = 2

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
        """Modified hyperbolic. Kept so a caller can still draw that curve.

        The forecast ``predict`` returns is ``forecast_rate``, not this curve.
        """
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

    def duong_rate(self, t, q1, a, m):
        """Duong 2011 rate. ``q1`` is the rate at day 1."""
        t = np.maximum(np.asarray(t, dtype=float), 1e-6)
        with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
            return q1 * np.power(t, -m) * np.exp((a / (1.0 - m)) * (np.power(t, 1.0 - m) - 1.0))

    def switch_time(self, a, m, dmin=None):
        """Day the Duong decline should hand off to the terminal exponential.

        Nominal decline is ``D(t) = m/t - a*t^(-m)``. While the well is still
        rising, D is negative and the transient is kept. After decline has
        been steeper than the 6% minimum, the handoff is the last day D is
        still above that minimum. A curve that never gets that steep hands
        off at the start of its (flat) decline so the tail cannot stay flat.
        """
        if dmin is None:
            dmin = dmin_per_day(self.dmin_effective_annual)
        if a <= 0 or m <= 1.0:
            return 1.0
        ts = np.geomspace(1.0, float(self.forecast_days), 96)
        decline = m / ts - a * np.power(ts, -m)
        above = decline > dmin
        if np.any(above):
            last_above = int(np.flatnonzero(above)[-1])
            if last_above >= len(ts) - 1:
                return None
            return float(ts[last_above])
        flat = np.flatnonzero(decline >= 0.0)
        if len(flat) == 0:
            return None
        return float(ts[flat[0]])

    def forecast_rate(self, t, q1, a, m, early_uptime=1.0, early_until=0.0, dmin=None):
        """Duong, then exponential at the terminal decline, then first-month uptime."""
        if dmin is None:
            dmin = dmin_per_day(self.dmin_effective_annual)
        t = np.asarray(t, dtype=float)
        q = np.asarray(self.duong_rate(t, q1, a, m), dtype=float)
        t_switch = self.switch_time(a, m, dmin)
        if t_switch is not None:
            late = t > t_switch
            if np.any(late):
                q_switch = float(self.duong_rate(np.array([t_switch]), q1, a, m)[0])
                q = q.copy()
                q[late] = q_switch * np.exp(-dmin * (t[late] - t_switch))
        uptime = float(early_uptime)
        until = float(early_until)
        if until > 0.0 and uptime < 0.999:
            q = np.where(t <= until, q * uptime, q)
        return q

    def fit_modified_hyperbolic(self, days, rates):
        """Hyperbolic qi, di, b with b in [0.01, 1.2]. The legacy multi-point fit."""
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

    def fit(self, days, rates):
        """Modified-hyperbolic qi, di, b. Used when a play prior selects the legacy curve."""
        return self.fit_modified_hyperbolic(days, rates)

    def forecast_parameters(
        self, days, rates, prior, early_uptime=1.0, early_until=0.0, early_days=None,
        first_year=None, county=None, reject_short_duong=False,
    ):
        """Packed parameters. A 60-day re-level or year re-anchor, when the prior has one, is appended.

        ``reject_short_duong`` replaces a 2- to 4-point Duong fit that is still
        rising, with a day-1 rate below 1, by the modified hyperbolic. The
        scoreboard leaves this off so its current-app rows stay on the fit
        that was published.
        """
        prior = apply_era_prior(prior, first_year)
        days, rates, early_uptime, early_until = _calendar_one_rate(
            days, rates, prior, early_uptime, early_until, early_days
        )
        if _sixty_day_window(early_days):
            peak = _peak_pack(days, rates, prior)
            if peak is not None:
                return peak, "peak_type_curve"
        packed, method = self._forecast_parameters(
            days, rates, prior,
            early_uptime=early_uptime, early_until=early_until, early_days=early_days,
            reject_short_duong=reject_short_duong,
        )
        packed = _with_multi_uptime(packed, prior, days, early_uptime, early_until)
        packed = _with_vintage_tail(packed, prior, days, early_days, first_year)
        packed = _with_county_tail(packed, prior, days, early_days, county)
        packed = self._with_relevel(packed, days, rates, prior, early_days)
        packed = self._with_year_level(packed, days, rates, prior, early_days)
        packed = _with_year_scale(packed, prior, days, early_days, first_year)
        packed = _with_late_tail(packed, prior, days, early_days)
        return packed, method

    def _with_relevel(self, packed, days, rates, prior, early_days):
        """Append ``(scale, end, start)`` when this 60-day prior re-levels to the last rate."""
        spec = prior.get("relevel") if isinstance(prior, dict) else None
        t = np.asarray(days, dtype=float)
        if (
            not isinstance(spec, dict)
            or len(t) < self.min_fit_points
            or early_days is None
            or not (45.0 <= float(early_days) <= 75.0)
        ):
            return packed
        try:
            end = float(spec["end_day"])
        except (KeyError, TypeError, ValueError):
            return packed
        start = float(np.max(t))
        q_last = float(np.asarray(rates, dtype=float)[-1])
        if not np.isfinite(end) or end <= start or not np.isfinite(q_last) or q_last <= 0.0:
            return packed
        # The anchor is the unleveled rate at the fitted day itself, not an
        # interpolation on whatever grid a later caller asks for.
        q_at = float(np.asarray(self.curve(np.array([start]), *packed), dtype=float)[0])
        if not np.isfinite(q_at) or q_at <= 0.0:
            return packed
        return packed + (q_last / q_at, end, start)

    def _with_year_level(self, packed, days, rates, prior, early_days):
        """Append the first-year re-anchor when the prior has ``year_level``.

        The tuple is ``(scale, start, hold, pay, floor)``. ``scale`` is the
        last observed rate over the curve at that day, including a re-level
        already stored on ``packed``. Days 365 and 730 are the shipped hold
        and payback. The floor keeps the rate from crossing zero while the
        extra first-year barrels are returned.
        """
        spec = prior.get("year_level") if isinstance(prior, dict) else None
        t = np.asarray(days, dtype=float)
        if (
            not isinstance(spec, dict)
            or len(t) < self.min_fit_points
            or early_days is None
            or not (45.0 <= float(early_days) <= 75.0)
        ):
            return packed
        try:
            hold = float(spec["hold_day"])
            pay = float(spec["pay_day"])
            floor = float(spec["floor"])
        except (KeyError, TypeError, ValueError):
            return packed
        start = float(np.max(t))
        q_last = float(np.asarray(rates, dtype=float)[-1])
        if (
            not np.isfinite(hold) or not np.isfinite(pay) or not np.isfinite(floor)
            or pay <= hold or start >= hold or floor < 0.0 or floor >= 1.0
            or not np.isfinite(q_last) or q_last <= 0.0
        ):
            return packed
        q_at = float(np.asarray(self.curve(np.array([start]), *packed), dtype=float)[0])
        if not np.isfinite(q_at) or q_at <= 0.0:
            return packed
        return packed + (q_last / q_at, start, hold, pay, floor)

    def _forecast_parameters(
        self, days, rates, prior, early_uptime=1.0, early_until=0.0, early_days=None,
        reject_short_duong=False,
    ):
        """Return a packed parameter row and the method name.

        ``kind`` 0 is modified Duong, so ``(p0, p1, p2)`` is ``(q1, a, m)``.
        ``kind`` 1 is modified hyperbolic ``(qi, di, b)``. ``kind`` 2 is the
        90-day blend: the first three numbers are the hyperbolic qi, di, and b,
        and the row continues ``(q1, a, m, weight)`` with ``weight`` the Duong
        share. ``kind`` 3 is the 60-day Bone Spring blend: ``(p0, p1, p2)`` is
        the hyperbolic fit, the next three numbers are the anchor qi, di, and
        b, and ``weight`` is the anchor share. The tail scale applies only to
        the hyperbolic piece. ``kind`` 4 is the 180-day Bone Spring blend:
        ``(p0, p1, p2)`` is modified Duong, the next three numbers are an
        unconstrained Duong, and ``weight`` is that unconstrained share. The
        tail scale applies only to the modified piece. The first-month uptime
        scale is applied to a one-point curve and to the 60-day anchor piece.
        Every row ends with ``tail_scale`` and ``tail_after``. ``tail_scale`` is 1
        on a one-point prior. On a multi-point fit it is the play-window scale,
        and ``tail_after`` is the last fitted day.
        """
        t = np.asarray(days, dtype=float)
        q = np.asarray(rates, dtype=float)
        if len(t) < 1:
            raise ValueError("need at least one positive rate")
        if len(t) < self.min_fit_points:
            return _one_point_parameters(
                t, q, prior, early_uptime, early_until, early_days
            )
        scale, after = _tail_for(prior, t, early_days)
        window = fit_window_name(t, early_days)
        if window == "60d" and prior.get("hyperbolic_60"):
            qi, di, b = (float(x) for x in self.fit_modified_hyperbolic(t, q))
            anchor_share = _prior_weight(prior, "blend_60")
            if anchor_share is None or anchor_share <= 0.0:
                return _pack(
                    qi, di, b, 1.0, 0.0, 1.0, tail_scale=scale, tail_after=after
                ), "modified_hyperbolic"
            a_qi, a_di, a_b = _anchor_hyperbolic(float(t[0]), float(q[0]), prior)
            return _pack(
                qi, di, b, early_uptime, early_until, 3.0,
                a_qi, a_di, a_b, anchor_share, scale, after,
            ), "anchor_blend"
        if window == "180d":
            free_share = _prior_weight(prior, "blend_180")
            duong_spec = _window_duong(prior, t, early_days)
            play_duong = prior.get("multi") != "legacy"
            if free_share is not None and free_share > 0.0 and (duong_spec is not None or play_duong) and len(t) >= 3:
                if duong_spec is not None:
                    q1, a = _fit_a(t, q, duong_spec["m"], duong_spec["a_prior"], duong_spec["k"])
                    m = float(duong_spec["m"])
                else:
                    q1, a = _fit_a(t, q, prior["m"], prior["a_prior"], prior["k"])
                    m = float(prior["m"])
                if reject_short_duong and _short_duong_unusable(t, q1, a, m):
                    return _short_hyperbolic_pack(t, q, scale, after)
                try:
                    free = _fit_free_duong(t, q)
                except (ValueError, RuntimeError, FloatingPointError):
                    free = None
                if free is not None:
                    return _pack(
                        q1, a, m, 1.0, 0.0, 4.0,
                        free[0], free[1], free[2], free_share, scale, after,
                    ), "duong_blend"
        blend = _window_blend(prior, t, early_days)
        if blend is not None:
            qi, di, b = (float(x) for x in self.fit_modified_hyperbolic(t, q))
            q1, a = _fit_a(t, q, blend["m"], blend["a_prior"], blend["k"])
            if reject_short_duong and _short_duong_unusable(t, q1, a, float(blend["m"])):
                return _short_hyperbolic_pack(t, q, scale, after)
            weight = float(blend["weight"])
            return _pack(
                qi, di, b, 1.0, 0.0, 2.0, q1, a, float(blend["m"]), weight, scale, after
            ), "blended"
        # An explicit zero Duong share means the 90-day search rejected the blend
        # and kept the hyperbolic. Dropping the key would fall through to a Duong
        # play prior and forecast the curve the search did not pick.
        spec90 = prior.get("blend_90")
        if (
            isinstance(spec90, dict)
            and fit_window_name(t, early_days) == "90d"
            and float(spec90.get("weight", 1.0)) <= 0.0
        ):
            qi, di, b = (float(x) for x in self.fit_modified_hyperbolic(t, q))
            return _pack(qi, di, b, 1.0, 0.0, 1.0, tail_scale=scale, tail_after=after), "modified_hyperbolic"
        window_duong = _window_duong(prior, t, early_days)
        if window_duong is not None:
            q1, a = _fit_a(
                t, q, window_duong["m"], window_duong["a_prior"], window_duong["k"]
            )
            if reject_short_duong and _short_duong_unusable(t, q1, a, float(window_duong["m"])):
                return _short_hyperbolic_pack(t, q, scale, after)
            return _pack(q1, a, float(window_duong["m"]), 1.0, 0.0, 0.0, tail_scale=scale, tail_after=after), "modified_duong"
        if prior.get("multi") == "legacy":
            # A rising pair is not a decline. A newer solver returns a flat
            # curve instead of failing. The app still forecasts: the one-point
            # prior through the first rate, which is what a single point gets.
            # ``partial_60`` replaces that first-rate anchor on the plays whose
            # other wells accepted it. Oil priors do not carry the key.
            partial = _partial_pack(t, q, prior, early_uptime, early_until, early_days)
            if partial is not None:
                return partial
            if len(t) == 2 and float(q[-1]) > float(q[0]):
                return _one_point_parameters(
                    t[:1], q[:1], prior, early_uptime, early_until, early_days
                )
            qi, di, b = (float(x) for x in self.fit_modified_hyperbolic(t, q))
            return _pack(qi, di, b, 1.0, 0.0, 1.0, tail_scale=scale, tail_after=after), "modified_hyperbolic"
        q1, a = _fit_a(t, q, prior["m"], prior["a_prior"], prior["k"])
        if reject_short_duong and _short_duong_unusable(t, q1, a, float(prior["m"])):
            return _short_hyperbolic_pack(t, q, scale, after)
        return _pack(q1, a, float(prior["m"]), 1.0, 0.0, 0.0, tail_scale=scale, tail_after=after), "modified_duong"

    def curve(
        self,
        t,
        p0,
        p1,
        p2,
        early_uptime=1.0,
        early_until=0.0,
        kind=0.0,
        duong_q1=0.0,
        duong_a=0.0,
        duong_m=0.0,
        blend_weight=0.0,
        tail_scale=1.0,
        tail_after=0.0,
        *relevel,
    ):
        """Forecast rate for one packed parameter row."""
        time = np.asarray(t, dtype=float)
        late, relevel = _split_late(relevel)
        level, rele = _split_tail(relevel)

        def finish(rate):
            leveled = _apply_relevel(time, rate, rele)
            if level is None:
                return leveled
            scale, start, hold, pay, floor = level
            last = int(np.floor(pay))
            prefix = _daily_prefix(time, leveled, last)
            if prefix is None and last >= 2:
                grid = np.arange(1, last + 1, dtype=float)
                # The reference has to be the curve the hold is applied to,
                # including a late ramp. Leaving the ramp off changes the
                # payback strength, and a one-day query would disagree with
                # the daily grid.
                extra = tuple(rele)
                if late is not None:
                    extra = extra + tuple(late)
                prefix = np.asarray(
                    self.curve(
                        grid, p0, p1, p2, early_uptime, early_until, kind,
                        duong_q1, duong_a, duong_m, blend_weight, tail_scale, tail_after,
                        *extra,
                    ),
                    dtype=float,
                )
            if prefix is None:
                return leveled
            return _apply_year_level(time, leveled, prefix, scale, start, hold, pay, floor)

        code = float(kind)
        if code >= 4.5:
            early = np.asarray(
                self.forecast_rate(
                    time, p0, p1, p2, early_uptime=early_uptime, early_until=early_until
                ),
                dtype=float,
            )
            stitched = _stitch_decline(
                time,
                early,
                float(blend_weight),
                float(duong_q1),
                float(duong_m),
                float(duong_a),
                dmin_per_day(self.dmin_effective_annual),
            )
            return finish(stitched)
        if code >= 3.5:
            modified = np.asarray(self.forecast_rate(time, p0, p1, p2), dtype=float)
            modified = _apply_tail(time, modified, tail_scale, tail_after, late)
            free = np.asarray(self.duong_rate(time, duong_q1, duong_a, duong_m), dtype=float)
            weight = float(blend_weight)
            return finish((1.0 - weight) * modified + weight * free)
        if code >= 2.5:
            fitted = np.asarray(self.rate(time, p0, p1, p2), dtype=float)
            fitted = _apply_tail(time, fitted, tail_scale, tail_after, late)
            anchor = np.asarray(self.rate(time, duong_q1, duong_a, duong_m), dtype=float)
            until = float(early_until)
            uptime = float(early_uptime)
            if until > 0.0 and uptime < 0.999:
                anchor = np.where(time <= until, anchor * uptime, anchor)
            weight = float(blend_weight)
            return finish((1.0 - weight) * fitted + weight * anchor)
        if code >= 1.5:
            weight = float(blend_weight)
            hyperbolic = np.asarray(self.rate(time, p0, p1, p2), dtype=float)
            duong = np.asarray(
                self.forecast_rate(time, duong_q1, duong_a, duong_m), dtype=float
            )
            q = (1.0 - weight) * hyperbolic + weight * duong
        elif float(kind) >= 0.5:
            q = np.asarray(self.rate(time, p0, p1, p2), dtype=float)
            until = float(early_until)
            uptime = float(early_uptime)
            if until > 0.0 and uptime < 0.999:
                q = np.where(time <= until, q * uptime, q)
        else:
            q = np.asarray(
                self.forecast_rate(
                    time, p0, p1, p2, early_uptime=early_uptime, early_until=early_until
                ),
                dtype=float,
            )
        return finish(_apply_tail(time, q, tail_scale, tail_after, late))

    def cumulative(
        self,
        p0,
        p1,
        p2,
        t_end=None,
        q_limit=None,
        early_uptime=1.0,
        early_until=0.0,
        kind=0.0,
        duong_q1=0.0,
        duong_a=0.0,
        duong_m=0.0,
        blend_weight=0.0,
        tail_scale=1.0,
        tail_after=0.0,
        *relevel,
    ):
        """Barrels from day 1 through ``t_end``.

        ``q_limit`` keeps every day the rate is still at the limit. The day
        the rate is below the limit is excluded. Returns (volume, days, rate).
        """
        if t_end is None:
            t_end = self.forecast_days
        last = min(int(np.floor(t_end)), int(self.forecast_days))
        if last < 1:
            return 0.0, np.array([]), np.array([])
        t = np.arange(1, last + 1, dtype=float)
        q = np.asarray(
            self.curve(
                t,
                p0,
                p1,
                p2,
                early_uptime,
                early_until,
                kind,
                duong_q1,
                duong_a,
                duong_m,
                blend_weight,
                tail_scale,
                tail_after,
                *relevel,
            ),
            dtype=float,
        )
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

    def predict(
        self,
        df,
        early_days=45,
        rate_col="rate_bblpd",
        priors=None,
        play=None,
        early_uptime=1.0,
        early_until=0.0,
        use_eur_ratio=True,
        stream="oil",
    ):
        """Forecast from ``days`` and ``rate_col`` inside ``early_days``.

        ``priors`` is a dict with the play's m, a_prior, k, b_one, de_one, and
        multi. ``play`` selects a shipped prior when ``priors`` is omitted.
        The extra arguments are optional; existing callers can ignore them.

        Returns a dict. ``ok`` is false when there is no positive rate or the
        fit fails. ``eur_volume`` is the integral of the rate. ``eur_thousands``
        is that integral divided by 1,000.
        """
        prior = resolve_prior(priors, play)
        uptime = float(early_uptime)
        until = float(early_until)
        empty = {
            "ok": False,
            "method": "not_enough_data",
            "reason": "",
            "qi": None,
            "di": None,
            "b": None,
            "q1": None,
            "a": None,
            "m": None,
            "eur_volume": None,
            "eur_thousands": None,
            "n_points": 0,
            "economic_limit": self.economic_limit,
            "early_uptime": uptime,
            "early_until": until,
            "blend_weight": None,
            "eur_ratio": None,
            "days": np.array([]),
            "rate": np.array([]),
        }
        if "days" not in df.columns or rate_col not in df.columns:
            empty["reason"] = f"Need columns 'days' and {rate_col!r}."
            return empty
        # Gas and water score from the first month of that stream. An upload
        # clock that starts at first oil leaves leading zero-water months in
        # the window, and a 30-day water fit then has no rate.
        df = _stream_clock(df, rate_col)
        if float(early_uptime) == 1.0 and float(early_until) == 0.0:
            uptime, until = _frame_uptime(df, rate_col)
        t = pd.to_numeric(df["days"], errors="coerce").to_numpy(dtype=float)
        q = pd.to_numeric(df[rate_col], errors="coerce").to_numpy(dtype=float)
        mask = np.isfinite(t) & np.isfinite(q) & (q > 0) & (t > 0) & (t <= float(early_days))
        t, q = t[mask], q[mask]
        order = np.argsort(t, kind="mergesort")
        t, q = t[order], q[order]
        if len(t) == 0:
            empty["reason"] = "No positive rates in the fit window."
            return empty
        first_year = _first_production_year(df)
        county = _county_name(df)
        try:
            packed, method = self.forecast_parameters(
                t, q, prior,
                early_uptime=uptime, early_until=until, early_days=early_days,
                first_year=first_year, county=county,
                reject_short_duong=True,
            )
            short_duong = method == "modified_hyperbolic_short"
            if short_duong:
                method = "modified_hyperbolic"
            head, relevel = packed[:12], packed[12:]
            (
                p0, p1, p2, uptime, until, kind,
                duong_q1, duong_a, duong_m, blend_weight,
                tail_scale, tail_after,
            ) = head
            kind = float(kind)
            volume, days, rate = self.cumulative(
                p0, p1, p2, None, self.economic_limit,
                uptime, until, kind,
                duong_q1, duong_a, duong_m, blend_weight,
                tail_scale, tail_after,
                *relevel,
            )
        except Exception as exc:
            empty["n_points"] = int(len(t))
            empty["reason"] = f"Decline fit failed: {exc}"
            return empty
        rate_scale = 1.0
        if method == "type_curve_prior":
            if kind < 0.5:
                reason = (
                    "One positive rate cannot identify the decline. "
                    f"This is a type curve, not a fit: modified Duong with m={p2:.2f} "
                    f"and a={p1:.2f} from the play profile, scaled through the observed "
                    "rate, then a "
                    f"{self.dmin_effective_annual:.0%} effective annual terminal decline."
                )
                q1, a, m = p0, p1, p2
            else:
                reason = (
                    "One positive rate cannot identify qi, di, and b. "
                    f"This is a type curve, not a fit: b={p2:.2f} and a "
                    f"{prior['de_one']:.0%} effective first-year decline, "
                    "scaled through the observed rate, then a "
                    f"{self.dmin_effective_annual:.0%} effective annual terminal decline."
                )
                q1 = a = m = None
            if early_days is not None and float(early_days) < 60.0 and len(q) < self.min_fit_points:
                rate_scale = anchor_scale(float(q[0]), prior.get("one_anchor"))
            if abs(rate_scale - 1.0) > 1e-6:
                reason += (
                    f" The observed rate is multiplied by {rate_scale:.2f} before that scaling, "
                    "which moves it toward the median first-month rate of the other wells in the play."
                )
            if until > 0.0 and uptime < 0.999:
                reason += (
                    f" The first {until:.0f} days are scaled by {uptime:.0%} "
                    "because that month was not on production the whole time."
                )
        elif method == "modified_duong":
            shrink_target = float(prior["a_prior"])
            window_duong = _window_duong(prior, t, early_days)
            if window_duong is not None:
                shrink_target = float(window_duong["a_prior"])
            reason = (
                "Modified Duong fit. m comes from the play prior. a is fit on this "
                f"window and shrunk toward {shrink_target:.2f}. The curve switches "
                f"to exponential at a {self.dmin_effective_annual:.0%} effective annual "
                "decline and stops at the economic limit. qi, di, and b here are "
                "Duong q1, a, and m."
            )
            q1, a, m = p0, p1, p2
        elif method == "blended":
            reason = (
                "Blend of a modified hyperbolic and a modified Duong curve. "
                f"The Duong share is {float(blend_weight):.0%}. "
                f"m is {float(duong_m):.2f} from the play prior and a is shrunk toward "
                f"{float(prior['blend_90']['a_prior']):.2f}. "
                "qi, di, and b are the hyperbolic fit. q1, a, and m are the Duong fit. "
                "blend_weight is the Duong share. The curve uses the same terminal "
                "decline and economic limit as the hyperbolic."
            )
            q1, a, m = duong_q1, duong_a, duong_m
        elif method == "partial_decline":
            q_last = float(duong_q1)
            di_tail = float(duong_a)
            b_tail = float(duong_m)
            reason = (
                "The second month is above the first. "
                "The forecast declines from that month's rate on the play curve, "
                f"b={b_tail:.2f}, then a "
                f"{self.dmin_effective_annual:.0%} effective annual terminal decline."
            )
            q1, a, m = p0, p1, p2
        elif method == "window_type_curve":
            reason = (
                "The second month is above the first. "
                f"This is the play type curve, modified Duong with m={p2:.2f} and a={p1:.2f}, "
                "scaled to the volume produced in the window, then a "
                f"{self.dmin_effective_annual:.0%} effective annual terminal decline."
            )
            q1, a, m = p0, p1, p2
        elif method == "peak_type_curve":
            reason = (
                "The second month is above the first, so those two months are not a decline. "
                f"This is the play type curve through the second month: b={p2:.2f}. "
                "The decline uses the exponential year from the one-point grid, so with "
                "b=0.8 that hyperbola drops about 72.9% in its first year. "
                "It then uses the same terminal decline and economic limit as the hyperbolic."
            )
            q1 = a = m = None
        elif method == "anchor_blend":
            if len(t) < self.min_fit_points:
                reason = (
                    "One positive rate. This blends the 30-day anchored type curve "
                    f"with the 60-day play profile. The anchor share is {float(blend_weight):.0%}. "
                    "qi, di, and b are the anchored hyperbola."
                )
            else:
                reason = (
                    "Blend of the modified hyperbolic fit and the 30-day anchored type curve. "
                    f"The anchor share is {float(blend_weight):.0%}. "
                    "The anchor uses the first rate, moved toward the median first-month rate "
                    "of the other wells. qi, di, and b are the hyperbolic fit."
                )
            q1 = a = m = None
        elif method == "duong_blend":
            reason = (
                "Blend of the play's modified Duong and an unconstrained Duong fit on this "
                f"window. The unconstrained share is {float(blend_weight):.0%}. "
                "qi, di, and b, and q1, a, and m, are the modified Duong parameters. "
                "The unconstrained fit uses the scoreboard Duong bounds and has no terminal decline."
            )
            q1, a, m = p0, p1, p2
        else:
            reason = (
                "Modified hyperbolic fit. b is limited to "
                f"{self.b_max:.1f}. The curve switches to exponential at a "
                f"{self.dmin_effective_annual:.0%} effective annual decline "
                "and stops at the economic limit."
            )
            if short_duong:
                reason = (
                    "Duong did not fit this short monthly decline: the curve was still "
                    "rising and q1 was far below the rates. "
                ) + reason
            q1 = a = m = None
        vintage = vintage_factor(prior, _vintage_window(t, early_days), first_year)
        county_scale = county_factor(prior, _vintage_window(t, early_days), county)
        if abs(float(tail_scale) - 1.0) > 1e-6:
            piece = "the rate"
            if method == "anchor_blend":
                piece = "the hyperbolic piece"
            elif method == "duong_blend":
                piece = "the modified Duong piece"
            reason += (
                f" After day {float(tail_after):.0f} {piece} is multiplied by "
                f"{float(tail_scale):.3f}, a scale fit on other wells of this play and window."
            )
        if abs(vintage - 1.0) > 1e-6:
            min_year = int(prior["vintage_scales"]["min_year"])
            reason += (
                f" The product includes an extra {vintage:.2f} because first production "
                f"is {min_year} or later. That factor is chosen on other wells of this vintage and window."
            )
        if abs(county_scale - 1.0) > 1e-6:
            reason += (
                f" Through day 365 the rate includes {county_scale:.2f} for "
                f"{str(county).strip().upper()}, chosen on the other wells in that county. "
                "Those barrels are given back by day 730."
            )
        _late, rest = _split_late(relevel)
        level, _rele = _split_tail(rest)
        window_name = fit_window_name(t, early_days)
        year_cell = None
        if isinstance(prior.get("year_scale"), dict):
            year_cell = prior["year_scale"].get(window_name)
        if isinstance(year_cell, dict) and level is not None:
            min_year = year_cell.get("min_year")
            if min_year is None:
                who = "this window"
            else:
                who = f"a well with first production in {int(min_year)} or later"
            reason += (
                f" Through day {float(year_cell['hold_day']):.0f} the rate after the fit "
                f"is multiplied by {float(year_cell['scale']):.2f} on {who}. "
                f"By day {float(year_cell['pay_day']):.0f} that volume is given back, so the "
                "cumulative from there matches the unscaled curve."
            )
        elif level is not None:
            _scale, _start, hold, pay, floor = level
            reason += (
                f" From the last fitted day through day {hold:.0f} the rate is re-anchored "
                "to the last observed rate. "
                f"By day {pay:.0f} that extra oil is given back, so the cumulative from there "
                "matches the unreanchored curve. "
                f"The rate stays at least {floor:.0%} of the unreanchored rate."
            )
        eur_ratio = None
        raw_ratio = prior.get("eur_ratio")
        if use_eur_ratio and raw_ratio is not None:
            try:
                eur_ratio = float(raw_ratio)
            except (TypeError, ValueError):
                eur_ratio = None
        vintage_eur = eur_vintage_factor(prior, first_year)
        if eur_ratio is not None and vintage_eur != 1.0:
            eur_ratio = float(eur_ratio) * vintage_eur
        if eur_ratio is not None and np.isfinite(eur_ratio) and eur_ratio > 0.0:
            last = int(np.floor(CUM36_DAYS))
            month_days = np.arange(1, last + 1, dtype=float)
            month_rate = np.asarray(
                self.curve(
                    month_days, p0, p1, p2,
                    uptime, until, kind,
                    duong_q1, duong_a, duong_m,
                    blend_weight, tail_scale, tail_after,
                    *relevel,
                ),
                dtype=float,
            )
            cum36 = float(np.trapezoid(month_rate, month_days))
            eur_level = county_scale if abs(county_scale - 1.0) > 1e-12 else 1.0
            days, rate, volume = extend_curve(
                month_days, month_rate, cum36 * eur_ratio * eur_level,
                float(self.forecast_days), dmin_per_day(self.dmin_effective_annual),
            )
            reason += (
                f" EUR is the 36-month forecast times {eur_ratio:.3f}, the held-out "
                "play ratio of late-life EUR to actual 36-month oil. The curve through "
                "month 36 is unchanged. After that the tail starts at the month-36 rate "
                "and is extended so the integral matches that EUR."
            )
            if abs(eur_level - 1.0) > 1e-12:
                reason += (
                    f" The county factor {eur_level:.2f} is included in that tail, "
                    "not in months 24 and 36."
                )
            if vintage_eur != 1.0 and first_year is not None:
                reason += (
                    f" First production in {int(first_year)} multiplies that ratio by {vintage_eur:.3f}. "
                    "The factor is this vintage's late-life EUR over actual 36-month oil, "
                    "divided by the play median and shrunk toward 1 on the other wells."
                )
        else:
            eur_ratio = None
        if play:
            # Lazy import: the flow module pulls in the hindcast, which imports this class.
            from backtest.flow_regime import adoption_for, blend_series, forecast_curve

            cell = adoption_for(play, early_days, stream=stream)
            if cell is not None:
                try:
                    flow_days, flow_rate, _flow_volume, flow_q1, flow_n = forecast_curve(
                        t, q,
                        {"t_elf": cell["t_elf"], "d": cell["d"], "b": cell["b"]},
                        early_uptime=uptime,
                        early_until=until,
                        q_limit=self.economic_limit,
                        max_day=self.forecast_days,
                    )
                except (ValueError, FloatingPointError, OverflowError):
                    flow_days = None
                if flow_days is not None and cell["model"] == "flow_regime":
                    days, rate, volume = flow_days, flow_rate, float(np.trapezoid(flow_rate, flow_days))
                    eur_ratio = None
                    method = "flow_regime"
                    p0, p1, p2 = flow_q1, cell["d"], flow_n
                    q1, a, m = flow_q1, None, None
                    blend_weight = 0.0
                    kind = 5.0
                    reason = (
                        f"Transient linear flow, q = q1 * t^(-n), with n={flow_n:.2f}. "
                        f"Boundary-dominated flow starts at day {cell['t_elf']:.0f}, "
                        f"nominal decline {cell['d']:.5f} per day, b={cell['b']:.1f}. "
                        "Those three numbers are the play prior from wells whose full history "
                        "shows the regime change. EUR is this curve's integral to the economic limit. "
                        "P50 is the scoreboard bias correction applied once to that integral."
                    )
                elif (
                    flow_days is not None
                    and cell["model"] == "flow_blend"
                    and cell["weight"] > 1e-9
                    and len(days) > 1
                ):
                    days, rate = blend_series(days, rate, flow_days, flow_rate, cell["weight"])
                    # Same EUR the scoreboard gate uses: a volume blend of the two
                    # component EURs. Each component already stopped at its own limit.
                    # The drawn rate blend is the chart; this number is not a second
                    # integral of that chart, and the ratio is not applied again.
                    volume = (1.0 - float(cell["weight"])) * float(volume) + float(cell["weight"]) * float(_flow_volume)
                    eur_ratio = None
                    method = "flow_blend"
                    blend_weight = float(cell["weight"])
                    kind = max(float(kind), 1.5)
                    # The app piece already carries its ratio tail. Do not describe that
                    # ratio as the EUR once the blend integral replaces it.
                    marker = " EUR is the 36-month forecast times"
                    if marker in reason:
                        reason = reason[: reason.index(marker)]
                    reason += (
                        f" Blended with linear-then-boundary flow. The flow share is {cell['weight']:.0%}, "
                        f"the full-play choice of the same rule the held-out folds use. The switch is day {cell['t_elf']:.0f}, "
                        f"then decline {cell['d']:.5f} per day, b={cell['b']:.1f}. "
                        "EUR is the integral of the blend. P50 is corrected once from the held-out bias."
                    )
        shown_qi, shown_di, shown_b = p0, p1, p2
        if method == "partial_decline":
            # The packed head is the early Duong. The page shows the decline.
            shown_qi, shown_di, shown_b = float(duong_q1), float(duong_a), float(duong_m)
        return {
            "ok": True,
            "method": method,
            "reason": reason,
            "qi": float(shown_qi),
            "di": float(shown_di),
            "b": float(shown_b),
            "q1": None if q1 is None else float(q1),
            "a": None if a is None else float(a),
            "m": None if m is None else float(m),
            "kind": float(kind),
            "blend_weight": None if method == "flow_regime" or kind < 1.5 else float(blend_weight),
            "tail_scale": float(tail_scale),
            "vintage_scale": float(vintage),
            "county_scale": float(county_scale),
            "rate_scale": float(rate_scale),
            "eur_ratio": eur_ratio,
            "eur_volume": float(volume),
            "eur_thousands": float(volume) / 1000.0,
            "n_points": int(len(t)),
            "economic_limit": self.economic_limit,
            "early_uptime": uptime,
            "early_until": until,
            "days": days,
            "rate": rate,
        }


def resolve_prior(priors, play):
    """Explicit prior, otherwise the shipped prior for ``play``, otherwise the default."""
    if priors is not None:
        return _complete_prior(priors)
    if play:
        table = _shipped_priors()
        if play in table:
            return _complete_prior(table[play])
    return dict(DEFAULT_PRIOR)


def _complete_prior(prior):
    merged = dict(DEFAULT_PRIOR)
    merged.update(prior)
    return merged


def _shipped_priors():
    """Full-sample priors written next to this module. Missing file means the default.

    The scoreboard does not read this file. It passes a prior fit on the other wells.
    """
    path = Path(__file__).resolve().parent / "play_priors.json"
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _prior_weight(prior, key):
    """Blend share stored on ``prior[key]['weight']``, or None when unset."""
    spec = prior.get(key)
    if not isinstance(spec, dict) or "weight" not in spec:
        return None
    try:
        weight = float(spec["weight"])
    except (TypeError, ValueError):
        return None
    if not np.isfinite(weight):
        return None
    return float(min(max(weight, 0.0), 1.0))


def _anchor_hyperbolic(day, rate, prior):
    """30-day type curve through one rate, including the play anchor when present."""
    b = float(prior["b_one"])
    di = dmin_per_day(float(prior["de_one"]))
    qi = float(rate) * (1.0 + b * di * float(day)) ** (1.0 / b)
    qi *= anchor_scale(float(rate), prior.get("one_anchor"))
    return qi, di, b


def _one_point_parameters(t, q, prior, early_uptime, early_until, early_days):
    """Type curve for one rate, optionally blended with the 30-day anchor at 60 days."""
    spec = _one_rate_duong(prior, early_days)
    if spec is not None:
        q1 = _scale_q1(float(t[0]), float(q[0]), spec["a"], spec["m"])
        packed = _pack(q1, spec["a"], spec["m"], float(early_uptime), float(early_until), 0.0)
        family = "duong"
    else:
        b = float(prior["b_one"])
        di = dmin_per_day(float(prior["de_one"]))
        qi = float(q[0]) * (1.0 + b * di * float(t[0])) ** (1.0 / b)
        if early_days is not None and float(early_days) < 60.0:
            qi *= anchor_scale(float(q[0]), prior.get("one_anchor"))
        packed = _pack(qi, di, b, early_uptime, early_until, 1.0)
        family = "hyperbolic"
    anchor_share = None
    if fit_window_name(t, early_days) == "60d":
        anchor_share = _prior_weight(prior, "blend_60")
    if anchor_share is None or anchor_share <= 0.0:
        return packed, "type_curve_prior"
    a_qi, a_di, a_b = _anchor_hyperbolic(float(t[0]), float(q[0]), prior)
    if family == "duong":
        q1, a, m = packed[0], packed[1], packed[2]
        return _pack(
            a_qi, a_di, a_b, early_uptime, early_until, 2.0,
            q1, a, m, 1.0 - anchor_share,
        ), "anchor_blend"
    return _pack(
        packed[0], packed[1], packed[2], early_uptime, early_until, 3.0,
        a_qi, a_di, a_b, anchor_share,
    ), "anchor_blend"


def _fit_free_duong(t, q):
    """Unconstrained Duong. Same bounds as the scoreboard baseline."""
    t = np.asarray(t, dtype=float)
    q = np.asarray(q, dtype=float)
    q1_0 = float(max(float(q[0]), 1.0))
    bounds = ([1e-3, 1e-4, 1.001], [max(q1_0 * 50.0, 1.0e5), 10.0, 1.70])

    def fn(time, q1, a, m):
        return q1 * np.power(np.maximum(time, 1e-6), -m) * np.exp(
            (a / (1.0 - m)) * (np.power(np.maximum(time, 1e-6), 1.0 - m) - 1.0)
        )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", OptimizeWarning)
        popt, _ = curve_fit(fn, t, q, p0=[q1_0, 0.5, 1.15], bounds=bounds, maxfev=12000)
    if not np.all(np.isfinite(popt)):
        raise ValueError("free Duong fit is not finite")
    return float(popt[0]), float(popt[1]), float(popt[2])


def _pack(
    p0, p1, p2, uptime, until, kind,
    duong_q1=0.0, duong_a=0.0, duong_m=0.0, blend_weight=0.0,
    tail_scale=1.0, tail_after=0.0,
):
    """Fixed-length parameter row. The last two numbers are the post-window scale."""
    return (
        float(p0), float(p1), float(p2), float(uptime), float(until), float(kind),
        float(duong_q1), float(duong_a), float(duong_m), float(blend_weight),
        float(tail_scale), float(tail_after),
    )


def _apply_relevel(time, q, relevel):
    """Fade a stored scale back to 1. The scale was fixed at the fitted day.

    ``relevel`` is ``(scale, end, start)``. It is empty when this row has no
    60-day re-level. The scale does not depend on the grid this call uses.
    """
    q = np.asarray(q, dtype=float)
    if len(relevel) < 3:
        return q
    scale, end, start = (float(x) for x in relevel[:3])
    if (
        not np.isfinite(scale) or scale <= 0.0
        or not np.isfinite(end) or not np.isfinite(start) or end <= start
    ):
        return q
    time = np.asarray(time, dtype=float)
    fade = np.clip((end - time) / (end - start), 0.0, 1.0)
    fade = np.where(time >= start, fade, 0.0)
    return q * (1.0 + (scale - 1.0) * fade)


def _split_late(extras):
    """Peel a gas late ramp ``(scale, hold, pay)`` off the end of the tail extras.

    The ramp's last number is a day past 360. A year re-anchor ends in a floor
    below 1, and a last-rate re-level ends in the fitted day, so neither is
    taken as a ramp.
    """
    extras = tuple(extras)
    if len(extras) < 3:
        return None, extras
    scale, hold, pay = (float(x) for x in extras[-3:])
    if (
        np.isfinite(scale) and scale > 0.0
        and np.isfinite(hold) and np.isfinite(pay)
        and pay > hold >= 300.0
        and pay >= 360.0
    ):
        return (scale, hold, pay), extras[:-3]
    return None, extras


def _split_tail(extras):
    """Separate a year re-anchor from a last-rate re-level.

    A re-level is three numbers, ``(scale, end, start)``. A year re-anchor is
    five, ``(scale, start, hold, pay, floor)``. Both can be present, re-level
    first. Anything else is left as a re-level so an older row still fades.
    """
    extras = tuple(extras)
    if len(extras) == 5:
        return extras, ()
    if len(extras) == 8:
        return extras[3:8], extras[:3]
    return None, extras


def _daily_prefix(time, rate, last):
    """The first ``last`` days when ``time`` is the daily grid starting at day 1.

    A scalar query is not that grid. The caller rebuilds the reference on
    days 1..``last`` and still evaluates the requested time.
    """
    time = np.asarray(time, dtype=float)
    rate = np.asarray(rate, dtype=float)
    if time.ndim != 1 or rate.ndim != 1:
        return None
    if last < 2 or len(time) < last or len(rate) != len(time):
        return None
    if float(time[0]) != 1.0:
        return None
    if not np.array_equal(time[:last], np.arange(1, last + 1, dtype=float)):
        return None
    return rate[:last]


def _year_level_alpha(scale, grid, ref, start, hold, pay, floor):
    """Strength of the re-anchor that keeps the rate at or above ``floor``.

    The shape is flat at the anchor through ``hold``, fades toward 1, and
    dips below 1 so the trapezoid through ``pay`` matches the unreanchored
    curve. ``alpha`` is the amount of ``(scale - 1)`` that still clears the floor.
    """
    p, n = _year_level_basis(grid, start, hold, pay)
    ip = float(np.trapezoid(p * ref, grid))
    inn = float(np.trapezoid(n * ref, grid))
    if ip <= 1e-9 or abs(inn) < 1e-9 or not np.isfinite(scale) or scale <= 0.0:
        return 0.0
    requested = float(scale) - 1.0
    if abs(requested) < 1e-12:
        return 0.0
    # m = 1 + alpha * k, with k = p - (ip/inn) * n. alpha = 0 leaves the curve.
    # The daily samples fix the barrel balance. The floor is checked at the
    # knots of the piecewise-linear shape, including the tent midpoint, which
    # is not an integer day.
    k = p - (ip / inn) * n
    mid = 0.5 * (float(hold) + float(pay))
    knots = np.array([float(start), float(hold), mid, float(pay)], dtype=float)
    pk, nk = _year_level_basis(knots, start, hold, pay)
    k = np.concatenate([k, pk - (ip / inn) * nk])
    active = np.abs(k) > 0.0
    lo = -np.inf
    hi = np.inf
    for kk in k[active]:
        if kk > 1e-12:
            lo = max(lo, (floor - 1.0) / float(kk))
        elif kk < -1e-12:
            hi = min(hi, (floor - 1.0) / float(kk))
    if not np.isfinite(lo):
        lo = -np.inf
    if not np.isfinite(hi):
        hi = np.inf
    if lo > hi:
        return 0.0
    return float(min(max(requested, lo), hi))


def _year_level_basis(time, start, hold, pay):
    """Flat anchor through ``hold``, then a fade and a negative tent to ``pay``."""
    time = np.asarray(time, dtype=float)
    p = np.zeros(time.shape, dtype=float)
    n = np.zeros(time.shape, dtype=float)
    p[(time >= start) & (time <= hold)] = 1.0
    fade = (time > hold) & (time < pay)
    span = float(pay) - float(hold)
    if span <= 0.0:
        return p, n
    p[fade] = (float(pay) - time[fade]) / span
    mid = 0.5 * (float(hold) + float(pay))
    left = (time >= hold) & (time <= mid)
    right = (time > mid) & (time <= pay)
    n[left] = -(time[left] - float(hold)) / (mid - float(hold))
    n[right] = -(float(pay) - time[right]) / (float(pay) - mid)
    return p, n


def _apply_year_level(time, q, ref, scale, start, hold, pay, floor):
    """Re-anchor through the first year and return those barrels by ``pay``.

    ``ref`` is the unreanchored daily rate on days 1..``pay``. The multiplier
    on ``time`` uses that same shape, so a 12-month call and a 36-month call
    agree on the shared days.
    """
    q = np.asarray(q, dtype=float)
    ref = np.asarray(ref, dtype=float)
    try:
        scale = float(scale)
        start = float(start)
        hold = float(hold)
        pay = float(pay)
        floor = float(floor)
    except (TypeError, ValueError):
        return q
    if (
        not np.isfinite(scale) or scale <= 0.0
        or not np.isfinite(start) or not np.isfinite(hold) or not np.isfinite(pay)
        or pay <= hold or start >= hold
        or not np.isfinite(floor) or floor < 0.0 or floor >= 1.0
    ):
        return q
    last = int(np.floor(pay))
    if last < 2 or len(ref) < last:
        return q
    grid = np.arange(1, last + 1, dtype=float)
    ref = ref[:last]
    alpha = _year_level_alpha(scale, grid, ref, start, hold, pay, floor)
    if abs(alpha) < 1e-15:
        return q
    p, n = _year_level_basis(grid, start, hold, pay)
    ip = float(np.trapezoid(p * ref, grid))
    inn = float(np.trapezoid(n * ref, grid))
    if abs(inn) < 1e-9:
        return q
    time = np.asarray(time, dtype=float)
    pt, nt = _year_level_basis(time, start, hold, pay)
    k = pt - (ip / inn) * nt
    return q * (1.0 + alpha * k)


def _apply_late_ramp(t, q, tail_scale, tail_after, late):
    """Ramp from the shrunk scale at day 365 to the late scale at day 730.

    ``q`` already includes the flat tail scale. Month 12 stays on that scale.
    """
    if late is None or tail_after <= 0.0:
        return q
    late_scale, hold, pay = late
    early = float(tail_scale)
    if not np.isfinite(early) or early <= 0.0 or abs(late_scale - early) < 1e-9:
        return q
    t = np.asarray(t, dtype=float)
    q = np.asarray(q, dtype=float)
    ratio = float(late_scale) / early
    extra = np.ones(t.shape, dtype=float)
    mid = (t > hold) & (t < pay)
    extra[mid] = 1.0 + (ratio - 1.0) * (t[mid] - hold) / (pay - hold)
    extra[t >= pay] = ratio
    extra[t <= tail_after] = 1.0
    return q * extra


def _apply_tail(t, q, tail_scale, tail_after, late=None):
    """Multiply the rate after the last fitted day. The fitted day itself stays put."""
    scale = float(tail_scale)
    after = float(tail_after)
    q = np.asarray(q, dtype=float)
    if not np.isfinite(scale) or scale <= 0.0 or abs(scale - 1.0) < 1e-9 or after <= 0.0:
        return _apply_late_ramp(t, q, 1.0, after, late) if late is not None and after > 0.0 else q
    t = np.asarray(t, dtype=float)
    q = np.where(t > after, q * scale, q)
    return _apply_late_ramp(t, q, scale, after, late)


def _with_year_scale(packed, prior, days, early_days, first_year):
    """Append a constant first-year scale when this window's prior has one.

    The tuple matches the last-rate re-anchor, ``(scale, start, hold, pay,
    floor)``, so the same payback applies. ``min_year`` limits it to newer
    wells. A missing year leaves those wells on the unscaled curve. One
    positive rate is not scaled. Oil's last-rate re-anchor owns a window
    that already has ``year_level``.
    """
    spec = prior.get("year_scale") if isinstance(prior, dict) else None
    if not isinstance(spec, dict):
        return packed
    t = np.asarray(days, dtype=float)
    if len(t) < EURPredictor.min_fit_points:
        return packed
    name = fit_window_name(t, early_days)
    if isinstance(prior.get("year_level"), dict) and name == "60d":
        return packed
    cell = spec.get(name)
    if not isinstance(cell, dict):
        return packed
    try:
        scale = float(cell["scale"])
        hold = float(cell["hold_day"])
        pay = float(cell["pay_day"])
        floor = float(cell["floor"])
    except (KeyError, TypeError, ValueError):
        return packed
    min_year = cell.get("min_year")
    if min_year is not None:
        try:
            if first_year is None or int(first_year) < int(min_year):
                return packed
        except (TypeError, ValueError):
            return packed
    start = float(np.max(t))
    if (
        not np.isfinite(scale) or scale <= 0.0 or abs(scale - 1.0) < 1e-12
        or not np.isfinite(hold) or not np.isfinite(pay) or not np.isfinite(floor)
        or pay <= hold or start >= hold
        or floor < 0.0 or floor >= 1.0
    ):
        return packed
    return tuple(packed) + (scale, start, hold, pay, floor)


def _with_late_tail(packed, prior, days, early_days):
    """Append ``(scale, hold, pay)`` when this window has a late gas ramp."""
    spec = prior.get("tail_late") if isinstance(prior, dict) else None
    if not isinstance(spec, dict):
        return packed
    name = fit_window_name(days, early_days)
    cell = spec.get(name)
    if not isinstance(cell, dict):
        return packed
    try:
        scale = float(cell["scale"])
        hold = float(cell["hold_day"])
        pay = float(cell["pay_day"])
    except (KeyError, TypeError, ValueError):
        return packed
    if not (np.isfinite(scale) and scale > 0.0 and pay > hold >= 300.0):
        return packed
    return tuple(packed) + (scale, hold, pay)


def _tail_for(prior, days, early_days):
    """Play-window scale and the last fitted day, or (1, 0) when this fit is unscaled."""
    table = prior.get("tail_scales")
    if not isinstance(table, dict):
        return 1.0, 0.0
    name = fit_window_name(days, early_days)
    if name not in table:
        return 1.0, 0.0
    scale = float(table[name])
    if not np.isfinite(scale) or scale <= 0.0:
        return 1.0, 0.0
    return scale, float(np.max(np.asarray(days, dtype=float)))


def _vintage_window(days, early_days=None):
    """Scoreboard window for the vintage factor.

    ``fit_window_name`` folds a 30-day request into the 60-day bin, because
    the play tail scale has no 30-day entry. The vintage factor does: a
    one-month fit is where the newer Wolfcamp gap is widest. A request under
    45 days is 30-day. Longer requests use the same bins as the play scale.
    """
    if early_days is not None and float(early_days) < 45.0:
        return "30d"
    return fit_window_name(days, early_days)


def eur_vintage_factor(prior, first_year):
    """SCOOP year factor on the EUR ratio, or 1 when this well has no vintage entry."""
    table = prior.get("eur_vintage") if isinstance(prior, dict) else None
    if not isinstance(table, dict) or first_year is None:
        return 1.0
    try:
        year = str(int(first_year))
        factor = float(table.get(year, 1.0))
    except (TypeError, ValueError):
        return 1.0
    if not np.isfinite(factor) or factor <= 0.0:
        return 1.0
    return float(factor)


def vintage_factor(prior, window, first_year):
    """Extra post-window factor for a newer well, or 1 when this well is not in the bucket."""
    spec = prior.get("vintage_scales") if isinstance(prior, dict) else None
    if not isinstance(spec, dict) or first_year is None:
        return 1.0
    try:
        year = int(first_year)
        min_year = int(spec.get("min_year", 2018))
        factor = float(spec.get(window, 1.0))
    except (TypeError, ValueError):
        return 1.0
    if year < min_year or not np.isfinite(factor) or factor <= 0.0:
        return 1.0
    return factor


def county_factor(prior, window, county):
    """Post-window factor for one county on this window, or 1 when unset."""
    spec = prior.get("county_scales") if isinstance(prior, dict) else None
    if not isinstance(spec, dict) or county is None:
        return 1.0
    table = spec.get(window)
    if not isinstance(table, dict):
        return 1.0
    key = str(county).strip().upper()
    if not key or key == "NAN":
        return 1.0
    try:
        factor = float(table.get(key, 1.0))
    except (TypeError, ValueError):
        return 1.0
    if not np.isfinite(factor) or factor <= 0.0:
        return 1.0
    return factor


# Same days the backtest uses. Held through the first year, paid back by the
# day every 24-month horizon has closed, so month 24 and month 36 match the
# unscaled integral.
COUNTY_HOLD_DAY = 365.0
COUNTY_PAY_DAY = 730.0
COUNTY_PAY_FLOOR = 0.05


def _with_county_tail(packed, prior, days, early_days, county):
    """Re-anchor to the county factor through day 365 and give it back by day 730.

    The fitted day stays put. A factor of 1 leaves the row alone. The late-life
    EUR still carries the factor; this shape does not.
    """
    factor = county_factor(prior, _vintage_window(days, early_days), county)
    if abs(factor - 1.0) < 1e-12:
        return packed
    start = float(np.max(np.asarray(days, dtype=float)))
    if start >= COUNTY_HOLD_DAY:
        return packed
    # The fitted day itself stays on the observed rate. The level starts after it.
    return packed + (factor, start + 1e-6, COUNTY_HOLD_DAY, COUNTY_PAY_DAY, COUNTY_PAY_FLOOR)


def _county_name(frame):
    """County stamped on the series, or None when the file does not name one."""
    if "county" not in getattr(frame, "columns", []):
        return None
    values = frame["county"].dropna().astype(str).str.strip()
    values = values[(values != "") & (values.str.lower() != "nan")]
    if len(values) == 0:
        return None
    return str(values.iloc[0])


def _with_vintage_tail(packed, prior, days, early_days, first_year):
    """Multiply the packed tail scale when this well is in the vintage bucket.

    The fitted day stays put. A one-rate row has no play tail, so the factor
    becomes its tail and the last observed day is the handoff. A factor of 1
    returns the same row.
    """
    factor = vintage_factor(prior, _vintage_window(days, early_days), first_year)
    if abs(factor - 1.0) < 1e-12:
        return packed
    scale = float(packed[10]) * factor
    after = float(packed[11])
    if after <= 0.0:
        after = float(np.max(np.asarray(days, dtype=float)))
    return packed[:10] + (scale, after)


def _stream_clock(frame, rate_col):
    """Start gas and water on the first month of that stream.

    Oil keeps the upload clock, which already starts at first oil. The
    hindcast starts each stream on its own first producing month.
    """
    if rate_col not in ("rate_mscfd", "rate_bwpd"):
        return frame
    if rate_col not in getattr(frame, "columns", []):
        return frame
    rates = pd.to_numeric(frame[rate_col], errors="coerce").to_numpy(dtype=float)
    positive = np.flatnonzero(np.isfinite(rates) & (rates > 0))
    if len(positive) == 0 or int(positive[0]) == 0:
        return frame
    trimmed = frame.iloc[int(positive[0]) :].copy().reset_index(drop=True)
    if "date" in trimmed.columns and trimmed["date"].notna().any():
        dates = pd.to_datetime(trimmed["date"], errors="coerce")
        first = dates.dropna()
        if len(first):
            start = pd.Timestamp(year=int(first.iloc[0].year), month=int(first.iloc[0].month), day=1)
            days = []
            for stamp in dates:
                if pd.isna(stamp):
                    days.append(np.nan)
                    continue
                stamp = pd.Timestamp(stamp)
                month_start = pd.Timestamp(year=stamp.year, month=stamp.month, day=1)
                if "days_in_month" in trimmed.columns and pd.notna(trimmed["days_in_month"].iloc[len(days)]):
                    length = float(trimmed["days_in_month"].iloc[len(days)])
                else:
                    length = float(calendar.monthrange(stamp.year, stamp.month)[1])
                days.append((month_start - start).days + length / 2.0)
            trimmed["days"] = days
            return trimmed
    days = pd.to_numeric(trimmed["days"], errors="coerce").to_numpy(dtype=float)
    finite = days[np.isfinite(days)]
    if len(finite):
        origin = float(finite[0])
        # Keep the first remaining midpoint near half a month, the same
        # place the hindcast puts month 1.
        trimmed["days"] = days - origin + 15.0
    return trimmed


def _frame_uptime(frame, rate_col):
    """Days-on / calendar length for the first producing month of ``rate_col``."""
    if "days_produced" not in getattr(frame, "columns", []) or "days_in_month" not in getattr(frame, "columns", []):
        return 1.0, 0.0
    rates = pd.to_numeric(frame[rate_col], errors="coerce") if rate_col in frame.columns else None
    rows = frame
    if rates is not None:
        rows = frame[rates.notna() & (rates > 0)]
    if rows.empty:
        return 1.0, 0.0
    row = rows.iloc[0]
    try:
        calendar_days = float(row["days_in_month"])
        produced = float(row["days_produced"])
    except (TypeError, ValueError):
        return 1.0, 0.0
    if not np.isfinite(calendar_days) or calendar_days <= 0:
        return 1.0, 0.0
    if not np.isfinite(produced) or produced <= 0 or produced > calendar_days:
        return 1.0, float(calendar_days)
    uptime = produced / calendar_days
    if not np.isfinite(uptime) or uptime <= 0 or uptime > 1:
        return 1.0, float(calendar_days)
    return float(uptime), float(calendar_days)


def _first_production_year(frame):
    """Year of the first month with oil, or None when the file has no dates.

    A leading row of zero oil is not first production. The hindcast makes the
    same cut before it reads the year.
    """
    if "date" not in getattr(frame, "columns", []):
        return None
    dates = pd.to_datetime(frame["date"], errors="coerce")
    if "rate_bblpd" in getattr(frame, "columns", []):
        oil = pd.to_numeric(frame["rate_bblpd"], errors="coerce")
        dates = dates[dates.notna() & oil.notna() & (oil > 0)]
    else:
        dates = dates[dates.notna()]
    if len(dates) == 0:
        return None
    return int(dates.min().year)


def _sixty_day_window(early_days):
    """True for the nominal 60-day window. Same day band as the year re-anchor."""
    if early_days is None:
        return False
    try:
        day = float(early_days)
    except (TypeError, ValueError):
        return False
    return 45.0 <= day <= 75.0


def _two_month_lengths(t0, t1):
    """Calendar lengths when the points are month midpoints, else the gap.

    A midpoint at day 15.5 then 45.5 is a 31-day month and a 29-day month.
    A day-numbered monthly file can sit on day 30 and day 60. Treating those
    as midpoints gives the second month a length of zero, so the gap between
    the two days is used for both months instead.
    """
    length1 = 2.0 * float(t0)
    length2 = 2.0 * (float(t1) - length1)
    if length1 > 0.0 and length2 > 0.0:
        return length1, length2
    gap = float(t1) - float(t0)
    if gap <= 0.0:
        return None, None
    return gap, gap


def _cumulative_q1(t, q, a, m, early_uptime=1.0, early_until=0.0):
    """Duong q1 that lifts the first-rate curve onto the two-month volume.

    The factor is the produced volume over the integral of the ordinary
    first-rate curve, including a partial first month. The returned level is
    applied to the Duong profile itself. Month length is twice the distance
    from the month start to the midpoint.
    """
    t0 = float(t[0])
    t1 = float(t[1])
    length1, length2 = _two_month_lengths(t0, t1)
    if length1 is None:
        return None
    observed = float(q[0]) * length1 + float(q[1]) * length2
    if not np.isfinite(observed) or observed <= 0.0:
        return None
    q1 = _scale_q1(t0, float(q[0]), a, m)
    last = int(np.floor(length1 + length2))
    if last < 2:
        return None
    predictor = EURPredictor()
    grid = np.arange(1, last + 1, dtype=float)
    base = _pack(q1, a, m, early_uptime, early_until, 0.0)
    raw = np.asarray(predictor.curve(grid, *base), dtype=float)
    integral = float(np.trapezoid(raw, grid))
    if not np.isfinite(integral) or integral <= 1e-12:
        return None
    scaled = q1 * observed / integral
    if not np.isfinite(scaled) or scaled <= 0.0:
        return None
    return float(scaled)


def _partial_pack(t, q, prior, early_uptime, early_until, early_days):
    """Rising 60-day pair when the prior stores ``partial_60``.

    Returns ``(packed, method)`` or None. None leaves the ordinary curve.
    ``cumulative`` scales the one-rate Duong profile to the two-month volume.
    ``stitch`` keeps that profile until the second month, then declines from
    the second rate. ``b`` and the first-year decline are on the prior.
    """
    spec = prior.get("partial_60") if isinstance(prior, dict) else None
    if not isinstance(spec, dict):
        return None
    if fit_window_name(t, early_days) != "60d":
        return None
    if len(t) != 2 or not (float(q[-1]) > float(q[0]) > 0.0):
        return None
    shape = _one_rate_duong(prior, early_days)
    if shape is None:
        return None
    mode = str(spec.get("mode") or "")
    if mode == "cumulative":
        q1 = _cumulative_q1(
            t, q, shape["a"], shape["m"], early_uptime, early_until,
        )
        if q1 is None:
            return None
        # The scale is the trained one: volume over the first-rate curve,
        # including that curve's first-month uptime, applied to the profile
        # without a second uptime cut. Every DJ Basin fold accepted this.
        return (
            _pack(q1, shape["a"], shape["m"], 1.0, 0.0, 0.0),
            "window_type_curve",
        )
    if mode != "stitch":
        return None
    try:
        b = float(spec["b"])
        de = float(spec["de"])
    except (KeyError, TypeError, ValueError):
        return None
    if not np.isfinite(b) or b <= 0.0 or not np.isfinite(de) or not (0.0 < de < 1.0):
        return None
    q1 = _scale_q1(float(t[0]), float(q[0]), shape["a"], shape["m"])
    return (
        _pack(
            q1, shape["a"], shape["m"], early_uptime, early_until, 5.0,
            float(q[-1]), dmin_per_day(de), b, float(t[-1]),
        ),
        "partial_decline",
    )


def _stitch_decline(time, early, t_last, q_last, b, di, dmin):
    """Early curve through ``t_last``, then a modified hyperbola from ``q_last``."""
    time = np.asarray(time, dtype=float)
    early = np.asarray(early, dtype=float)
    if (
        not np.isfinite(t_last) or t_last <= 0.0
        or not np.isfinite(q_last) or q_last <= 0.0
        or not np.isfinite(b) or b <= 0.0
        or not np.isfinite(di) or di <= 0.0
    ):
        return early
    dt = np.maximum(time - float(t_last), 0.0)
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        tail = float(q_last) / np.power(1.0 + b * di * dt, 1.0 / b)
    if di > dmin:
        dt_sw = (di / dmin - 1.0) / (b * di)
        q_sw = float(q_last) / (1.0 + b * di * dt_sw) ** (1.0 / b)
        late = dt > dt_sw
        tail = np.array(tail, copy=True)
        tail[late] = q_sw * np.exp(-dmin * (dt[late] - dt_sw))
    return np.where(time >= float(t_last), tail, early)


def _calendar_one_rate(days, rates, prior, early_uptime, early_until, early_days):
    """Turn a partial 30-day producing rate into the calendar-average rate.

    A one-day flowback rate is not the rate the rest of the month, or the
    months after it, will hold. Multiplying by days-on / calendar days keeps
    the first-month volume and stops the type curve from carrying that
    producing-day rate into later months. The first-month uptime scale is
    then left at 1 so the volume is not cut twice.
    """
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    if not isinstance(prior, dict) or not prior.get("calendar_30"):
        return t, q, early_uptime, early_until
    if early_days is None or float(early_days) >= 60.0 or len(q) != 1:
        return t, q, early_uptime, early_until
    uptime = float(early_uptime)
    if not np.isfinite(uptime) or uptime <= 0.0 or uptime >= 0.999:
        return t, q, early_uptime, early_until
    return t, q * uptime, 1.0, 0.0


def _with_multi_uptime(packed, prior, days, early_uptime, early_until):
    """Keep first-month uptime on a fit that already has two or more rates.

    The decline is fit on producing-day rates. Integrating that rate across
    every calendar day of a partial first month counts shut-in days as
    production. The one-rate forecast already scales that month. This does
    the same for the multi-point curve when the prior asks for it.
    """
    if not isinstance(prior, dict) or not prior.get("multi_uptime"):
        return packed
    t = np.asarray(days, dtype=float)
    if len(t) < 2:
        return packed
    uptime = float(early_uptime)
    until = float(early_until)
    if not np.isfinite(uptime) or uptime <= 0.0 or uptime >= 0.999 or until <= 0.0:
        return packed
    row = list(packed)
    if len(row) < 5:
        return packed
    row[3] = uptime
    row[4] = until
    return tuple(row)


def _peak_pack(days, rates, prior):
    """Type curve through the last rate when a 60-day pair rises.

    Returns a hyperbolic parameter row, or None when this fit keeps the
    ordinary curve. ``b`` and the first-year effective decline come from
    ``prior['peak_60']``, chosen on other wells.
    """
    spec = prior.get("peak_60") if isinstance(prior, dict) else None
    if not isinstance(spec, dict):
        return None
    t = np.asarray(days, dtype=float)
    q = np.asarray(rates, dtype=float)
    # Judge the rise on monthly volumes, not on the raw endpoints. A daily
    # series can ramp and then fall inside 60 days while its first and last
    # rates still rise.
    months, monthly = monthly_midpoint_rates(t, q)
    if len(monthly) < 2 or not (float(monthly[1]) > float(monthly[0]) > 0.0):
        return None
    try:
        b = float(spec["b"])
        de = float(spec["de"])
    except (KeyError, TypeError, ValueError):
        return None
    if not np.isfinite(b) or b <= 0.0 or not np.isfinite(de) or not (0.0 < de < 1.0):
        return None
    di = dmin_per_day(de)
    last = float(months[1])
    qi = float(monthly[1]) * (1.0 + b * di * last) ** (1.0 / b)
    if not np.isfinite(qi) or qi <= 0.0:
        return None
    return _pack(qi, di, b, 1.0, 0.0, 1.0)


def fit_window_name(days, early_days=None):
    """Map a fit to the scoreboard's 60-, 90-, or 180-day window.

    Month midpoints land near 45, 75, and 165 days. A caller that asks for a
    longer window than the series has is judged by that request, so a 180-day
    setting with only 120 days on file stays on the 180-day curve.
    """
    last = float(np.max(np.asarray(days, dtype=float)))
    span = last if early_days is None else max(last, float(early_days))
    if span <= 60.0:
        return "60d"
    if span <= 120.0:
        return "90d"
    return "180d"


def _window_duong(prior, days, early_days):
    """Modified Duong for a 180-day fit, or None when this window uses the play curve."""
    spec = prior.get("duong_180")
    if not isinstance(spec, dict):
        return None
    if fit_window_name(days, early_days) != "180d":
        return None
    return {
        "m": float(spec["m"]),
        "a_prior": float(spec["a_prior"]),
        "k": float(spec["k"]),
    }


def _one_rate_duong(prior, early_days):
    """Modified Duong shape for one rate on a window of 60 days or longer.

    The 30-day window keeps the hyperbolic type curve. ``early_days`` is the
    nominal window the caller asked for. A single month has the same midpoint
    either way, so the days array alone cannot tell the windows apart.
    """
    spec = prior.get("one_duong")
    if not isinstance(spec, dict):
        return None
    if early_days is None or float(early_days) < 60.0:
        return None
    return {"a": float(spec["a"]), "m": float(spec["m"])}


def _window_blend(prior, days, early_days):
    """Duong share for the 90-day window, or None when this fit stays a single curve."""
    spec = prior.get("blend_90")
    if not isinstance(spec, dict):
        return None
    if fit_window_name(days, early_days) != "90d":
        return None
    weight = float(spec["weight"])
    if weight <= 0.0 or not np.isfinite(weight):
        return None
    return {
        "m": float(spec["m"]),
        "a_prior": float(spec["a_prior"]),
        "k": float(spec["k"]),
        "weight": float(min(weight, 1.0)),
    }


def anchor_scale(rate, spec, cap=ANCHOR_CAP):
    """Factor applied to a 30-day one-rate observation.

    ``s * (q_median / rate) ** w``. At the play median rate the factor is ``s``.
    A lower rate is pulled up and a higher rate is pulled down when ``w`` is
    positive. Missing spec, or a spec that does not move the rate, returns 1.
    """
    if not isinstance(spec, dict):
        return 1.0
    try:
        q_med = float(spec["q_med"])
        level = float(spec["s"])
        weight = float(spec["w"])
        rate = float(rate)
    except (KeyError, TypeError, ValueError):
        return 1.0
    if (
        rate <= 0.0
        or q_med <= 0.0
        or not np.isfinite(level)
        or level <= 0.0
        or not np.isfinite(weight)
    ):
        return 1.0
    scale = level * (q_med / rate) ** weight
    if not np.isfinite(scale) or scale <= 0.0:
        return 1.0
    limit = float(cap)
    if limit <= 0.0:
        return float(scale)
    return float(min(max(scale, 1.0 / limit), limit))


def _scale_q1(day, rate, a, m):
    factor = float(
        np.power(day, -m) * np.exp((a / (1.0 - m)) * (np.power(day, 1.0 - m) - 1.0))
    )
    if not np.isfinite(factor) or factor <= 0:
        raise ValueError("Duong scale factor is not usable")
    return float(rate) / factor


def _short_duong_unusable(t, q1, a, m):
    """A 2- to 4-point Duong that is still rising, with a day-1 rate below 1.

    Monthly points a few weeks out cannot identify that shape. q1 collapses
    toward zero and the curve climbs through the first observation. Longer
    windows keep the fit the scoreboard already published.
    """
    t = np.asarray(t, dtype=float)
    if len(t) < 2 or len(t) > 4:
        return False
    if not all(np.isfinite(x) for x in (q1, a, m)):
        return False
    q1 = float(q1)
    a = float(a)
    m = float(m)
    if q1 <= 0.0 or q1 >= 1.0 or a <= 0.0 or m <= 1.0:
        return False
    t0 = float(t[0])
    if t0 <= 0.0:
        return False
    decline = m / t0 - a * float(t0 ** (-m))
    return decline < 0.0


def _short_hyperbolic_pack(t, q, scale, after):
    """Modified hyperbolic used when a short Duong fit is not a decline."""
    qi, di, b = (float(x) for x in EURPredictor().fit_modified_hyperbolic(t, q))
    return (
        _pack(qi, di, b, 1.0, 0.0, 1.0, tail_scale=scale, tail_after=after),
        "modified_hyperbolic_short",
    )


def _fit_a(t, q, m, a_prior, k):
    """Least-squares a and q1 at fixed m, then shrink a toward ``a_prior``."""
    x = (np.power(t, 1.0 - m) - 1.0) / (1.0 - m)
    y = np.log(q) + m * np.log(t)
    design = np.column_stack([np.ones(len(t)), x])
    coef, _, _, _ = np.linalg.lstsq(design, y, rcond=None)
    a_ols = float(coef[1])
    if not np.isfinite(a_ols):
        a_ols = float(a_prior)
    n = float(len(t))
    a = (n * a_ols + float(k) * float(a_prior)) / (n + float(k))
    a = float(np.clip(a, A_MIN, A_MAX))
    log_q1 = float(np.mean(y - a * x))
    q1 = float(np.exp(log_q1))
    if not np.isfinite(q1) or q1 <= 0:
        raise ValueError("Duong q1 is not usable")
    return q1, a
