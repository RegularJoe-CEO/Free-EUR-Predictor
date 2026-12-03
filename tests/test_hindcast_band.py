"""The P10/P90 band is the inverted scoreboard error, not a made-up spread."""

import numpy as np
import pytest

from ui.hindcast_band import (
    PLAYS,
    default_fit_window,
    error_row,
    format_pct,
    headline_180,
    invert_signed_percent,
    load_scoreboard,
    markdown_36m,
    volume_band,
)


def test_windows_cover_the_last_rate():
    assert default_fit_window(15) == 30
    assert default_fit_window(45.5) == 60
    assert default_fit_window(90) == 90
    assert default_fit_window(100) == 180
    assert default_fit_window(400) == 180


def test_signed_error_inverts_to_the_actual():
    assert invert_signed_percent(1000, 0) == pytest.approx(1000)
    assert invert_signed_percent(1000, 100) == pytest.approx(500)
    assert invert_signed_percent(1000, -50) == pytest.approx(2000)
    assert invert_signed_percent(1000, -100) is None
    assert invert_signed_percent(1000, -150) is None


def test_band_uses_the_published_late_life_row():
    row = error_row("wolfcamp", 180, "eur")
    assert row is not None
    assert row.n_wells == 72
    assert np.isfinite(row.p10_pct) and np.isfinite(row.p90_pct)
    band = volume_band(1000, row)
    assert band.p50 == pytest.approx(1000)
    assert band.p10 == pytest.approx(1000 / (1 + row.p10_pct / 100))
    assert band.p90 == pytest.approx(1000 / (1 + row.p90_pct / 100))
    assert band.p10 > band.p50 > band.p90
    assert band.median_outcome == pytest.approx(1000 / (1 + row.bias_pct / 100))
    assert band.median_outcome != pytest.approx(band.p50)


def test_thirty_day_high_side_is_not_bounded():
    row = error_row("wolfcamp", 30, "eur")
    assert row.p10_pct == pytest.approx(-100)
    band = volume_band(800, row)
    assert band.p10 is None
    assert band.p10_scale is None
    assert band.p90 is not None
    assert band.p90 < band.p50


def test_headline_comes_from_the_scoreboard_file():
    text = headline_180()
    table = markdown_36m()
    for play, label in PLAYS:
        row = error_row(play, 180, "36m")
        assert row is not None
        rendered = f"{label} {format_pct(row.median_abs_pct)} ({row.n_wells} leases)"
        assert rendered in text
        assert format_pct(row.median_abs_pct) in table
    wolf = error_row("wolfcamp", 180, "36m")
    assert format_pct(wolf.median_abs_pct) == "14.8%"


def test_every_current_app_eur_row_inverts_or_is_unbounded():
    plays = load_scoreboard()
    plays = plays.loc[plays["model"] == "current_app", "play"].drop_duplicates()
    for play in plays:
        for window in (30, 60, 90, 180):
            row = error_row(play, window, "eur")
            assert row.n_scored > 0
            band = volume_band(1000, row)
            assert band.p50 == 1000
            if np.isfinite(row.p90_pct):
                assert band.p90 == pytest.approx(invert_signed_percent(1000, row.p90_pct))
            if row.p10_pct <= -100:
                assert band.p10 is None
            else:
                assert band.p10 == pytest.approx(invert_signed_percent(1000, row.p10_pct))
