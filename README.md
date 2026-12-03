# Free EUR Predictor

EUR for an oil or gas rate series. The web app and `run_eur.py` call the same model, `EURPredictor` in `src/eur_predictor.py`.

With two or more rates the decline is modified Duong. The exponent comes from a play prior, and the fit shrinks toward that prior. It switches to exponential at a 6% effective annual terminal decline and stops at 50 bbl/d or 30 years. EUR is the integral of that rate. For oil, that integral is barrels, and MBO is barrels / 1,000. Bone Spring keeps the modified hyperbolic, because the Duong prior did not improve that play without hurting another horizon.

One rate cannot identify the decline. The app then scales a type curve through that rate and says it is a prior, not a fit. On a partial first month, that month of the forecast is scaled by days on production.

Held-out median absolute percent error on 36-month cumulative oil is in [BACKTEST.md](BACKTEST.md). The app rows are 5-fold by well. Baselines are not.

| Play | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- |
| Wolfcamp | 58.4% | 31.8% | 25.2% | 14.8% |
| Bone Spring | 55.8% | 63.6% | 65.7% | 29.1% |
| Middle Bakken | 53.2% | 34.4% | 24.6% | 20.4% |
| Three Forks | 47.7% | 33.1% | 38.1% | 17.2% |

At 180 days the app is ahead of Duong on Wolfcamp (14.8% vs 25.6%), Middle Bakken (20.4% vs 34.8%), and Three Forks (17.2% vs 31.9%). Bone Spring stays at 29.1%, and Duong is 25.1% there. At 90 days the app is ahead of Duong on Wolfcamp (25.2% vs 51.6%) and Middle Bakken (24.6% vs 47.8%). Three Forks is 38.1% vs Duong 38.8%. Bone Spring is 65.7% vs Duong 51.9%. Duong is not scored at 30 or 60 days.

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
