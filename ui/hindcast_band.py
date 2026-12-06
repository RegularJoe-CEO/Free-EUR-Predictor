"""P10/P90 from the published hindcast, without refitting anything.

Scoreboard percent error is (forecast - actual) / actual * 100. Positive means
the forecast was high. ``p10_pct_error`` and ``p90_pct_error`` are the 10th
and 90th percentiles of that signed error.

Inverting a signed percent error gives the actual that would have produced it:

    outcome = forecast / (1 + signed_error / 100)

The high outcome uses the 10th percentile (the forecast was low). The low
outcome uses the 90th percentile (the forecast was high). The app labels those
P10 and P90, which is the reserves naming: P10 is the high side. They are
percentiles of past error on this play and window, not a probability for the
well on screen.

P50 is the bias-corrected median, forecast / (1 + bias / 100), using the
median signed error on the same scoreboard row. The raw model forecast is
reported beside it.

A signed error of -100% makes the denominator zero. That high side is not a
finite multiple of the forecast.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCOREBOARD_PATH = ROOT / "backtest" / "results" / "scoreboard.csv"
COVERAGE_PATH = ROOT / "backtest" / "results" / "fit_diagnostics.csv"

FIT_WINDOWS = (30, 60, 90, 180)
WINDOW_MONTHS = {30: 1, 60: 2, 90: 3, 180: 6}
# Nominal month. N months of history is N times this, which is what
# "largest window <= N*30.4 days" measures.
NOMINAL_MONTH_DAYS = 30.4375
PLAYS = (
    ("wolfcamp", "Wolfcamp"),
    ("bone_spring", "Bone Spring"),
    ("eagle_ford", "Eagle Ford"),
    ("middle_bakken", "Middle Bakken"),
    ("three_forks", "Three Forks"),
    ("midland", "Midland"),
    ("dj_basin", "DJ Basin"),
    ("scoop_stack", "SCOOP/STACK"),
)
# Gas-primary plays. They are not in the oil table.
GAS_PLAYS = PLAYS + (
    ("haynesville", "Haynesville"),
)
# fit_diagnostics.csv is split by basin, not by play.
PLAY_SAMPLE = {
    "wolfcamp": "texas",
    "bone_spring": "texas",
    "eagle_ford": "eagle_ford",
    "middle_bakken": "bakken",
    "three_forks": "bakken",
    "midland": "midland",
    "dj_basin": "dj",
    "scoop_stack": "scoop_stack",
}


def monthly_history_end(last_day: float, frame=None) -> float:
    """Day the last month ends on, on the same clock as the midpoints.

    A monthly point is stored at the middle of its month, about 15 days
    before the month ends. Two months therefore reach about 60 days, not 45.
    """
    if frame is not None and "date" in getattr(frame, "columns", []):
        dates = pd.to_datetime(frame["date"], errors="coerce")
        days = pd.to_numeric(frame["days"], errors="coerce")
        usable = dates.notna() & days.notna()
        if bool(usable.any()):
            idx = days[usable].idxmax()
            stamp = pd.Timestamp(dates.loc[idx])
            length = calendar.monthrange(int(stamp.year), int(stamp.month))[1]
            return float(days.loc[idx]) + length / 2.0
    return float(last_day) + NOMINAL_MONTH_DAYS / 2.0


def default_fit_window(last_day: float, days=None, rates=None, *, history_end=None) -> int:
    """Largest standard window the history reaches that still holds its rates.

    Daily history is measured at the last point. Monthly history is measured
    at the end of the last month (``history_end``), so N months lands on the
    largest window at or under N*30.4 days and the last month stays inside
    the fit. If that window holds no positive rate, or a monthly file still
    has a later positive month, the window steps out to the smallest one
    that includes it. A history shorter than 30 days stays on 30.
    """
    span = float(last_day if history_end is None else history_end)
    covered = [window for window in FIT_WINDOWS if span + 1e-9 >= window]
    chosen = covered[-1] if covered else FIT_WINDOWS[0]
    positive = _positive_rate_days(days, rates)
    if positive is None or len(positive) == 0:
        return chosen
    last_positive = float(np.max(positive))
    if last_positive <= chosen + 1e-9:
        return chosen
    if not np.any(positive <= chosen + 1e-9):
        return _smallest_window(float(np.min(positive)))
    if history_end is not None:
        return _smallest_window(last_positive)
    return chosen


def _smallest_window(day: float) -> int:
    for window in FIT_WINDOWS:
        if day <= window + 1e-9:
            return window
    return FIT_WINDOWS[-1]


def fit_window_for(parsed) -> int:
    """Default fit window for one parsed upload."""
    frame = parsed.frame
    rates = frame["rate_bblpd"] if "rate_bblpd" in frame.columns else None
    history_end = monthly_history_end(parsed.last_day, frame) if parsed.cadence == "monthly" else None
    return default_fit_window(parsed.last_day, frame["days"], rates, history_end=history_end)


def _positive_rate_days(days, rates):
    """Days that carry a positive rate, or None when the caller did not pass a series."""
    if days is None or rates is None:
        return None
    day_values = pd.to_numeric(pd.Series(days), errors="coerce").to_numpy(dtype=float)
    rate_values = pd.to_numeric(pd.Series(rates), errors="coerce").to_numpy(dtype=float)
    if len(day_values) != len(rate_values):
        return None
    keep = np.isfinite(day_values) & np.isfinite(rate_values) & (rate_values > 0) & (day_values > 0)
    return day_values[keep]


def format_number(value: float | None) -> str:
    if value is None or not np.isfinite(value):
        return "Not bounded"
    magnitude = abs(float(value))
    if magnitude >= 10000:
        return f"{value:,.0f}"
    if magnitude >= 100:
        return f"{value:,.1f}"
    return f"{value:,.2f}"


def format_volume(value: float | None, unit: str = "MBO") -> str:
    number = format_number(value)
    if number == "Not bounded":
        return number
    return f"{number} {unit}"


def format_pct(value: float | None, signed: bool = False) -> str:
    if value is None or not np.isfinite(value):
        return "n/a"
    if signed:
        return f"{value:+.1f}%"
    return f"{value:.1f}%"


def invert_signed_percent(forecast: float, signed_pct: float) -> float | None:
    """Actual implied by a signed percent error on ``forecast``.

    Returns None when the error is at or below -100%, where the forecast would
    have to be zero or negative to produce that error.
    """
    if forecast is None or not np.isfinite(forecast) or forecast < 0:
        return None
    if signed_pct is None or not np.isfinite(signed_pct):
        return None
    denominator = 1.0 + float(signed_pct) / 100.0
    if denominator <= 1e-9:
        return None
    value = float(forecast) / denominator
    if not np.isfinite(value) or value < 0:
        return None
    return value


@dataclass(frozen=True)
class ErrorRow:
    play: str
    fit_window: str
    fit_months: int
    target: str
    n_wells: int
    n_scored: int
    median_abs_pct: float
    p10_pct: float
    p90_pct: float
    bias_pct: float

    @property
    def window_days(self) -> int:
        return int(self.fit_window.replace("d", ""))


# A hindcast tail wider than this, relative to the bias-corrected median,
# is too wide to print as a reserves-style number.
TAIL_CAP = 5.0


@dataclass(frozen=True)
class VolumeBand:
    """Displayed EUR band for one scoreboard row.

    ``p50`` is the bias-corrected median outcome, forecast / (1 + bias/100).
    ``p10`` is the high side and ``p90`` the low side, from the same row's
    signed-error percentiles, capped at ``TAIL_CAP`` times ``p50``.
    ``p90 <= p50 <= p10``. Scales multiply the model rate.
    """

    p50: float
    p10: float
    p90: float
    p10_scale: float
    p90_scale: float
    p50_scale: float
    raw_forecast: float
    p10_capped: bool
    p90_capped: bool
    target_label: str
    row: ErrorRow


@dataclass(frozen=True)
class FitCoverage:
    sample: str
    fit_window: str
    n_wells: int
    n_prior: int
    n_underdetermined: int
    median_m: float


def _scoreboard_path(path: Path | None) -> Path:
    return SCOREBOARD_PATH if path is None else path


def load_scoreboard(path: Path | None = None, stream: str | None = "oil") -> pd.DataFrame:
    """Scoreboard rows for one stream. ``oil`` is the default. ``None`` returns every stream."""
    frame = pd.read_csv(_scoreboard_path(path))
    if stream is None or "stream" not in frame.columns:
        if stream in (None, "oil"):
            return frame
        return frame.iloc[0:0].copy()
    values = frame["stream"].fillna("oil").astype(str).str.strip().replace({"": "oil"})
    return frame.loc[values == stream].reset_index(drop=True)


def scored_plays(stream: str = "oil", path: Path | None = None) -> tuple[str, ...]:
    """Plays that have a current-app row for ``stream``."""
    frame = load_scoreboard(path, stream=stream)
    if frame.empty or "model" not in frame.columns:
        return ()
    found = frame.loc[frame["model"] == "current_app", "play"].drop_duplicates()
    return tuple(str(play) for play in found)


def _row_from_frame(frame: pd.DataFrame, play: str, window_days: int, target: str) -> ErrorRow | None:
    window = f"{int(window_days)}d"
    matched = frame[
        (frame["play"] == play)
        & (frame["fit_window"] == window)
        & (frame["target"] == target)
        & (frame["model"] == "current_app")
    ]
    if matched.empty:
        return None
    record = matched.iloc[0]

    def _num(name: str) -> float:
        value = record[name]
        if pd.isna(value):
            return float("nan")
        return float(value)

    return ErrorRow(
        play=str(record["play"]),
        fit_window=str(record["fit_window"]),
        fit_months=int(record["fit_months"]),
        target=str(record["target"]),
        n_wells=int(record["n_wells"]),
        n_scored=int(record["n_scored"]),
        median_abs_pct=_num("median_abs_pct_error"),
        p10_pct=_num("p10_pct_error"),
        p90_pct=_num("p90_pct_error"),
        bias_pct=_num("bias_signed_median_pct"),
    )


def error_row(
    play: str,
    window_days: int,
    target: str = "eur",
    path: Path | None = None,
    stream: str = "oil",
) -> ErrorRow | None:
    """One current-app scoreboard row. ``target`` is ``eur``, ``36m``, ``24m``, or ``12m``."""
    frame = load_scoreboard(path, stream=stream)
    return _row_from_frame(frame, play, window_days, target)


def row_is_noisy(row: ErrorRow) -> bool:
    """True when a tail is unbounded or more than ``TAIL_CAP`` times the median outcome."""
    if not np.isfinite(row.p10_pct) or not np.isfinite(row.p90_pct) or not np.isfinite(row.bias_pct):
        return True
    if row.p10_pct <= -100.0 or row.bias_pct <= -100.0 or row.p90_pct <= -100.0:
        return True
    median_den = 1.0 + row.bias_pct / 100.0
    high_den = 1.0 + row.p10_pct / 100.0
    low_den = 1.0 + row.p90_pct / 100.0
    if median_den <= 1e-9 or high_den <= 1e-9 or low_den <= 1e-9:
        return True
    high_over_median = median_den / high_den
    low_under_median = low_den / median_den
    return high_over_median > TAIL_CAP or low_under_median > TAIL_CAP


_MONTH_LABEL = {
    "oil": "36-month cumulative oil",
    "gas": "36-month cumulative gas",
    "water": "36-month cumulative water",
}


def band_source(
    play: str,
    window_days: int,
    path: Path | None = None,
    stream: str = "oil",
) -> tuple[ErrorRow | None, str]:
    """Late-life EUR, or the 36-month row when that EUR tail is too wide."""
    late = error_row(play, window_days, "eur", path, stream=stream)
    months = error_row(play, window_days, "36m", path, stream=stream)
    month_label = _MONTH_LABEL.get(stream, "36-month cumulative")
    if late is not None and not row_is_noisy(late):
        return late, "late-life EUR"
    if months is not None:
        return months, month_label
    return late, "late-life EUR"


def volume_band(forecast: float, row: ErrorRow, target_label: str = "late-life EUR") -> VolumeBand:
    """Bias-corrected P50 with P90 and P10 from the same signed-error row.

    P50 is forecast / (1 + median signed error / 100). The high side inverts
    the 10th percentile of signed error and the low side inverts the 90th.
    A tail that does not invert, or that exceeds ``TAIL_CAP`` times P50, is
    replaced by that cap.
    """
    raw = float(forecast)
    p50 = invert_signed_percent(raw, row.bias_pct)
    if p50 is None or p50 <= 0:
        p50 = raw if raw > 0 else 0.0
    high = invert_signed_percent(raw, row.p10_pct)
    low = invert_signed_percent(raw, row.p90_pct)
    cap_high = TAIL_CAP * p50
    cap_low = p50 / TAIL_CAP
    p10_capped = high is None or high > cap_high
    p90_capped = low is None or low < cap_low
    p10 = cap_high if p10_capped else high
    p90 = cap_low if p90_capped else low
    p90 = min(p90, p50)
    p10 = max(p10, p50)

    def _scale(outcome: float) -> float:
        if raw <= 0:
            return 1.0
        return outcome / raw

    return VolumeBand(
        p50=p50,
        p10=p10,
        p90=p90,
        p10_scale=_scale(p10),
        p90_scale=_scale(p90),
        p50_scale=_scale(p50),
        raw_forecast=raw,
        p10_capped=p10_capped,
        p90_capped=p90_capped,
        target_label=target_label,
        row=row,
    )


def display_band(
    forecast: float,
    play: str,
    window_days: int,
    path: Path | None = None,
    stream: str = "oil",
) -> VolumeBand | None:
    """Band the page shows for one play, fit window, and stream."""
    row, label = band_source(play, window_days, path, stream=stream)
    if row is None or not np.isfinite(row.bias_pct):
        return None
    return volume_band(forecast, row, label)


def format_edge(value: float, *, capped_high: bool = False, capped_low: bool = False) -> str:
    number = format_number(value)
    if capped_high:
        return f"above {number}"
    if capped_low:
        return f"below {number}"
    return number


def fit_coverage(window_days: int, play: str | None = None, path: Path | None = None) -> FitCoverage | None:
    coverage_path = COVERAGE_PATH if path is None else path
    if not coverage_path.exists():
        return None
    frame = pd.read_csv(coverage_path)
    window = f"{int(window_days)}d"
    matched = frame[frame["fit_window"] == window]
    sample = PLAY_SAMPLE.get(play or "", "")
    if sample and "sample" in matched.columns:
        narrowed = matched[matched["sample"] == sample]
        if narrowed.empty:
            return None
        matched = narrowed
    if matched.empty:
        return None
    record = matched.iloc[0]
    median = record["median_m"] if "median_m" in record.index else float("nan")
    return FitCoverage(
        sample=str(record["sample"]) if "sample" in record.index else sample,
        fit_window=window,
        n_wells=int(record["n_wells"]),
        n_prior=int(record["n_prior"]),
        n_underdetermined=int(record["n_underdetermined"]),
        median_m=float(median) if pd.notna(median) else float("nan"),
    )


def play_label(play: str) -> str:
    for key, label in GAS_PLAYS:
        if key == play:
            return label
    return play


def headline_180(path: Path | None = None) -> str:
    """One sentence on the 180-day, 36-month scoreboard rows."""
    frame = load_scoreboard(path)
    parts = []
    for play, label in PLAYS:
        row = _row_from_frame(frame, play, 180, "36m")
        if row is None or not np.isfinite(row.median_abs_pct):
            continue
        parts.append(f"{label} {format_pct(row.median_abs_pct)} ({row.n_wells} leases)")
    if not parts:
        return "The 180-day scoreboard row is not in this install."
    return "180-day fit, median absolute error on 36-month oil: " + ", ".join(parts) + "."


def markdown_36m(path: Path | None = None) -> str:
    """Median absolute percent error on 36-month oil, current model."""
    frame = load_scoreboard(path)
    header = "| Play | 30-day | 60-day | 90-day | 180-day |"
    rule = "| --- | --- | --- | --- | --- |"
    lines = [header, rule]
    for play, label in PLAYS:
        cells = [label]
        for window in FIT_WINDOWS:
            row = _row_from_frame(frame, play, window, "36m")
            cells.append("n/a" if row is None else format_pct(row.median_abs_pct))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
