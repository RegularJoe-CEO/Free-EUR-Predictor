"""Build a forecast view from EURPredictor.predict and the published scoreboard.

The decline math is not reimplemented. The app model is called through
``EURPredictor.predict``. The modified Arps baseline is the public fitter in
``backtest.models``, which is the curve the scoreboard compares against.
"""

from __future__ import annotations

from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from backtest.models import (
    APP_FORECAST_DAYS,
    fit_modified_arps,
    integrate_daily,
    modified_arps_rate,
)
from src.eur_predictor import EURPredictor
from ui.hindcast_band import (
    WINDOW_MONTHS,
    ErrorRow,
    FitCoverage,
    VolumeBand,
    error_row,
    fit_coverage,
    format_pct,
    format_volume,
    play_label,
    volume_band,
)
from ui.parse_production import ParseResult

INK = "#1f1c18"
MUTED = "#5e584e"
GRID = "#e4ddd0"
SPINE = "#cfc6b8"
FORECAST = "#1e3a4c"
BAND = "#1e3a4c"
ARPS = "#8c4a2f"
ACTUAL = "#3f3a34"
MONTH_DAYS = 365.25 / 12.0

SPAN_DAYS = {
    "36 months": 365.25 * 3,
    "10 years": 365.25 * 10,
    "Economic limit": None,
}


@dataclass
class ArpsResult:
    ok: bool
    reason: str
    qi: float | None
    di: float | None
    b: float | None
    eur_volume: float | None
    days: np.ndarray
    rate: np.ndarray
    matches_model: bool


@dataclass
class ForecastCase:
    ok: bool
    reason: str
    method: str
    rate_col: str
    is_oil: bool
    unit: str
    volume_name: str
    rate_label: str
    qi: float | None
    di: float | None
    b: float | None
    q1: float | None
    a: float | None
    m: float | None
    n_points: int
    economic_limit: float
    eur_volume: float | None
    eur_thousands: float | None
    first_year_decline: float | None
    life_days: float | None
    hit_time_cap: bool
    b_at_cap: bool
    history_days: np.ndarray
    history_rate: np.ndarray
    forecast_days: np.ndarray
    forecast_rate: np.ndarray
    play: str
    fit_window: int
    n_months: int
    short_history: bool
    band: VolumeBand | None
    context_36m: ErrorRow | None
    coverage: FitCoverage | None
    arps: ArpsResult
    export_csv: str


