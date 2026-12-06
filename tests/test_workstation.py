import numpy as np
import pytest

from ui.parse_production import load_production
from ui.workstation import mature_forecast, mature_figure, _visible_y_range
from plotly.subplots import make_subplots
import plotly.graph_objects as go


def _history(rising=False, shut_in=False):
    sign = 1 if rising else -1
    rows = ["days,oil rate"]
    for day in range(1, 731):
        rate = 300 * np.exp(sign * .001 * day)
        if shut_in and day == 730:
            rate = 0
        rows.append(f"{day},{rate:.10f}")
    return load_production(("\n".join(rows) + "\n").encode())


def test_mature_preserves_produced_and_integrates_exponential():
    case = mature_forecast(_history(), "rate_bblpd", 24, 5)
    assert case.annual_decline == pytest.approx(1-np.exp(-.001*365.25), rel=1e-6)
    assert case.produced == pytest.approx(sum(300*np.exp(-.001*day) for day in range(1,731)))
    assert case.remaining == pytest.approx((case.forecast_rates[0]-5)/.001, rel=1e-6)
    assert case.forecast_cumulative[0] == case.produced
    assert case.forecast_cumulative[-1] == pytest.approx(case.produced+case.remaining)
    assert len(mature_figure(case, "BOPD", True).data) == 4


def test_mature_rejects_increasing_and_shut_in():
    with pytest.raises(ValueError, match="flat or increasing"):
        mature_forecast(_history(rising=True), "rate_bblpd", 24, 5)
    with pytest.raises(ValueError, match="shut in or zero"):
        mature_forecast(_history(shut_in=True), "rate_bblpd", 24, 5)

def test_mature_rejects_trailing_shut_in_months_before_trim():
    import pandas as pd
    dates = pd.date_range("2020-01-01", periods=26, freq="MS")
    rows = ["Date,Oil (BBL)"]
    rows += [f"{d:%Y-%m-%d},{3000*np.exp(-i*.03):.6f}" if i < 24 else f"{d:%Y-%m-%d},0"
             for i, d in enumerate(dates)]
    parsed = load_production(("\n".join(rows)+"\n").encode())
    assert parsed.n_rows == 24
    assert parsed.latest_reported_rates["rate_bblpd"] == 0
    with pytest.raises(ValueError, match="shut in or zero"):
        mature_forecast(parsed, "rate_bblpd", 24, 5)


def test_sparse_daily_volume_counts_only_observed_producing_days():
    days = np.arange(1, 731, 7)
    rates = 300*np.exp(-.001*days)
    rows = ["days,oil rate"] + [f"{d},{q:.10f}" for d,q in zip(days,rates)]
    parsed = load_production(("\n".join(rows)+"\n").encode())
    assert parsed.cadence == "daily"
    case = mature_forecast(parsed, "rate_bblpd", 24, 5)
    assert case.produced == pytest.approx(rates.sum())
    assert case.history_cumulative[-1] == pytest.approx(rates.sum())


@pytest.mark.parametrize("log_scale", [False, True])
def test_visible_range_excludes_full_horizon_extremes(log_scale):
    fig = make_subplots(rows=2, cols=1)
    fig.add_trace(go.Scatter(x=[0,12,36,120], y=[1000,100,20,1], mode="lines"), row=1,col=1)
    fig.add_trace(go.Scatter(x=[0,12,36,120], y=[0,20,60,1000], mode="lines"), row=2,col=1)
    _visible_y_range(fig, 36, log_scale)
    assert fig.layout.yaxis2.range[1] < 100
    assert fig.layout.yaxis2.range[1] >= 60
    if log_scale:
        assert fig.layout.yaxis.range[0] > 1
    else:
        assert fig.layout.yaxis.range[1] >= 1000
