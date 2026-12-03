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

P50 is the model forecast, unshifted. The median signed error (bias) is
reported beside it. The median hindcast outcome is the same inversion applied
to the bias, and it is not relabeled as P50.

A signed error of -100% makes the denominator zero. That high side is not a
finite multiple of the forecast.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCOREBOARD_PATH = ROOT / "backtest" / "results" / "scoreboard.csv"
COVERAGE_PATH = ROOT / "backtest" / "results" / "fit_diagnostics.csv"

FIT_WINDOWS = (30, 60, 90, 180)
WINDOW_MONTHS = {30: 1, 60: 2, 90: 3, 180: 6}
PLAYS = (
    ("wolfcamp", "Wolfcamp"),
    ("bone_spring", "Bone Spring"),
    ("middle_bakken", "Middle Bakken"),
    ("three_forks", "Three Forks"),
)
# fit_diagnostics.csv is split by basin, not by play.
PLAY_SAMPLE = {
    "wolfcamp": "texas",
    "bone_spring": "texas",
    "middle_bakken": "bakken",
    "three_forks": "bakken",
}


def default_fit_window(last_day: float) -> int:
    """Smallest tested window that still contains the last rate."""
    day = float(last_day)
    for window in FIT_WINDOWS:
        if day <= window:
            return window
    return FIT_WINDOWS[-1]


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


@dataclass(frozen=True)
class VolumeBand:
    """EUR outcomes implied by one scoreboard row.

    ``p50`` is the model forecast. ``p10`` is the high outcome and ``p90`` is
    the low outcome. Either tail is None when the published percentile does
    not invert to a finite positive volume.
    """

    p50: float
    p10: float | None
    p90: float | None
    p10_scale: float | None
    p90_scale: float | None
    median_outcome: float | None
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


def load_scoreboard(path: Path | None = None) -> pd.DataFrame:
    return pd.read_csv(_scoreboard_path(path))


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
) -> ErrorRow | None:
    """One current-app scoreboard row. ``target`` is ``eur``, ``36m``, ``24m``, or ``12m``."""
    frame = load_scoreboard(path)
    return _row_from_frame(frame, play, window_days, target)


def volume_band(forecast: float, row: ErrorRow) -> VolumeBand:
    """Scale ``forecast`` by the inverted signed-error percentiles on ``row``."""
    p50 = float(forecast)
    p10 = invert_signed_percent(p50, row.p10_pct)
    p90 = invert_signed_percent(p50, row.p90_pct)
    median_outcome = invert_signed_percent(p50, row.bias_pct)

    def _scale(outcome: float | None) -> float | None:
        if outcome is None or not np.isfinite(p50) or p50 <= 0:
            return None
        return outcome / p50

    return VolumeBand(
        p50=p50,
        p10=p10,
        p90=p90,
        p10_scale=_scale(p10),
        p90_scale=_scale(p90),
        median_outcome=median_outcome,
        row=row,
    )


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
        if not narrowed.empty:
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
    for key, label in PLAYS:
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
