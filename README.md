# Early-life oil EUR

EUR from the first 30 to 180 days of production. The web app and `run_eur.py` call the same model, `EURPredictor` in `src/eur_predictor.py`.

With two or more rates the decline is modified Duong. m comes from a play prior, and a is fit on the window and shrunk toward that prior. The curve switches to exponential at a 6% effective annual terminal decline and stops at 50 bbl/d or 30 years. After the last fitted day the rate is multiplied by a play-and-window scale chosen on other wells. Oil and water shrink that scale toward 1. Gas keeps the raw scale when the training search pins it to the top of the grid, because gas/oil rises after the fit window and shrinking that capped scale was leaving it on the table. An interior gas scale still shrinks. One rate on a window of 60 days or longer is not scaled that way. A Wolfcamp well with first production in 2018 or later takes one more factor after the fitted day, including a one-rate fit. The factor is chosen on the other wells of that vintage and window. It has to move their training 36-month bias toward zero by more than 2 points, without raising the training 12-month error by more than 0.5 points or any other training horizon by more than 1 point. It is not shrunk toward 1. On every Wolfcamp well the same rule chooses 1.18 at 30 days, 1.06 at 60 days, 1.22 at 90 days, and 1.00 at 180 days, and those are the factors in the shipped prior. The scoreboard uses each training fold's own choice. A 30-day one-rate forecast first multiplies the observed rate by `s * (median rate / this rate) ** w`, with `s`, `w`, and the median chosen on other wells, then draws the hyperbolic type curve through that rate. The factor is capped at 20. For oil, EUR is the 36-month forecast times the per-play ratio of reference EUR to actual 36-month oil stored in the prior. The curve through month 36 is unchanged. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches that EUR. MBO is barrels / 1,000. Bone Spring at 60 days stays on the modified hyperbolic, then blends it with the 30-day anchored type curve. On the scoreboard the anchor share is chosen on the other wells of each fold. It has to stay within 2 points of the unblended curve on every horizon, and the lowest equal-weight sum of the 12-, 24-, 36-month, and late-life EUR errors wins. With the re-chosen anchor, the same rule on every Bone Spring well chooses 0.20, and that is the share on the scoreboard and in the shipped file. At 90 days the shipped prior is a Duong share of 0.75 with m = 1.45 and a shrunk toward 8 at strength 8. At 180 days the shipped prior is m = 1.15 with a shrunk toward 1 at strength 8, and the unconstrained share is 0.40. Those Bone Spring values, and the priors for Middle Bakken, Three Forks, Midland, and the DJ Basin, are the priors shipped on main. Wolfcamp and Eagle Ford in the shipped file are a retune fit on this well set. The scoreboard does not read that file. It re-chooses Wolfcamp and Eagle Ford on each training fold and keeps the other plays on main's structural prior, with the training-fold statistics refit on the other wells.

One rate cannot identify the decline. The app then scales a type curve through a rate and says it is a prior, not a fit. At 30 days the curve is the hyperbolic prior, and the rate is the observed rate moved toward the play median as above. At 60 days and longer it is the play's modified Duong profile: m and a come from the other wells, and only the rate level is scaled to the observed point. On a partial first month, that month of the forecast is scaled by days on production. In the model result, `qi`, `di`, and `b` are Duong `q1`, `a`, and `m` when the fit is Duong. On the 90-day Bone Spring blend they stay the hyperbolic qi, di, and b, and `q1`, `a`, `m`, and `blend_weight` carry the Duong side. On the 60-day blend, qi, di, and b stay the hyperbolic fit and `blend_weight` is the anchor share. On the 180-day blend, qi, di, and b are the modified Duong q1, a, and m, and `blend_weight` is the unconstrained share. The app labels them that way.

