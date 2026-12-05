"""EUR is the 36-month forecast times a held-out play ratio. Horizons stay put."""

import numpy as np
import pandas as pd
import pytest

from backtest.eur_ratio import apply_eur_ratios, shrink_ratio
from src.eur_predictor import CUM36_DAYS, EURPredictor, dmin_per_day, extend_curve


def test_stored_k_is_kept_unless_the_inner_error_falls_by_more_than_half_a_point(monkeypatch):
    from backtest import eur_ratio

    scores = {0.0: (10.0, 0.0), 32.0: (10.2, 1.0), 1024.0: (12.0, 0.0)}

    def fake(_rows, _wells, k):
        return scores.get(float(k), (20.0, 0.0))

    monkeypatch.setattr(eur_ratio, "_k_score", fake)
    assert eur_ratio._choose_k(None, None) == 0.0
    # 10.2 is only 0.2 above the best, inside the half-point bar.
    assert eur_ratio._choose_k(None, None, incumbent=32.0) == 32.0
    assert eur_ratio._choose_k(None, None, incumbent=1024.0) == 0.0

def test_county_basis_does_not_move_the_ratio_for_other_windows():
    """A higher 30-day integral changes that window's EUR and leaves the ratio."""
    rows = []
    for well in range(12):
        well_id = f"w{well:03d}"
        actual_36 = 100000.0 + 1000.0 * well
        actual_eur = actual_36 * 1.5
        for window, forecast in (("30d", actual_36 * 0.8), ("180d", actual_36 * 0.9)):
            for target, actual, value in (
                ("36m", actual_36, forecast),
                ("eur", actual_eur, forecast),
            ):
                rows.append({
                    "well_id": well_id,
                    "play": "wolfcamp",
                    "fit_window": window,
                    "model": "current_app",
                    "target": target,
                    "actual_bbl": actual,
                    "forecast_bbl": value,
                    "pct_error": (value - actual) / actual * 100.0,
                })
    plain = pd.DataFrame(rows)
    scaled = plain.copy()
    mask = (scaled.fit_window == "30d") & (scaled.target == "36m")
    scaled.loc[mask, "forecast_basis_bbl"] = scaled.loc[mask, "forecast_bbl"]
    scaled.loc[mask, "forecast_bbl"] = scaled.loc[mask, "forecast_bbl"] * 1.2
    plain_eur, plain_report = apply_eur_ratios(plain)
    scaled_eur, scaled_report = apply_eur_ratios(scaled)
    assert [row["k"] for row in plain_report] == [row["k"] for row in scaled_report]
    assert [row["ratio"] for row in plain_report] == [row["ratio"] for row in scaled_report]
    for window in ("30d", "180d"):
        before = plain_eur[(plain_eur.fit_window == window) & (plain_eur.target == "eur")]["forecast_bbl"].to_numpy()
        after = scaled_eur[(scaled_eur.fit_window == window) & (scaled_eur.target == "eur")]["forecast_bbl"].to_numpy()
        if window == "180d":
            np.testing.assert_allclose(after, before)
        else:
            np.testing.assert_allclose(after, before * 1.2)
    assert "forecast_basis_bbl" not in scaled_eur.columns
    # The county factor is applied after the ratio, and only to EUR.
    scaled.loc[mask, "county_scale"] = 1.1
    county_eur, _county_report = apply_eur_ratios(scaled)
    boosted = county_eur[(county_eur.fit_window == "30d") & (county_eur.target == "eur")]["forecast_bbl"].to_numpy()
    plain_30 = scaled_eur[(scaled_eur.fit_window == "30d") & (scaled_eur.target == "eur")]["forecast_bbl"].to_numpy()
    np.testing.assert_allclose(boosted, plain_30 * 1.1)
    untouched = county_eur[(county_eur.fit_window == "180d") & (county_eur.target == "eur")]["forecast_bbl"].to_numpy()
    base_180 = scaled_eur[(scaled_eur.fit_window == "180d") & (scaled_eur.target == "eur")]["forecast_bbl"].to_numpy()
    np.testing.assert_allclose(untouched, base_180)


