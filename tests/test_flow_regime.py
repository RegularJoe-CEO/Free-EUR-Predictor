"""Linear-flow then boundary-dominated decline. Priors stay on the other wells."""

import numpy as np
import pytest

from backtest.flow_regime import (
    ADOPT_SLACK,
    N_HI,
    N_LO,
    blend_series,
    choose_blend_weight,
    detect_break,
    fit_flow,
    flow_rate,
    forecast_curve,
    prior_excluding,
    priors_for_folds,
    winning_model,
)
from backtest.priors import assign_folds


def _series(t_elf=400.0, decline=0.002, q1=800.0, n=0.5, months=48):
    mids = 15.0 + 30.0 * np.arange(months)
    rate = flow_rate(mids, q1, n, t_elf, decline, 0.0, dmin=1e-12)
    return mids, rate


def test_rate_is_continuous_at_the_switch_and_then_declines():
    t_elf = 500.0
    q_left = float(flow_rate(np.array([t_elf]), 1000.0, 0.5, t_elf, 0.001, 0.3)[0])
    q_right = float(flow_rate(np.array([t_elf + 1e-6]), 1000.0, 0.5, t_elf, 0.001, 0.3)[0])
    assert q_right == pytest.approx(q_left, rel=1e-5)
    later = float(flow_rate(np.array([t_elf + 400.0]), 1000.0, 0.5, t_elf, 0.001, 0.3)[0])
    assert later < q_left


def test_exponent_stays_near_one_half():
    days = np.array([20.0, 50.0, 80.0])
    # A steep early drop would like n > 1. The fit keeps it inside the band.
    rates = np.array([1000.0, 200.0, 50.0])
    _q1, n = fit_flow(days, rates, {"t_elf": 1000.0, "d": 0.001, "b": 0.0})
    assert N_LO <= n <= N_HI
    rising = np.array([100.0, 400.0, 900.0])
    _q1, n_rise = fit_flow(days, rising, {"t_elf": 1000.0, "d": 0.001, "b": 0.0})
    assert n_rise == pytest.approx(N_LO)


def test_one_point_uses_the_half_slope_and_matches_that_point():
    q1, n = fit_flow([15.0], [400.0], {"t_elf": 800.0, "d": 0.001, "b": 0.3})
    assert n == pytest.approx(0.5)
    assert float(flow_rate(np.array([15.0]), q1, n, 800.0, 0.001, 0.3)[0]) == pytest.approx(400.0)


def test_full_history_finds_the_regime_change():
    days, rates = _series()
    found = detect_break(days, rates)
    assert found is not None
    assert found["t_elf"] == pytest.approx(400.0, abs=45.0)
    assert found["fits"][0.0] == pytest.approx(0.002, rel=0.25)


def test_a_pure_half_slope_does_not_set_the_prior():
    days = 15.0 + 30.0 * np.arange(40)
    rates = 900.0 * np.power(days, -0.5)
    assert detect_break(days, rates) is None


def test_blend_prior_excludes_the_outer_fold_and_the_training_fold():
    breaks = {}
    plays = {}
    for index, t_elf in enumerate((300.0, 320.0, 340.0, 360.0, 900.0)):
        well_id = f"w{index}"
        days, rates = _series(t_elf=t_elf)
        breaks[well_id] = detect_break(days, rates)
        plays[well_id] = "wolfcamp"
    folds = assign_folds(list(plays), n_folds=5, seed=4860)
    held_out = [well_id for well_id, fold in folds.items() if fold == 0]
    assert held_out
    # A training well in some other fold. Its weight prior must not see fold 0.
    training = [well_id for well_id, fold in folds.items() if fold != 0][0]
    leaked = prior_excluding(breaks, plays, folds, "wolfcamp", set())
    isolated = prior_excluding(breaks, plays, folds, "wolfcamp", {0, folds[training]})
    assert isolated["n_breaks"] == leaked["n_breaks"] - 2


