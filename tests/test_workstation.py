import numpy as np
import pytest

from ui.parse_production import load_production
from ui.workstation import mature_forecast, mature_figure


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
