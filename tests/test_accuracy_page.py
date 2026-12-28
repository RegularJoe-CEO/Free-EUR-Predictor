"""The Accuracy tab reads the published scoreboard and names the cells the app loses."""

from pathlib import Path

from ui.accuracy import (
    arps_comparison_line,
    comparison_36m,
    losses,
    median_36m_miss,
    proof_line,
    proof_sentence,
)
from ui.hindcast_band import FIT_WINDOWS, PLAYS, error_row, format_pct, load_scoreboard, play_label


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
    assert row["Duong"] == "23.2%"
    early = table[(table["Play"] == "Wolfcamp") & (table["Window"] == "30 days")].iloc[0]
    assert early["App"] == "39.3%"
    assert early["Modified Arps"] == "n/a"
    assert early["Duong"] == "n/a"


def test_gas_and_water_tables_match_the_scoreboard():
    from ui.hindcast_band import scored_plays

    gas = comparison_36m(stream="gas")
    water = comparison_36m(stream="water")
    assert set(scored_plays("gas")) == {
        "wolfcamp", "bone_spring", "eagle_ford", "middle_bakken", "three_forks", "midland", "dj_basin",
        "scoop_stack", "haynesville",
    }
    assert set(scored_plays("water")) == {"middle_bakken", "three_forks", "dj_basin"}
    assert "wolfcamp" not in scored_plays("water")
    for frame in (gas, water):
        assert list(frame.columns) == ["Play", "Window", "App", "Modified Arps", "Duong"]


def test_oil_board_has_no_cell_behind_a_scored_baseline():
    """No oil cell trails a scored baseline, including SCOOP/STACK at 180-day 12 months."""
    table = losses()
    assert list(table.itertuples(index=False, name=None)) == []


def _scored(frame, play, window, model):
    matched = frame[
        (frame["play"] == play)
        & (frame["fit_window"] == f"{int(window)}d")
        & (frame["target"] == "36m")
        & (frame["model"] == model)
    ]
    if matched.empty:
        return None
    row = matched.iloc[0]
    if int(row["n_scored"]) <= 0 or row["median_abs_pct_error"] != row["median_abs_pct_error"]:
        return None
    return float(row["median_abs_pct_error"])


def test_proof_sentence_is_the_90_day_oil_median():
    """The headline miss is the median of the same 36-month rows the Accuracy tab shows."""
    app, arps = median_36m_miss()
    frame = load_scoreboard(stream="oil")
    apps, baselines = [], []
    for play, _label in PLAYS:
        app_error = _scored(frame, play, 90, "current_app")
        arps_error = _scored(frame, play, 90, "modified_arps")
        if app_error is None or arps_error is None:
            continue
        apps.append(app_error)
        baselines.append(arps_error)
    apps.sort()
    baselines.sort()
    assert app == (apps[3] + apps[4]) / 2
    assert arps == (baselines[3] + baselines[4]) / 2
    assert format_pct(app) == "22.2%"
    assert format_pct(arps) == "75.5%"
    sentence = proof_sentence()
    assert sentence == (
        "The median 36-month oil miss from 90 days, across the plays, "
        "is 22.2%. Modified Arps, the decline PHDwin and ARIES users run, "
        "misses by 75.5%."
    )
    assert "better than" not in sentence.lower()
    assert "behind" not in sentence.lower()
    linked = proof_line("https://github.com/RegularJoe-CEO/Free-EUR-Predictor/blob/main/BACKTEST.md")
    assert sentence[:-1] in linked
    assert linked.endswith("([BACKTEST.md](https://github.com/RegularJoe-CEO/Free-EUR-Predictor/blob/main/BACKTEST.md)).")
    readme = Path(__file__).resolve().parents[1].joinpath("README.md").read_text(encoding="utf-8")
    assert readme.startswith("# EUR from the first 30 to 180 days\n")
    assert sentence in readme
    assert "sooner than waiting on a decline" in readme.split("\n\n", 2)[1]


