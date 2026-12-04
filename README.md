# Early-life oil EUR

EUR from the first 30 to 180 days of production. The web app and `run_eur.py` call the same model, `EURPredictor` in `src/eur_predictor.py`.

With two or more rates the decline is modified Duong. m comes from a play prior, and a is fit on the window and shrunk toward that prior. The curve switches to exponential at a 6% effective annual terminal decline and stops at 50 bbl/d or 30 years. After the last fitted day the rate is multiplied by a play-and-window scale chosen on other wells, then shrunk toward 1. One rate on a window of 60 days or longer is not scaled that way. A 30-day one-rate forecast first multiplies the observed rate by `s * (median rate / this rate) ** w`, with `s`, `w`, and the median chosen on other wells, then draws the hyperbolic type curve through that rate. The factor is capped at 20. For oil, EUR is the 36-month forecast times the per-play ratio of reference EUR to actual 36-month oil stored in the prior. The curve through month 36 is unchanged. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches that EUR. MBO is barrels / 1,000. Bone Spring at 60 days stays on the modified hyperbolic, then blends it with the 30-day anchored type curve. The shipped prior uses an anchor share of 0.50. A share has to leave every horizon, including late-life EUR, no worse than the unblended hyperbolic, and the equal-weight sum of those horizons wins. At 90 days the shipped prior is a Duong share of 0.75 with m = 1.45 and a shrunk toward 8 at strength 8. At 180 days the shipped prior is m = 1.15 with a shrunk toward 1 at strength 8, and the unconstrained share is 0.40. Those Bone Spring values, and the priors for Middle Bakken, Three Forks, Midland, and the DJ Basin, are the priors shipped on main. Wolfcamp and Eagle Ford keep a retune fit on this well set. Gas and water use the priors shipped on main.

One rate cannot identify the decline. The app then scales a type curve through a rate and says it is a prior, not a fit. At 30 days the curve is the hyperbolic prior, and the rate is the observed rate moved toward the play median as above. At 60 days and longer it is the play's modified Duong profile: m and a come from the other wells, and only the rate level is scaled to the observed point. On a partial first month, that month of the forecast is scaled by days on production. In the model result, `qi`, `di`, and `b` are Duong `q1`, `a`, and `m` when the fit is Duong. On the 90-day Bone Spring blend they stay the hyperbolic qi, di, and b, and `q1`, `a`, `m`, and `blend_weight` carry the Duong side. On the 60-day blend, qi, di, and b stay the hyperbolic fit and `blend_weight` is the anchor share. On the 180-day blend, qi, di, and b are the modified Duong q1, a, and m, and `blend_weight` is the unconstrained share. The app labels them that way.