def test_shrink_ratio_stays_between_the_play_and_the_pool():
    play = 2.0
    pool = 1.5
    assert shrink_ratio(play, pool, n=0, k=8) == pytest.approx(pool)
    assert shrink_ratio(play, pool, n=8, k=8) == pytest.approx(1.75)
    assert shrink_ratio(play, pool, n=80, k=0) == pytest.approx(play)


def test_ratio_changes_eur_and_leaves_the_36_month_forecast():
    rows = []
    plays = ("wolfcamp", "bone_spring", "middle_bakken", "three_forks")
    for play_index, play in enumerate(plays):
        for well in range(8):
            well_id = f"{play_index}{well:03d}"
            actual_36 = 100000.0 + 1000.0 * well
            actual_eur = actual_36 * (1.4 + 0.05 * play_index)
            forecast_36 = actual_36 * 0.8
            for window in ("30d", "60d", "90d", "180d"):
                for target, actual, forecast in (
                    ("36m", actual_36, forecast_36),
                    ("eur", actual_eur, forecast_36 * 0.5),
                ):
                    rows.append({
                        "well_id": well_id,
                        "play": play,
                        "fit_window": window,
                        "fit_months": 1,
                        "model": "current_app",
                        "target": target,
                        "actual_bbl": actual,
                        "forecast_bbl": forecast,
                        "pct_error": (forecast - actual) / actual * 100.0,
                        "fit_ok": True,
                    })
    frame = pd.DataFrame(rows)
    updated, report = apply_eur_ratios(frame)
    before = frame[(frame.model == "current_app") & (frame.target == "36m")]["forecast_bbl"].to_numpy()
    after = updated[(updated.model == "current_app") & (updated.target == "36m")]["forecast_bbl"].to_numpy()
    np.testing.assert_allclose(after, before)
    eur = updated[(updated.model == "current_app") & (updated.target == "eur")]
    month = updated[(updated.model == "current_app") & (updated.target == "36m")]
    merged = eur.merge(
        month[["well_id", "fit_window", "forecast_bbl"]],
        on=["well_id", "fit_window"],
        suffixes=("_eur", "_36"),
    )
    assert len(report) > 0
    assert (merged["forecast_bbl_eur"] > merged["forecast_bbl_36"]).all()
    # The old EUR was half the 36-month forecast. The ratio lifts it above that.
    assert merged["forecast_bbl_eur"].median() > frame.loc[
        (frame.target == "eur"), "forecast_bbl"
    ].median()