The page plots actual rates, the model fit through the fit window, the P50 forecast, a shaded P90 to P10 band, and the modified Arps baseline (the modified hyperbolic PHDwin and ARIES expose, without the play prior). A lower panel shows cumulative volume. The band comes from the held-out scoreboard row for the play, stream, and fit window you select. P50 is the model EUR divided by (1 + median signed percent error / 100). The band is only as wide as that scoreboard row. See [Error band](#error-band).

Held-out median absolute percent error on 36-month cumulative oil is in [BACKTEST.md](BACKTEST.md). The app rows are 5-fold by well, seed 4860. A scored well used a prior fit on the other folds. Baselines are not held out.

| Play | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- |
| Wolfcamp | 39.3% | 36.2% | 29.7% | 15.7% |
| Bone Spring | 44.7% | 38.2% | 27.1% | 19.7% |
| Eagle Ford | 37.0% | 24.9% | 17.5% | 10.1% |
| Middle Bakken | 28.0% | 29.3% | 23.9% | 20.2% |
| Three Forks | 24.6% | 28.3% | 23.2% | 19.1% |
| Midland | 30.2% | 21.9% | 18.1% | 12.4% |
| DJ Basin | 40.9% | 26.1% | 18.4% | 18.0% |

At 180 days the app is ahead of Duong on Wolfcamp (15.7% vs 23.2%), Bone Spring (19.7% vs 23.7%), Eagle Ford (10.1% vs 17.2%), Middle Bakken (20.2% vs 32.6%), Three Forks (19.1% vs 30.9%), Midland (12.4% vs 15.8%), and DJ Basin (18.0% vs 31.8%). At 90 days the app is ahead of Duong on Wolfcamp (29.7% vs 46.2%), Bone Spring (27.1% vs 48.9%), Eagle Ford (17.5% vs 36.0%), Middle Bakken (23.9% vs 42.6%), Three Forks (23.2% vs 42.9%), Midland (18.1% vs 41.0%), and DJ Basin (18.4% vs 67.2%). Duong is not scored at 30 or 60 days. The app beats Duong in every scored oil cell, including Three Forks at 12 months on a 90-day fit: 19.1% against 25.2% for Duong. It is also ahead of modified Arps in every scored oil cell. Bone Spring at 12 months on a 60-day fit is 29.4% against Arps 29.9%. Wolfcamp at 12 months on a 60-day fit is 29.6% against Arps 32.5%. On 36-month oil and late-life EUR the app is ahead of modified Arps, Duong, and SEPD in every play and window.

This oil board is a re-run of the committed scorer. The previous file's Bone Spring 60-day forecasts tracked the full-sample anchor share of 0.20. The fold search selects 0, 0.10, 0.20, 0.20, and 0.20, because fold 0's training 12-month error rises by more than 2 points at every positive share. Oil cells that moved by more than 0.5 points: Bone Spring 60-day 36-month 48.62 to 38.23 and EUR 49.22 to 43.99 (the corrected baseline then kept a flow blend), Bone Spring 60-day 12-month 31.54 to 32.54, Middle Bakken 30-day 36-month 27.06 to 27.99, 60-day 12-month 21.31 to 23.12, 60-day 24-month 26.78 to 25.92, 60-day 36-month 29.88 to 29.31, 60-day EUR 37.09 to 38.66, 90-day 12-month 18.91 to 19.60, 90-day 36-month 25.47 to 23.89, 90-day EUR 34.76 to 33.77, 180-day 24-month 19.44 to 18.25, 180-day 36-month 23.57 to 20.20, and 180-day EUR 32.30 to 30.39. The last-rate re-level is on top of that board. It moves Wolfcamp 60-day 36-month oil from 38.56 to 36.53, Eagle Ford from 25.83 to 24.87, and the DJ Basin from 30.18 to 26.07. The largest step the other way is Middle Bakken 180-day EUR, 30.39 to 31.28. Bone Spring oil at 60 days is then re-anchored to the last observed rate through day 365, and those barrels are given back by day 730. The 12-month cell moves from 32.54 to 29.37, ahead of modified Arps at 29.95. No other current-app cell moves, and the 108-month Bone Spring EUR subset stays 45.4.

Gas uses that same model on the gas stream. Water uses it where the public file reports water (Middle Bakken, Three Forks, and the DJ Basin). The gas and water priors are the files shipped on main, applied to every well. Texas RRC oil leases have casinghead gas and no water column. Two Wolfcamp leases and one Eagle Ford lease reported no casinghead gas and are not in the gas rows. Median absolute percent error on 36-month cumulative volume:

| Play | Stream | 30-day fit | 60-day fit | 90-day fit | 180-day fit |
| --- | --- | --- | --- | --- | --- |
| Wolfcamp | Gas | 45.8% | 50.5% | 40.3% | 34.2% |
| Bone Spring | Gas | 56.8% | 43.8% | 37.1% | 28.4% |
| Eagle Ford | Gas | 44.0% | 33.9% | 26.9% | 24.1% |
| Middle Bakken | Gas | 45.3% | 44.2% | 40.2% | 31.4% |
| Three Forks | Gas | 43.1% | 43.4% | 37.8% | 26.0% |
| Midland | Gas | 44.0% | 46.9% | 40.2% | 35.5% |
| DJ Basin | Gas | 41.8% | 47.5% | 38.5% | 40.0% |
| Middle Bakken | Water | 34.0% | 32.4% | 26.5% | 20.3% |
| Three Forks | Water | 31.6% | 27.1% | 25.8% | 19.6% |
| DJ Basin | Water | 98.9% | 75.3% | 38.1% | 28.1% |

Bias, late-life EUR, and the Arps, Duong, and SEPD columns are in [BACKTEST.md](BACKTEST.md). Oil scores every well at 12, 24, and 36 months, including a rising two-point window, which uses the one-point prior the app returns. Modified Arps, Duong, and SEPD skip wells they cannot fit. The Scored column says how many. Gas and water on this board are the held-out search from main's code on the expanded wells, because this branch's gas and water re-search was more than 2 points worse. On 36-month gas the app misses modified Arps at Bone Spring 60 days (43.8% vs 42.8%) and DJ Basin 60 days (47.5% vs 47.4%) and 90 days (38.5% vs 37.7%). It misses Duong at Wolfcamp 180 days (34.2% vs 32.9%) and Midland 180 days (35.5% vs 32.1%). Across 12, 24, and 36 months and late-life EUR, modified Arps also beats the app on Bone Spring 60-day 12, 24, and 36 months, Bone Spring 90-day 12 months (30.5% vs 25.1%), Wolfcamp 90-day and 180-day 12 months, Midland 60-day and 90-day 12 months, and the DJ Basin at 60-day 36 months, 90-day 12 and 36 months, and 180-day 12 and 24 months. Bone Spring at 90 days is where gas/oil rises from about 1.2 to 2.0 by month 12. The training search pins that tail to the top of the grid. Applying it from the end of the fit lifts month 12 on the long wells, which were already high. The extra scale now stays at the shrunk 1.055 through day 365 and ramps to a late scale, chosen on the other wells, by day 730. Month 12 stays 30.5%. 24-month error moves from 37.2% to 33.3% (ahead of Arps at 36.3%), 36-month from 40.9% to 37.1%, and late-life EUR from 50.7% to 47.3%. On the wells with at least 108 months, month 12 stays 28.2%, 24-month moves from 36.4% to 33.7%, 36-month from 40.0% to 38.8%, and late-life EUR from 50.4% to 47.5%. A forecast that multiplies the oil curve by early-life gas/oil beat the direct gas fit on 7 of 56 cells, so the app does not use it. DJ Basin water at 60 days is 75.3% against 63.5% for modified Arps, on all 120 wells.

Three cells blend that forecast with a late-life flow regime. The blend is kept only when held-out late-life EUR median absolute error falls by at least 2 points, no horizon is more than 2 points worse, absolute EUR bias does not grow by more than 10 points, and a play with wells under 108 months does not get worse on that subset. The page weight is that same rule on every well of the play. Oil: Three Forks at 90 days, weight 0.1, EUR 33.9% to 32.0%, bias −17.8 to −16.0. Bone Spring at 60 days, weight 0.4, EUR 55.0% to 44.0%, bias +20.3 to −15.3. Gas: Midland at 90 days, weight 0.1, EUR 54.1% to 51.5%, bias +2.9 to −6.4; Wolfcamp at 60 days, weight 0.2, EUR 63.9% to 61.6%, bias −31.7 to −38.2. Wolfcamp's 108-month EUR moves from 61.6% to 59.5%.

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
