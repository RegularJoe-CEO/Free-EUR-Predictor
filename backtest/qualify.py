"""Shared monthly-history gates for the Midland and DJ Basin caches.

The rules match the Delaware lease cleaner in ``backtest.fetch_public``:
gap-free months from first oil through the last month with oil, trailing
zeros dropped, a minimum first-six-month total, and a single-month cap.
The late-life EUR reference has to exist. RRC rows have no days-on count.
A days-on count is kept when the source reports one.
"""

import calendar

import pandas as pd

from backtest.fetch_public import MAX_MONTH_OIL_BBL, MIN_FIRST6_OIL_BBL, _add_month
from backtest.hindcast import late_life_eur, month_index_frame

# Vintage that still has 108 months on a dump that reaches late 2026, matching
# the Delaware ladder step that the published Texas sample uses. The per-year
# cap is 120 / 6 vintages so a full pool lands on about 120 wells.
NEW_PLAY_MIN_MONTHS = 108
NEW_PLAY_YEAR_MIN = 2012
NEW_PLAY_YEAR_MAX = 2017
NEW_PLAY_PER_YEAR = 20
NEW_PLAY_TARGET = 120


def _days_in_month(ym):
    return calendar.monthrange(int(ym[:4]), int(ym[4:]))[1]


def qualify_history(by_ym, days_by_ym=None, min_months=NEW_PLAY_MIN_MONTHS):
    """Return ``(record, None)`` or ``(None, reason)``.

    ``by_ym`` maps ``YYYYMM`` to oil barrels. ``days_by_ym`` maps the same
    key to a days-on count. Missing days stay missing and the rate uses the
    calendar length.
    """
    if not by_ym:
        return None, "no_months"
    if any(oil < 0 for oil in by_ym.values()):
        return None, "negative_oil"
    positive = [ym for ym, oil in by_ym.items() if oil > 0]
    if not positive:
        return None, "no_oil"
    first_oil = min(positive)
    last = max(positive)
    rows = []
    ym = first_oil
    while ym <= last:
        if ym not in by_ym:
            return None, "gap"
        days = None if not days_by_ym else days_by_ym.get(ym)
        rows.append({
            "ym": ym,
            "oil_bbl": float(by_ym[ym]),
            "days_in_month": _days_in_month(ym),
            "days_produced": days,
        })
        ym = _add_month(ym, 1)
    if len(rows) < min_months:
        return None, "shorter_than_min"
    oils = [row["oil_bbl"] for row in rows]
    if max(oils) > MAX_MONTH_OIL_BBL:
        return None, "month_too_large"
    if sum(oils[:6]) < MIN_FIRST6_OIL_BBL:
        return None, "weak_start"
    history = pd.DataFrame(rows)
    reference = late_life_eur(month_index_frame(history))
    if reference is None:
        return None, "no_eur_reference"
    return {
        "first_ym": first_oil,
        "first_year": int(first_oil[:4]),
        "n_months": len(rows),
        "produced_fraction": float(reference["produced_fraction"]),
        "tail_was_floored": bool(reference["tail_was_floored"]),
        "months": rows,
    }, None