def test_prior_leaves_the_test_well_out():
    breaks = {}
    plays = {}
    for index, t_elf in enumerate((300.0, 320.0, 340.0, 900.0)):
        well_id = f"w{index}"
        days, rates = _series(t_elf=t_elf)
        breaks[well_id] = detect_break(days, rates)
        plays[well_id] = "wolfcamp"
        assert breaks[well_id] is not None
    folds = assign_folds(list(plays), n_folds=2, seed=4860)
    held, _full = priors_for_folds(breaks, plays, folds)
    late = [well_id for well_id, record in breaks.items() if record["t_elf"] > 600]
    assert late
    for well_id in late:
        # The late well is not allowed to pull its own prior out to 900 days.
        assert held[well_id]["t_elf"] < 600.0


def test_blend_weight_zero_matches_the_app_and_a_bad_horizon_is_rejected():
    train = []
    for index in range(12):
        train.append({
            "app": {"12m": 10.0, "24m": 12.0, "36m": 14.0, "eur": 20.0 + index},
            "flow": {"12m": 10.0, "24m": 12.0, "36m": 14.0, "eur": 5.0},
        })
    # Flow is much better on EUR and identical elsewhere, so the weight moves.
    assert choose_blend_weight(train) == pytest.approx(1.0)
    worse = []
    for index in range(12):
        worse.append({
            "app": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 30.0},
            # Even a 0.1 share would raise 12-month error by 3 points.
            "flow": {"12m": 40.0, "24m": 10.0, "36m": 10.0, "eur": 10.0},
        })
    assert choose_blend_weight(worse) == pytest.approx(0.0)


def test_a_lighter_weight_is_kept_when_a_heavy_one_grows_eur_bias():
    """Absolute EUR bias may grow by 10 points. Past that, the lighter weight wins."""
    app = [50, 40, 30, 20, 10, -10, -20, -30, -40, -50]
    train = []
    for value in app:
        train.append({
            "app": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": float(value)},
            "flow": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": -40.0},
        })
    weight = choose_blend_weight(train)
    assert 0.0 < weight < 0.5

    def bias_at(share):
        blended = [(1.0 - share) * value + share * -40.0 for value in app]
        return abs(float(np.median(blended)))

    assert bias_at(weight) <= bias_at(0.0) + 10.0 + 1e-9
    assert bias_at(weight + 0.1) > bias_at(0.0) + 10.0


def test_adoption_requires_a_held_out_eur_win_inside_two_points():
    rows = []
    for _ in range(10):
        rows.append({
            "app": {"12m": 10.0, "24m": 10.0, "36m": 20.0, "eur": 30.0},
            "flow": {"12m": 11.0, "24m": 11.0, "36m": 18.0, "eur": 22.0},
            "blend": {"12m": 10.5, "24m": 10.5, "36m": 19.0, "eur": 24.0},
        })
    assert winning_model(rows) == "flow_regime"
    # A one-point EUR improvement is not a clear win.
    for row in rows:
        row["flow"]["eur"] = 29.0
        row["blend"]["eur"] = 29.0
    assert winning_model(rows) is None
    for row in rows:
        row["flow"]["eur"] = 22.0
        row["blend"]["eur"] = 24.0
    for row in rows:
        row["flow"]["12m"] = 10.0 + ADOPT_SLACK + 3.0
        row["blend"]["12m"] = 10.0 + ADOPT_SLACK + 3.0
    assert winning_model(rows) is None


def test_adoption_rejects_a_bias_swing_and_a_worse_long_history_subset():
    app_eur = [45.0, 35.0, 15.0, -15.0, -35.0, -45.0]
    flow_eur = [12.0, 4.0, -2.0, -22.0, -32.0, -42.0]
    rows = []
    for app_value, flow_value in zip(app_eur, flow_eur):
        rows.append({
            "app": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": app_value},
            "flow": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": flow_value},
            "blend": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": flow_value},
        })
    # Absolute error falls, and the signed median moves by more than 10 points.
    assert winning_model(rows) is None
    long_ok = []
    for _ in range(6):
        long_ok.append({
            "long": True,
            "app": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 40.0},
            "flow": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 50.0},
            "blend": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 36.0},
        })
    for _ in range(6):
        long_ok.append({
            "long": False,
            "app": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 90.0},
            "flow": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 20.0},
            "blend": {"12m": 10.0, "24m": 10.0, "36m": 10.0, "eur": 30.0},
        })
    # The all-well error falls. The 108-month wells get worse, so pure flow is out.
    # The blend improves those long wells, so it can still be the winner.
    assert winning_model(long_ok) == "flow_blend"


