"""The Accuracy tab reads the published scoreboard and names the cells the app loses."""

from ui.accuracy import comparison_36m, losses
from ui.hindcast_band import FIT_WINDOWS, PLAYS, error_row, format_pct


def test_36_month_table_is_the_scoreboard_file():
    table = comparison_36m()
    assert list(table.columns) == ["Play", "Window", "App", "Modified Arps", "Duong"]
    assert len(table) == len(PLAYS) * len(FIT_WINDOWS)
    windows = {30: "30 days", 60: "60 days", 90: "90 days", 180: "180 days"}
    for play, label in PLAYS:
        for window in FIT_WINDOWS:
            shown = table[(table["Play"] == label) & (table["Window"] == windows[window])].iloc[0]
            row = error_row(play, window, "36m")
            assert shown["App"] == format_pct(row.median_abs_pct)


def test_wolfcamp_180_day_matches_the_headline_numbers():
    table = comparison_36m()
    row = table[(table["Play"] == "Wolfcamp") & (table["Window"] == "180 days")].iloc[0]
    assert row["App"] == "15.7%"
    assert row["Modified Arps"] == "53.7%"
    assert row["Duong"] == "19.6%"
    early = table[(table["Play"] == "Wolfcamp") & (table["Window"] == "30 days")].iloc[0]
    assert early["App"] == "39.3%"
    assert early["Modified Arps"] == "n/a"
    assert early["Duong"] == "n/a"
    ninety = table[(table["Play"] == "Wolfcamp") & (table["Window"] == "90 days")].iloc[0]
    assert ninety["App"] == "29.7%"
    assert ninety["Duong"] == "53.2%"


def test_gas_and_water_tables_match_the_scoreboard():
    from ui.hindcast_band import scored_plays

    gas = comparison_36m(stream="gas")
    water = comparison_36m(stream="water")
    assert set(scored_plays("gas")) == {
        "wolfcamp", "bone_spring", "eagle_ford", "middle_bakken", "three_forks", "midland", "dj_basin",
        "scoop_stack",
    }
    assert set(scored_plays("water")) == {"middle_bakken", "three_forks", "dj_basin"}
    assert "wolfcamp" not in scored_plays("water")
    for frame in (gas, water):
        assert list(frame.columns) == ["Play", "Window", "App", "Modified Arps", "Duong"]


def test_oil_board_has_no_cell_behind_a_scored_baseline():
    """The tuned plays stay ahead. On SCOOP/STACK, Duong still wins 180-day 12-month oil."""
    table = losses()
    assert list(table.itertuples(index=False, name=None)) == [
        ("SCOOP/STACK", "180 days", "12-month oil", "10.2%", "Duong", "8.7%"),
    ]