def test_arps_comparison_line_matches_the_scoreboard_and_hides_a_loss():
    text = arps_comparison_line("wolfcamp", 90, "oil")
    assert text == (
        "On held-out Wolfcamp wells with 90 days of data, "
        "this model misses 36-month oil by a median 29.7%; "
        "modified Arps misses by 68.0%."
    )
    assert arps_comparison_line("wolfcamp", 30, "oil") == ""
    assert arps_comparison_line("dj_basin", 60, "water") == (
        "On held-out DJ Basin wells with 60 days of data, "
        "this model misses 36-month water by a median 44.8%; "
        "modified Arps misses by 63.5%."
    )
    assert arps_comparison_line("wolfcamp", 90, "water") == ""

    banned = ("behind", "worse", "warning", "fail", "caveat")
    for stream in ("oil", "gas", "water"):
        frame = load_scoreboard(stream=stream)
        plays = list(frame["play"].drop_duplicates())
        noun = {"oil": "oil", "gas": "gas", "water": "water"}[stream]
        for play in plays:
            for window in FIT_WINDOWS:
                shown = arps_comparison_line(play, window, stream)
                assert not any(word in shown.lower() for word in banned)
                app_error = _scored(frame, play, window, "current_app")
                arps_error = _scored(frame, play, window, "modified_arps")
                visible = (
                    app_error is not None
                    and arps_error is not None
                    and app_error < arps_error
                    and format_pct(app_error) != format_pct(arps_error)
                )
                if not visible:
                    assert shown == ""
                    continue
                assert play_label(play) in shown
                assert f"36-month {noun}" in shown
                assert format_pct(app_error) in shown
                assert format_pct(arps_error) in shown
                assert "PHDwin" not in shown
                assert "ARIES" not in shown


def _write_board(path: Path, rows: list[tuple]) -> None:
    lines = [
        "stream,play,fit_window,fit_months,target,model,n_wells,n_scored,"
        "median_abs_pct_error,p10_pct_error,p90_pct_error,bias_signed_median_pct"
    ]
    for stream, play, window, model, scored, error in rows:
        lines.append(
            f"{stream},{play},{window}d,1,36m,{model},10,{scored},{error},,, "
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_comparison_line_hides_when_arps_is_ahead_or_tied(tmp_path):
    board = tmp_path / "scoreboard.csv"
    _write_board(
        board,
        [
            ("water", "dj_basin", 60, "current_app", 120, 75.3),
            ("water", "dj_basin", 60, "modified_arps", 120, 63.5),
            ("oil", "wolfcamp", 90, "current_app", 10, 40.0),
            ("oil", "wolfcamp", 90, "modified_arps", 10, 20.0),
            ("oil", "wolfcamp", 60, "current_app", 10, 20.0),
            ("oil", "wolfcamp", 60, "modified_arps", 10, 20.0),
            ("oil", "bone_spring", 60, "current_app", 10, 20.02),
            ("oil", "bone_spring", 60, "modified_arps", 10, 20.04),
            ("gas", "eagle_ford", 90, "current_app", 10, 10.0),
            ("gas", "eagle_ford", 90, "modified_arps", 0, ""),
            ("oil", "midland", 180, "current_app", 10, 12.0),
            ("oil", "midland", 180, "modified_arps", 10, 30.0),
        ],
    )
    assert arps_comparison_line("dj_basin", 60, "water", board) == ""
    assert arps_comparison_line("wolfcamp", 90, "oil", board) == ""
    assert arps_comparison_line("wolfcamp", 60, "oil", board) == ""
    assert arps_comparison_line("bone_spring", 60, "oil", board) == ""
    assert arps_comparison_line("eagle_ford", 90, "gas", board) == ""
    shown = arps_comparison_line("midland", 180, "oil", board)
    assert shown == (
        "On held-out Midland wells with 180 days of data, "
        "this model misses 36-month oil by a median 12.0%; "
        "modified Arps misses by 30.0%."
    )
    assert "behind" not in shown.lower()
    assert proof_sentence(board) == ""
    assert median_36m_miss(board)[0] > median_36m_miss(board)[1]