The page plots actual rates, the model fit through the fit window, the P50 forecast, a shaded P90 to P10 band, and the modified Arps baseline (the modified hyperbolic PHDwin and ARIES expose, without the play prior). A lower panel shows cumulative volume. The band comes from the scoreboard row for the play, stream, and fit window you select. P50 is the model EUR divided by (1 + median signed percent error / 100). The band is only as wide as that scoreboard row. See [Error band](#error-band).

Median absolute percent error on 36-month cumulative oil is in [BACKTEST.md](BACKTEST.md). The app rows apply the shipped priors to every well in the expanded set. They are not a new held-out search. Baselines are not held out.

| Play | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- |
| Wolfcamp | 40.3% | 38.7% | 27.6% | 15.8% |
| Bone Spring | 55.5% | 34.2% | 27.5% | 20.6% |
| Eagle Ford | 32.4% | 25.9% | 17.4% | 10.2% |
| Middle Bakken | 28.8% | 29.4% | 24.4% | 20.6% |
| Three Forks | 24.9% | 29.2% | 25.5% | 19.1% |
| Midland | 27.5% | 22.1% | 18.2% | 12.2% |
| DJ Basin | 32.9% | 30.3% | 18.4% | 18.5% |

At 180 days the app is ahead of Duong on Wolfcamp (15.8% vs 23.2%), Bone Spring (20.6% vs 23.7%), Eagle Ford (10.2% vs 17.2%), Middle Bakken (20.6% vs 32.6%), Three Forks (19.1% vs 30.9%), Midland (12.2% vs 15.8%), and DJ Basin (18.5% vs 31.8%). At 90 days the app is ahead of Duong on Wolfcamp (27.6% vs 46.2%), Bone Spring (27.5% vs 48.9%), Eagle Ford (17.4% vs 36.0%), Middle Bakken (24.4% vs 42.6%), Three Forks (25.5% vs 42.9%), Midland (18.2% vs 41.0%), and DJ Basin (18.4% vs 67.2%). Duong is not scored at 30 or 60 days. The app beats Duong and SEPD in every scored oil cell, including Three Forks at 12 months on a 90-day fit: 20.7% against 25.2% for Duong. It does not beat modified Arps in every cell. Bone Spring at 12 months on a 60-day fit is 31.5% against Arps 29.9%. Wolfcamp at 12 months on a 60-day fit is 33.6% against Arps 32.5%. On 36-month oil and late-life EUR the app is ahead of modified Arps, Duong, and SEPD in every play and window. The largest move versus the frozen main priors, on this same well set, is +1.6 points (Wolfcamp 30-day late-life EUR).

Gas uses that same model on the gas stream. Water uses it where the public file reports water (Middle Bakken, Three Forks, and the DJ Basin). The gas and water priors are the files shipped on main, applied to every well. Texas RRC oil leases have casinghead gas and no water column. Two Wolfcamp leases and one Eagle Ford lease reported no casinghead gas and are not in the gas rows. Median absolute percent error on 36-month cumulative volume:

| Play | Stream | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- | --- |
| Wolfcamp | Gas | 45.9% | 50.5% | 40.5% | 26.5% |
| Bone Spring | Gas | 58.9% | 40.3% | 40.9% | 25.5% |
| Eagle Ford | Gas | 44.1% | 35.5% | 31.5% | 26.4% |
| Middle Bakken | Gas | 35.4% | 52.5% | 49.8% | 41.9% |
| Three Forks | Gas | 39.8% | 43.8% | 37.6% | 26.0% |
| Midland | Gas | 46.1% | 64.4% | 46.7% | 40.0% |
| DJ Basin | Gas | 37.2% | 40.7% | 36.0% | 38.3% |
| Middle Bakken | Water | 31.9% | 32.9% | 26.4% | 17.1% |
| Three Forks | Water | 25.8% | 33.6% | 27.9% | 18.4% |
| DJ Basin | Water | 94.7% | 46.1% | 34.1% | 26.9% |

Bias, late-life EUR, and the Arps, Duong, and SEPD columns are in [BACKTEST.md](BACKTEST.md). On late-life gas EUR the app is ahead of modified Arps and Duong in every scored cell. On 36-month gas it misses modified Arps at Middle Bakken 60 days (52.5% vs 46.9%), Middle Bakken 90 days (49.8% vs 46.4%), and Midland 60 days (64.4% vs 48.3%). It also misses Arps at 12 months in other cells, including Bone Spring at 60 days (35.3% vs 32.8%) and at 90 days (30.5% vs 25.1%, which also loses to Duong 27.9% and SEPD 24.5%). It misses Duong at Middle Bakken 180 days (41.9% vs 40.0%) and Midland 180 days (40.0% vs 32.1%). A forecast that multiplies the oil curve by early-life gas/oil beat the direct gas fit on 12 of 56 cells, so the app does not use it. DJ Basin water uses the same prior as main. Applied to every well, the 60-day fit is 46.1% against 63.5% for modified Arps. The old 75.3% figure was the held-out board, not this shipped prior.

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

Late-life EUR in the hindcast is cumulative oil through the last reported month plus an exponential tail on the last 24 months, at least 12 of them producing. The tail is floored at a 6% effective annual decline and stops at 50 bbl/d or 40 years. It does not require 108 months of measured cumulative. A well under 108 months still gets that reference. The published EUR rows include those wells. On the 124 Wolfcamp wells under 108 months, 71% are already at 50 bbl/d, so the median tail is zero. The 90th percentile tail there is 21% of the reference. Wells with at least 108 months: Wolfcamp 116 of 240, Bone Spring 62 of 222, Eagle Ford 141 of 240, Middle Bakken 120 of 120, Three Forks 120 of 120, Midland 240 of 240, and DJ Basin 120 of 120. [BACKTEST.md](BACKTEST.md) reports late-life EUR on every well and again on the 108-month subset. On 36-month oil the errors are smaller, and the app quotes that row beside the EUR band.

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
