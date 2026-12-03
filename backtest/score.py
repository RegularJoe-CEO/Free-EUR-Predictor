"""Percent-error summaries for the hindcast scoreboard.

``percent_error`` is signed: positive means the forecast is higher than the
actual. Median percent error is the median of the absolute percent errors.
Bias is the median of the signed percent errors. P10 and P90 are the 10th
and 90th percentiles of the signed percent errors (linear interpolation).
"""

import numpy as np


def percent_error(forecast, actual):
    forecast = np.asarray(forecast, dtype=float)
    actual = np.asarray(actual, dtype=float)
    return (forecast - actual) / actual * 100.0


def summarize_percent_errors(errors):
    """Return median absolute error, P10, P90, and signed-median bias.

    Non-finite errors are dropped. An empty sample returns NaNs and n_scored 0.
    """
    values = np.asarray(list(errors), dtype=float)
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return {
            "n_scored": 0,
            "median_abs_pct_error": np.nan,
            "p10_pct_error": np.nan,
            "p90_pct_error": np.nan,
            "bias_signed_median_pct": np.nan,
        }
    return {
        "n_scored": int(len(values)),
        "median_abs_pct_error": float(np.median(np.abs(values))),
        "p10_pct_error": float(np.percentile(values, 10)),
        "p90_pct_error": float(np.percentile(values, 90)),
        "bias_signed_median_pct": float(np.median(values)),
    }
