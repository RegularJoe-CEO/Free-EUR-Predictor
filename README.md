# Free EUR Predictor

Modified-hyperbolic EUR for an oil or gas rate series. The web app and `run_eur.py` call the same model, `EURPredictor` in `src/eur_predictor.py`.

The decline is Arps hyperbolic with b between 0.01 and 1.2. It switches to exponential at a 6% effective annual terminal decline and stops at 50 bbl/d or 30 years. EUR is the integral of that rate. For oil, that integral is barrels, and MBO is barrels / 1,000.

Two positive rates are the minimum for a fit. One rate cannot identify qi, di, and b. The app then scales a fixed type curve through that rate (b = 1.2, 70% effective first-year decline, then the same terminal decline) and says it is a prior, not a fit.

Measured errors on 72 Wolfcamp and 40 Bone Spring single-well leases are in [BACKTEST.md](BACKTEST.md). Median absolute percent error on 36-month cumulative oil:

| Play | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- |
| Wolfcamp | 79.7% | 70.5% | 47.9% |
| Bone Spring | 63.6% | 65.7% | 29.1% |

A 180-day fit matches the modified-hyperbolic baseline on both plays. Duong, which needs three rates, is lower on that same 180-day window: 25.6% Wolfcamp and 25.1% Bone Spring. A 30-day window is one month. The app does not fit it. The type curve's median absolute error on 36-month oil is 58.4% Wolfcamp and 55.8% Bone Spring, and both are biased low.

The same scoreboard includes 68 Middle Bakken and 47 Three Forks wells from the free NDIC monthly workbooks. On 36-month oil, a 180-day fit has median absolute error of 37.0% (Middle Bakken) and 41.4% (Three Forks). Details, including how days on production enter the rate, are in [BACKTEST.md](BACKTEST.md).

### Try it

[https://free-eur-predictor.replit.app/](https://free-eur-predictor.replit.app/)

```bash
pip install -r requirements.txt
streamlit run app.py
```

Or:

```bash
python run_eur.py sample_well.csv --days=45
```

Upload a Texas RRC lease production CSV, or a file with `days` and `rate_bblpd`. The sample well is daily rates; the button in the app loads it.
