"""Scoreboard tables for the Accuracy tab.

Reads ``backtest/results/scoreboard.csv``. Does not refit a well.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ui.hindcast_band import FIT_WINDOWS, GAS_PLAYS, PLAYS, format_pct, load_scoreboard

WINDOW_LABEL = {30: "30 days", 60: "60 days", 90: "90 days", 180: "180 days"}
TARGET_LABEL = {
    "oil": {
        "12m": "12-month oil",
        "24m": "24-month oil",
        "36m": "36-month oil",
        "eur": "late-life EUR",
    },
    "gas": {
        "12m": "12-month gas",
        "24m": "24-month gas",
        "36m": "36-month gas",
        "eur": "late-life EUR",
    },
    "water": {
        "12m": "12-month water",
        "24m": "24-month water",
        "36m": "36-month water",
        "eur": "late-life EUR",
    },
}
LOSS_KEY = {"oil": "Oil", "gas": "Gas", "water": "Water"}
# Named in the comparison table, plus SEPD so a loss against it is not dropped.
BASELINES = (
    ("modified_arps", "Modified Arps"),
    ("duong", "Duong"),
    ("sepd", "SEPD"),
)
LOSS_COLUMNS = ["Play", "Window", "Oil", "App", "Baseline", "Baseline error"]


def _match(frame: pd.DataFrame, play: str, window: int, target: str, model: str):
    matched = frame[
        (frame["play"] == play)
        & (frame["fit_window"] == f"{int(window)}d")
        & (frame["target"] == target)
        & (frame["model"] == model)
    ]
    if matched.empty:
        return None
    return matched.iloc[0]


def _scored_error(row) -> float | None:
    if row is None:
        return None
    if int(row["n_scored"]) <= 0 or pd.isna(row["median_abs_pct_error"]):
        return None
    return float(row["median_abs_pct_error"])


def comparison_36m(path: Path | None = None, stream: str = "oil") -> pd.DataFrame:
    """Median absolute percent error on 36-month volume, app against Arps and Duong."""
    frame = load_scoreboard(path, stream=stream)
    rows = []
    catalog = PLAYS if stream == "oil" else GAS_PLAYS
    plays = [(play, label) for play, label in catalog if play in set(frame["play"])] if len(frame) else []
    for play, label in plays:
        for window in FIT_WINDOWS:
            app = _scored_error(_match(frame, play, window, "36m", "current_app"))
            arps = _scored_error(_match(frame, play, window, "36m", "modified_arps"))
            duong = _scored_error(_match(frame, play, window, "36m", "duong"))
            rows.append(
                {
                    "Play": label,
                    "Window": WINDOW_LABEL[window],
                    "App": "n/a" if app is None else format_pct(app),
                    "Modified Arps": "n/a" if arps is None else format_pct(arps),
                    "Duong": "n/a" if duong is None else format_pct(duong),
                }
            )
    return pd.DataFrame(rows)


def losses(path: Path | None = None, stream: str = "oil") -> pd.DataFrame:
    """Cells where the app's median absolute error is higher than a scored baseline.

    A baseline with nothing scored is not a win for the app and not a loss.
    """
    frame = load_scoreboard(path, stream=stream)
    labels = TARGET_LABEL[stream]
    key = LOSS_KEY[stream]
    columns = ["Play", "Window", key, "App", "Baseline", "Baseline error"]
    rows = []
    plays = [(play, label) for play, label in PLAYS if play in set(frame["play"])] if len(frame) else []
    for play, label in plays:
        for window in FIT_WINDOWS:
            for target in labels:
                app_row = _match(frame, play, window, target, "current_app")
                app_error = _scored_error(app_row)
                if app_error is None:
                    continue
                for model, model_label in BASELINES:
                    base_error = _scored_error(_match(frame, play, window, target, model))
                    if base_error is None or not app_error > base_error:
                        continue
                    rows.append(
                        {
                            "Play": label,
                            "Window": WINDOW_LABEL[window],
                            key: labels[target],
                            "App": format_pct(app_error),
                            "Baseline": model_label,
                            "Baseline error": format_pct(base_error),
                        }
                    )
    return pd.DataFrame(rows, columns=columns)