def compute_case(
    parsed: ParseResult,
    *,
    fit_window: int,
    play: str,
    rate_col: str,
    economic_limit: float,
) -> ForecastCase:
    frame = parsed.frame
    is_oil = rate_col == "rate_bblpd"
    unit = "MBO" if is_oil else "MMscf"
    volume_name = "bbl" if is_oil else "Mscf"
    rate_label = "Oil (bbl/d)" if is_oil else "Gas (Mscf/d)"
    history_days, history_rate = _history(frame, rate_col)
    empty_arps = ArpsResult(False, "", None, None, None, None, np.array([]), np.array([]), False)

    try:
        result = EURPredictor(economic_limit=economic_limit).predict(
            frame, early_days=float(fit_window), rate_col=rate_col, play=play
        )
    except Exception as exc:
        result = {"ok": False, "reason": str(exc), "method": "not_enough_data", "n_points": 0}

    fit_days, fit_rates = _fit_points(frame, rate_col, fit_window)
    arps = _arps_forecast(fit_days, fit_rates, economic_limit) if len(fit_days) else empty_arps

    if not result.get("ok"):
        return ForecastCase(
            ok=False,
            reason=str(result.get("reason") or "The forecast did not run."),
            method=str(result.get("method") or "not_enough_data"),
            rate_col=rate_col,
            is_oil=is_oil,
            unit=unit,
            volume_name=volume_name,
            rate_label=rate_label,
            qi=None,
            di=None,
            b=None,
            q1=None,
            a=None,
            m=None,
            n_points=int(result.get("n_points") or 0),
            economic_limit=float(economic_limit),
            eur_volume=None,
            eur_thousands=None,
            first_year_decline=None,
            life_days=None,
            hit_time_cap=False,
            b_at_cap=False,
            history_days=history_days,
            history_rate=history_rate,
            forecast_days=np.array([]),
            forecast_rate=np.array([]),
            play=play,
            fit_window=int(fit_window),
            n_months=parsed.n_months,
            short_history=parsed.n_months < WINDOW_MONTHS[int(fit_window)],
            band=None,
            context_36m=None,
            coverage=fit_coverage(int(fit_window), play),
            arps=arps,
            export_csv="",
        )

    qi = float(result["qi"])
    di = float(result["di"])
    b = float(result["b"])
    q1 = _optional_float(result.get("q1"))
    a_param = _optional_float(result.get("a"))
    m_param = _optional_float(result.get("m"))
    method = str(result.get("method") or "")
    forecast_days = np.asarray(result["days"], dtype=float)
    forecast_rate = np.asarray(result["rate"], dtype=float)
    eur_volume = float(result["eur_volume"])
    eur_thousands = float(result["eur_thousands"])
    first_year = _first_year_decline(forecast_days, forecast_rate)
    life_days = float(forecast_days[-1]) if len(forecast_days) else None
    hit_time_cap = bool(
        life_days is not None
        and life_days >= EURPredictor.forecast_days - 1
        and len(forecast_rate)
        and forecast_rate[-1] > economic_limit * 1.001
    )
    # qi/di/b are q1/a/m on a Duong fit. The b cap is a hyperbolic limit.
    b_at_cap = method != "modified_duong" and b >= EURPredictor.b_max - 1e-3
    if method == "modified_hyperbolic" and arps.ok and arps.qi is not None:
        arps.matches_model = bool(
            np.allclose([qi, di, b], [arps.qi, arps.di, arps.b], rtol=1e-4, atol=1e-5)
        )

    band = None
    context = None
    if is_oil:
        row = error_row(play, int(fit_window), "eur")
        if row is not None and np.isfinite(row.p10_pct) and np.isfinite(row.p90_pct):
            band = volume_band(eur_thousands, row)
        context = error_row(play, int(fit_window), "36m")

    case = ForecastCase(
        ok=True,
        reason=str(result.get("reason") or ""),
        method=method,
        rate_col=rate_col,
        is_oil=is_oil,
        unit=unit,
        volume_name=volume_name,
        rate_label=rate_label,
        qi=qi,
        di=di,
        b=b,
        q1=q1,
        a=a_param,
        m=m_param,
        n_points=int(result["n_points"]),
        economic_limit=float(result.get("economic_limit", economic_limit)),
        eur_volume=eur_volume,
        eur_thousands=eur_thousands,
        first_year_decline=first_year,
        life_days=life_days,
        hit_time_cap=hit_time_cap,
        b_at_cap=b_at_cap,
        history_days=history_days,
        history_rate=history_rate,
        forecast_days=forecast_days,
        forecast_rate=forecast_rate,
        play=play,
        fit_window=int(fit_window),
        n_months=parsed.n_months,
        short_history=parsed.n_months < WINDOW_MONTHS[int(fit_window)],
        band=band,
        context_36m=context,
        coverage=fit_coverage(int(fit_window), play),
        arps=arps,
        export_csv="",
    )
    case.export_csv = forecast_csv(case)
    return case


def _optional_float(value) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(number):
        return None
    return number


def _first_year_decline(days: np.ndarray, rate: np.ndarray) -> float | None:
    """1 - q(365)/q(1) on the forecast ``predict`` returned, not on an Arps curve."""
    if len(days) < 2 or float(days[-1]) < 365.0:
        return None
    q_start = float(np.interp(1.0, days, rate))
    q_year = float(np.interp(365.0, days, rate))
    if not np.isfinite(q_start) or q_start <= 0 or not np.isfinite(q_year):
        return None
    return 1.0 - q_year / q_start


