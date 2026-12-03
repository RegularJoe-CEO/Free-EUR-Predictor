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
    assert row["App"] == "14.6%"
    assert row["Modified Arps"] == "44.4%"
    assert row["Duong"] == "26.5%"
    early = table[(table["Play"] == "Wolfcamp") & (table["Window"] == "30 days")].iloc[0]
    assert early["App"] == "38.0%"
    assert early["Modified Arps"] == "n/a"
    assert early["Duong"] == "n/a"


def test_gas_and_water_tables_match_the_scoreboard():
    from ui.hindcast_band import scored_plays

    gas = comparison_36m(stream="gas")
    water = comparison_36m(stream="water")
    assert set(scored_plays("gas")) == {
        "wolfcamp", "bone_spring", "eagle_ford", "middle_bakken", "three_forks", "midland", "dj_basin",
    }
    assert set(scored_plays("water")) == {"middle_bakken", "three_forks", "dj_basin"}
    wolf = gas[(gas["Play"] == "Wolfcamp") & (gas["Window"] == "180 days")].iloc[0]
    assert wolf["App"] == "26.3%"
    bakken = water[(water["Play"] == "Middle Bakken") & (water["Window"] == "180 days")].iloc[0]
    assert bakken["App"] == "15.0%"
    assert "wolfcamp" not in scored_plays("water")


def test_the_only_loss_is_three_forks_90_day_against_duong():
    table = losses()
    assert len(table) == 1
    row = table.iloc[0]
    assert row["Play"] == "Three Forks"
    assert row["Window"] == "90 days"
    assert row["Oil"] == "12-month oil"
    assert row["App"] == "25.3%"
    assert row["Baseline"] == "Duong"
    assert row["Baseline error"] == "21.0%"
