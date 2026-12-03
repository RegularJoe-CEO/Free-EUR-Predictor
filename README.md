# Early-life oil EUR

EUR from the first 30 to 180 days of production. The web app and `run_eur.py` call the same model, `EURPredictor` in `src/eur_predictor.py`.

With two or more rates the decline is modified Duong. m comes from a play prior, and a is fit on the window and shrunk toward that prior. The curve switches to exponential at a 6% effective annual terminal decline and stops at 50 bbl/d or 30 years. After the last fitted day the rate is multiplied by a play-and-window scale chosen on other wells, then shrunk toward 1. One rate on a window of 60 days or longer is not scaled that way. A 30-day one-rate forecast first multiplies the observed rate by `s * (median rate / this rate) ** w`, with `s`, `w`, and the median chosen on other wells, then draws the hyperbolic type curve through that rate. The factor is capped at 20. For oil, EUR is the 36-month forecast times a held-out per-play ratio of reference EUR to actual 36-month oil. The curve through month 36 is unchanged. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches that EUR. MBO is barrels / 1,000. Bone Spring at 60 days stays on the modified hyperbolic, then blends it with the 30-day anchored type curve. The anchor share is chosen on the other wells of each fold: 0.35, 0.35, 0.65, 0.40, and 0.50. The prior shipped for the app, fit on every Bone Spring well, uses an anchor share of 0.50. At 90 days it is a fixed blend: 0.75 modified Duong (m = 1.45, a shrunk toward 8) and 0.25 modified hyperbolic. At 180 days it is modified Duong blended with an unconstrained Duong fit on that window. The modified-Duong prior is chosen on that window alone. The prior shipped for the app is m = 1.15 with a shrunk toward 1 at strength 8, and the unconstrained share shipped for the app is 0.40. Every scoreboard fold picks modified Duong, then an unconstrained share of 0.40, 0.35, 0.20, 0.35, and 0.90.

One rate cannot identify the decline. The app then scales a type curve through a rate and says it is a prior, not a fit. At 30 days the curve is the hyperbolic prior, and the rate is the observed rate moved toward the play median as above. At 60 days and longer it is the play's modified Duong profile: m and a come from the other wells, and only the rate level is scaled to the observed point. On a partial first month, that month of the forecast is scaled by days on production. In the model result, `qi`, `di`, and `b` are Duong `q1`, `a`, and `m` when the fit is Duong. On the 90-day Bone Spring blend they stay the hyperbolic qi, di, and b, and `q1`, `a`, `m`, and `blend_weight` carry the Duong side. On the 60-day blend, qi, di, and b stay the hyperbolic fit and `blend_weight` is the anchor share. On the 180-day blend, qi, di, and b are the modified Duong q1, a, and m, and `blend_weight` is the unconstrained share. The app labels them that way.

The page plots actual rates, the model fit through the fit window, the P50 forecast, a shaded P90 to P10 band, and the modified Arps baseline (the modified hyperbolic PHDwin and ARIES expose, without the play prior). A lower panel shows cumulative oil. For oil the band comes from the held-out error distribution for the play and fit window you select. P50 is the model EUR divided by (1 + median signed percent error / 100). The band is only as wide as that scoreboard row. See [Error band](#error-band).

Held-out median absolute percent error on 36-month cumulative oil is in [BACKTEST.md](BACKTEST.md). The app rows are 5-fold by well. Baselines are not.

| Play | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- |
| Wolfcamp | 38.0% | 28.0% | 22.9% | 14.6% |
| Bone Spring | 48.7% | 38.6% | 27.1% | 21.1% |
| Eagle Ford | 41.9% | 38.8% | 20.3% | 10.8% |
| Middle Bakken | 33.2% | 33.7% | 24.6% | 21.4% |
| Three Forks | 26.7% | 33.5% | 37.0% | 18.3% |
| Midland | 30.4% | 24.6% | 21.2% | 12.1% |
| DJ Basin | 39.5% | 30.2% | 18.4% | 18.0% |

At 180 days the app is ahead of Duong on Wolfcamp (14.6% vs 26.5%), Bone Spring (21.1% vs 25.9%), Eagle Ford (10.8% vs 18.8%), Middle Bakken (21.4% vs 34.8%), Three Forks (18.3% vs 31.9%), Midland (12.1% vs 15.2%), and DJ Basin (18.0% vs 31.8%). At 90 days the app is ahead of Duong on Wolfcamp (22.9% vs 51.6%), Bone Spring (27.1% vs 50.8%), Eagle Ford (20.3% vs 47.8%), Middle Bakken (24.6% vs 47.8%), Midland (21.2% vs 41.8%), and DJ Basin (18.4% vs 67.2%). Three Forks is 37.0% vs Duong 38.8%. Duong is not scored at 30 or 60 days. The one cell that still loses is Three Forks at 12 months on a 90-day fit: the app is 25.3% against 21.0% for Duong. Midland and DJ Basin do not lose a scored cell to modified Arps or Duong. The five plays that were already on the scoreboard match main on every current-app cell. Their EUR ratio is shrunk inside that fixed group, so adding these two basins does not move them.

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

Upload a Texas RRC lease production CSV (monthly or daily, oil required, gas and water optional), or a file with `days` and `rate_bblpd`. Column names are matched loosely (`Oil (BBL)`, `BOPD`, `LEASE_OIL_PROD_VOL`, and the usual RRC headers). The sample well is daily rates. The "Try the sample well" button on the main page loads it. The results page downloads the forecast as a CSV and a one-page PDF. Both use the model EUR, P90, P50, P10, and Arps EUR shown on the page. The CSV is monthly: date and month, actual oil rate and cumulative where the file has them, then P90, P50, P10, and modified Arps rate and cumulative. Its header also records the well, play, fit window, and model version (the git short SHA when the checkout has one). The PDF is one page: the same rate and cumulative charts, that EUR table in MBO, the scoreboard line for the play and fit window, and a one-line method note. Matplotlib writes the PDF. It is already in `requirements.txt` and `pyproject.toml`.
