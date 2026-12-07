"""Interactive engineering charts and an isolated mature-well screening model."""
from dataclasses import dataclass

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from scipy.stats import theilslopes

from ui.forecast import MONTH_DAYS, _cumulative, _history, _month_length, _x_max_days, tied_band


def _trace(fig, days, values, name, color, row, *, dots=False, dash=None, legend=True, log=False, fill=None):
    x = np.asarray(days, dtype=float) / MONTH_DAYS
    y = np.asarray(values, dtype=float)
    if log:
        y = np.where(y > 0, y, np.nan)
    fig.add_trace(go.Scatter(x=x, y=y, name=name, legendgroup=name,
        showlegend=legend, mode="markers" if dots else "lines",
        marker=dict(color=color, size=6), line=dict(color=color, width=2, dash=dash),
        fill=fill, fillcolor="rgba(25,113,103,0.15)",
        hovertemplate="%{x:.1f} months<br>%{y:,.2f}<extra>%{fullData.name}</extra>"),
        row=row, col=1)


def _layout(fig, rate_label, cumulative_label, log_scale):
    fig.update_layout(height=680, margin=dict(l=12, r=12, t=24, b=20),
                      hovermode="x unified", legend=dict(orientation="h", y=1.06),
                      template="plotly_white", dragmode="zoom")
    fig.update_yaxes(title_text=rate_label, type="log" if log_scale else "linear", row=1, col=1)
    fig.update_yaxes(title_text=cumulative_label, row=2, col=1)
    fig.update_xaxes(title_text="Months from first production", row=2, col=1)
    return fig


def interactive_forecast(case, *, log_scale, span):
    """Use the existing forecast arrays and calibrated bands, without refitting."""
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.09,
                        row_heights=[.58, .42])
    actual_days = case.history_days
    actual_rate = case.history_rate
    actual_cum = np.cumsum(case.history_volume) / 1000
    for row, y in ((1, actual_rate), (2, actual_cum)):
        _trace(fig, actual_days, y, "Actuals", "#2563eb", row, dots=True,
               legend=row == 1, log=log_scale and row == 1)
    d, q = case.forecast_days, case.forecast_rate
    fit = d <= case.fit_window
    _trace(fig, d[fit], q[fit], "Model fit", "#64748b", 1, log=log_scale)
    band = tied_band(case)
    if band is not None:
        for row in (1, 2):
            for name in ("p90", "p10", "p50"):
                c = band[name]
                y = c.rate if row == 1 else c.cumulative / 1000
                _trace(fig, c.days, y, name.upper(), "#197167" if name == "p50" else "#84b8b0",
                       row, legend=row == 1, log=log_scale and row == 1,
                       fill="tonexty" if name == "p10" else None)
    else:
        for row, y in ((1, q), (2, _cumulative(d, q) / 1000)):
            _trace(fig, d[~fit], y[~fit], "Forecast", "#197167", row,
                   legend=row == 1, log=log_scale and row == 1)
    if case.arps.ok:
        ad, aq = case.arps.days, case.arps.rate
        after = ad >= case.fit_window
        for row, y in ((1, aq), (2, _cumulative(ad, aq) / 1000)):
            _trace(fig, ad[after], y[after], "Modified Arps", "#b45309", row,
                   dash="dash", legend=row == 1, log=log_scale and row == 1)
    fig.add_vline(x=case.fit_window / MONTH_DAYS, line_dash="dot", line_color="#475569")
    xmax = _x_max_days(case, span) / MONTH_DAYS
    fig.update_xaxes(range=[0, xmax])
    _layout(fig, case.rate_label, f"Cumulative ({case.unit})", log_scale)
    _visible_y_range(fig, xmax, log_scale)
    return fig


def _visible_y_range(fig, xmax, log_scale):
    """Scale both axes to the selected range, not the full forecast tail."""
    for row in (1, 2):
        log = log_scale and row == 1
        values = []
        for trace in fig.data:
            if trace.yaxis != ("y" if row == 1 else "y2"):
                continue
            x = np.asarray(trace.x, dtype=float)
            y = np.asarray(trace.y, dtype=float)
            inside = (x >= 0) & (x <= xmax) & np.isfinite(y)
            if log:
                inside &= y > 0
            values.extend(y[inside])
            # Include the line's value at the visible right boundary.
            if trace.mode == "lines" and len(x) > 1:
                j = int(np.searchsorted(x, xmax, side="right"))
                if 0 < j < len(x) and x[j-1] < xmax < x[j] and np.isfinite(y[j-1:j+1]).all():
                    edge = np.interp(xmax, x[j-1:j+1], y[j-1:j+1])
                    if not log or edge > 0:
                        values.append(edge)
        if not values:
            continue
        if log:
            lo, hi = np.log10([min(values), max(values)])
            pad = max((hi-lo)*.06, .08)
            limits = [lo-pad, hi+pad]
        else:
            lo, hi = min(0., min(values)), max(values)
            limits = [lo, hi + max((hi-lo)*.06, 1e-6)]
        fig.update_yaxes(range=limits, autorange=False, row=row, col=1)


