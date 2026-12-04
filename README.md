# Early-life oil EUR

EUR from the first 30 to 180 days of production. The web app and `run_eur.py` call the same model, `EURPredictor` in `src/eur_predictor.py`.

With two or more rates the decline is modified Duong. m comes from a play prior, and a is fit on the window and shrunk toward that prior. The curve switches to exponential at a 6% effective annual terminal decline and stops at 50 bbl/d or 30 years. After the last fitted day the rate is multiplied by a play-and-window scale chosen on other wells, then shrunk toward 1. One rate on a window of 60 days or longer is not scaled that way. A 30-day one-rate forecast first multiplies the observed rate by `s * (median rate / this rate) ** w`, with `s`, `w`, and the median chosen on other wells, then draws the hyperbolic type curve through that rate. The factor is capped at 20. For oil, EUR is the 36-month forecast times a held-out per-play ratio of reference EUR to actual 36-month oil. The curve through month 36 is unchanged. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches that EUR. MBO is barrels / 1,000. Bone Spring at 60 days stays on the modified hyperbolic, then blends it with the 30-day anchored type curve. The anchor share is chosen on the other wells of each fold: 0.10, 0.20, 0.20, 0.20, and 0.20. The prior shipped for the app, fit on every Bone Spring well, uses an anchor share of 0.20. At 90 days the training folds do not share one cell. The Duong shares are 0.75 (m = 1.15, a toward 1, strength 8), 0.85 (m = 1.15, a toward 1, strength 8), 0.80 (m = 1.15, a toward 1, strength 8), 0.80 (m = 1.15, a toward 1, strength 8), and 0.75 (m = 1.45, a toward 8, strength 8). The prior shipped for the app is a Duong share of 0.80 with m = 1.15 and a shrunk toward 1 at strength 8. At 180 days it is modified Duong blended with an unconstrained Duong fit on that window. The modified-Duong prior is chosen on that window alone. The prior shipped for the app is m = 1.45 with a shrunk toward 8 at strength 8, and the unconstrained share shipped for the app is 0.45. The scoreboard folds pick modified Duong, then unconstrained shares of 0.45, 0.60, 0.50, 0.60, and 0.50.

One rate cannot identify the decline. The app then scales a type curve through a rate and says it is a prior, not a fit. At 30 days the curve is the hyperbolic prior, and the rate is the observed rate moved toward the play median as above. At 60 days and longer it is the play's modified Duong profile: m and a come from the other wells, and only the rate level is scaled to the observed point. On a partial first month, that month of the forecast is scaled by days on production. In the model result, `qi`, `di`, and `b` are Duong `q1`, `a`, and `m` when the fit is Duong. On the 90-day Bone Spring blend they stay the hyperbolic qi, di, and b, and `q1`, `a`, `m`, and `blend_weight` carry the Duong side. On the 60-day blend, qi, di, and b stay the hyperbolic fit and `blend_weight` is the anchor share. On the 180-day blend, qi, di, and b are the modified Duong q1, a, and m, and `blend_weight` is the unconstrained share. The app labels them that way.

