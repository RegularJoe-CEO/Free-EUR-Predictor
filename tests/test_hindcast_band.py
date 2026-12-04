"""The P10/P90 band is the inverted scoreboard error, not a made-up spread."""

import numpy as np
import pytest

from ui.hindcast_band import (
    PLAYS,
    default_fit_window,
    display_band,
    error_row,
    format_pct,
    headline_180,
    invert_signed_percent,
    load_scoreboard,
    markdown_36m,
    volume_band,
)


def test_default_window_is_the_largest_the_history_covers():
    assert default_fit_window(15) == 30
    assert default_fit_window(30) == 30
    assert default_fit_window(45.5) == 30
    assert default_fit_window(60) == 60
    assert default_fit_window(90) == 90
    assert default_fit_window(100) == 90
    assert default_fit_window(105) == 90
    assert default_fit_window(180) == 180
    assert default_fit_window(400) == 180
    # Day 45 is past a 30-day window. The default moves out until that rate is inside it.
    assert default_fit_window(45, days=[15, 45], rates=[0, 600]) == 60


def test_signed_error_inverts_to_the_actual():
    assert invert_signed_percent(1000, 0) == pytest.approx(1000)
    assert invert_signed_percent(1000, 100) == pytest.approx(500)
    assert invert_signed_percent(1000, -50) == pytest.approx(2000)
    assert invert_signed_percent(1000, -100) is None
    assert invert_signed_percent(1000, -150) is None


def test_p50_is_the_bias_corrected_median():
    row = error_row("wolfcamp", 90, "36m")
    band = volume_band(1000, row, "36-month cumulative oil")
    assert band.p50 == pytest.approx(1000 / (1 + row.bias_pct / 100))
    assert band.p90 <= band.p50 <= band.p10
    assert band.raw_forecast == pytest.approx(1000)
    assert band.p50 != pytest.approx(band.raw_forecast)


def test_wide_tail_is_capped_at_five_times_p50():
    from dataclasses import replace

    row = error_row("wolfcamp", 30, "eur")
    # The 30-day anchor lifted this row off the -100% P10 it had before.
    # The cap is still what the page uses when a signed error is unbounded.
    assert row.p10_pct > -100
    live = volume_band(800, row)
    assert live.p10_capped is False
    assert live.p90 <= live.p50 <= live.p10
    unbounded = replace(row, p10_pct=-100.0)
    band = volume_band(800, unbounded)
    assert band.p10_capped
    assert band.p10 == pytest.approx(5 * band.p50)
    assert band.p90 <= band.p50 <= band.p10


def test_displayed_band_is_monotonic_for_every_row():
    frame = load_scoreboard()
    current = frame[frame["model"] == "current_app"][["play", "fit_window"]].drop_duplicates()
    assert len(current) > 0
    for record in current.itertuples(index=False):
        window = int(str(record.fit_window).replace("d", ""))
        band = display_band(1000.0, record.play, window)
        assert band is not None, (record.play, window)
        assert band.p90 <= band.p50 + 1e-6
        assert band.p50 <= band.p10 + 1e-6
        assert band.p10 <= band.p50 * 5 + 1e-6
        assert band.p90 + 1e-6 >= band.p50 / 5


def test_wolfcamp_90_day_band_uses_the_eur_row():
    # The late-life EUR tail for this row is inside the 5x cap, so the page
    # uses that row. A wider tail falls back to 36-month oil.
    band = display_band(1000.0, "wolfcamp", 90)
    assert band.target_label == "late-life EUR"
    assert band.p90 <= band.p50 <= band.p10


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
    assert format_pct(wolf.median_abs_pct) == "15.7%"


def test_every_scoreboard_window_has_a_finite_row():
    frame = load_scoreboard()
    plays = frame.loc[frame["model"] == "current_app", "play"].drop_duplicates()
    for play in plays:
        for window in (30, 60, 90, 180):
            assert error_row(play, window, "36m") is not None
            assert error_row(play, window, "eur") is not None