def test_removing_another_basin_leaves_the_other_plays_unchanged():
    """Midland and the DJ Basin are their own basins. Dropping them does not move Delaware or Bakken."""
    rows = []
    plays = ("wolfcamp", "bone_spring", "middle_bakken", "three_forks", "midland", "dj_basin")
    for play_index, play in enumerate(plays):
        # The added basins have a very different EUR/cum ratio, which would
        # move a pool that mixed every play.
        ratio = 3.5 if play in ("midland", "dj_basin") else 1.4 + 0.05 * play_index
        for well in range(8):
            well_id = f"{play_index}{well:03d}"
            actual_36 = 100000.0 + 1000.0 * well
            actual_eur = actual_36 * ratio
            forecast_36 = actual_36 * 0.8
            for window in ("30d", "60d", "90d", "180d"):
                for target, actual, forecast in (
                    ("36m", actual_36, forecast_36),
                    ("eur", actual_eur, forecast_36 * 0.5),
                ):
                    rows.append({
                        "well_id": well_id,
                        "play": play,
                        "fit_window": window,
                        "fit_months": 1,
                        "model": "current_app",
                        "target": target,
                        "actual_bbl": actual,
                        "forecast_bbl": forecast,
                        "pct_error": (forecast - actual) / actual * 100.0,
                        "fit_ok": True,
                    })
    full = pd.DataFrame(rows)
    held = full[~full["play"].isin(["midland", "dj_basin"])].copy()
    full_out, _full_report = apply_eur_ratios(full)
    held_out, _held_report = apply_eur_ratios(held)
    keep = ~full_out["play"].isin(["midland", "dj_basin"])
    left = full_out.loc[keep, ["well_id", "play", "fit_window", "target", "forecast_bbl", "pct_error"]]
    right = held_out[["well_id", "play", "fit_window", "target", "forecast_bbl", "pct_error"]]
    left = left.sort_values(["well_id", "fit_window", "target"]).reset_index(drop=True)
    right = right.sort_values(["well_id", "fit_window", "target"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(left, right)


def test_extended_tail_is_continuous_and_matches_the_target():
    days = np.arange(1, int(np.floor(CUM36_DAYS)) + 1, dtype=float)
    rate = 200.0 * np.exp(-0.002 * days)
    base = float(np.trapezoid(rate, days))
    target = base * 1.6
    extended_days, extended_rate, volume = extend_curve(
        days, rate, target, EURPredictor.forecast_days, dmin_per_day(0.06)
    )
    assert extended_days[len(days) - 1] == days[-1]
    assert extended_rate[len(days) - 1] == pytest.approx(rate[-1])
    # One day of the 6% decline, not a jump.
    step = extended_rate[len(days)] / rate[-1]
    assert step == pytest.approx(np.exp(-dmin_per_day(0.06)), rel=0.02)
    assert volume == pytest.approx(target, rel=0.01)
    assert volume == pytest.approx(float(np.trapezoid(extended_rate, extended_days)))


def test_year_factor_caption_keeps_the_decimal():
    from types import SimpleNamespace

    from ui.forecast import _life_text

    reason = (
        " EUR is the 36-month forecast times 1.404, the held-out play ratio. "
        "First production in 2015 multiplies that ratio by 0.956. "
        "The factor is this vintage's late-life EUR over actual 36-month oil."
    )
    case = SimpleNamespace(life_days=1000.0, reason=reason, rate_col="rate_bblpd")
    text = _life_text(case)
    assert "multiplies that ratio by 0.956." in text


def test_eur_vintage_factor_scales_only_the_matching_year():
    from src.eur_predictor import eur_vintage_factor

    prior = {"eur_vintage": {"2015": 0.956}}
    assert eur_vintage_factor(prior, 2015) == pytest.approx(0.956)
    assert eur_vintage_factor(prior, 2014) == 1.0
    assert eur_vintage_factor({}, None) == 1.0


def test_predict_uses_the_ratio_and_keeps_the_month_36_rate():
    days = np.array([15.0, 45.0, 75.0])
    rate = np.array([800.0, 500.0, 320.0])
    prior = {"multi": "duong", "m": 1.35, "a_prior": 4.0, "k": 8.0, "b_one": 1.2, "de_one": 0.70}
    plain = EURPredictor().predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}), early_days=90, priors=prior, use_eur_ratio=False
    )
    scaled = dict(prior)
    scaled["eur_ratio"] = 1.8
    lifted = EURPredictor().predict(
        pd.DataFrame({"days": days, "rate_bblpd": rate}), early_days=90, priors=scaled
    )
    assert plain["eur_ratio"] is None
    assert lifted["eur_ratio"] == pytest.approx(1.8)
    assert lifted["eur_volume"] > plain["eur_volume"]
    last = int(np.floor(CUM36_DAYS))
    plain_rate = EURPredictor().curve(
        np.array([float(last)]),
        plain["qi"], plain["di"], plain["b"],
        kind=0.0,
    )
    lifted_at_36 = lifted["rate"][lifted["days"] == float(last)]
    assert lifted_at_36[0] == pytest.approx(float(plain_rate[0]), rel=1e-6)
    assert lifted["eur_volume"] == pytest.approx(float(np.trapezoid(lifted["rate"], lifted["days"])))
    dated = pd.DataFrame({
        "days": days,
        "rate_bblpd": rate,
        "date": ["2015-03-01", "2015-04-01", "2015-05-01"],
    })
    vintage = dict(scaled)
    vintage["eur_vintage"] = {"2015": 1.1}
    year = EURPredictor().predict(dated, early_days=90, priors=vintage)
    assert year["eur_ratio"] == pytest.approx(1.8 * 1.1)
    assert year["eur_volume"] == pytest.approx(lifted["eur_volume"] * 1.1, rel=1e-4)
    assert "First production in 2015 multiplies that ratio by 1.100" in year["reason"]