The page plots actual rates, the model fit through the fit window, the P50 forecast, a shaded P90 to P10 band, and the modified Arps baseline (the modified hyperbolic PHDwin and ARIES expose, without the play prior). A lower panel shows cumulative volume. The band comes from the held-out error distribution for the play, stream, and fit window you select. P50 is the model EUR divided by (1 + median signed percent error / 100). The band is only as wide as that scoreboard row. See [Error band](#error-band).

Held-out median absolute percent error on 36-month cumulative oil is in [BACKTEST.md](BACKTEST.md). The app rows are 5-fold by well. Baselines are not.

| Play | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- |
| Wolfcamp | 41.1% | 38.6% | 30.5% | 15.8% |
| Bone Spring | 48.0% | 50.6% | 28.1% | 19.8% |
| Eagle Ford | 37.0% | 25.8% | 17.5% | 10.1% |
| Middle Bakken | 27.1% | 29.9% | 25.5% | 23.6% |
| Three Forks | 24.4% | 28.0% | 24.6% | 18.5% |
| Midland | 29.7% | 21.9% | 18.1% | 12.4% |
| DJ Basin | 39.5% | 30.2% | 18.4% | 18.0% |

At 180 days the app is ahead of Duong on Wolfcamp (15.8% vs 23.2%), Bone Spring (19.8% vs 23.7%), Eagle Ford (10.1% vs 17.2%), Middle Bakken (23.6% vs 32.6%), Three Forks (18.5% vs 30.9%), Midland (12.4% vs 15.8%), and DJ Basin (18.0% vs 31.8%). At 90 days the app is ahead of Duong on Wolfcamp (30.5% vs 46.2%), Bone Spring (28.1% vs 48.9%), Eagle Ford (17.5% vs 36.0%), Middle Bakken (25.5% vs 42.6%), Three Forks (24.6% vs 42.9%), Midland (18.1% vs 41.0%), and DJ Basin (18.4% vs 67.2%). Duong is not scored at 30 or 60 days. The app beats Duong in every scored cell, including Three Forks at 12 months on a 90-day fit: 19.8% against 25.2% for Duong. It does not beat modified Arps in every cell. Bone Spring at 12 months is 31.7% against Arps 29.9% on a 60-day fit and 24.5% against 24.0% on a 90-day fit. Wolfcamp at 12 months on a 60-day fit is 33.9% against Arps 32.5%. On 36-month oil and late-life EUR the app is ahead of modified Arps in every play and window.

Gas uses that same model on the gas stream, with priors held out on gas. Water uses it where the public file reports water (Middle Bakken, Three Forks, and the DJ Basin). Texas RRC oil leases have casinghead gas and no water column. Two Wolfcamp leases and one Eagle Ford lease reported no casinghead gas and are not in the gas rows. Median absolute percent error on 36-month cumulative volume, on the expanded well set:

| Play | Stream | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- | --- |
| Wolfcamp | Gas | 45.8% | 53.6% | 40.3% | 34.2% |
| Bone Spring | Gas | 56.8% | 43.8% | 39.8% | 28.4% |
| Eagle Ford | Gas | 44.0% | 33.9% | 26.9% | 24.1% |
| Middle Bakken | Gas | 45.3% | 44.2% | 40.2% | 31.4% |
| Three Forks | Gas | 43.1% | 43.4% | 37.8% | 26.0% |
| Midland | Gas | 44.0% | 46.9% | 43.1% | 35.5% |
| DJ Basin | Gas | 41.8% | 47.5% | 38.5% | 40.0% |
| Middle Bakken | Water | 34.0% | 32.4% | 26.5% | 20.3% |
| Three Forks | Water | 31.6% | 27.1% | 25.8% | 19.6% |
| DJ Basin | Water | 98.9% | 75.3% | 38.1% | 28.1% |

Bias, late-life EUR, and the Arps, Duong, and SEPD columns are in [BACKTEST.md](BACKTEST.md). On late-life gas EUR the app is ahead of modified Arps and Duong in every scored cell. On 36-month gas it misses modified Arps in several cells, including Bone Spring at 60 days (43.8% vs 42.8%) and Wolfcamp at 180 days against Duong (34.2% vs 32.9%). Midland gas at 180 days is 35.5% against 32.1% for Duong. A forecast that multiplies the oil curve by early-life gas/oil beat the direct gas fit on 7 of 56 cells, so the app does not use it. DJ Basin water is unchanged, because those wells were not added to: the 60-day fit is still 75.3% against 63.5% for modified Arps.

## Error band

The scoreboard's percent error is (forecast - actual) / actual * 100. Positive means the forecast was high. P10 and P90 in those tables are the 10th and 90th percentiles of that signed error.

The app inverts them. For a model EUR F and a signed error e:

```
outcome = F / (1 + e / 100)
```

The high case, labeled P10, uses the 10th percentile of signed error. The low case, labeled P90, uses the 90th percentile. P50 is the bias-corrected median, F / (1 + bias / 100), not the raw model EUR. The model EUR is shown beside it. A tail that is unbounded or wider than 5 times P50 is shown as above or below that cap, so the displayed numbers stay P90 <= P50 <= P10.

The page uses the late-life EUR row when its tails stay within 5 times that median. Otherwise it uses 36-month cumulative oil.

On the chart, P90, P50, and P10 start at the model rate at the end of the fit and at the oil already produced. The scoreboard correction ramps in over the next 12 months, and the integral to the economic limit still matches those EUR outcomes. It is not an uncertainty on each day's rate.

The row is late-life EUR for the current model, the play you select, and the fit window (30, 60, 90, or 180 days). Plays in the scoreboard are Wolfcamp, Bone Spring, Eagle Ford, Middle Bakken, Three Forks, Midland, and DJ Basin. If the published P10 signed error is -100%, the high case is not a finite multiple and the app says so.

The numbers are 5-fold held out by well. The curve on the page uses the shipped play prior, fit on the whole play. A scored well used a prior fit on the other folds.

Late-life EUR in the hindcast is cumulative oil through the last reported month plus an exponential tail. It is not measured ultimate recovery. On 36-month oil the errors are smaller, and the app quotes that row beside the EUR band. Both sets of numbers are in [BACKTEST.md](BACKTEST.md).

## Try it

[https://free-eur-predictor.replit.app/](https://free-eur-predictor.replit.app/)

```bash
pip install -r requirements.txt
streamlit run app.py
```

Or:

```bash
python run_eur.py sample_well.csv --days=45
```

Upload a Texas RRC lease production CSV (monthly or daily, oil required, gas and water optional), or a file with `days` and `rate_bblpd`. Column names are matched loosely (`Oil (BBL)`, `BOPD`, `LEASE_OIL_PROD_VOL`, and the usual RRC headers). The sample well is daily rates. The "Try the sample well" button on the main page loads it. Gas and water are in the stream picker, the chart, and the CSV and PDF only for a play that has a held-out row for that stream. The results page downloads the forecast as a CSV and a one-page PDF. Both use the model EUR, and P90, P50, and P10 when that row exists. The CSV is monthly: date and month, actual rate and cumulative where the file has them, then P90, P50, P10, and modified Arps rate and cumulative. Its header also records the well, play, fit window, and model version (the git short SHA when the checkout has one). The PDF is one page: the same rate and cumulative charts, that EUR table, the scoreboard line for the play and fit window, and a one-line method note. Matplotlib writes the PDF. It is already in `requirements.txt` and `pyproject.toml`.