def _history(frame: pd.DataFrame, rate_col: str) -> tuple[np.ndarray, np.ndarray]:
    days = pd.to_numeric(frame["days"], errors="coerce").to_numpy(dtype=float)
    rate = pd.to_numeric(frame[rate_col], errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(days) & np.isfinite(rate)
    return days[mask], rate[mask]


def _fit_points(frame: pd.DataFrame, rate_col: str, fit_window: int) -> tuple[np.ndarray, np.ndarray]:
    """Same window ``EURPredictor.predict`` documents: days in (0, early_days], rate > 0."""
    days = pd.to_numeric(frame["days"], errors="coerce").to_numpy(dtype=float)
    rate = pd.to_numeric(frame[rate_col], errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(days) & np.isfinite(rate) & (rate > 0) & (days > 0) & (days <= float(fit_window))
    days, rate = days[mask], rate[mask]
    order = np.argsort(days, kind="mergesort")
    return days[order], rate[order]


def _arps_forecast(days: np.ndarray, rates: np.ndarray, economic_limit: float) -> ArpsResult:
    try:
        qi, di, b = (float(value) for value in fit_modified_arps(days, rates))
    except ValueError as exc:
        return ArpsResult(False, str(exc), None, None, None, None, np.array([]), np.array([]), False)
    try:
        volume = integrate_daily(
            lambda t, qi=qi, di=di, b=b: modified_arps_rate(t, qi, di, b),
            APP_FORECAST_DAYS,
            q_limit=economic_limit,
            max_day=APP_FORECAST_DAYS,
        )
    except ValueError as exc:
        return ArpsResult(False, str(exc), qi, di, b, None, np.array([]), np.array([]), False)
    timeline = np.arange(1, APP_FORECAST_DAYS + 1, dtype=float)
    rate = np.asarray(modified_arps_rate(timeline, qi, di, b), dtype=float)
    above = np.flatnonzero(rate >= economic_limit)
    if len(above) == 0:
        timeline = timeline[:0]
        rate = rate[:0]
    else:
        last = int(above[-1]) + 1
        timeline = timeline[:last]
        rate = rate[:last]
    return ArpsResult(True, "", qi, di, b, float(volume), timeline, rate, False)


def forecast_csv(case: ForecastCase) -> str:
    if not case.ok or len(case.forecast_days) < 2:
        return ""
    days = case.forecast_days
    rate = case.forecast_rate
    cumulative = _cumulative(days, rate)
    columns = {
        "days": days.astype(int),
        "months": np.round(days / MONTH_DAYS, 3),
        "rate_p50": np.round(rate, 4),
        f"cumulative_{case.volume_name}_p50": np.round(cumulative, 2),
        f"cumulative_{case.unit.lower()}_p50": np.round(cumulative / 1000.0, 4),
    }
    if case.band is not None and case.band.p10_scale is not None:
        columns["rate_p10"] = np.round(rate * case.band.p10_scale, 4)
        columns[f"cumulative_{case.volume_name}_p10"] = np.round(cumulative * case.band.p10_scale, 2)
    if case.band is not None and case.band.p90_scale is not None:
        columns["rate_p90"] = np.round(rate * case.band.p90_scale, 4)
        columns[f"cumulative_{case.volume_name}_p90"] = np.round(cumulative * case.band.p90_scale, 2)
    if case.arps.ok and len(case.arps.days):
        arps_rate = np.interp(days, case.arps.days, case.arps.rate, left=np.nan, right=np.nan)
        columns["rate_modified_arps"] = np.round(arps_rate, 4)
    return pd.DataFrame(columns).to_csv(index=False)


def _cumulative(days: np.ndarray, rate: np.ndarray) -> np.ndarray:
    if len(days) < 2:
        return np.zeros(len(days))
    increment = np.diff(days) * (rate[:-1] + rate[1:]) / 2.0
    return np.concatenate([[0.0], np.cumsum(increment)])


def _rate_unit(case: ForecastCase) -> str:
    return "bbl/d" if case.is_oil else "Mscf/d"


def parameter_text(case: ForecastCase) -> str:
    if not case.ok or case.qi is None or case.b is None or case.di is None:
        return ""
    if case.method == "blended" and case.q1 is not None and case.a is not None and case.m is not None:
        return (
            f"90-day blend. qi {case.qi:,.1f} {_rate_unit(case)}, "
            f"Di {case.di:.5f} /day, b {case.b:.3f}, plus Duong "
            f"q1 {case.q1:,.1f}, a {case.a:.3f}, m {case.m:.2f}. "
            f"{case.n_points} rates in the fit window.{_year_life(case)}"
        )
    if case.method == "modified_duong" and case.q1 is not None and case.a is not None and case.m is not None:
        year = ""
        if case.first_year_decline is not None and np.isfinite(case.first_year_decline):
            year = f" First-year decline {case.first_year_decline:.0%} on the forecast rate."
        life = _life_text(case)
        return (
            f"q1 {case.q1:,.1f} {_rate_unit(case)}, a {case.a:.3f}, "
            f"m {case.m:.2f} from the play prior. "
            f"{case.n_points} rates in the fit window.{year}{life}"
        )
    if case.b_at_cap:
        b_text = f"b {case.b:.3f} (at the {EURPredictor.b_max:.1f} cap)"
    else:
        b_text = f"b {case.b:.3f}"
    return (
        f"qi {case.qi:,.1f} {_rate_unit(case)}, "
        f"Di {case.di:.5f} /day nominal, {b_text}. "
        f"{case.n_points} rates in the fit window.{_year_life(case)}"
    )


def _year_life(case: ForecastCase) -> str:
    year = ""
    if case.first_year_decline is not None and np.isfinite(case.first_year_decline):
        year = f" First-year decline {case.first_year_decline:.0%} on the forecast rate."
    return year + _life_text(case)


def _life_text(case: ForecastCase) -> str:
    if case.life_days is None:
        return ""
    years = case.life_days / 365.25
    if case.hit_time_cap:
        return (
            f" The integral hits the {EURPredictor.forecast_days / 365.25:.0f}-year cap "
            "still above the economic limit."
        )
    return f" The rate reaches {case.economic_limit:.0f} {_rate_unit(case)} at {years:.1f} years."


def arps_text(case: ForecastCase) -> str:
    if case.arps.ok and case.arps.qi is not None and case.arps.eur_volume is not None:
        eur = case.arps.eur_volume / 1000.0
        if case.arps.matches_model:
            return (
                f"Modified Arps matches this fit (same qi, Di, and b), "
                f"{format_volume(eur, case.unit)}."
            )
        if case.method == "modified_duong":
            note = " On a Duong fit these are not q1, a, and m."
        else:
            note = " It does not use the one-point prior."
        return (
            f"Modified Arps baseline: qi {case.arps.qi:,.1f}, Di {case.arps.di:.5f} /day, "
            f"b {case.arps.b:.3f}, {format_volume(eur, case.unit)}. "
            f"Same terminal decline and economic limit.{note}"
        )
    if case.n_points < 2:
        return "Modified Arps needs two positive rates, so it is not drawn. This window is the type-curve prior."
    if case.arps.reason:
        return f"Modified Arps did not fit: {case.arps.reason}"
    return "Modified Arps did not fit."


def band_summary(case: ForecastCase) -> str:
    if not case.is_oil:
        return (
            "The hindcast is oil. No P10/P90 band is drawn for gas, and the gas EUR is not a reserves category."
        )
    if case.band is None:
        return "No late-life EUR row was found in the scoreboard for this play and fit window."
    row = case.band.row
    label = f"{play_label(case.play)} {case.fit_window}-day"
    p50 = format_volume(case.band.p50, case.unit)
    median = format_volume(case.band.median_outcome, case.unit)
    parts = [
        f"P50 is the model EUR ({p50}), not shifted for bias. "
        f"On the {label} late-life EUR hindcast the median signed error is {format_pct(row.bias_pct, signed=True)}, "
        f"so the median outcome was {median}."
    ]
    if case.band.p10 is None:
        parts.append(
            f"The published P10 signed error is {format_pct(row.p10_pct, signed=True)}, "
            "which does not invert to a finite high case."
        )
    else:
        parts.append(
            f"P10 (high) {format_volume(case.band.p10, case.unit)} and "
            f"P90 (low) {format_volume(case.band.p90, case.unit)} invert the published "
            f"{format_pct(row.p10_pct, signed=True)} and {format_pct(row.p90_pct, signed=True)} "
            "signed errors: outcome = forecast / (1 + error / 100)."
        )
    parts.append("The shaded band is that multiple of the forecast rate. It is not a reserves category.")
    if case.band.p90 is not None and case.band.p90 > case.band.p50:
        parts.append(
            "Signed error on this row is still negative at the 90th percentile, so the low case sits above the model EUR."
        )
    return " ".join(parts)


def band_detail(case: ForecastCase) -> str:
    """Full derivation, including the 36-month row and fit coverage."""
    if case.band is None:
        return band_summary(case)
    row = case.band.row
    lines = [
        "Signed percent error in the scoreboard is (forecast - actual) / actual * 100. "
        "Positive means the forecast was high. P10 and P90 in that table are the 10th and 90th "
        "percentiles of the signed error, not the reserves P10 and P90.",
        "The chart labels follow the reserves names. The high case (P10) uses the 10th percentile "
        "of signed error, because that is where the forecast was low and the actual was high. "
        "The low case (P90) uses the 90th percentile. "
        "outcome = forecast / (1 + signed error / 100). "
        "A signed error of -100% has no finite inverse, and the app says the high side is not bounded.",
        (
            f"This band uses the current-app late-life EUR row for {play_label(row.play)}, "
            f"{row.fit_window} ({row.fit_months} months): "
            f"{row.n_scored} of {row.n_wells} leases scored, "
            f"median absolute error {format_pct(row.median_abs_pct)}, "
            f"signed P10 {format_pct(row.p10_pct, signed=True)}, "
            f"signed P90 {format_pct(row.p90_pct, signed=True)}, "
            f"bias {format_pct(row.bias_pct, signed=True)}."
        ),
        "The shaded band multiplies the whole forecast rate by P10 / P50 and P90 / P50, so the "
        "shaded cumulative matches those EUR outcomes. It is not an uncertainty on each day's rate.",
        "Late-life EUR in the hindcast is cumulative oil through the last reported month plus an "
        "exponential tail. It is not measured ultimate recovery. On a well still in transient flow "
        "the tail is capped, so the reference can sit below a real EUR. See BACKTEST.md.",
        "The scoreboard rows are 5-fold held out by well. This curve uses the shipped play prior, "
        "the one fit on the whole play for the interactive app. A scored well used a prior fit on the other folds.",
    ]
    if case.context_36m is not None and np.isfinite(case.context_36m.median_abs_pct):
        ctx = case.context_36m
        lines.append(
            f"On 36-month oil for the same play and window, median absolute error is "
            f"{format_pct(ctx.median_abs_pct)}, signed P10 {format_pct(ctx.p10_pct, signed=True)}, "
            f"signed P90 {format_pct(ctx.p90_pct, signed=True)}, "
            f"bias {format_pct(ctx.bias_pct, signed=True)}. That row is measured oil, and it is not the band drawn here."
        )
    if case.coverage is not None and np.isfinite(case.coverage.median_m):
        lines.append(
            f"Fit coverage, {case.coverage.sample} sample, {case.fit_window} days: "
            f"{case.coverage.n_prior} of {case.coverage.n_wells} wells used the type-curve prior. "
            f"Median m or b on that row is {case.coverage.median_m:.2f}."
        )
    return "\n\n".join(lines)


def short_history_text(case: ForecastCase) -> str | None:
    if not case.short_history:
        return None
    needed = WINDOW_MONTHS[case.fit_window]
    return (
        f"This file covers about {case.n_months} months. The {case.fit_window}-day hindcast row was fit on "
        f"{needed} months of production, so the error band is wider than the history you supplied."
    )


def make_figure(case: ForecastCase, *, log_scale: bool, span: str) -> Figure:
    fig, ax = plt.subplots(figsize=(10.2, 4.7), dpi=120)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    draw_forecast(ax, case, log_scale=log_scale, span=span)
    fig.tight_layout()
    return fig


def draw_forecast(ax, case: ForecastCase, *, log_scale: bool, span: str) -> None:
    x_max = SPAN_DAYS.get(span)
    if x_max is None:
        candidates = [case.history_days.max() if len(case.history_days) else 0.0]
        if len(case.forecast_days):
            candidates.append(case.forecast_days.max())
        x_max = max(candidates) if candidates else MONTH_DAYS
    x_max = max(float(x_max), MONTH_DAYS)

    def months(days: np.ndarray) -> np.ndarray:
        return np.asarray(days, dtype=float) / MONTH_DAYS

    high = None
    low = None
    if case.band is not None and len(case.forecast_days):
        if case.band.p10_scale is not None:
            high = case.forecast_rate * case.band.p10_scale
        if case.band.p90_scale is not None:
            low = case.forecast_rate * case.band.p90_scale

    plotted_rates = []
    if len(case.forecast_days):
        inside = case.forecast_days <= x_max
        x_forecast = months(case.forecast_days[inside])
        y_forecast = case.forecast_rate[inside]
        if len(x_forecast):
            if low is not None and high is not None:
                ax.fill_between(
                    x_forecast,
                    low[inside],
                    high[inside],
                    color=BAND,
                    alpha=0.14,
                    linewidth=0,
                    label="P10 to P90",
                    zorder=1,
                )
                plotted_rates.extend([low[inside], high[inside], y_forecast])
            elif low is not None:
                ax.plot(x_forecast, low[inside], color=BAND, lw=1.0, ls=(0, (2, 2)), label="P90 low", zorder=2)
                plotted_rates.extend([low[inside], y_forecast])
            elif high is not None:
                ax.plot(x_forecast, high[inside], color=BAND, lw=1.0, ls=(0, (2, 2)), label="P10 high", zorder=2)
                plotted_rates.extend([high[inside], y_forecast])
            else:
                plotted_rates.append(y_forecast)
            ax.plot(x_forecast, y_forecast, color=FORECAST, lw=1.9, label="P50 forecast", zorder=3)

    if case.arps.ok and len(case.arps.days):
        inside = case.arps.days <= x_max
        if inside.any():
            label = "Modified Arps (same fit)" if case.arps.matches_model else "Modified Arps"
            ax.plot(
                months(case.arps.days[inside]),
                case.arps.rate[inside],
                color=ARPS,
                lw=1.25,
                ls=(0, (5, 2.5)),
                label=label,
                zorder=2,
            )

    if len(case.history_days):
        show = case.history_days <= x_max
        hist_x = case.history_days[show]
        hist_y = case.history_rate[show]
        if log_scale:
            positive = hist_y > 0
            hist_x = hist_x[positive]
            hist_y = hist_y[positive]
        if len(hist_x):
            size = 28 if len(hist_x) <= 24 else 16
            ax.scatter(
                months(hist_x),
                hist_y,
                s=size,
                c=ACTUAL,
                edgecolors="white",
                linewidths=0.4,
                label="Actuals",
                zorder=4,
            )
            plotted_rates.append(hist_y)

    window_months = case.fit_window / MONTH_DAYS
    if 0 < window_months <= (x_max / MONTH_DAYS):
        ax.axvline(window_months, color="#8a8378", lw=0.8, ls=(0, (2, 2)), zorder=1)
        ax.annotate(
            "Fit window",
            xy=(window_months, 1.0),
            xycoords=("data", "axes fraction"),
            xytext=(4, -2),
            textcoords="offset points",
            ha="left",
            va="top",
            fontsize=7.5,
            color="#5e584e",
            annotation_clip=False,
        )

    ax.set_xlim(0, x_max / MONTH_DAYS)
    ax.set_xlabel("Months since first production", color=INK, fontsize=9)
    ax.set_ylabel(case.rate_label, color=INK, fontsize=9)
    _style_axis(ax, log_scale=log_scale, plotted_rates=plotted_rates, economic_limit=case.economic_limit)
    legend = ax.legend(frameon=True, fontsize=8, loc="upper right")
    legend.get_frame().set_edgecolor(SPINE)
    legend.get_frame().set_linewidth(0.6)
    legend.get_frame().set_facecolor("white")


def _style_axis(ax, *, log_scale: bool, plotted_rates: list, economic_limit: float) -> None:
    ax.grid(True, which="major", axis="both", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    if log_scale:
        ax.set_yscale("log")
        ax.grid(True, which="minor", axis="y", color="#efeae1", linewidth=0.4)
    finite = []
    for series in plotted_rates:
        values = np.asarray(series, dtype=float)
        values = values[np.isfinite(values) & (values > 0 if log_scale else np.ones(len(values), dtype=bool))]
        if len(values):
            finite.append(values)
    if finite:
        stacked = np.concatenate(finite)
        if log_scale:
            floor = max(float(np.min(stacked)) * 0.7, 1.0)
            ceiling = float(np.max(stacked)) * 1.35
            if ceiling <= floor:
                ceiling = floor * 10
            ax.set_ylim(floor, ceiling)
        else:
            ax.set_ylim(0, max(float(np.max(stacked)) * 1.08, economic_limit * 1.2))
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color(SPINE)
    ax.spines["bottom"].set_color(SPINE)
    ax.tick_params(colors=MUTED, labelsize=8)


def make_pdf(case: ForecastCase, source_name: str) -> bytes:
    """One-page summary. The chart is 36 months on a log rate scale."""
    import io
    import textwrap
    from datetime import date

    fig = plt.figure(figsize=(8.5, 11), dpi=120)
    fig.patch.set_facecolor("white")
    fig.text(0.07, 0.955, "Early-life oil EUR" if case.is_oil else "Early-life gas EUR", fontsize=16, color=INK, fontname="DejaVu Sans")
    fig.text(
        0.07,
        0.932,
        f"{source_name}  |  {play_label(case.play)} analogue  |  {case.fit_window}-day fit  |  {date.today().isoformat()}",
        fontsize=8,
        color=MUTED,
        fontname="DejaVu Sans",
    )
    if case.ok and case.eur_thousands is not None:
        if case.is_oil and case.band is not None:
            trio = (
                f"P90  {format_volume(case.band.p90, case.unit)}      "
                f"P50  {format_volume(case.band.p50, case.unit)}      "
                f"P10  {format_volume(case.band.p10, case.unit)}"
            )
        else:
            trio = f"EUR  {format_volume(case.eur_thousands, case.unit)}"
        fig.text(0.07, 0.90, trio, fontsize=11, color=INK, fontname="DejaVu Sans")
    y_head = 0.878
    for paragraph, color in ((parameter_text(case), INK), (arps_text(case), MUTED)):
        for line in textwrap.wrap(paragraph, width=110)[:2]:
            fig.text(0.07, y_head, line, fontsize=8, color=color, fontname="DejaVu Sans")
            y_head -= 0.014

    ax = fig.add_axes((0.10, 0.50, 0.84, 0.26))
    draw_forecast(ax, case, log_scale=True, span="36 months")

    paragraphs = [band_summary(case)]
    if case.method == "type_curve_prior":
        paragraphs.append(case.reason)
    if case.method == "blended":
        paragraphs.append(
            "90-day Bone Spring blend of modified Duong and modified hyperbolic, "
            "then the same 6% terminal decline and economic limit. "
            "qi, di, and b are the hyperbolic fit. q1, a, and m are the Duong fit. "
            "Not a reserves category. Hindcast writeup: BACKTEST.md."
        )
    elif case.method == "modified_duong":
        paragraphs.append(
            "Modified Duong. m is the play prior, not a fit on this well. "
            f"The curve switches to exponential at a {EURPredictor.dmin_effective_annual:.0%} "
            "effective annual decline and stops at "
            f"{case.economic_limit:.0f} or {EURPredictor.forecast_days / 365.25:.0f} years. "
            "qi, di, and b in the model dict are q1, a, and m. "
            "Not a reserves category. Hindcast writeup: BACKTEST.md."
        )
    else:
        paragraphs.append(
            "Modified hyperbolic: b between "
            f"{EURPredictor.b_min:.2f} and {EURPredictor.b_max:.1f}, exponential once nominal decline "
            f"reaches a {EURPredictor.dmin_effective_annual:.0%} effective annual minimum, "
            f"stop at {case.economic_limit:.0f} or {EURPredictor.forecast_days / 365.25:.0f} years. "
            "Not a reserves category. Hindcast writeup: BACKTEST.md."
        )
    y = 0.42
    for paragraph in paragraphs:
        for line in textwrap.wrap(paragraph, width=108):
            if y < 0.06:
                break
            fig.text(0.07, y, line, fontsize=8, color=INK, fontname="DejaVu Sans")
            y -= 0.016
        y -= 0.008
    buffer = io.BytesIO()
    fig.savefig(buffer, format="pdf")
    plt.close(fig)
    return buffer.getvalue()