@dataclass(frozen=True)
class MatureForecast:
    history_days: np.ndarray
    history_rates: np.ndarray
    history_cumulative: np.ndarray
    forecast_days: np.ndarray
    forecast_rates: np.ndarray
    forecast_cumulative: np.ndarray
    produced: float
    remaining: float
    annual_decline: float
    n_points: int


def mature_forecast(parsed, rate_col, months, cutoff):
    """Screen a mature well with robust log-linear exponential decline.

    The observed volume is never refit. No early-life priors or uncertainty
    bands are transferred to this model. Reported rates are calendar-equivalent
    for monthly volumes, so the future curve assumes comparable uptime.
    """
    if not np.isfinite(cutoff) or cutoff <= 0 or months < 12:
        raise ValueError("Select a positive economic cutoff and at least 12 months.")
    latest = parsed.latest_reported_rates.get(rate_col)
    if latest is not None and (not np.isfinite(latest) or latest <= 0):
        raise ValueError("Latest reporting period is shut in or zero.")
    days, rates, volumes = _history(parsed.frame, rate_col)
    # Sparse daily observations still represent one producing day each.
    # Never infer a full month of volume from the gaps between daily rows.
    if parsed.cadence == "daily":
        volumes = np.maximum(rates, 0.)
    if len(days) < 6 or np.ptp(days) < 330:
        raise ValueError("Mature-well screening requires at least 12 months of history.")
    order = np.argsort(days)
    days, rates, volumes = days[order], rates[order], volumes[order]
    if not np.all(np.diff(days) > 0):
        raise ValueError("Resolve duplicate reporting periods before mature-well forecasting.")
    monthly = parsed.cadence == "monthly"
    if monthly:
        # Fit calendar-equivalent rates where volumes are known; avoid
        # projecting producing-day rates as uninterrupted calendar volume.
        dates = parsed.frame.loc[np.isfinite(parsed.frame["days"]) & np.isfinite(parsed.frame[rate_col]), "date"] if "date" in parsed.frame else None
        lengths = np.array([_month_length(d) or MONTH_DAYS for d in dates.to_numpy()[order]]) if dates is not None else np.full(len(days), MONTH_DAYS)
        rates = volumes / lengths
        origin = days[-1] + lengths[-1] / 2
    else:
        origin = days[-1] + .5
    if rates[-1] <= 0:
        raise ValueError("Latest reporting period is shut in or zero. Resolve well status before forecasting.")
    use = (days >= days[-1] - months * MONTH_DAYS) & (rates > 0)
    t, q = days[use], rates[use]
    if len(t) < 6 or np.ptp(t) < 150:
        raise ValueError("Selected period needs six positive observations spanning at least 150 days.")
    # Limit the regression to at most 180 deterministic samples for daily data.
    idx = np.linspace(0, len(t)-1, min(len(t), 180), dtype=int)
    slope, intercept, _, _ = theilslopes(np.log(q[idx]), t[idx] - origin)
    if not np.isfinite(slope) or slope >= -1e-9:
        raise ValueError("Recent rates are flat or increasing; no defensible exponential decline was identified.")
    q0 = float(np.exp(intercept))
    if not np.isfinite(q0) or q0 <= 0:
        raise ValueError("The fitted rate is invalid.")
    duration = min(30 * 365.25, max(0., np.log(q0 / cutoff) / -slope))
    future = np.linspace(0., duration, max(2, int(np.ceil(duration / 7)) + 1)) if duration else np.array([0.])
    future_rate = q0 * np.exp(slope * future)
    produced = float(np.sum(volumes))
    future_volume = q0 * np.expm1(slope * future) / slope
    return MatureForecast(days, rates, np.cumsum(volumes), origin + future,
                          future_rate, produced + future_volume, produced,
                          float(future_volume[-1]), float(-np.expm1(slope * 365.25)), len(t))


def mature_figure(case, rate_label, log_scale):
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=.09)
    for row, actual, forecast in ((1, case.history_rates, case.forecast_rates),
                                   (2, case.history_cumulative / 1000, case.forecast_cumulative / 1000)):
        _trace(fig, case.history_days, actual, "Actuals", "#2563eb", row,
               dots=True, legend=row == 1, log=log_scale and row == 1)
        _trace(fig, case.forecast_days, forecast, "Exponential screening forecast",
               "#197167", row, legend=row == 1, log=log_scale and row == 1)
    fig.add_vline(x=case.forecast_days[0] / MONTH_DAYS, line_dash="dot")
    return _layout(fig, rate_label, "Cumulative (thousands)", log_scale)
