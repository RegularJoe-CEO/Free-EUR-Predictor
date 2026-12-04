"""Build a forecast view from EURPredictor.predict and the published scoreboard.

The decline math is not reimplemented. The app model is called through
``EURPredictor.predict``. The modified Arps baseline is the public fitter in
``backtest.models``, which is the curve the scoreboard compares against.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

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
    FitCoverage,
    VolumeBand,
    display_band,
    fit_coverage,
    format_edge,
    format_number,
    format_pct,
    format_volume,
    play_label,
    scored_plays,
)
from ui.parse_production import ParseResult

INK = "#1f1c18"
MUTED = "#5e584e"
GRID = "#e4ddd0"
SPINE = "#cfc6b8"
FORECAST = "#1e3a4c"
BAND = "#1e3a4c"
FIT = "#3d6b82"
ARPS = "#8c4a2f"
ACTUAL = "#3f3a34"
MONTH_DAYS = 365.25 / 12.0
# Scoreboard correction is applied only after the fit window, and it ramps in
# over 12 months. At the end of the fit the multiplier is 1, so the rate is
# the model rate. K is solved so the integral to the economic limit is the
# displayed EUR.
RAMP_DAYS = 12.0 * MONTH_DAYS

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
    history_volume: np.ndarray
    forecast_days: np.ndarray
    forecast_rate: np.ndarray
    play: str
    fit_window: int
    n_months: int
    short_history: bool
    band: VolumeBand | None
    coverage: FitCoverage | None
    arps: ArpsResult
    export_csv: str

    history_dates: np.ndarray | None = None
    blend_weight: float | None = None


def stream_name(rate_col: str) -> str:
    if rate_col == "rate_bblpd":
        return "oil"
    if rate_col == "rate_bwpd":
        return "water"
    return "gas"


def _stream_units(rate_col: str) -> tuple[bool, str, str, str]:
    if rate_col == "rate_bblpd":
        return True, "MBO", "bbl", "Oil rate (BOPD)"
    if rate_col == "rate_bwpd":
        return False, "Mbbl", "bbl", "Water rate (BWPD)"
    return False, "MMscf", "Mscf", "Gas rate (Mscf/d)"


def _priors_for(stream: str, play: str, priors):
    """Oil keeps the shipped oil prior. Gas and water use their own file when the play was scored."""
    if stream == "oil":
        return priors, True
    if priors is not None:
        return priors, "eur_ratio" in priors
    from src.eur_predictor import DEFAULT_PRIOR

    path = Path(__file__).resolve().parents[1] / "src" / f"play_priors_{stream}.json"
    if path.exists() and play in scored_plays(stream):
        table = json.loads(path.read_text())
        prior = table.get(play)
        if isinstance(prior, dict):
            return prior, "eur_ratio" in prior
    return dict(DEFAULT_PRIOR), False


def compute_case(
    parsed: ParseResult,
    *,
    fit_window: int,
    play: str,
    rate_col: str,
    economic_limit: float,
    priors=None,
) -> ForecastCase:
    frame = parsed.frame
    stream = stream_name(rate_col)
    is_oil, unit, volume_name, rate_label = _stream_units(rate_col)
    history_days, history_rate, history_volume = _history(frame, rate_col)
    empty_arps = ArpsResult(False, "", None, None, None, None, np.array([]), np.array([]), False)
    stream_priors, use_ratio = _priors_for(stream, play, priors)

    try:
        result = EURPredictor(economic_limit=economic_limit).predict(
            frame, early_days=float(fit_window), rate_col=rate_col, play=play,
            priors=stream_priors, use_eur_ratio=use_ratio, stream=stream,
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
            history_volume=history_volume,
            forecast_days=np.array([]),
            forecast_rate=np.array([]),
            play=play,
            fit_window=int(fit_window),
            n_months=parsed.n_months,
            short_history=parsed.n_months < WINDOW_MONTHS[int(fit_window)],
            band=None,
            coverage=fit_coverage(int(fit_window), play) if is_oil else None,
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
    b_at_cap = method not in ("modified_duong", "duong_blend", "flow_regime", "flow_blend") and b >= EURPredictor.b_max - 1e-3
    if method == "modified_hyperbolic" and arps.ok and arps.qi is not None:
        arps.matches_model = bool(
            np.allclose([qi, di, b], [arps.qi, arps.di, arps.b], rtol=1e-4, atol=1e-5)
        )

    band = None
    # The published row is the Duong current-app fit. A short hyperbolic
    # fallback is a different forecast, so its bias correction is not that row.
    fallback = "Duong did not fit" in str(result.get("reason") or "")
    if play in scored_plays(stream) and not fallback:
        band = display_band(eur_thousands, play, int(fit_window), stream=stream)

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
        history_volume=history_volume,
        forecast_days=forecast_days,
        forecast_rate=forecast_rate,
        play=play,
        fit_window=int(fit_window),
        n_months=parsed.n_months,
        short_history=parsed.n_months < WINDOW_MONTHS[int(fit_window)],
        band=band,
        coverage=fit_coverage(int(fit_window), play) if is_oil else None,
        arps=arps,
        export_csv="",
        blend_weight=_optional_float(result.get("blend_weight")),
    )
    case.history_dates = _history_dates(frame, rate_col)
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


def _history(frame: pd.DataFrame, rate_col: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Days, rate, and the volume each point represents.

    A reported monthly volume is kept as stored. A monthly rate with a date
    uses that calendar month's length. Daily points are one day of rate.
    A monthly point with neither a volume nor a date counts as one average
    month, not the gap to the next point, so a missing month does not inflate it.
    """
    days = pd.to_numeric(frame["days"], errors="coerce").to_numpy(dtype=float)
    rate = pd.to_numeric(frame[rate_col], errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(days) & np.isfinite(rate)
    days, rate = days[mask], rate[mask]
    month_col = {
        "rate_bblpd": "oil_bbl_month",
        "rate_bwpd": "water_bbl_month",
    }.get(rate_col, "gas_mcf_month")
    reported = None
    if month_col in frame.columns:
        reported = pd.to_numeric(frame[month_col], errors="coerce").to_numpy(dtype=float)[mask]
    dates = None
    if "date" in frame.columns:
        dates = pd.to_datetime(frame["date"], errors="coerce").to_numpy()[mask]
    if len(days) >= 2:
        gaps = np.diff(np.sort(days))
        typical = float(np.median(gaps[gaps > 0])) if np.any(gaps > 0) else 1.0
    else:
        typical = 1.0
    daily = typical <= 1.5
    volumes = np.empty(len(days), dtype=float)
    for index, point_rate in enumerate(rate):
        if reported is not None and np.isfinite(reported[index]):
            volumes[index] = max(float(reported[index]), 0.0)
            continue
        if daily:
            volumes[index] = max(float(point_rate), 0.0)
            continue
        length = _month_length(None if dates is None else dates[index])
        if length is None:
            length = 30.4375
        volumes[index] = max(float(point_rate), 0.0) * length
    return days, rate, volumes


def _history_dates(frame: pd.DataFrame, rate_col: str) -> np.ndarray | None:
    """Calendar stamps aligned with ``_history``, when the file has a date column."""
    if "date" not in frame.columns:
        return None
    days = pd.to_numeric(frame["days"], errors="coerce").to_numpy(dtype=float)
    rate = pd.to_numeric(frame[rate_col], errors="coerce").to_numpy(dtype=float)
    mask = np.isfinite(days) & np.isfinite(rate)
    parsed = pd.to_datetime(frame["date"], errors="coerce")
    if not parsed.notna().any():
        return None
    return parsed.to_numpy()[mask]


def _month_length(value) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        return None
    stamp = pd.Timestamp(value)
    if pd.isna(stamp):
        return None
    return float(stamp.days_in_month)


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


def displayed_eur(case: ForecastCase) -> dict[str, float | None]:
    """Model, P90, P50, P10, and Arps EUR in the same units the page metrics use.

    P90, P50, and P10 are ``case.band`` from ``display_band``. Arps is the
    modified-hyperbolic integral. Nothing here refits the well or rereads the scoreboard.
    """
    arps = None
    if case.arps.ok and case.arps.eur_volume is not None:
        arps = case.arps.eur_volume / 1000.0
    band = case.band
    return {
        "model": case.eur_thousands,
        "p90": None if band is None else band.p90,
        "p50": None if band is None else band.p50,
        "p10": None if band is None else band.p10,
        "arps": arps,
    }


def model_version() -> str:
    """Short git SHA of this checkout, or ``unknown`` when git is not available."""
    root = Path(__file__).resolve().parents[1]
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = done.stdout.strip()
    if sha and all(ch in "0123456789abcdef" for ch in sha):
        return sha
    return "unknown"


def forecast_csv(case: ForecastCase, well_name: str = "") -> str:
    """Monthly forecast. Header EUR is ``displayed_eur``, the figures on the page."""
    if not case.ok or len(case.forecast_days) < 2:
        return ""
    name = well_name.replace("\n", " ").replace("\r", " ")
    unit_key = {"rate_bblpd": "mbo", "rate_bwpd": "mbbl"}.get(case.rate_col, "mmscf")
    eur = displayed_eur(case)
    lines = [
        f"# well_name,{name}",
        f"# play,{play_label(case.play)}",
        f"# fit_window_days,{case.fit_window}",
        f"# eur_model_{unit_key},{_header_number(eur['model'])}",
    ]
    if case.band is not None:
        lines.append(f"# eur_p90_{unit_key},{_header_number(eur['p90'])}")
        lines.append(f"# eur_p50_{unit_key},{_header_number(eur['p50'])}")
        lines.append(f"# eur_p10_{unit_key},{_header_number(eur['p10'])}")
    lines.append(f"# arps_eur_{unit_key},{_header_number(eur['arps'])}")
    lines.append(f"# model_version,{model_version()}")
    body = _monthly_frame(case).to_csv(index=False, lineterminator="\n")
    return "\n".join(lines) + "\n" + body


def _header_number(value: float | None) -> str:
    if value is None or not np.isfinite(value):
        return ""
    return f"{float(value):.6f}"


def _monthly_frame(case: ForecastCase) -> pd.DataFrame:
    last = float(case.forecast_days[-1])
    if case.arps.ok and len(case.arps.days):
        last = max(last, float(case.arps.days[-1]))
    starts, ends, labels, exclusive = _export_bins(case, last)
    actual_rate, actual_cum = _monthly_actuals(case, starts, ends, exclusive=exclusive)
    volume = {"rate_bblpd": "bbl", "rate_bwpd": "bbl"}.get(case.rate_col, "mscf")
    columns: dict[str, object] = {
        "month": np.arange(1, len(ends) + 1),
        "date": labels,
    }
    if case.rate_col == "rate_bwpd":
        columns["actual_water_rate_bbl_d"] = np.round(actual_rate, 2)
        columns["actual_water_cum_bbl"] = np.round(actual_cum, 1)
    elif case.is_oil:
        columns["actual_oil_rate_bbl_d"] = np.round(actual_rate, 2)
        columns["actual_oil_cum_bbl"] = np.round(actual_cum, 1)
    else:
        columns["actual_gas_rate_mscfd"] = np.round(actual_rate, 2)
        columns["actual_gas_cum_mscf"] = np.round(actual_cum, 1)
    tied = tied_band(case)
    if tied is not None:
        for name in ("p90", "p50", "p10"):
            rate, cum = _sample_curve(tied[name].days, tied[name].cumulative, starts, ends)
            columns[f"rate_{name}"] = np.round(rate, 2)
            columns[f"cum_{name}_{volume}"] = np.round(cum, 1)
    else:
        rate, cum = _sample_curve(
            case.forecast_days,
            _cumulative(case.forecast_days, case.forecast_rate),
            starts,
            ends,
        )
        columns["rate_p50"] = np.round(rate, 2)
        columns[f"cum_p50_{volume}"] = np.round(cum, 1)
    if case.arps.ok and len(case.arps.days) >= 2:
        rate, cum = _sample_curve(
            case.arps.days,
            _cumulative(case.arps.days, case.arps.rate),
            starts,
            ends,
        )
        columns["rate_modified_arps"] = np.round(rate, 2)
        columns[f"cum_modified_arps_{volume}"] = np.round(cum, 1)
    return pd.DataFrame(columns)


def _export_bins(case: ForecastCase, last: float):
    """Month bins for the CSV. Dated files use calendar months. Undated files use equal months."""
    calendar = _calendar_bins(case, last)
    if calendar is not None:
        return calendar
    count = max(1, int(np.ceil((last / MONTH_DAYS) - 1e-9)))
    ends = np.arange(1, count + 1, dtype=float) * MONTH_DAYS
    ends[-1] = min(float(ends[-1]), last)
    starts = np.concatenate([[0.0], ends[:-1]])
    return starts, ends, [""] * count, False


def _calendar_bins(case: ForecastCase, last: float):
    """Inclusive starts and exclusive ends, in the same day numbers as the forecast."""
    if case.history_dates is None or len(case.history_dates) == 0:
        return None
    days = np.asarray(case.history_days, dtype=float)
    stamps = pd.to_datetime(np.asarray(case.history_dates), errors="coerce")
    if len(stamps) != len(days):
        return None
    valid = np.isfinite(days) & ~pd.isna(stamps)
    if not valid.any():
        return None
    day_vals = days[valid]
    stamp_vals = pd.DatetimeIndex(stamps[valid])
    if len(day_vals) >= 2:
        gaps = np.diff(np.sort(day_vals))
        positive = gaps[gaps > 0]
        typical = float(np.median(positive)) if len(positive) else 1.0
    else:
        typical = 1.0
    daily = typical <= 1.5
    if daily:
        index = int(np.argmin(day_vals))
        origin_day = float(day_vals[index])
        origin = pd.Timestamp(stamp_vals[index]).normalize()

        def day_of(stamp: pd.Timestamp) -> float:
            return origin_day + float((stamp.normalize() - origin).days)

        first_month = pd.Timestamp(origin.year, origin.month, 1)
        last_date = origin + pd.Timedelta(days=float(last) - origin_day)
    else:
        earliest = pd.Timestamp(stamp_vals.min())
        first_month = pd.Timestamp(earliest.year, earliest.month, 1)

        def day_of(stamp: pd.Timestamp) -> float:
            return float((stamp.normalize() - first_month).days)

        last_date = first_month + pd.Timedelta(days=float(last))
    last_month = pd.Timestamp(last_date.year, last_date.month, 1)
    starts: list[float] = []
    ends: list[float] = []
    labels: list[str] = []
    cursor = first_month
    for _ in range(480):
        if cursor > last_month:
            break
        nxt = pd.Timestamp(cursor + pd.DateOffset(months=1))
        starts.append(day_of(cursor))
        ends.append(day_of(nxt))
        labels.append(f"{cursor.year:04d}-{cursor.month:02d}")
        cursor = nxt
    if not starts:
        return None
    return np.asarray(starts, dtype=float), np.asarray(ends, dtype=float), labels, True


def _monthly_actuals(case: ForecastCase, starts: np.ndarray, ends: np.ndarray, *, exclusive: bool):
    """Mean rate, and cumulative volume, using the same history volume as the chart."""
    days = np.asarray(case.history_days, dtype=float)
    rate = np.asarray(case.history_rate, dtype=float)
    volume = np.asarray(case.history_volume, dtype=float)
    rates = np.full(len(ends), np.nan)
    cums = np.full(len(ends), np.nan)
    if len(days) == 0:
        return rates, cums
    order = np.argsort(days, kind="mergesort")
    days, rate, volume = days[order], rate[order], volume[order]
    running = np.cumsum(volume)
    last = float(days[-1])
    for i, (start, end) in enumerate(zip(starts, ends)):
        start = float(start)
        end = float(end)
        if start >= last:
            break
        if exclusive:
            known = days < end - 1e-6
            inside = known & (days >= start - 1e-6)
        else:
            known = days <= end + 1e-6
            inside = known & (days > start)
        if not known.any():
            continue
        if inside.any():
            rates[i] = float(np.mean(rate[inside]))
        cums[i] = float(running[known][-1])
    return rates, cums


def _sample_curve(days: np.ndarray, cumulative: np.ndarray, starts: np.ndarray, ends: np.ndarray):
    """Monthly average rate and end-of-month cumulative on a curve the chart already drew."""
    days = np.asarray(days, dtype=float)
    cumulative = np.asarray(cumulative, dtype=float)
    rates = np.full(len(ends), np.nan)
    cums = np.full(len(ends), np.nan)
    if len(days) < 2:
        return rates, cums
    first = float(days[0])
    last = float(days[-1])
    final = float(cumulative[-1])
    for i, (start, end) in enumerate(zip(starts, ends)):
        start = float(start)
        end = float(end)
        if end + 1e-9 < first:
            continue
        right = min(end, last)
        left = min(max(start, first), right)
        c_right = final if end >= last else float(np.interp(right, days, cumulative))
        c_left = float(cumulative[0]) if left <= first else float(np.interp(left, days, cumulative))
        if right > left and start < last:
            rates[i] = (c_right - c_left) / (right - left)
        cums[i] = c_right
    return rates, cums


def _cumulative(days: np.ndarray, rate: np.ndarray) -> np.ndarray:
    if len(days) < 2:
        return np.zeros(len(days))
    increment = np.diff(days) * (rate[:-1] + rate[1:]) / 2.0
    return np.concatenate([[0.0], np.cumsum(increment)])


def _rate_unit(case: ForecastCase) -> str:
    if case.rate_col == "rate_bwpd":
        return "bbl/d"
    return "BOPD" if case.is_oil else "Mscf/d"


def parameter_text(case: ForecastCase) -> str:
    if not case.ok or case.qi is None or case.b is None or case.di is None:
        return ""
    if case.method == "flow_regime":
        return (
            f"Linear flow. q1 {case.qi:,.1f} {_rate_unit(case)}, "
            f"exponent n {case.b:.2f}. "
            f"The play prior switches to boundary-dominated flow after that. "
            f"{case.n_points} rates in the fit window.{_year_life(case)}"
        )
    if case.method == "flow_blend":
        share = ""
        if case.blend_weight is not None:
            share = f" Flow-regime share {case.blend_weight:.0%}."
        return (
            f"Current fit blended with linear-then-boundary flow.{share} "
            f"{case.n_points} rates in the fit window.{_year_life(case)}"
        )
    if case.method == "anchor_blend":
        share = ""
        if case.blend_weight is not None:
            share = f" Anchor share {case.blend_weight:.0%}."
        if case.b_at_cap:
            b_text = f"b {case.b:.3f} (at the {EURPredictor.b_max:.1f} cap)"
        else:
            b_text = f"b {case.b:.3f}"
        return (
            f"60-day blend. qi {case.qi:,.1f} {_rate_unit(case)}, "
            f"Di {case.di:.5f} /day, {b_text}.{share} "
            f"The rest is the 30-day anchored type curve on the first rate. "
            f"{case.n_points} rates in the fit window.{_year_life(case)}"
        )
    if case.method == "duong_blend" and case.q1 is not None and case.a is not None and case.m is not None:
        share = ""
        if case.blend_weight is not None:
            share = f" Unconstrained share {case.blend_weight:.0%}."
        return (
            f"q1 {case.q1:,.1f} {_rate_unit(case)}, a {case.a:.3f}, "
            f"m {case.m:.2f} from the play prior.{share} "
            f"The rest is an unconstrained Duong fit on this window. "
            f"{case.n_points} rates in the fit window.{_year_life(case)}"
        )
    if case.method == "blended" and case.q1 is not None and case.a is not None and case.m is not None:
        return (
            f"90-day blend. qi {case.qi:,.1f} {_rate_unit(case)}, "
            f"Di {case.di:.5f} /day, b {case.b:.3f}, plus Duong "
            f"q1 {case.q1:,.1f}, a {case.a:.3f}, m {case.m:.2f}. "
            f"{case.n_points} rates in the fit window.{_year_life(case)}"
        )
    if case.method == "modified_duong" and case.q1 is not None and case.a is not None and case.m is not None:
        life = _life_text(case)
        return (
            f"q1 {case.q1:,.1f} {_rate_unit(case)}, a {case.a:.3f}, "
            f"m {case.m:.2f} from the play prior. "
            f"{case.n_points} rates in the fit window.{_decline_sentence(case)}{life}"
        )
    if case.b_at_cap:
        b_text = f"b {case.b:.3f} (at the {EURPredictor.b_max:.1f} cap)"
    else:
        b_text = f"b {case.b:.3f}"
    note = ""
    if "Duong did not fit" in (case.reason or ""):
        note = "Duong did not fit this short decline. "
    return (
        f"{note}qi {case.qi:,.1f} {_rate_unit(case)}, "
        f"Di {case.di:.5f} /day nominal, {b_text}. "
        f"{case.n_points} rates in the fit window.{_year_life(case)}"
    )


def _decline_sentence(case: ForecastCase) -> str:
    """First-year decline, only when it is a real 0% to 100% drop.

    A fit that runs past the data can make q(365)/q(1) enormous. That is not
    a decline, and the caption leaves it out.
    """
    value = case.first_year_decline
    if value is None:
        return ""
    try:
        decline = float(value)
    except (TypeError, ValueError):
        return ""
    if not np.isfinite(decline) or decline < 0.0 or decline > 1.0:
        return ""
    return f" First-year decline {decline:.0%} on the forecast rate."


def _year_life(case: ForecastCase) -> str:
    return _decline_sentence(case) + _life_text(case)


def _life_text(case: ForecastCase) -> str:
    if case.life_days is None:
        return ""
    if "36-month forecast times" in case.reason:
        noun = {"rate_bblpd": "oil", "rate_bwpd": "water"}.get(case.rate_col, "gas")
        return (
            " EUR is the 36-month forecast times the play ratio of late-life EUR "
            f"to actual 36-month {noun}. The tail after month 36 starts at that rate "
            "and is extended so the integral matches the EUR."
        )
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
    if case.band is None and "Duong did not fit" in (case.reason or ""):
        return (
            "P50 and the error band are withheld. This forecast is the modified "
            "hyperbolic, and the scoreboard row is the Duong fit."
        )
    if case.band is None and not case.is_oil:
        return (
            f"No held-out {stream_name(case.rate_col)} row for this play. "
            "The EUR is the model integral, not a reserves category."
        )
    if case.band is None:
        return "No scoreboard row was found for this play and fit window."
    row = case.band.row
    label = f"{play_label(case.play)} {case.fit_window}-day {case.band.target_label}"
    parts = [
        f"P50 is the bias-corrected median on {label}: "
        f"model EUR / (1 + {format_pct(row.bias_pct, signed=True)} / 100). "
        f"Model EUR is {format_volume(case.eur_thousands, case.unit)}."
    ]
    if case.band.p10_capped or case.band.p90_capped:
        parts.append(
            f"A hindcast tail wider than {5:g} times P50 is shown as above or below that cap."
        )
    parts.append("P90 and P10 invert the signed-error percentiles on that same row.")
    return " ".join(parts)


def short_history_text(case: ForecastCase) -> str | None:
    if not case.short_history or case.band is None:
        return None
    needed = WINDOW_MONTHS[case.fit_window]
    return (
        f"This file covers about {case.n_months} months. The {case.fit_window}-day hindcast row was fit on "
        f"{needed} months of production, so the error band is wider than the history you supplied."
    )


def scoreboard_line(case: ForecastCase) -> str:
    """Play, window, well count, and median error for the row behind the band."""
    if case.band is None and "Duong did not fit" in (case.reason or ""):
        return (
            f"{play_label(case.play)} | {case.fit_window}-day window | "
            "error band withheld. The scoreboard row is the Duong fit, not this hyperbolic forecast."
        )
    if case.band is None and not case.is_oil:
        return f"No scoreboard row for this {stream_name(case.rate_col)} forecast."
    if case.band is None:
        return "No scoreboard row for this play and fit window."
    row = case.band.row
    if row.n_scored == row.n_wells:
        wells = f"{row.n_wells} wells"
    else:
        wells = f"{row.n_scored} of {row.n_wells} wells"
    return (
        f"{play_label(case.play)} | {case.fit_window}-day window | {wells} | "
        f"median absolute error {format_pct(row.median_abs_pct)} "
        f"(bias {format_pct(row.bias_pct, signed=True)}) on {case.band.target_label}"
    )


@dataclass(frozen=True)
class TiedCurve:
    """One displayed band curve, tied to the fit window."""

    days: np.ndarray
    rate: np.ndarray
    cumulative: np.ndarray
    eur: float
    k: float


def tied_band(case: ForecastCase) -> dict[str, TiedCurve] | None:
    """P90, P50, and P10 rates that meet the model at the end of the fit.

    Cumulative at that day is the oil already produced. Afterward the
    scoreboard factor ramps in over ``RAMP_DAYS``:

        multiplier = 1 + (K - 1) * (1 - exp(-(t - t_end) / RAMP_DAYS))

    K is solved so the integral to the economic limit equals the displayed EUR.
    """
    if case.band is None or len(case.forecast_days) < 2:
        return None
    t_end = float(case.fit_window)
    mask = case.forecast_days >= t_end - 1e-6
    days = np.asarray(case.forecast_days[mask], dtype=float)
    model = np.asarray(case.forecast_rate[mask], dtype=float)
    if len(days) < 2:
        return None
    if days[0] > t_end + 1e-6:
        q_end = float(np.interp(t_end, case.forecast_days, case.forecast_rate))
        days = np.concatenate([[t_end], days])
        model = np.concatenate([[q_end], model])
    actual = _actual_volume_at(case, t_end)
    weight = 1.0 - np.exp(-(days - days[0]) / RAMP_DAYS)
    model_integral = _integral(days, model)
    weight_integral = _integral(days, model * weight)
    curves: dict[str, TiedCurve] = {}
    for name, eur in (("p90", case.band.p90), ("p50", case.band.p50), ("p10", case.band.p10)):
        target = float(eur) * 1000.0
        if weight_integral > 1.0:
            k = 1.0 + (target - actual - model_integral) / weight_integral
        else:
            k = 1.0
        rate = model * (1.0 + (k - 1.0) * weight)
        cumulative = actual + _cumulative(days, rate)
        curves[name] = TiedCurve(days, rate, cumulative, float(eur), float(k))
    return curves


def _actual_volume_at(case: ForecastCase, t_end: float) -> float:
    """Produced volume, in the rate's volume units, at the end of the fit."""
    if len(case.history_days) == 0:
        return 0.0
    produced = np.cumsum(case.history_volume) if len(case.history_volume) else np.array([])
    eligible = np.flatnonzero(case.history_days <= t_end + 1e-6)
    if len(eligible) == 0:
        return 0.0
    last = eligible[int(np.argmax(case.history_days[eligible]))]
    return float(produced[last])


def _integral(days: np.ndarray, rate: np.ndarray) -> float:
    if len(days) < 2:
        return 0.0
    return float(np.sum(np.diff(days) * (rate[:-1] + rate[1:]) / 2.0))


def _forecast_rate_on(case: ForecastCase, day: float) -> float | None:
    """Rate on ``day`` only when that day sits inside the returned forecast.

    ``numpy.interp`` repeats the end value outside the series. A gas forecast
    can stop at the economic limit before the fit window, and that repeated
    rate is not a model rate on the missing day.
    """
    if len(case.forecast_days) < 2:
        return None
    days = np.asarray(case.forecast_days, dtype=float)
    if float(day) < float(days[0]) - 1e-6 or float(day) > float(days[-1]) + 1e-6:
        return None
    value = float(np.interp(float(day), days, case.forecast_rate))
    if not np.isfinite(value):
        return None
    return value


def endpoint_rates(case: ForecastCase) -> tuple[float | None, float | None]:
    """Model rate at the end of the fit, and the last measured rate in the window.

    The model number is the curve ``predict`` returned, read at the fit window.
    It is omitted when the forecast stops before that day. The scoreboard ramp
    is still 1 on a day the forecast does reach, so P50 starts on this rate.
    """
    model = _forecast_rate_on(case, float(case.fit_window))
    actual = None
    if len(case.history_days):
        days = np.asarray(case.history_days, dtype=float)
        eligible = np.flatnonzero(days <= float(case.fit_window) + 1e-6)
        if len(eligible):
            last = eligible[int(np.argmax(days[eligible]))]
            actual = float(case.history_rate[last])
            if not np.isfinite(actual):
                actual = None
    return model, actual


def _fmt_rate(value: float) -> str:
    return f"{value:,.0f}"


def chart_note(case: ForecastCase, span: str, log_scale: bool) -> str:
    """Say what the chart draws, including the fit rate against the last actual."""
    unit = _rate_unit(case)
    model, actual = endpoint_rates(case)
    covers = model is not None
    if case.rate_col == "rate_bwpd":
        cumulative = (
            "The lower panel is cumulative water (Mbbl). "
            "The forecast there starts from water already produced."
        )
    elif case.is_oil:
        cumulative = (
            "The lower panel is cumulative oil (MBO). "
            "The forecast there starts from oil already produced."
        )
    else:
        cumulative = (
            f"The lower panel is cumulative gas ({case.unit}). "
            "The forecast there starts from gas already produced."
        )
    if not covers:
        last = float(case.forecast_days[-1]) if len(case.forecast_days) else None
        if last is None:
            lead = "Points are the measured rates. This fit has no forecast rate to draw."
        else:
            lead = (
                "Points are the measured rates. "
                f"The model fit stops on day {last:.0f}, before the end of the fit window, "
                "so there is no model rate on that day."
            )
    elif case.band is None:
        lead = (
            "Points are the measured rates. The line through the fit window is the model fit. "
            "The forecast and the dashed modified Arps line start at the end of that window."
        )
    else:
        lead = (
            "Points are the measured rates. The line through the fit window is the model fit. "
            "P50 leaves the end of that window on the model rate, "
            "then the scoreboard correction ramps in over 12 months."
        )
    if model is not None and actual is not None:
        lead += (
            f" The fit at the end of the window is {_fmt_rate(model)} {unit},"
            f" and the last measured rate in the window is {_fmt_rate(actual)} {unit}."
        )
        if case.is_oil and case.play == "bone_spring" and int(case.fit_window) == 60:
            lead += (
                " When the second month is above the first, the 60-day Bone Spring forecast "
                "is the play type curve through that second rate. "
                "With the shipped prior that curve drops about 72.9% in its first year. "
                "A declining pair is re-anchored to the last observed rate through day 365, "
                "and those extra barrels are given back by day 730."
            )
        else:
            lead += " The curve is fit to the whole window, so it is not pinned to the last day."
    parts = [lead, cumulative]
    if log_scale:
        parts.append("Zero rates are omitted on the log scale.")
    if span != "Economic limit" and case.life_days is not None:
        parts.append(
            f"Charts show {span}. EUR is the integral out to {case.life_days / 365.25:.1f} years."
        )
    return " ".join(parts)


def make_figure(case: ForecastCase, *, log_scale: bool, span: str) -> Figure:
    fig, axes = plt.subplots(
        2,
        1,
        sharex=True,
        figsize=(10.8, 7.7),
        dpi=120,
        layout="constrained",
        gridspec_kw={"height_ratios": [1.4, 1.0]},
    )
    fig.patch.set_facecolor("white")
    for ax in axes:
        ax.set_facecolor("white")
    draw_forecast(axes[0], case, log_scale=log_scale, span=span, show_xlabel=False)
    draw_cumulative(axes[1], case, span=span)
    return fig


def draw_forecast(
    ax,
    case: ForecastCase,
    *,
    log_scale: bool,
    span: str,
    compact: bool = False,
    show_xlabel: bool = True,
) -> None:
    fonts = _fonts(compact)
    x_max = _x_max_days(case, span)
    # The model fit runs through the window so the end-of-fit gap is visible.
    # P50, the band, and Arps leave that window on the model rate. The
    # scoreboard scale ramps in after it.
    plotted = _plot_fit(ax, case, x_max, log_scale=log_scale)
    plotted.extend(_plot_band(ax, case, x_max, volume=False))
    plotted.extend(_plot_arps(ax, case, x_max, volume=False))
    plotted.extend(_plot_actuals(ax, case, x_max, log_scale=log_scale, volume=False))
    _mark_fit_window(ax, case, x_max, fonts["marker"])
    _finish_axis(
        ax,
        case,
        x_max,
        plotted,
        log_scale=log_scale,
        ylabel=case.rate_label,
        show_xlabel=show_xlabel,
        fonts=fonts,
        legend_loc="upper right",
        y_floor=case.economic_limit * 1.2,
    )


def draw_cumulative(ax, case: ForecastCase, *, span: str, compact: bool = False) -> None:
    fonts = _fonts(compact)
    x_max = _x_max_days(case, span)
    plotted = _plot_band(ax, case, x_max, volume=True)
    plotted.extend(_plot_arps(ax, case, x_max, volume=True))
    plotted.extend(_plot_actuals(ax, case, x_max, log_scale=False, volume=True))
    _mark_fit_window(ax, case, x_max, fonts["marker"])
    if case.rate_col == "rate_bwpd":
        ylabel = "Cumulative water (Mbbl)"
    elif case.is_oil:
        ylabel = "Cumulative oil (MBO)"
    else:
        ylabel = f"Cumulative gas ({case.unit})"
    _finish_axis(
        ax,
        case,
        x_max,
        plotted,
        log_scale=False,
        ylabel=ylabel,
        show_xlabel=True,
        fonts=fonts,
        legend_loc=None,
        y_floor=1.0,
    )


def _fonts(compact: bool) -> dict[str, int]:
    if compact:
        return {"label": 10, "tick": 8, "legend": 8, "marker": 8}
    return {"label": 16, "tick": 13, "legend": 13, "marker": 13}


def _months(days: np.ndarray) -> np.ndarray:
    return np.asarray(days, dtype=float) / MONTH_DAYS


def _x_max_days(case: ForecastCase, span: str) -> float:
    x_max = SPAN_DAYS.get(span)
    if x_max is None:
        candidates = []
        if len(case.history_days):
            candidates.append(float(np.nanmax(case.history_days)))
        if len(case.forecast_days):
            candidates.append(float(case.forecast_days.max()))
        if case.arps.ok and len(case.arps.days):
            candidates.append(float(case.arps.days.max()))
        x_max = max(candidates) if candidates else MONTH_DAYS
    return max(float(x_max), MONTH_DAYS)


def _plot_fit(ax, case: ForecastCase, x_max: float, *, log_scale: bool) -> list:
    """Model rate from the first forecast day through the end of the fit."""
    if len(case.forecast_days) < 2:
        return []
    end = float(case.fit_window)
    days = np.asarray(case.forecast_days, dtype=float)
    rate = np.asarray(case.forecast_rate, dtype=float)
    shown = days <= end + 1e-6
    days, rate = days[shown], rate[shown]
    # Add the window endpoint only when the returned series covers that day.
    # A forecast that already ended keeps its last day. Extending it would
    # draw a flat segment at the final rate across days the model did not return.
    covered = _forecast_rate_on(case, end)
    if covered is not None and (len(days) == 0 or float(days[-1]) < end - 1e-6):
        days = np.concatenate([days, [end]])
        rate = np.concatenate([rate, [covered]])
    keep = (days <= x_max + 1e-6) & np.isfinite(rate)
    if log_scale:
        keep = keep & (rate > 0)
    days, rate = days[keep], rate[keep]
    if len(days) < 2:
        return []
    ax.plot(_months(days), rate, color=FIT, lw=1.7, label="Model fit", zorder=2)
    return [rate]


def _plot_band(ax, case: ForecastCase, x_max: float, *, volume: bool) -> list:
    tied = tied_band(case)
    if tied is None:
        if len(case.forecast_days) == 0:
            return []
        shown = (case.forecast_days >= float(case.fit_window)) & (case.forecast_days <= x_max)
        if not np.any(shown):
            return []
        y = case.forecast_rate[shown]
        if volume:
            full = _cumulative(case.forecast_days, case.forecast_rate) / 1000.0
            y = full[shown]
        ax.plot(_months(case.forecast_days[shown]), y, color=FORECAST, lw=2.5, label="Forecast", zorder=3)
        return [y]
    shown = tied["p50"].days <= x_max
    x = _months(tied["p50"].days[shown])
    if len(x) == 0:
        return []

    def _y(name: str) -> np.ndarray:
        curve = tied[name]
        if volume:
            return curve.cumulative[shown] / 1000.0
        return curve.rate[shown]

    y90, y50, y10 = _y("p90"), _y("p50"), _y("p10")
    ax.fill_between(x, y90, y10, color=BAND, alpha=0.2, linewidth=0, label="P90 to P10", zorder=1)
    ax.plot(x, y50, color=FORECAST, lw=2.5, label="P50", zorder=3)
    return [y90, y50, y10]


def _plot_arps(ax, case: ForecastCase, x_max: float, *, volume: bool) -> list:
    if not case.arps.ok or len(case.arps.days) == 0:
        return []
    inside = (case.arps.days >= float(case.fit_window)) & (case.arps.days <= x_max)
    if not inside.any():
        return []
    y = case.arps.rate
    if volume:
        y = _cumulative(case.arps.days, case.arps.rate) / 1000.0
    shown = y[inside]
    label = "Modified Arps (same fit)" if case.arps.matches_model else "Modified Arps"
    ax.plot(
        _months(case.arps.days[inside]),
        shown,
        color=ARPS,
        lw=1.8,
        ls="--",
        label=label,
        zorder=2,
    )
    return [shown]


def _plot_actuals(ax, case: ForecastCase, x_max: float, *, log_scale: bool, volume: bool) -> list:
    if len(case.history_days) == 0:
        return []
    show = case.history_days <= x_max
    hist_x = case.history_days[show]
    hist_y = case.history_rate[show]
    if volume:
        full = np.cumsum(case.history_volume) / 1000.0
        hist_y = full[show]
    elif log_scale:
        positive = hist_y > 0
        hist_x = hist_x[positive]
        hist_y = hist_y[positive]
    if len(hist_x) == 0:
        return []
    size = 42 if len(hist_x) <= 24 else 28
    ax.scatter(
        _months(hist_x),
        hist_y,
        s=size,
        c=ACTUAL,
        edgecolors="white",
        linewidths=0.6,
        label="Actuals",
        zorder=4,
    )
    return [hist_y]


def _mark_fit_window(ax, case: ForecastCase, x_max: float, marker_size: int) -> None:
    window_months = case.fit_window / MONTH_DAYS
    if not (0 < window_months <= x_max / MONTH_DAYS):
        return
    ax.axvline(window_months, color=INK, lw=1.7, zorder=5, label="_end_of_fit")
    ax.annotate(
        "End of fit",
        xy=(window_months, 0.98),
        xycoords=("data", "axes fraction"),
        xytext=(6, 0),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=marker_size,
        fontweight="bold",
        color=INK,
        annotation_clip=False,
        zorder=6,
        bbox={"boxstyle": "square,pad=0.16", "fc": "white", "ec": "none", "alpha": 0.92},
    )


def _finish_axis(
    ax,
    case: ForecastCase,
    x_max: float,
    plotted: list,
    *,
    log_scale: bool,
    ylabel: str,
    show_xlabel: bool,
    fonts: dict[str, int],
    legend_loc: str | None,
    y_floor: float,
) -> None:
    ax.set_xlim(0, (x_max / MONTH_DAYS) * 1.03)
    if show_xlabel:
        ax.set_xlabel("Months from first production", color=INK, fontsize=fonts["label"], labelpad=8)
    ax.set_ylabel(ylabel, color=INK, fontsize=fonts["label"], labelpad=8)
    _style_axis(ax, log_scale=log_scale, plotted_rates=plotted, y_floor=y_floor, tick_size=fonts["tick"])
    if legend_loc:
        _legend(ax, fonts["legend"], legend_loc)


def _legend(ax, size: int, loc: str) -> None:
    handles, labels = ax.get_legend_handles_labels()
    order = [
        "Actuals",
        "Model fit",
        "P50",
        "Forecast",
        "P90 to P10",
        "Modified Arps",
        "Modified Arps (same fit)",
    ]
    paired = [(handle, label) for handle, label in zip(handles, labels) if label and not str(label).startswith("_")]
    if not paired:
        return
    paired.sort(key=lambda item: order.index(item[1]) if item[1] in order else 99)
    handles, labels = zip(*paired)
    legend = ax.legend(handles, labels, frameon=True, fontsize=size, loc=loc, borderaxespad=0.35)
    frame = legend.get_frame()
    frame.set_edgecolor(SPINE)
    frame.set_linewidth(0.8)
    frame.set_facecolor("white")


def _style_axis(ax, *, log_scale: bool, plotted_rates: list, y_floor: float, tick_size: int) -> None:
    ax.grid(True, which="major", axis="both", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    if log_scale:
        ax.set_yscale("log")
        ax.grid(True, which="minor", axis="y", color="#efeae1", linewidth=0.4)
    finite = []
    for series in plotted_rates:
        values = np.asarray(series, dtype=float)
        keep = np.isfinite(values) & (values > 0 if log_scale else np.ones(len(values), dtype=bool))
        values = values[keep]
        if len(values):
            finite.append(values)
    if finite:
        stacked = np.concatenate(finite)
        if log_scale:
            floor = max(float(np.min(stacked)) * 0.7, 1.0)
            ceiling = float(np.max(stacked)) * 1.45
            if ceiling <= floor:
                ceiling = floor * 10
            ax.set_ylim(floor, ceiling)
        else:
            ax.set_ylim(0, max(float(np.max(stacked)) * 1.12, y_floor))
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.spines["left"].set_color(SPINE)
    ax.spines["bottom"].set_color(SPINE)
    ax.tick_params(colors=INK, labelsize=tick_size, width=0.8, length=4)


def method_note(case: ForecastCase) -> str:
    limit = f"{case.economic_limit:.0f} {_rate_unit(case)}"
    if case.method == "modified_duong":
        return f"Modified Duong with m from the play prior, then a 6% effective annual decline, stop at {limit}."
    if case.method == "blended":
        return (
            "Bone Spring 90-day blend of modified Duong and modified hyperbolic, "
            f"then the same terminal decline, stop at {limit}."
        )
    if case.method == "anchor_blend":
        return (
            "60-day Bone Spring blend of the modified hyperbolic and the 30-day "
            f"anchored type curve. The anchor share is chosen on other wells, stop at {limit}."
        )
    if case.method == "duong_blend":
        return (
            "180-day Bone Spring blend of modified Duong and an unconstrained Duong "
            f"fit on this window, stop at {limit}."
        )
    if case.method == "type_curve_prior":
        return "One rate only, so this is a type-curve prior scaled through that rate, not a fitted decline."
    return f"Modified hyperbolic, exponential at a 6% effective annual decline, stop at {limit}."


def make_pdf(
    case: ForecastCase,
    source_name: str,
    *,
    log_scale: bool = True,
    span: str = "36 months",
) -> bytes:
    """One page. The charts are the page charts. The EUR table is ``displayed_eur``."""
    import io
    from datetime import date

    fig = plt.figure(figsize=(8.5, 11), dpi=120)
    fig.patch.set_facecolor("white")
    title = {
        "rate_bblpd": "Early-life oil EUR",
        "rate_bwpd": "Early-life water EUR",
    }.get(case.rate_col, "Early-life gas EUR")
    fig.text(0.07, 0.965, title, fontsize=16, color=INK, fontname="DejaVu Sans")
    fig.text(
        0.07,
        0.942,
        f"{source_name}    {play_label(case.play)}    {case.fit_window}-day fit window    {date.today().isoformat()}",
        fontsize=9,
        color=INK,
        fontname="DejaVu Sans",
    )
    rate_ax = fig.add_axes((0.11, 0.64, 0.84, 0.28))
    cum_ax = fig.add_axes((0.11, 0.45, 0.84, 0.17))
    draw_forecast(rate_ax, case, log_scale=log_scale, span=span, compact=True, show_xlabel=False)
    draw_cumulative(cum_ax, case, span=span, compact=True)
    _draw_eur_table(fig, case)
    fig.text(0.07, 0.132, scoreboard_line(case), fontsize=8, color=INK, fontname="DejaVu Sans")
    fig.text(0.07, 0.102, method_note(case), fontsize=8, color=MUTED, fontname="DejaVu Sans")
    fig.text(
        0.07,
        0.082,
        "Decline-curve estimate from the rates in the file. No pressure, no well model, no reserves category.",
        fontsize=8,
        color=MUTED,
        fontname="DejaVu Sans",
    )

    buffer = io.BytesIO()
    fig.savefig(buffer, format="pdf")
    plt.close(fig)
    return buffer.getvalue()


def _draw_eur_table(fig: Figure, case: ForecastCase) -> None:
    rows = _eur_table_values(case)
    if not rows:
        return
    ax = fig.add_axes((0.07, 0.16, 0.86, 0.24))
    ax.axis("off")
    ax.text(
        0.0,
        0.92,
        f"EUR summary ({case.unit})",
        fontsize=11,
        color=INK,
        fontname="DejaVu Sans",
        transform=ax.transAxes,
    )
    table = ax.table(
        cellText=[[value for _, value in rows]],
        colLabels=[label for label, _ in rows],
        loc="upper left",
        bbox=[0.0, 0.15, min(0.18 * len(rows), 0.96), 0.62],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(9)
    for (row, _col), cell in table.get_celld().items():
        cell.set_edgecolor(SPINE)
        cell.set_linewidth(0.6)
        cell.set_facecolor("#f4f1ea" if row == 0 else "white")
        cell.set_text_props(color=INK, fontname="DejaVu Sans")


def _eur_table_values(case: ForecastCase) -> list[tuple[str, str]]:
    """Same numbers as the page metrics, formatted with the same helpers."""
    eur = displayed_eur(case)
    rows: list[tuple[str, str]] = []
    if eur["model"] is not None:
        rows.append(("Model", format_number(eur["model"])))
    if case.band is not None:
        rows.append(("P90", format_edge(case.band.p90, capped_low=case.band.p90_capped)))
        rows.append(("P50", format_number(eur["p50"])))
        rows.append(("P10", format_edge(case.band.p10, capped_high=case.band.p10_capped)))
    elif eur["p50"] is not None:
        rows.append(("EUR", format_number(eur["p50"])))
    if eur["arps"] is not None:
        rows.append(("Arps", format_number(eur["arps"])))
    return rows