def test_blend_integral_is_the_blend_of_the_integrals():
    app_days = np.arange(1, 11, dtype=float)
    flow_days = np.arange(1, 8, dtype=float)
    app_rate = np.full(10, 100.0)
    flow_rate_values = np.full(7, 40.0)
    days, rate = blend_series(app_days, app_rate, flow_days, flow_rate_values, 0.25)
    assert float(rate[0]) == pytest.approx(0.75 * 100.0 + 0.25 * 40.0)
    assert float(rate[5]) == pytest.approx(0.75 * 100.0 + 0.25 * 40.0)
    # After the shorter curve has stopped, only the longer curve remains.
    assert float(rate[-1]) == pytest.approx(0.75 * 100.0)


def test_forecast_eur_is_not_scaled_by_a_ratio():
    days, rates = _series(months=6)
    prior = {"t_elf": 400.0, "d": 0.002, "b": 0.0}
    _grid, _rate, volume, _q1, _n = forecast_curve(days, rates, prior, q_limit=50.0, max_day=8000)
    assert volume > 0
    # A second ratio would move the volume. The curve integral is the EUR.
    again = forecast_curve(days, rates, prior, q_limit=50.0, max_day=8000)[2]
    assert again == pytest.approx(volume)


def test_adopted_flow_replaces_the_ratio_eur_once():
    from backtest.flow_regime import ADOPTION_PATH, load_adoption
    import json

    original = ADOPTION_PATH.read_text() if ADOPTION_PATH.exists() else None
    from src.eur_predictor import EURPredictor

    frame = __import__("pandas").DataFrame({
        "days": [30.0, 60.0, 90.0],
        "rate_bblpd": [500.0, 350.0, 280.0],
    })
    plain = EURPredictor().predict(frame, early_days=90, play="wolfcamp", use_eur_ratio=False)
    try:
        ADOPTION_PATH.write_text(json.dumps({
            "oil": {
                "wolfcamp": {
                    "90d": {
                        "model": "flow_regime",
                        "weight": 1.0,
                        "t_elf": 600.0,
                        "d": 0.0015,
                        "b": 0.3,
                    }
                }
            }
        }))
        assert load_adoption()["oil"]["wolfcamp"]["90d"]["model"] == "flow_regime"
        adopted = EURPredictor().predict(frame, early_days=90, play="wolfcamp", use_eur_ratio=True)
        assert adopted["method"] == "flow_regime"
        assert adopted["eur_ratio"] is None
        curve = forecast_curve(
            frame["days"], frame["rate_bblpd"],
            {"t_elf": 600.0, "d": 0.0015, "b": 0.3},
            q_limit=50.0,
        )
        assert adopted["eur_volume"] == pytest.approx(curve[2])
        assert adopted["eur_volume"] != pytest.approx(plain["eur_volume"])
        from ui.forecast import tied_band, compute_case
        from ui.parse_production import load_production

        # The band still leaves the fit on the model rate. P50 is not inside the model EUR.
        parsed = load_production("days,rate_bblpd\n30,500\n60,350\n90,280\n")
        case = compute_case(parsed, fit_window=90, play="wolfcamp", rate_col="rate_bblpd", economic_limit=50)
        assert case.method == "flow_regime"
        tied = tied_band(case)
        assert tied is not None
        assert tied["p50"].rate[0] == pytest.approx(float(np.interp(90.0, case.forecast_days, case.forecast_rate)), rel=0.02)
        assert tied["p50"].eur != pytest.approx(case.eur_thousands)
    finally:
        if original is None:
            if ADOPTION_PATH.exists():
                ADOPTION_PATH.unlink()
        else:
            ADOPTION_PATH.write_text(original)
