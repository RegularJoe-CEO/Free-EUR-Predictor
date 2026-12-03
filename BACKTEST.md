# Backtest scoreboard

Regenerate this file and `backtest/results/scoreboard.csv` from the cached wells with:

```bash
python -m backtest.run_scoreboard
```

Rebuild the cache from the public RRC and NDIC files with:

```bash
python -m backtest.fetch_public
```

The fetch downloads the PDQ dump and the horizontal-permit file into `$BACKTEST_RAW` (default `/tmp/rrc`), and the NDIC monthly workbooks into `$BACKTEST_RAW/ndic`. Those archives are not committed. The scoreboard command reads only `backtest/data/`. `python -m backtest.fetch_public --only ndic` rebuilds the Bakken files and leaves the Texas CSVs in place. `python -m backtest.fetch_public --only midland` rebuilds the Midland files from that same PDQ dump. `python -m backtest.fetch_public --only dj` rebuilds the DJ Basin files from the ECMC downloads in `$BACKTEST_RAW/ecmc`.

## Sample

wolfcamp 120, bone_spring 120, eagle_ford 120 single-well oil leases. Core sample, and those wells are kept: at least 108 continuous months from first oil, first production year 2012-2017, up to 12 wells per year by API, then the longest remaining histories until Wolfcamp and Bone Spring each have 40 wells or that pool runs out. Eagle Ford is cut with that same step. Expansion adds single-well horizontal oil leases from the same gates with at least 36 continuous months, first production year 2008-2023, up to 20 wells per year by API, then the longest remaining histories, until each play has 120 wells or the 36-month pool runs out.

| Play | Wells |
| --- | --- |
| Wolfcamp | 120 |
| Bone Spring | 120 |
| Eagle Ford | 120 |

Middle Bakken 68, Three Forks 47 horizontal wells from NDIC file numbers. The Bakken section records the operator, county, and vintage cut.

| Play | Wells |
| --- | --- |
| Middle Bakken | 68 |
| Three Forks | 47 |

Midland is 120 Spraberry and Wolfcamp single-well leases in six Midland Basin counties. DJ Basin is 120 horizontal Niobrara and Codell wells from the free Colorado ECMC downloads. Both keep at least 108 continuous months from first oil in 2012-2017. The file hashes are `midland` and `dj` in `backtest/data/source.json`.

| Play | Wells |
| --- | --- |
| Midland | 120 |
| DJ Basin | 120 |

## Where the data comes from

Oil volumes are lease-month `LEASE_OIL_PROD_VOL` from the RRC Production Data Query dump (`PDQ_DSV.zip`, table `OG_LEASE_CYCLE_DATA_TABLE`).

* Dump: https://mft.rrc.texas.gov/link/1f5ddb8d-329a-4459-b7f8-177b4f5ee60d
* Layout manual: https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf
* File bytes: 3734056883
* SHA-256: `08c4e2e2b5a3db94890b58714c7cf77ee21d61d3af6365a146d769996e7a2395`

A lease is kept only when `OG_WELL_COMPLETION` lists exactly one API and the RRC horizontal drilling permit file (`daf318`) validates that same API, on that same lease, as an oil well in a Wolfcamp, Bone Spring, or Eagle Ford field. There is no allocation of multi-well leases. Spraberry field names, and field names that cite more than one of those plays, are excluded. Gas-well condensate is not in this scoreboard. Eagle Ford uses the same single-well rule as the Permian plays. The field name has to contain Eagle Ford (`EAGLE FORD` or `EAGLEFORD`) and no other scored play.

* Permits: https://mft.rrc.texas.gov/link/c725637f-6748-47b9-ad74-e0396879d88b
* Layout manual: https://www.rrc.texas.gov/media/yi0p3f3j/horizontaldrillingpermits.pdf
* File bytes: 62712604
* SHA-256: `e787fcbe25970428815943bbd9565d1c11c482184e9a273f9bfc059dd66a3102`

Wolfcamp and Bone Spring are RRC District 08 and 8A (internal district numbers 10 and 11). Eagle Ford is Districts 1, 2, 3, 4, and 5 (internal 01, 02, 03, 04, and 05), which is where the oil horizontal permits in `daf318` sit. Cache built at 2026-12-03T19:18:34Z.

The PDQ lease cycle does not report days on production. Average daily rate is monthly oil divided by the number of calendar days in that month. A well that produced for part of the month is treated as if it produced all month, which pulls the rate down. Months of zero oil after the last month with oil are dropped: the dump writes the still-open reporting cycle as zero on essentially every lease. A zero month between two producing months is kept as a shut-in.

Keeping only single-well leases drops the multi-well allocation leases that hold most modern pad wells. The sample is the population RRC lets you score without inventing an allocation, and it tilts toward leases that stayed one well.

North Dakota Bakken wells are in this cache as Middle Bakken and Three Forks. The workbook URLs, the days-on rate, and the sample rule are in the Bakken section.

## Hindcast

Months are counted from the first month with oil greater than zero. Nominal day windows use the nearest month count, because the source is monthly:

| Nominal window | Months fit | Why |
| --- | --- | --- |
| 30 days | 1 | one calendar month is the closest bin RRC reports |
| 60 days | 2 | two calendar months |
| 90 days | 3 | three calendar months |
| 180 days | 6 | six calendar months |

Each producing month is placed at its calendar midpoint, in days since the start of the first producing month. Shut-in months (oil = 0) stay on that calendar so later midpoints keep the gap, and they are left out of the rate fit. Actual cumulative oil is the sum of reported monthly oil, including zeros. When a month reports days on production between 1 and the calendar length, the rate is monthly oil divided by that count. A missing count, a zero, or a longer count uses the calendar length. NDIC and the Colorado ECMC production reports supply that count. RRC does not, so RRC and Midland rates use the calendar length.

Targets are actual cumulative oil at 12, 24, and 36 months, and a late-life EUR reference. The reference is cumulative oil through the last reported month plus the remaining oil from an exponential decline fit to the last 24 months (at least 12 of them producing). The exponential stops at 50 bbl/d or 40 years. If the fitted tail is flatter than a 6% effective annual decline, or is still rising, the tail is replaced by that 6% floor. Across 360 Texas wells the median share of the late-life EUR reference already produced is 100.0% (P10 99.2%, P90 100.0%). 88.6% of the wells are already at or below 50 bbl/d, so for those wells the reference is the measured cumulative and the tail adds nothing. The 6% tail floor was applied on 36.1% of wells. This reference is not measured ultimate recovery. On a shale well that is still in transient flow, the floor cuts the tail and the exponential ignores a hyperbolic b, so the reference can sit below a real EUR.

Historical audit of the 227-well cache (Wolfcamp, Bone Spring, Middle Bakken, and Three Forks) that this scoreboard expands, checked once against the model EUR and left unchanged. These counts are not recomputed from whatever files the scoreboard loads, so a Texas-only cache still prints this paragraph and does not drop the Three Forks figures. The model uses the same 50 bbl/d limit and the same 6% terminal decline. Its time cap is 10949 days from first production. The reference cap is 40 years from the last producing month. Rebuilding the tail with only the days left until day 10949 changes 1 of those 227 wells, by 2.6% of that well's reference. Median remaining oil is zero: 89.4% of those wells are already at or below 50 bbl/d, so the reference is the measured cumulative, not an Arps tail. Oil reported after the last month still at or above 50 bbl/d is a median 8.5% of cumulative. The forecast does not count barrels below that limit. Dropping that oil and using the model's time cap would shrink the reference by about 9% and move current-app EUR bias by about 5 to 13 points (Wolfcamp 90-day -60.7 to -50.7, Bone Spring 90-day -84.1 to -73.0, Three Forks 180-day -35.3 to -26.1). The same change pushes high baselines further high (Wolfcamp 90-day modified Arps +284.5 to +301.4). The low bias would remain, and the dropped barrels were reported, so the reference stays the measured cumulative plus the exponential tail.

## Models


* **current app** — `EURPredictor.predict` in `src/eur_predictor.py`. With two or more rates this is a modified Duong curve, `q(t) = q1 * t^(-m) * exp(a/(1-m) * (t^(1-m) - 1))`, unless the held-out search keeps the legacy modified hyperbolic for that play. m, the shrinkage target for a, and the shrinkage strength are a play prior. They are not fit on the well being forecast. Bone Spring at the 90-day window is the exception that is neither curve alone: the rate is 0.75 times a modified Duong (m = 1.45, a shrunk toward 8 with strength 8) plus 0.25 times the modified hyperbolic. That weight and that Duong prior are the cell every training fold picked. The 60-day Bone Spring window stays on the modified hyperbolic even when the play prior is Duong. A partial first month makes the second month look like a rise, and a two-point Duong fit on that pair runs high. The hyperbolic is then blended with the 30-day anchored type curve, which uses only the first rate. The anchor share is chosen on the other wells of the fold. A share has to keep every training horizon's median absolute error within 2 points of the unblended hyperbolic, and the lowest sum of the 12-, 24-, and 36-month errors wins. At 180 days the same grid is scored on that window alone. Modified Duong replaces the hyperbolic there when the training 36-month error falls by more than 2 points without raising another horizon on that window by more than 2. A fold that fails the gate stays on the hyperbolic. That prior is not the 90-day blend. The modified Duong is then blended with an unconstrained Duong fit on the same window, the curve the Duong baseline fits. The unconstrained share is chosen on the other wells by the lowest training 12-month median absolute error, without raising any training horizon by more than 2 points. The tail scale stays on the modified piece. The unconstrained piece has no terminal decline. `blend_weight` on the result is the Duong share. On a blend, qi, di, and b stay the hyperbolic parameters, and q1, a, and m are the Duong parameters. The rate switches to exponential once its nominal decline flattens through a 6% effective annual minimum. On these wells that handoff is after the rate has already fallen through 50 bbl/d, so it does not move 36-month oil. After the last fitted day a multi-point forecast is multiplied by a play-and-window scale. The scale is chosen on the other folds. It is the training value that moves 36-month signed bias toward zero without raising any training horizon's median absolute error by more than 1 point, then shrunk toward 1 by n/(n+8), where n is the number of months in the window. That is the weight an n-month Duong fit already gives its own a against a strength-8 prior. One positive rate on a window of 60 days or longer is not given that tail scale. One positive rate on the 30-day window is a modified-hyperbolic type curve (b and a first-year effective decline from the same prior). Before the curve is anchored, the observed rate is multiplied by `s * (q_median / q) ** w`. `q_median` is the median first-month rate of the other wells. `s` and `w` are chosen on those wells from a fixed grid. A cell has to keep every training horizon's median absolute error within 1 point of the unanchored type curve, and the lowest 36-month median absolute error wins. The factor is clipped to 20. At `w = 0` this is a uniform play scale. That uniform scale does not survive the 1-point gate at a size that moves 36-month oil, because the same factor that lifts the low rates also lifts the high ones. Positive `w` pulls a low rate up and a high rate down. One positive rate on a window of 60 days or longer is a modified Duong type curve. m and a are the median rate profile of the other wells in the play, fit through month 36, and only q1 is scaled through the observed rate. The same profile was scored on the 30-day window and rejected; that comparison is below. When that month has fewer days on production than calendar days, the forecast rate during the month is multiplied by that ratio. The 12-, 24-, and 36-month forecasts are the integral of the rate, in barrels, through the last day of the target month, using `numpy.trapezoid` on days 1..T. Those horizons do not stop at the economic limit. The app EUR is the 36-month integral times a held-out per-play ratio of reference EUR to actual 36-month oil. The curve through month 36 is that integral's rate. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches the EUR. See Late-life EUR below. MBO is the barrel total divided by 1,000. The rows below are 5-fold held out by well inside each play (hash order, seed 4860). A well's prior is chosen on the other folds only, on a fixed grid, preferring a lower 36-month median absolute error without raising any training-window median absolute error by more than 2 points against the previous modified-hyperbolic app. A candidate replaces that previous curve only when the training 36-month error falls by more than 2 points. Baselines are not held out. `src/play_priors.json` is the same search fit on every well of a play, for the interactive app when a play is passed. This table does not use that file.
* **modified Arps** — hyperbolic with b limited to [0.01, 1.2], then exponential once instantaneous nominal decline reaches a 6% effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Integral stops at 50 bbl/d or 10949 days. This is the modified hyperbolic PHDwin and ARIES expose. It does not use the app's one-point prior, so a window with one positive rate is unscored.
* **Duong** — `q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )`, with m in (1.001, 1.70] and a in (0, 10]. Needs at least three positive rates.
* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.

Percent error is `(forecast - actual) / actual * 100`. Positive means the forecast is high. Median percent error in the tables is the median of the absolute percent errors. Bias is the median of the signed percent errors. P10 and P90 are the 10th and 90th percentiles of the signed errors. A well counts as scored only when that model returned a finite forecast and the actual is positive. `Wells` is every cached well in the play. `Scored` is the subset with a forecast.

## Late-life EUR

The 12-, 24-, and 36-month rows are the integral of the forecast rate. They do not use this ratio. The current-app late-life EUR is that 36-month forecast times a held-out per-play ratio. On the other wells of the fold, the ratio is reference EUR divided by actual 36-month oil. The play median is shrunk toward the median of the training wells in a fixed group by n/(n+k), where n is the number of training wells in the play. Wolfcamp, Bone Spring, Eagle Ford, Middle Bakken, and Three Forks share one group. Midland and the DJ Basin each use only their own wells. k is chosen on the inner folds of that group's training wells (seed 4860), by the lowest EUR median absolute error. A well outside the group is not in the pool and does not choose k. The page keeps the forecast through month 36 and extends the tail after that, starting at the month-36 rate, so the drawn integral matches this EUR.

| Play | Fold | k | Ratio | Test wells |
| --- | --- | --- | --- | --- |
| bone_spring | 0 | 128 | 1.662 | 24 |
| bone_spring | 1 | 128 | 1.705 | 24 |
| bone_spring | 2 | 1024 | 1.651 | 24 |
| bone_spring | 3 | 256 | 1.633 | 24 |
| bone_spring | 4 | 16 | 1.804 | 24 |
| dj_basin | 0 | 0 | 1.440 | 24 |
| dj_basin | 1 | 0 | 1.435 | 24 |
| dj_basin | 2 | 0 | 1.429 | 24 |
| dj_basin | 3 | 0 | 1.429 | 24 |
| dj_basin | 4 | 0 | 1.433 | 24 |
| eagle_ford | 0 | 128 | 1.608 | 24 |
| eagle_ford | 1 | 128 | 1.601 | 24 |
| eagle_ford | 2 | 1024 | 1.629 | 24 |
| eagle_ford | 3 | 256 | 1.611 | 24 |
| eagle_ford | 4 | 16 | 1.608 | 24 |
| middle_bakken | 0 | 128 | 1.598 | 14 |
| middle_bakken | 1 | 128 | 1.602 | 14 |
| middle_bakken | 2 | 1024 | 1.630 | 14 |
| middle_bakken | 3 | 256 | 1.617 | 13 |
| middle_bakken | 4 | 16 | 1.567 | 13 |
| midland | 0 | 0 | 1.506 | 24 |
| midland | 1 | 0 | 1.544 | 24 |
| midland | 2 | 0 | 1.544 | 24 |
| midland | 3 | 0 | 1.555 | 24 |
| midland | 4 | 0 | 1.511 | 24 |
| three_forks | 0 | 128 | 1.613 | 10 |
| three_forks | 1 | 128 | 1.605 | 10 |
| three_forks | 2 | 1024 | 1.632 | 9 |
| three_forks | 3 | 256 | 1.609 | 9 |
| three_forks | 4 | 16 | 1.569 | 9 |
| wolfcamp | 0 | 128 | 1.674 | 24 |
| wolfcamp | 1 | 128 | 1.672 | 24 |
| wolfcamp | 2 | 1024 | 1.644 | 24 |
| wolfcamp | 3 | 256 | 1.655 | 24 |
| wolfcamp | 4 | 16 | 1.719 | 24 |


## Headline: 36-month cumulative oil

Current app (held out) against modified Arps and Duong. Median absolute percent error, signed P10 and P90, and signed-median bias.

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 48.7 | -87.9 | 57.1 | -31.6 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 38.6 | -53.2 | 76.5 | -2.9 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 120 | 114 | 54.4 | -65.7 | 158.2 | 14.7 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 27.1 | -57.7 | 42.8 | -14.8 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 120 | 119 | 59.4 | -61.1 | 155.1 | 34.1 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 120 | 112 | 50.8 | -51.5 | 242.0 | 21.6 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 21.1 | -32.0 | 68.5 | 1.4 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 39.7 | -40.4 | 98.6 | 14.1 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 25.9 | -32.3 | 74.4 | 5.9 |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 38.0 | -56.7 | 168.9 | -3.4 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 28.0 | -80.3 | 16.0 | -24.5 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 120 | 109 | 92.9 | -52.4 | 218.4 | 80.9 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 22.9 | -64.3 | 16.4 | -18.5 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 120 | 113 | 74.9 | -47.1 | 190.7 | 58.5 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 120 | 107 | 51.6 | -45.2 | 293.3 | 11.6 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 14.6 | -47.5 | 19.2 | -6.5 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 44.4 | -41.4 | 120.6 | 21.6 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 120 | 119 | 26.5 | -32.3 | 125.7 | 3.2 |
| eagle_ford | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 41.9 | -84.3 | 63.7 | -17.8 |
| eagle_ford | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 38.8 | -70.3 | 38.9 | -23.1 |
| eagle_ford | 60d (2 mo) | 36-month cum | modified Arps | 120 | 120 | 61.2 | -26.7 | 190.0 | 51.6 |
| eagle_ford | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 20.3 | -54.9 | 17.1 | -17.0 |
| eagle_ford | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 68.0 | -40.2 | 179.7 | 63.5 |
| eagle_ford | 90d (3 mo) | 36-month cum | Duong | 120 | 119 | 47.8 | -39.9 | 260.9 | 32.2 |
| eagle_ford | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 10.8 | -33.7 | 12.4 | -6.4 |
| eagle_ford | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 36.5 | -24.9 | 104.9 | 26.7 |
| eagle_ford | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 18.8 | -19.8 | 54.0 | 10.9 |
| middle_bakken | 30d (1 mo) | 36-month cum | current app | 68 | 68 | 33.2 | -52.4 | 84.3 | -4.3 |
| middle_bakken | 30d (1 mo) | 36-month cum | modified Arps | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | current app | 68 | 68 | 33.7 | -66.9 | 45.5 | -21.0 |
| middle_bakken | 60d (2 mo) | 36-month cum | modified Arps | 68 | 61 | 53.7 | -65.7 | 165.0 | -5.0 |
| middle_bakken | 60d (2 mo) | 36-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | current app | 68 | 68 | 24.6 | -56.0 | 53.9 | -17.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | modified Arps | 68 | 66 | 49.3 | -53.5 | 191.0 | 12.9 |
| middle_bakken | 90d (3 mo) | 36-month cum | Duong | 68 | 60 | 47.8 | -38.8 | 323.9 | 27.5 |
| middle_bakken | 180d (6 mo) | 36-month cum | current app | 68 | 68 | 21.4 | -36.5 | 43.3 | -5.8 |
| middle_bakken | 180d (6 mo) | 36-month cum | modified Arps | 68 | 68 | 37.0 | -37.8 | 153.9 | 22.3 |
| middle_bakken | 180d (6 mo) | 36-month cum | Duong | 68 | 68 | 34.8 | -19.0 | 217.6 | 30.8 |
| three_forks | 30d (1 mo) | 36-month cum | current app | 47 | 47 | 26.7 | -59.0 | 37.9 | -9.1 |
| three_forks | 30d (1 mo) | 36-month cum | modified Arps | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | current app | 47 | 47 | 33.5 | -68.8 | 40.8 | -12.4 |
| three_forks | 60d (2 mo) | 36-month cum | modified Arps | 47 | 41 | 51.5 | -51.5 | 180.5 | 6.5 |
| three_forks | 60d (2 mo) | 36-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | current app | 47 | 47 | 37.0 | -52.7 | 43.6 | -17.0 |
| three_forks | 90d (3 mo) | 36-month cum | modified Arps | 47 | 47 | 50.8 | -53.6 | 181.0 | 9.8 |
| three_forks | 90d (3 mo) | 36-month cum | Duong | 47 | 41 | 38.8 | -42.7 | 212.1 | 6.9 |
| three_forks | 180d (6 mo) | 36-month cum | current app | 47 | 47 | 18.3 | -37.1 | 35.6 | -1.6 |
| three_forks | 180d (6 mo) | 36-month cum | modified Arps | 47 | 47 | 41.4 | -29.8 | 123.2 | 28.7 |
| three_forks | 180d (6 mo) | 36-month cum | Duong | 47 | 47 | 31.9 | -15.7 | 168.1 | 27.7 |
| midland | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 30.4 | -52.2 | 53.5 | -11.6 |
| midland | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 24.6 | -56.6 | 36.8 | -9.9 |
| midland | 60d (2 mo) | 36-month cum | modified Arps | 120 | 119 | 134.0 | -36.6 | 277.7 | 134.0 |
| midland | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 21.2 | -39.5 | 30.4 | -0.7 |
| midland | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 132.5 | -39.0 | 242.9 | 132.5 |
| midland | 90d (3 mo) | 36-month cum | Duong | 120 | 119 | 41.8 | -28.9 | 407.8 | 37.1 |
| midland | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 12.1 | -20.5 | 22.1 | 2.3 |
| midland | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 31.2 | -29.7 | 126.4 | 10.3 |
| midland | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 15.2 | -18.5 | 53.8 | 4.5 |
| dj_basin | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 39.5 | -56.0 | 95.5 | -15.5 |
| dj_basin | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 30.2 | -54.0 | 45.3 | -11.4 |
| dj_basin | 60d (2 mo) | 36-month cum | modified Arps | 120 | 120 | 101.6 | -10.4 | 261.8 | 101.6 |
| dj_basin | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 18.4 | -29.7 | 38.8 | 0.7 |
| dj_basin | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 113.9 | -7.2 | 232.1 | 113.9 |
| dj_basin | 90d (3 mo) | 36-month cum | Duong | 120 | 120 | 67.2 | -17.0 | 520.6 | 67.2 |
| dj_basin | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 18.0 | -12.3 | 35.3 | 14.9 |
| dj_basin | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 66.3 | -15.8 | 155.2 | 66.3 |
| dj_basin | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 31.8 | -4.0 | 95.1 | 31.8 |

The current app does not beat every baseline in every cell. Three Forks at the 90d window on 12-month cum loses to Duong: the app is 25.3% against 21.0%.


## Full scoreboard

### Wolfcamp

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wolfcamp | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 41.8 | -57.5 | 174.8 | -15.2 |
| wolfcamp | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 39.9 | -58.3 | 202.9 | -5.7 |
| wolfcamp | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 38.0 | -56.7 | 168.9 | -3.4 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 37.4 | -58.1 | 217.6 | -13.9 |
| wolfcamp | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 27.0 | -75.2 | 23.6 | -16.9 |
| wolfcamp | 60d (2 mo) | 12-month cum | modified Arps | 120 | 109 | 43.2 | -56.0 | 95.8 | 19.1 |
| wolfcamp | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 26.7 | -75.1 | 20.8 | -19.8 |
| wolfcamp | 60d (2 mo) | 24-month cum | modified Arps | 120 | 109 | 74.7 | -52.0 | 171.6 | 57.0 |
| wolfcamp | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 28.0 | -80.3 | 16.0 | -24.5 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 120 | 109 | 92.9 | -52.4 | 218.4 | 80.9 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 35.4 | -81.8 | 20.8 | -29.1 |
| wolfcamp | 60d (2 mo) | late-life EUR | modified Arps | 120 | 109 | 302.8 | -83.6 | 816.4 | 302.8 |
| wolfcamp | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 18.0 | -62.3 | 17.8 | -10.4 |
| wolfcamp | 90d (3 mo) | 12-month cum | modified Arps | 120 | 113 | 31.2 | -30.6 | 68.6 | 22.3 |
| wolfcamp | 90d (3 mo) | 12-month cum | Duong | 120 | 107 | 28.7 | -26.3 | 126.3 | 17.9 |
| wolfcamp | 90d (3 mo) | 12-month cum | SEPD | 120 | 107 | 31.4 | -30.0 | 74.7 | 24.1 |
| wolfcamp | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 20.9 | -62.0 | 18.1 | -14.1 |
| wolfcamp | 90d (3 mo) | 24-month cum | modified Arps | 120 | 113 | 55.8 | -39.1 | 139.9 | 44.5 |
| wolfcamp | 90d (3 mo) | 24-month cum | Duong | 120 | 107 | 39.9 | -35.2 | 223.1 | 16.8 |
| wolfcamp | 90d (3 mo) | 24-month cum | SEPD | 120 | 107 | 57.3 | -38.3 | 145.8 | 49.4 |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 22.9 | -64.3 | 16.4 | -18.5 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 120 | 113 | 74.9 | -47.1 | 190.7 | 58.5 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 120 | 107 | 51.6 | -45.2 | 293.3 | 11.6 |
| wolfcamp | 90d (3 mo) | 36-month cum | SEPD | 120 | 107 | 79.9 | -45.6 | 203.9 | 76.4 |
| wolfcamp | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 31.3 | -73.6 | 31.9 | -23.5 |
| wolfcamp | 90d (3 mo) | late-life EUR | modified Arps | 120 | 113 | 253.8 | -79.0 | 760.5 | 253.8 |
| wolfcamp | 90d (3 mo) | late-life EUR | Duong | 120 | 107 | 76.5 | -80.7 | 2450.7 | -27.9 |
| wolfcamp | 90d (3 mo) | late-life EUR | SEPD | 120 | 107 | 638.6 | -76.8 | 1479.2 | 638.6 |
| wolfcamp | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 6.7 | -34.4 | 5.1 | -4.0 |
| wolfcamp | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 14.4 | -11.0 | 32.7 | 10.4 |
| wolfcamp | 180d (6 mo) | 12-month cum | Duong | 120 | 119 | 11.2 | -10.2 | 39.2 | 7.0 |
| wolfcamp | 180d (6 mo) | 12-month cum | SEPD | 120 | 119 | 14.6 | -13.0 | 33.0 | 10.4 |
| wolfcamp | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 11.3 | -38.9 | 13.6 | -4.8 |
| wolfcamp | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 31.9 | -29.0 | 76.0 | 18.4 |
| wolfcamp | 180d (6 mo) | 24-month cum | Duong | 120 | 119 | 18.4 | -23.7 | 77.7 | 6.9 |
| wolfcamp | 180d (6 mo) | 24-month cum | SEPD | 120 | 119 | 34.6 | -31.0 | 80.8 | 18.4 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 14.6 | -47.5 | 19.2 | -6.5 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 44.4 | -41.4 | 120.6 | 21.6 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 120 | 119 | 26.5 | -32.3 | 125.7 | 3.2 |
| wolfcamp | 180d (6 mo) | 36-month cum | SEPD | 120 | 119 | 46.6 | -43.4 | 129.3 | 22.0 |
| wolfcamp | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 27.9 | -51.2 | 41.5 | -13.8 |
| wolfcamp | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 86.3 | -80.4 | 559.0 | 23.7 |
| wolfcamp | 180d (6 mo) | late-life EUR | Duong | 120 | 119 | 61.8 | -80.2 | 836.1 | -35.5 |
| wolfcamp | 180d (6 mo) | late-life EUR | SEPD | 120 | 119 | 93.3 | -80.3 | 1128.8 | 74.8 |

### Bone Spring

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 51.0 | -90.0 | 60.3 | -30.3 |
| bone_spring | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 50.8 | -88.9 | 53.8 | -33.6 |
| bone_spring | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 48.7 | -87.9 | 57.1 | -31.6 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 46.2 | -86.9 | 33.0 | -38.2 |
| bone_spring | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 28.4 | -63.7 | 43.3 | -8.5 |
| bone_spring | 60d (2 mo) | 12-month cum | modified Arps | 120 | 114 | 29.6 | -53.2 | 67.5 | -4.0 |
| bone_spring | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 38.0 | -54.0 | 56.3 | -4.3 |
| bone_spring | 60d (2 mo) | 24-month cum | modified Arps | 120 | 114 | 47.9 | -59.2 | 112.1 | 6.3 |
| bone_spring | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 38.6 | -53.2 | 76.5 | -2.9 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 120 | 114 | 54.4 | -65.7 | 158.2 | 14.7 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 38.2 | -58.1 | 80.8 | -12.3 |
| bone_spring | 60d (2 mo) | late-life EUR | modified Arps | 120 | 114 | 99.9 | -94.5 | 669.9 | 65.8 |
| bone_spring | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 20.3 | -53.7 | 22.9 | -9.3 |
| bone_spring | 90d (3 mo) | 12-month cum | modified Arps | 120 | 119 | 24.0 | -38.8 | 57.5 | -0.3 |
| bone_spring | 90d (3 mo) | 12-month cum | Duong | 120 | 112 | 28.1 | -30.4 | 103.5 | 17.4 |
| bone_spring | 90d (3 mo) | 12-month cum | SEPD | 120 | 112 | 24.6 | -34.8 | 53.4 | 3.8 |
| bone_spring | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 28.5 | -53.1 | 35.0 | -15.4 |
| bone_spring | 90d (3 mo) | 24-month cum | modified Arps | 120 | 119 | 43.4 | -55.5 | 108.6 | 15.8 |
| bone_spring | 90d (3 mo) | 24-month cum | Duong | 120 | 112 | 43.9 | -43.6 | 185.6 | 20.4 |
| bone_spring | 90d (3 mo) | 24-month cum | SEPD | 120 | 112 | 43.4 | -45.5 | 111.3 | 19.8 |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 27.1 | -57.7 | 42.8 | -14.8 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 120 | 119 | 59.4 | -61.1 | 155.1 | 34.1 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 120 | 112 | 50.8 | -51.5 | 242.0 | 21.6 |
| bone_spring | 90d (3 mo) | 36-month cum | SEPD | 120 | 112 | 60.2 | -56.0 | 154.9 | 49.5 |
| bone_spring | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 43.3 | -66.2 | 59.0 | -20.8 |
| bone_spring | 90d (3 mo) | late-life EUR | modified Arps | 120 | 119 | 100.0 | -94.4 | 677.8 | 70.8 |
| bone_spring | 90d (3 mo) | late-life EUR | Duong | 120 | 112 | 89.3 | -91.5 | 1269.6 | -6.8 |
| bone_spring | 90d (3 mo) | late-life EUR | SEPD | 120 | 112 | 436.6 | -91.1 | 1309.5 | 436.6 |
| bone_spring | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 7.6 | -15.9 | 21.3 | -1.1 |
| bone_spring | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 10.8 | -11.2 | 27.4 | 3.9 |
| bone_spring | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 10.1 | -11.1 | 28.5 | 3.6 |
| bone_spring | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 10.5 | -11.0 | 28.3 | 4.8 |
| bone_spring | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 15.8 | -25.1 | 51.7 | 1.5 |
| bone_spring | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 28.2 | -30.1 | 65.6 | 9.8 |
| bone_spring | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 19.8 | -27.0 | 55.1 | 6.8 |
| bone_spring | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 28.0 | -30.6 | 71.7 | 15.2 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 21.1 | -32.0 | 68.5 | 1.4 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 39.7 | -40.4 | 98.6 | 14.1 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 25.9 | -32.3 | 74.4 | 5.9 |
| bone_spring | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 44.5 | -44.3 | 110.4 | 18.5 |
| bone_spring | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 36.1 | -48.5 | 109.7 | -10.1 |
| bone_spring | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 85.7 | -86.9 | 547.4 | -31.1 |
| bone_spring | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 78.7 | -87.0 | 573.5 | -33.0 |
| bone_spring | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 96.4 | -86.9 | 1157.1 | 20.3 |

### Eagle Ford

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| eagle_ford | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 45.4 | -85.6 | 52.9 | -25.9 |
| eagle_ford | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 44.6 | -84.8 | 61.0 | -19.6 |
| eagle_ford | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 41.9 | -84.3 | 63.7 | -17.8 |
| eagle_ford | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 38.6 | -88.4 | 53.1 | -22.8 |
| eagle_ford | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 31.8 | -73.1 | 32.9 | -17.0 |
| eagle_ford | 60d (2 mo) | 12-month cum | modified Arps | 120 | 120 | 32.8 | -40.4 | 72.5 | 8.2 |
| eagle_ford | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 34.7 | -70.6 | 39.2 | -21.5 |
| eagle_ford | 60d (2 mo) | 24-month cum | modified Arps | 120 | 120 | 43.4 | -36.7 | 137.5 | 30.9 |
| eagle_ford | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 38.8 | -70.3 | 38.9 | -23.1 |
| eagle_ford | 60d (2 mo) | 36-month cum | modified Arps | 120 | 120 | 61.2 | -26.7 | 190.0 | 51.6 |
| eagle_ford | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 36.5 | -76.0 | 29.1 | -23.9 |
| eagle_ford | 60d (2 mo) | late-life EUR | modified Arps | 120 | 120 | 221.5 | -82.2 | 816.4 | 221.5 |
| eagle_ford | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 20.0 | -57.9 | 14.1 | -12.5 |
| eagle_ford | 90d (3 mo) | 12-month cum | modified Arps | 120 | 120 | 25.7 | -29.4 | 58.7 | 13.5 |
| eagle_ford | 90d (3 mo) | 12-month cum | Duong | 120 | 119 | 28.0 | -25.8 | 100.1 | 15.9 |
| eagle_ford | 90d (3 mo) | 12-month cum | SEPD | 120 | 119 | 26.7 | -28.7 | 55.6 | 13.7 |
| eagle_ford | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 19.6 | -56.7 | 16.6 | -14.5 |
| eagle_ford | 90d (3 mo) | 24-month cum | modified Arps | 120 | 120 | 49.5 | -33.0 | 125.0 | 34.7 |
| eagle_ford | 90d (3 mo) | 24-month cum | Duong | 120 | 119 | 40.1 | -35.1 | 178.9 | 28.9 |
| eagle_ford | 90d (3 mo) | 24-month cum | SEPD | 120 | 119 | 52.3 | -32.3 | 121.6 | 40.6 |
| eagle_ford | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 20.3 | -54.9 | 17.1 | -17.0 |
| eagle_ford | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 68.0 | -40.2 | 179.7 | 63.5 |
| eagle_ford | 90d (3 mo) | 36-month cum | Duong | 120 | 119 | 47.8 | -39.9 | 260.9 | 32.2 |
| eagle_ford | 90d (3 mo) | 36-month cum | SEPD | 120 | 119 | 76.3 | -40.8 | 184.9 | 72.9 |
| eagle_ford | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 24.3 | -62.4 | 19.8 | -12.2 |
| eagle_ford | 90d (3 mo) | late-life EUR | modified Arps | 120 | 120 | 262.6 | -77.9 | 772.5 | 262.6 |
| eagle_ford | 90d (3 mo) | late-life EUR | Duong | 120 | 119 | 76.9 | -77.8 | 3325.1 | 4.4 |
| eagle_ford | 90d (3 mo) | late-life EUR | SEPD | 120 | 119 | 728.6 | -74.0 | 1565.1 | 728.6 |
| eagle_ford | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 6.8 | -33.6 | 2.0 | -5.4 |
| eagle_ford | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 11.4 | -8.9 | 28.4 | 7.3 |
| eagle_ford | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 9.7 | -10.9 | 21.0 | 5.8 |
| eagle_ford | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 11.5 | -9.4 | 29.3 | 8.4 |
| eagle_ford | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 8.6 | -35.2 | 8.4 | -5.5 |
| eagle_ford | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 26.2 | -17.0 | 69.7 | 20.1 |
| eagle_ford | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 15.7 | -16.6 | 40.7 | 6.8 |
| eagle_ford | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 27.9 | -17.8 | 81.1 | 23.2 |
| eagle_ford | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 10.8 | -33.7 | 12.4 | -6.4 |
| eagle_ford | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 36.5 | -24.9 | 104.9 | 26.7 |
| eagle_ford | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 18.8 | -19.8 | 54.0 | 10.9 |
| eagle_ford | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 40.5 | -27.5 | 124.8 | 35.9 |
| eagle_ford | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 16.9 | -47.7 | 22.1 | -5.6 |
| eagle_ford | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 69.3 | -65.5 | 513.4 | 27.1 |
| eagle_ford | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 49.2 | -65.1 | 108.9 | -33.2 |
| eagle_ford | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 256.7 | -65.6 | 1210.2 | 256.7 |

### Middle Bakken

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| middle_bakken | 30d (1 mo) | 12-month cum | current app | 68 | 68 | 32.9 | -45.6 | 109.6 | 0.9 |
| middle_bakken | 30d (1 mo) | 12-month cum | modified Arps | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 12-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 12-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | current app | 68 | 68 | 33.2 | -50.6 | 85.4 | -4.5 |
| middle_bakken | 30d (1 mo) | 24-month cum | modified Arps | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | current app | 68 | 68 | 33.2 | -52.4 | 84.3 | -4.3 |
| middle_bakken | 30d (1 mo) | 36-month cum | modified Arps | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | current app | 68 | 68 | 33.9 | -49.9 | 66.5 | -4.0 |
| middle_bakken | 30d (1 mo) | late-life EUR | modified Arps | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 12-month cum | current app | 68 | 68 | 26.7 | -65.5 | 51.9 | -4.7 |
| middle_bakken | 60d (2 mo) | 12-month cum | modified Arps | 68 | 61 | 35.2 | -48.0 | 70.3 | -2.6 |
| middle_bakken | 60d (2 mo) | 12-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 12-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 24-month cum | current app | 68 | 68 | 31.6 | -65.8 | 49.1 | -16.8 |
| middle_bakken | 60d (2 mo) | 24-month cum | modified Arps | 68 | 61 | 45.2 | -57.4 | 116.4 | -3.4 |
| middle_bakken | 60d (2 mo) | 24-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 24-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | current app | 68 | 68 | 33.7 | -66.9 | 45.5 | -21.0 |
| middle_bakken | 60d (2 mo) | 36-month cum | modified Arps | 68 | 61 | 53.7 | -65.7 | 165.0 | -5.0 |
| middle_bakken | 60d (2 mo) | 36-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | late-life EUR | current app | 68 | 68 | 47.3 | -77.4 | 63.0 | -20.6 |
| middle_bakken | 60d (2 mo) | late-life EUR | modified Arps | 68 | 61 | 86.9 | -93.2 | 718.8 | -43.8 |
| middle_bakken | 60d (2 mo) | late-life EUR | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | late-life EUR | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 12-month cum | current app | 68 | 68 | 20.9 | -45.3 | 51.1 | -4.0 |
| middle_bakken | 90d (3 mo) | 12-month cum | modified Arps | 68 | 66 | 20.9 | -24.7 | 81.5 | 3.0 |
| middle_bakken | 90d (3 mo) | 12-month cum | Duong | 68 | 60 | 29.4 | -20.6 | 163.2 | 28.2 |
| middle_bakken | 90d (3 mo) | 12-month cum | SEPD | 68 | 60 | 26.8 | -26.7 | 84.5 | 4.0 |
| middle_bakken | 90d (3 mo) | 24-month cum | current app | 68 | 68 | 23.7 | -51.0 | 55.5 | -15.8 |
| middle_bakken | 90d (3 mo) | 24-month cum | modified Arps | 68 | 66 | 34.9 | -43.9 | 134.4 | 11.6 |
| middle_bakken | 90d (3 mo) | 24-month cum | Duong | 68 | 60 | 38.0 | -32.4 | 238.1 | 30.1 |
| middle_bakken | 90d (3 mo) | 24-month cum | SEPD | 68 | 60 | 44.2 | -45.4 | 145.6 | 12.2 |
| middle_bakken | 90d (3 mo) | 36-month cum | current app | 68 | 68 | 24.6 | -56.0 | 53.9 | -17.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | modified Arps | 68 | 66 | 49.3 | -53.5 | 191.0 | 12.9 |
| middle_bakken | 90d (3 mo) | 36-month cum | Duong | 68 | 60 | 47.8 | -38.8 | 323.9 | 27.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | SEPD | 68 | 60 | 53.8 | -54.1 | 211.3 | 22.2 |
| middle_bakken | 90d (3 mo) | late-life EUR | current app | 68 | 68 | 43.7 | -70.2 | 57.6 | -17.6 |
| middle_bakken | 90d (3 mo) | late-life EUR | modified Arps | 68 | 66 | 79.6 | -80.6 | 816.0 | -7.2 |
| middle_bakken | 90d (3 mo) | late-life EUR | Duong | 68 | 60 | 82.4 | -76.9 | 2181.6 | 9.7 |
| middle_bakken | 90d (3 mo) | late-life EUR | SEPD | 68 | 60 | 90.6 | -79.5 | 1552.8 | 48.6 |
| middle_bakken | 180d (6 mo) | 12-month cum | current app | 68 | 68 | 13.3 | -17.3 | 45.9 | 6.2 |
| middle_bakken | 180d (6 mo) | 12-month cum | modified Arps | 68 | 68 | 18.4 | -5.4 | 69.4 | 17.9 |
| middle_bakken | 180d (6 mo) | 12-month cum | Duong | 68 | 68 | 24.0 | -1.5 | 93.3 | 24.0 |
| middle_bakken | 180d (6 mo) | 12-month cum | SEPD | 68 | 68 | 19.2 | -5.6 | 69.4 | 18.1 |
| middle_bakken | 180d (6 mo) | 24-month cum | current app | 68 | 68 | 21.5 | -28.7 | 44.0 | -1.6 |
| middle_bakken | 180d (6 mo) | 24-month cum | modified Arps | 68 | 68 | 30.9 | -30.2 | 101.7 | 21.6 |
| middle_bakken | 180d (6 mo) | 24-month cum | Duong | 68 | 68 | 30.5 | -14.7 | 179.3 | 24.2 |
| middle_bakken | 180d (6 mo) | 24-month cum | SEPD | 68 | 68 | 32.3 | -30.9 | 105.7 | 20.4 |
| middle_bakken | 180d (6 mo) | 36-month cum | current app | 68 | 68 | 21.4 | -36.5 | 43.3 | -5.8 |
| middle_bakken | 180d (6 mo) | 36-month cum | modified Arps | 68 | 68 | 37.0 | -37.8 | 153.9 | 22.3 |
| middle_bakken | 180d (6 mo) | 36-month cum | Duong | 68 | 68 | 34.8 | -19.0 | 217.6 | 30.8 |
| middle_bakken | 180d (6 mo) | 36-month cum | SEPD | 68 | 68 | 38.9 | -38.2 | 157.4 | 25.2 |
| middle_bakken | 180d (6 mo) | late-life EUR | current app | 68 | 68 | 33.4 | -57.1 | 70.7 | -9.0 |
| middle_bakken | 180d (6 mo) | late-life EUR | modified Arps | 68 | 68 | 61.8 | -75.1 | 622.5 | -2.0 |
| middle_bakken | 180d (6 mo) | late-life EUR | Duong | 68 | 68 | 74.1 | -73.7 | 1583.3 | 12.7 |
| middle_bakken | 180d (6 mo) | late-life EUR | SEPD | 68 | 68 | 76.9 | -76.7 | 1412.0 | -5.6 |

### Three Forks

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| three_forks | 30d (1 mo) | 12-month cum | current app | 47 | 47 | 26.7 | -52.8 | 70.2 | -5.5 |
| three_forks | 30d (1 mo) | 12-month cum | modified Arps | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 12-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 12-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | current app | 47 | 47 | 24.6 | -53.5 | 48.2 | -8.2 |
| three_forks | 30d (1 mo) | 24-month cum | modified Arps | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | current app | 47 | 47 | 26.7 | -59.0 | 37.9 | -9.1 |
| three_forks | 30d (1 mo) | 36-month cum | modified Arps | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | current app | 47 | 47 | 35.2 | -62.4 | 43.6 | -9.1 |
| three_forks | 30d (1 mo) | late-life EUR | modified Arps | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 12-month cum | current app | 47 | 47 | 28.2 | -55.6 | 36.5 | -9.1 |
| three_forks | 60d (2 mo) | 12-month cum | modified Arps | 47 | 41 | 36.2 | -42.2 | 90.1 | 18.1 |
| three_forks | 60d (2 mo) | 12-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 12-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 24-month cum | current app | 47 | 47 | 31.1 | -66.1 | 31.6 | -11.4 |
| three_forks | 60d (2 mo) | 24-month cum | modified Arps | 47 | 41 | 47.0 | -47.0 | 132.4 | 9.9 |
| three_forks | 60d (2 mo) | 24-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 24-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | current app | 47 | 47 | 33.5 | -68.8 | 40.8 | -12.4 |
| three_forks | 60d (2 mo) | 36-month cum | modified Arps | 47 | 41 | 51.5 | -51.5 | 180.5 | 6.5 |
| three_forks | 60d (2 mo) | 36-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | late-life EUR | current app | 47 | 47 | 46.3 | -77.6 | 73.0 | -14.3 |
| three_forks | 60d (2 mo) | late-life EUR | modified Arps | 47 | 41 | 91.5 | -89.9 | 765.0 | -19.8 |
| three_forks | 60d (2 mo) | late-life EUR | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | late-life EUR | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 12-month cum | current app | 47 | 47 | 25.3 | -37.4 | 39.9 | -7.0 |
| three_forks | 90d (3 mo) | 12-month cum | modified Arps | 47 | 47 | 26.4 | -28.8 | 99.0 | 9.3 |
| three_forks | 90d (3 mo) | 12-month cum | Duong | 47 | 41 | 21.0 | -21.1 | 137.8 | 5.9 |
| three_forks | 90d (3 mo) | 12-month cum | SEPD | 47 | 41 | 27.7 | -27.7 | 105.8 | 9.2 |
| three_forks | 90d (3 mo) | 24-month cum | current app | 47 | 47 | 27.8 | -45.8 | 39.1 | -13.5 |
| three_forks | 90d (3 mo) | 24-month cum | modified Arps | 47 | 47 | 37.2 | -48.7 | 133.8 | 12.7 |
| three_forks | 90d (3 mo) | 24-month cum | Duong | 47 | 41 | 32.0 | -35.9 | 165.4 | 9.3 |
| three_forks | 90d (3 mo) | 24-month cum | SEPD | 47 | 41 | 44.9 | -36.6 | 155.3 | 13.3 |
| three_forks | 90d (3 mo) | 36-month cum | current app | 47 | 47 | 37.0 | -52.7 | 43.6 | -17.0 |
| three_forks | 90d (3 mo) | 36-month cum | modified Arps | 47 | 47 | 50.8 | -53.6 | 181.0 | 9.8 |
| three_forks | 90d (3 mo) | 36-month cum | Duong | 47 | 41 | 38.8 | -42.7 | 212.1 | 6.9 |
| three_forks | 90d (3 mo) | 36-month cum | SEPD | 47 | 41 | 66.6 | -44.7 | 197.2 | 26.9 |
| three_forks | 90d (3 mo) | late-life EUR | current app | 47 | 47 | 39.5 | -62.2 | 70.0 | -8.4 |
| three_forks | 90d (3 mo) | late-life EUR | modified Arps | 47 | 47 | 81.3 | -83.3 | 775.3 | -0.1 |
| three_forks | 90d (3 mo) | late-life EUR | Duong | 47 | 41 | 76.9 | -78.7 | 1548.3 | -3.8 |
| three_forks | 90d (3 mo) | late-life EUR | SEPD | 47 | 41 | 94.4 | -69.3 | 1645.7 | 56.5 |
| three_forks | 180d (6 mo) | 12-month cum | current app | 47 | 47 | 10.7 | -13.2 | 47.3 | 2.8 |
| three_forks | 180d (6 mo) | 12-month cum | modified Arps | 47 | 47 | 21.4 | -4.4 | 59.9 | 18.9 |
| three_forks | 180d (6 mo) | 12-month cum | Duong | 47 | 47 | 23.1 | -3.7 | 101.2 | 23.1 |
| three_forks | 180d (6 mo) | 12-month cum | SEPD | 47 | 47 | 20.8 | -4.5 | 59.9 | 19.9 |
| three_forks | 180d (6 mo) | 24-month cum | current app | 47 | 47 | 16.0 | -28.2 | 37.1 | 1.1 |
| three_forks | 180d (6 mo) | 24-month cum | modified Arps | 47 | 47 | 33.2 | -18.2 | 92.9 | 21.7 |
| three_forks | 180d (6 mo) | 24-month cum | Duong | 47 | 47 | 29.4 | -11.5 | 149.6 | 28.8 |
| three_forks | 180d (6 mo) | 24-month cum | SEPD | 47 | 47 | 36.8 | -21.9 | 102.5 | 20.6 |
| three_forks | 180d (6 mo) | 36-month cum | current app | 47 | 47 | 18.3 | -37.1 | 35.6 | -1.6 |
| three_forks | 180d (6 mo) | 36-month cum | modified Arps | 47 | 47 | 41.4 | -29.8 | 123.2 | 28.7 |
| three_forks | 180d (6 mo) | 36-month cum | Duong | 47 | 47 | 31.9 | -15.7 | 168.1 | 27.7 |
| three_forks | 180d (6 mo) | 36-month cum | SEPD | 47 | 47 | 45.2 | -32.7 | 143.1 | 26.4 |
| three_forks | 180d (6 mo) | late-life EUR | current app | 47 | 47 | 24.8 | -52.4 | 51.9 | 2.2 |
| three_forks | 180d (6 mo) | late-life EUR | modified Arps | 47 | 47 | 52.5 | -60.7 | 521.8 | 1.9 |
| three_forks | 180d (6 mo) | late-life EUR | Duong | 47 | 47 | 67.2 | -62.6 | 1346.6 | 21.7 |
| three_forks | 180d (6 mo) | late-life EUR | SEPD | 47 | 47 | 82.7 | -61.9 | 1234.5 | 3.9 |

### Midland

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| midland | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 34.1 | -58.8 | 37.1 | -25.1 |
| midland | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 31.4 | -55.1 | 49.1 | -13.9 |
| midland | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 30.4 | -52.2 | 53.5 | -11.6 |
| midland | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 24.8 | -52.0 | 37.7 | -11.9 |
| midland | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 20.2 | -62.9 | 21.1 | -9.6 |
| midland | 60d (2 mo) | 12-month cum | modified Arps | 120 | 119 | 46.8 | -43.9 | 96.3 | 35.1 |
| midland | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 24.2 | -58.4 | 27.4 | -7.7 |
| midland | 60d (2 mo) | 24-month cum | modified Arps | 120 | 119 | 89.1 | -36.0 | 190.0 | 89.1 |
| midland | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 24.6 | -56.6 | 36.8 | -9.9 |
| midland | 60d (2 mo) | 36-month cum | modified Arps | 120 | 119 | 134.0 | -36.6 | 277.7 | 134.0 |
| midland | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 31.1 | -64.0 | 48.2 | -13.0 |
| midland | 60d (2 mo) | late-life EUR | modified Arps | 120 | 119 | 602.4 | -61.4 | 1188.5 | 602.4 |
| midland | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 12.6 | -42.9 | 18.4 | -2.7 |
| midland | 90d (3 mo) | 12-month cum | modified Arps | 120 | 120 | 45.1 | -19.6 | 81.6 | 40.9 |
| midland | 90d (3 mo) | 12-month cum | Duong | 120 | 119 | 28.4 | -19.2 | 134.5 | 25.5 |
| midland | 90d (3 mo) | 12-month cum | SEPD | 120 | 119 | 43.9 | -17.8 | 84.5 | 40.7 |
| midland | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 17.5 | -40.1 | 27.4 | -0.9 |
| midland | 90d (3 mo) | 24-month cum | modified Arps | 120 | 120 | 89.5 | -30.5 | 173.0 | 89.5 |
| midland | 90d (3 mo) | 24-month cum | Duong | 120 | 119 | 38.8 | -21.2 | 262.9 | 35.6 |
| midland | 90d (3 mo) | 24-month cum | SEPD | 120 | 119 | 93.3 | -31.2 | 176.3 | 93.3 |
| midland | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 21.2 | -39.5 | 30.4 | -0.7 |
| midland | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 132.5 | -39.0 | 242.9 | 132.5 |
| midland | 90d (3 mo) | 36-month cum | Duong | 120 | 119 | 41.8 | -28.9 | 407.8 | 37.1 |
| midland | 90d (3 mo) | 36-month cum | SEPD | 120 | 119 | 141.2 | -40.2 | 264.4 | 141.2 |
| midland | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 32.7 | -46.8 | 51.4 | -3.2 |
| midland | 90d (3 mo) | late-life EUR | modified Arps | 120 | 120 | 550.1 | -67.2 | 1154.1 | 550.1 |
| midland | 90d (3 mo) | late-life EUR | Duong | 120 | 119 | 59.2 | -61.7 | 2736.1 | 11.3 |
| midland | 90d (3 mo) | late-life EUR | SEPD | 120 | 119 | 1179.4 | -67.4 | 2183.2 | 1179.4 |
| midland | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 5.8 | -19.6 | 6.8 | -3.9 |
| midland | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 12.4 | -6.6 | 33.3 | 9.7 |
| midland | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 8.0 | -7.0 | 28.2 | 5.5 |
| midland | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 12.3 | -7.5 | 34.9 | 9.1 |
| midland | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 9.4 | -18.2 | 16.6 | 1.3 |
| midland | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 26.2 | -20.1 | 86.7 | 15.3 |
| midland | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 12.4 | -12.5 | 51.9 | 7.0 |
| midland | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 26.2 | -21.4 | 90.2 | 14.1 |
| midland | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 12.1 | -20.5 | 22.1 | 2.3 |
| midland | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 31.2 | -29.7 | 126.4 | 10.3 |
| midland | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 15.2 | -18.5 | 53.8 | 4.5 |
| midland | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 32.2 | -31.9 | 138.4 | 9.7 |
| midland | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 19.9 | -39.3 | 45.1 | -1.9 |
| midland | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 58.7 | -63.6 | 541.9 | -27.8 |
| midland | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 41.9 | -62.3 | 72.1 | -28.6 |
| midland | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 59.7 | -63.8 | 1192.7 | -29.2 |

### DJ Basin

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dj_basin | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 42.8 | -63.8 | 68.0 | -28.2 |
| dj_basin | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 39.3 | -57.4 | 83.2 | -22.4 |
| dj_basin | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 39.5 | -56.0 | 95.5 | -15.5 |
| dj_basin | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 38.2 | -58.2 | 98.1 | -18.1 |
| dj_basin | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 29.8 | -55.9 | 32.0 | -13.2 |
| dj_basin | 60d (2 mo) | 12-month cum | modified Arps | 120 | 120 | 34.4 | -29.3 | 100.5 | 21.3 |
| dj_basin | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 29.3 | -54.1 | 35.5 | -11.5 |
| dj_basin | 60d (2 mo) | 24-month cum | modified Arps | 120 | 120 | 61.1 | -14.5 | 171.6 | 61.1 |
| dj_basin | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 30.2 | -54.0 | 45.3 | -11.4 |
| dj_basin | 60d (2 mo) | 36-month cum | modified Arps | 120 | 120 | 101.6 | -10.4 | 261.8 | 101.6 |
| dj_basin | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 31.6 | -53.3 | 54.5 | -11.8 |
| dj_basin | 60d (2 mo) | late-life EUR | modified Arps | 120 | 120 | 500.2 | -44.4 | 1194.0 | 500.2 |
| dj_basin | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 17.4 | -34.7 | 27.5 | -5.5 |
| dj_basin | 90d (3 mo) | 12-month cum | modified Arps | 120 | 120 | 30.3 | -8.2 | 80.1 | 30.3 |
| dj_basin | 90d (3 mo) | 12-month cum | Duong | 120 | 120 | 45.5 | -7.3 | 127.7 | 45.5 |
| dj_basin | 90d (3 mo) | 12-month cum | SEPD | 120 | 120 | 30.0 | -9.2 | 84.7 | 30.0 |
| dj_basin | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 17.3 | -34.2 | 31.5 | -2.0 |
| dj_basin | 90d (3 mo) | 24-month cum | modified Arps | 120 | 120 | 70.5 | -6.8 | 152.0 | 70.5 |
| dj_basin | 90d (3 mo) | 24-month cum | Duong | 120 | 120 | 60.8 | -12.8 | 314.6 | 60.8 |
| dj_basin | 90d (3 mo) | 24-month cum | SEPD | 120 | 120 | 73.6 | -14.9 | 163.5 | 73.6 |
| dj_basin | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 18.4 | -29.7 | 38.8 | 0.7 |
| dj_basin | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 113.9 | -7.2 | 232.1 | 113.9 |
| dj_basin | 90d (3 mo) | 36-month cum | Duong | 120 | 120 | 67.2 | -17.0 | 520.6 | 67.2 |
| dj_basin | 90d (3 mo) | 36-month cum | SEPD | 120 | 120 | 121.4 | -24.6 | 256.5 | 121.4 |
| dj_basin | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 18.6 | -31.3 | 47.3 | -2.1 |
| dj_basin | 90d (3 mo) | late-life EUR | modified Arps | 120 | 120 | 601.8 | -49.5 | 1035.5 | 601.8 |
| dj_basin | 90d (3 mo) | late-life EUR | Duong | 120 | 120 | 62.3 | -54.4 | 9556.8 | 20.5 |
| dj_basin | 90d (3 mo) | late-life EUR | SEPD | 120 | 120 | 1250.1 | -52.1 | 2026.3 | 1250.1 |
| dj_basin | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 8.5 | -9.9 | 20.8 | 5.1 |
| dj_basin | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 22.8 | 2.1 | 52.4 | 22.8 |
| dj_basin | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 17.2 | -1.6 | 45.1 | 17.2 |
| dj_basin | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 23.6 | 1.2 | 52.4 | 23.6 |
| dj_basin | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 12.8 | -10.6 | 33.2 | 11.2 |
| dj_basin | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 48.2 | -6.5 | 103.6 | 48.2 |
| dj_basin | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 27.5 | -2.1 | 77.5 | 27.5 |
| dj_basin | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 51.4 | -7.8 | 111.3 | 51.4 |
| dj_basin | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 18.0 | -12.3 | 35.3 | 14.9 |
| dj_basin | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 66.3 | -15.8 | 155.2 | 66.3 |
| dj_basin | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 31.8 | -4.0 | 95.1 | 31.8 |
| dj_basin | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 79.5 | -18.0 | 175.2 | 79.5 |
| dj_basin | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 16.5 | -10.3 | 50.3 | 13.7 |
| dj_basin | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 78.9 | -52.6 | 775.1 | 71.2 |
| dj_basin | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 41.2 | -50.8 | 163.6 | -11.7 |
| dj_basin | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 169.8 | -55.1 | 1685.4 | 169.8 |

## Current app fit coverage

The app returns a forecast for every well with a positive rate. One positive rate is the type-curve prior and is counted below as prior and as underdetermined (`n_fit_points` < 3). `Median m or b` is the median of the value stored as `b`: Duong m on a multi-point fit or on a 60-day-and-longer one-point profile, or the hyperbolic b on a 30-day one-point prior. Duong and SEPD are not fit on fewer than three positive rates. Modified Arps is not fit on fewer than two and does not use the prior.

| Sample | Fit window | Wells | Fits | Fit rate % | Prior | Underdetermined | Median m or b |
| --- | --- | --- | --- | --- | --- | --- | --- |
| texas | 30d | 240 | 240 | 100.0 | 240 | 240 | 1.20 |
| texas | 60d | 240 | 240 | 100.0 | 17 | 240 | 1.27 |
| texas | 90d | 240 | 240 | 100.0 | 8 | 21 | 1.29 |
| texas | 180d | 240 | 240 | 100.0 | 0 | 1 | 1.35 |
| eagle_ford | 30d | 120 | 120 | 100.0 | 120 | 120 | 1.00 |
| eagle_ford | 60d | 120 | 120 | 100.0 | 0 | 120 | 1.45 |
| eagle_ford | 90d | 120 | 120 | 100.0 | 0 | 1 | 1.45 |
| eagle_ford | 180d | 120 | 120 | 100.0 | 0 | 0 | 1.45 |

## Held-out priors

Each row is the prior fit on the other folds and then applied to the test wells. `Multi` is `duong` or `legacy`. `De one` is the 30-day one-point first-year effective decline. `60d+ a` and `60d+ m` are the modified Duong profile for a single rate on a window of 60 days or longer. Bone Spring also uses the 90-day blend described above. That blend is the same on every fold, so it is not a column in this table. `180d m`, `180d a prior`, and `180d k` are the modified Duong prior for the Bone Spring 180-day window on that fold. n/a means the fold kept the hyperbolic there, or the play has no separate 180-day prior. `60d scale`, `90d scale`, and `180d scale` multiply the rate after the last fitted day. They are the shrunk training scales described above. `30d s`, `30d w`, and `30d q med` are the 30-day one-rate anchor described above. `30d q med` is barrels per day. `60d anchor w` is the 30-day anchor share in the Bone Spring 60-day blend. `180d duong w` is the unconstrained Duong share in the Bone Spring 180-day blend. n/a on those two columns means the play does not use that blend.

The same Duong profile was applied to the 30-day window, held out on this split, and rejected. 36-month median absolute error and bias moved from 38.0 / -3.4 to 70.7 / -0.5 on Wolfcamp, from 48.7 / -31.6 to 74.1 / -3.8 on Bone Spring, from 41.9 / -17.8 to 77.1 / +6.3 on Eagle Ford, from 33.2 / -4.3 to 59.0 / +0.7 on Middle Bakken, and from 26.7 / -9.1 to 59.2 / +1.1 on Three Forks. Twelve- and 24-month median absolute errors rose by more than 2 points on every play. The 30-day window keeps the anchored hyperbolic type curve.

On the 227-well cache, before this expansion, a uniform multiplicative scale on that same unanchored type curve was also rejected. Chosen on the other folds to cut 36-month bias without raising any training horizon's median absolute error by more than 1 point, then shrunk by 1/(1+8), it left 36-month median absolute error at 58.4 on Wolfcamp, moved Bone Spring from 55.8 to 57.4, Middle Bakken from 53.2 to 53.0, and left Three Forks at 47.7. The largest move was Wolfcamp 24-month, from 56.6 to 58.5. Dropping the shrinkage made it worse: Wolfcamp 36-month went to 68.6 and Wolfcamp 24-month rose by 11.9 points. The raw scale the slack would allow is too small to matter, and a scale large enough to center the bias widens the spread.

On that same 227-well cache, refitting b and the first-year decline on a wider grid, held out, with the same 1-point slack, missed the bar. The largest regression was Middle Bakken late-life EUR, 70.8 to 75.2. Wolfcamp 36-month went from 58.4 to 59.6. Subtracting a held-out cleanup allowance from Bakken days-on (and leaving a full month alone) improved Middle Bakken 36-month from 53.2 to 44.4 and did not move the other plays, because Texas has no days-on column and Three Forks' folds kept an allowance of zero. That is smaller than the rate anchor, and the anchor already lifts the short months, which are the low-rate months. Shifting the Bakken clock so production starts at the end of a partial month changed Middle Bakken 36-month from 53.2 to 53.2 and raised the 12-month error by 0.6. A median analog proportional to the first-month rate, with no damping, centered the bias and raised every play's 36-month error: Wolfcamp 58.4 to 65.8, Bone Spring 55.8 to 60.2, Middle Bakken 53.2 to 58.5, Three Forks 47.7 to 52.4. Wolfcamp 24-month rose by 12.2 points. The anchor keeps the type curve and damps the first-month rate toward that median, so one noisy month does not set the whole forecast.

| Play | Fold | Test wells | Multi | m | a prior | k | b one | De one | 180d m | 180d a prior | 180d k | 60d+ a | 60d+ m | 60d scale | 90d scale | 180d scale | 30d s | 30d w | 30d q med | 60d anchor w | 180d duong w |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| eagle_ford | 0 | 24 | duong | 1.45 | 8.0 | 2 | 1.2 | 0.80 | n/a | n/a | n/a | 7.66 | 1.42 | 1.012 | 1.033 | 1.034 | 1.30 | 0.70 | 119.3 | n/a | n/a |
| eagle_ford | 1 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 7.80 | 1.44 | 1.040 | 1.055 | 1.026 | 1.80 | 0.70 | 132.8 | n/a | n/a |
| eagle_ford | 2 | 24 | duong | 1.45 | 8.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 7.30 | 1.42 | 1.004 | 1.000 | 1.069 | 2.00 | 0.70 | 132.8 | n/a | n/a |
| eagle_ford | 3 | 24 | duong | 1.45 | 8.0 | 8 | 1.0 | 0.90 | n/a | n/a | n/a | 6.57 | 1.40 | 1.000 | 1.000 | 1.043 | 2.00 | 0.70 | 132.8 | n/a | n/a |
| eagle_ford | 4 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.90 | n/a | n/a | n/a | 7.75 | 1.42 | 1.040 | 1.055 | 1.043 | 1.60 | 0.70 | 118.9 | n/a | n/a |
| dj_basin | 0 | 24 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.80 | n/a | n/a | n/a | 9.97 | 1.50 | 1.024 | 1.000 | 1.000 | 1.10 | 0.50 | 192.2 | n/a | n/a |
| dj_basin | 1 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 9.27 | 1.48 | 1.036 | 1.000 | 1.000 | 1.80 | 0.80 | 185.8 | n/a | n/a |
| dj_basin | 2 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.90 | n/a | n/a | n/a | 8.63 | 1.46 | 1.040 | 1.000 | 1.000 | 1.20 | 0.50 | 192.2 | n/a | n/a |
| dj_basin | 3 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 8.31 | 1.46 | 1.024 | 1.000 | 0.983 | 0.90 | 0.50 | 185.5 | n/a | n/a |
| dj_basin | 4 | 24 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.80 | n/a | n/a | n/a | 9.22 | 1.47 | 1.040 | 1.000 | 1.000 | 1.60 | 0.70 | 176.1 | n/a | n/a |
| bone_spring | 0 | 24 | duong | 1.35 | 4.0 | 2 | 0.8 | 0.80 | 1.15 | 1.00 | 8 | 5.59 | 1.35 | 0.980 | 1.011 | 1.009 | 1.60 | 0.50 | 132.3 | 0.35 | 0.40 |
| bone_spring | 1 | 24 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.15 | 1.00 | 8 | 3.80 | 1.28 | 0.992 | 1.011 | 1.017 | 1.10 | 0.50 | 132.3 | 0.35 | 0.35 |
| bone_spring | 2 | 24 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.35 | 8.00 | 2 | 4.11 | 1.29 | 0.980 | 1.000 | 0.957 | 1.30 | 0.40 | 104.5 | 0.65 | 0.20 |
| bone_spring | 3 | 24 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.15 | 1.00 | 8 | 4.81 | 1.32 | 0.996 | 1.005 | 1.017 | 1.30 | 0.50 | 118.3 | 0.40 | 0.35 |
| bone_spring | 4 | 24 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.35 | 8.00 | 2 | 3.18 | 1.24 | 0.988 | 1.011 | 1.000 | 1.40 | 0.50 | 108.0 | 0.50 | 0.90 |
| wolfcamp | 0 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 9.20 | 1.45 | 1.024 | 1.033 | 1.086 | 2.00 | 0.80 | 140.1 | n/a | n/a |
| wolfcamp | 1 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 8.20 | 1.42 | 1.008 | 1.005 | 1.086 | 2.40 | 0.80 | 128.9 | n/a | n/a |
| wolfcamp | 2 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 8.55 | 1.43 | 1.020 | 1.022 | 1.086 | 2.00 | 0.80 | 144.0 | n/a | n/a |
| wolfcamp | 3 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 6.57 | 1.38 | 1.000 | 1.038 | 1.086 | 1.80 | 0.80 | 152.4 | n/a | n/a |
| wolfcamp | 4 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 8.70 | 1.44 | 1.024 | 1.005 | 1.086 | 2.00 | 0.80 | 140.1 | n/a | n/a |
| midland | 0 | 24 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 10.73 | 1.51 | 1.000 | 1.000 | 1.000 | 1.20 | 0.80 | 263.9 | n/a | n/a |
| midland | 1 | 24 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.90 | n/a | n/a | n/a | 9.31 | 1.48 | 1.008 | 1.000 | 1.009 | 1.40 | 0.80 | 273.0 | n/a | n/a |
| midland | 2 | 24 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 9.81 | 1.49 | 1.020 | 1.005 | 1.000 | 1.20 | 0.80 | 262.0 | n/a | n/a |
| midland | 3 | 24 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.90 | n/a | n/a | n/a | 9.01 | 1.47 | 1.016 | 1.005 | 1.000 | 1.40 | 0.70 | 253.7 | n/a | n/a |
| midland | 4 | 24 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 9.58 | 1.48 | 1.016 | 1.005 | 1.000 | 1.20 | 0.80 | 242.6 | n/a | n/a |
| middle_bakken | 0 | 14 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 3.19 | 1.27 | 1.004 | 1.000 | 1.043 | 1.30 | 0.70 | 368.2 | n/a | n/a |
| middle_bakken | 1 | 14 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.62 | 1.23 | 1.040 | 1.005 | 1.026 | 1.40 | 0.70 | 302.4 | n/a | n/a |
| middle_bakken | 2 | 14 | duong | 1.45 | 8.0 | 2 | 0.8 | 0.55 | n/a | n/a | n/a | 2.61 | 1.23 | 1.004 | 1.000 | 1.017 | 0.80 | 0.60 | 386.1 | n/a | n/a |
| middle_bakken | 3 | 13 | duong | 1.35 | 4.0 | 2 | 0.8 | 0.90 | n/a | n/a | n/a | 2.59 | 1.24 | 1.036 | 1.005 | 1.000 | 1.20 | 0.80 | 403.6 | n/a | n/a |
| middle_bakken | 4 | 13 | duong | 1.45 | 8.0 | 2 | 0.8 | 0.90 | n/a | n/a | n/a | 3.00 | 1.26 | 1.000 | 1.000 | 1.017 | 1.40 | 0.70 | 333.3 | n/a | n/a |
| three_forks | 0 | 10 | duong | 1.45 | 8.0 | 2 | 1.2 | 0.90 | n/a | n/a | n/a | 2.69 | 1.25 | 1.000 | 1.055 | 1.051 | 0.80 | 0.50 | 470.8 | n/a | n/a |
| three_forks | 1 | 10 | duong | 1.25 | 2.0 | 8 | 1.0 | 0.90 | n/a | n/a | n/a | 2.36 | 1.21 | 1.004 | 1.016 | 1.009 | 1.10 | 0.60 | 370.2 | n/a | n/a |
| three_forks | 2 | 9 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.84 | 1.25 | 1.004 | 1.055 | 1.000 | 1.20 | 0.50 | 351.2 | n/a | n/a |
| three_forks | 3 | 9 | duong | 1.35 | 4.0 | 2 | 0.8 | 0.90 | n/a | n/a | n/a | 2.60 | 1.23 | 1.000 | 1.005 | 0.966 | 1.10 | 0.50 | 420.5 | n/a | n/a |
| three_forks | 4 | 9 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 3.44 | 1.29 | 1.000 | 1.000 | 1.000 | 1.30 | 0.60 | 289.3 | n/a | n/a |

## Bakken

Middle Bakken and Three Forks, from the free NDIC monthly production workbooks.

Oil and days on production come from the Oil sheet of one workbook per month. The index that names the files is https://www.dmr.nd.gov/oilgas/mprindex.asp. Each file is `https://www.dmr.nd.gov/oilgas/mpr/YYYY_MM.xlsx`. This cache uses 137 workbooks, 2015_05.xlsx through 2026_09.xlsx, 375872729 bytes in total. Per-file byte counts and SHA-256 are `ndic.workbooks` in `backtest/data/source.json`. The PDF on the same index is the typeset copy of the month. The xlsx is the public workbook. No subscription well-search is used.

The Oil sheet is one row per NDIC file number, which is one well. `Oil` is barrels. `Days` is the number of days the well produced. There is no lease allocation.

Rate. Monthly oil is divided by `Days` when that count is from 1 through the calendar length of the month, inclusive. A missing count, a zero, or a count longer than the month uses the calendar length. RRC rows have no `Days` column, so every RRC rate uses the calendar length. The fit point stays at the calendar midpoint either way. A shut-in month (oil = 0) keeps its place on that calendar and stays out of the rate fit. Cumulative oil, including the 12-, 24-, and 36-month targets, is the sum of monthly barrels. Modified Arps, Duong, and SEPD integrate that producing-day rate across every calendar day, including a partial first month. The app's one-point forecast multiplies the first month by days on production over the calendar length when that ratio is below one, and leaves later months at full uptime.

On this sample the first producing month has a median of 22.0 days on production and a median calendar length of 30.0 days (115 wells). Across 13223 producing months, 33.6% have fewer days on than calendar days.

Selection. The pool is BAKKEN, BAKKEN/THREE FORKS, or THREE FORKS. Sanish is a separate NDIC pool and is not included. The bench comes from the last token of the well name. Three Forks tokens are TFH, HTF, TF, and the Hess-style T or T2 (`43-35T`, `11T2`). Middle Bakken tokens are MBH, MB, the Hess-style B or B2, and a horizontal H, H2, or HS. One trailing `-R` or `R` is a re-entry marker and is ignored (`1H-R`, `7TFH-R`). A generic H in the THREE FORKS pool is labeled Three Forks. A name with no horizontal designator is dropped. A well whose months disagree on the bench is dropped.

First oil in the first workbook month is dropped. That month is the start of the xlsx record (2015_05.xlsx), so a well already producing then may have started earlier. From the first oil month through the last oil month, every calendar month has to be present in the workbooks. A zero between two oil months is a shut-in and stays. Months after the last oil month are not history. The well needs at least 108 of those months, at least 8000 bbl in the first six, and no month above 450000 bbl. 1682 wells pass those gates. Drop counts are `ndic.drop_reasons` in `source.json`.

The sample keeps Dunn, McKenzie, Mountrail, Williams. Within each bench it keeps the 8 operators with the most eligible wells in those counties, and at most 1 well per operator, per county, per first-production year, taking the lowest API10 in that cell. The operator count is the first step of a fixed ladder that reaches at least 100 wells: 6, 8, 10 operators in the four core counties; 8, 12 operators in the four core counties plus Burke and Divide. Cache built at 2026-12-03T15:54:34Z.

* Middle Bakken: 1327 eligible, 68 sampled. Operators: HESS BAKKEN INVESTMENTS II, LLC, CONTINENTAL RESOURCES, INC., WHITING OIL AND GAS CORPORATION, EOG RESOURCES, INC., HRC OPERATING, LLC, BURLINGTON RESOURCES OIL & GAS COMPANY LP, STATOIL OIL & GAS LP, OASIS PETROLEUM NORTH AMERICA LLC.
* Three Forks: 286 eligible, 47 sampled. Operators: OASIS PETROLEUM NORTH AMERICA LLC, BURLINGTON RESOURCES OIL & GAS COMPANY LP, STATOIL OIL & GAS LP, WHITING OIL AND GAS CORPORATION, MARATHON OIL COMPANY, SLAWSON EXPLORATION COMPANY, INC., ZAVANNA, LLC, LIBERTY RESOURCES MANAGEMENT COMPANY, LLC.

First-production years: Middle Bakken 2015: 25, 2016: 22, 2017: 21; Three Forks 2015: 17, 2016: 16, 2017: 14.

Counties: Middle Bakken Dunn 13, McKenzie 24, Mountrail 16, Williams 15; Three Forks Dunn 7, McKenzie 14, Mountrail 12, Williams 14.

Across 115 Bakken wells the median share of the late-life EUR reference already produced is 100.0% (P10 98.8%, P90 100.0%). 87.8% of the wells are already at or below 50 bbl/d, so for those wells the reference is the measured cumulative and the tail adds nothing. The 6% tail floor was applied on 41.7% of wells.

### 36-month cumulative oil

All four models. Median absolute percent error, signed P10 and P90, and signed-median bias.

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| middle_bakken | 30d (1 mo) | 36-month cum | current app | 68 | 68 | 33.2 | -52.4 | 84.3 | -4.3 |
| middle_bakken | 30d (1 mo) | 36-month cum | modified Arps | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | current app | 68 | 68 | 33.7 | -66.9 | 45.5 | -21.0 |
| middle_bakken | 60d (2 mo) | 36-month cum | modified Arps | 68 | 61 | 53.7 | -65.7 | 165.0 | -5.0 |
| middle_bakken | 60d (2 mo) | 36-month cum | Duong | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | SEPD | 68 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | current app | 68 | 68 | 24.6 | -56.0 | 53.9 | -17.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | modified Arps | 68 | 66 | 49.3 | -53.5 | 191.0 | 12.9 |
| middle_bakken | 90d (3 mo) | 36-month cum | Duong | 68 | 60 | 47.8 | -38.8 | 323.9 | 27.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | SEPD | 68 | 60 | 53.8 | -54.1 | 211.3 | 22.2 |
| middle_bakken | 180d (6 mo) | 36-month cum | current app | 68 | 68 | 21.4 | -36.5 | 43.3 | -5.8 |
| middle_bakken | 180d (6 mo) | 36-month cum | modified Arps | 68 | 68 | 37.0 | -37.8 | 153.9 | 22.3 |
| middle_bakken | 180d (6 mo) | 36-month cum | Duong | 68 | 68 | 34.8 | -19.0 | 217.6 | 30.8 |
| middle_bakken | 180d (6 mo) | 36-month cum | SEPD | 68 | 68 | 38.9 | -38.2 | 157.4 | 25.2 |
| three_forks | 30d (1 mo) | 36-month cum | current app | 47 | 47 | 26.7 | -59.0 | 37.9 | -9.1 |
| three_forks | 30d (1 mo) | 36-month cum | modified Arps | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | current app | 47 | 47 | 33.5 | -68.8 | 40.8 | -12.4 |
| three_forks | 60d (2 mo) | 36-month cum | modified Arps | 47 | 41 | 51.5 | -51.5 | 180.5 | 6.5 |
| three_forks | 60d (2 mo) | 36-month cum | Duong | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | SEPD | 47 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | current app | 47 | 47 | 37.0 | -52.7 | 43.6 | -17.0 |
| three_forks | 90d (3 mo) | 36-month cum | modified Arps | 47 | 47 | 50.8 | -53.6 | 181.0 | 9.8 |
| three_forks | 90d (3 mo) | 36-month cum | Duong | 47 | 41 | 38.8 | -42.7 | 212.1 | 6.9 |
| three_forks | 90d (3 mo) | 36-month cum | SEPD | 47 | 41 | 66.6 | -44.7 | 197.2 | 26.9 |
| three_forks | 180d (6 mo) | 36-month cum | current app | 47 | 47 | 18.3 | -37.1 | 35.6 | -1.6 |
| three_forks | 180d (6 mo) | 36-month cum | modified Arps | 47 | 47 | 41.4 | -29.8 | 123.2 | 28.7 |
| three_forks | 180d (6 mo) | 36-month cum | Duong | 47 | 47 | 31.9 | -15.7 | 168.1 | 27.7 |
| three_forks | 180d (6 mo) | 36-month cum | SEPD | 47 | 47 | 45.2 | -32.7 | 143.1 | 26.4 |


### Bakken fit coverage

| Fit window | Wells | Fits | Fit rate % | Prior | Underdetermined | Median m or b |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 115 | 115 | 100.0 | 115 | 115 | 0.80 |
| 60d | 115 | 115 | 100.0 | 13 | 115 | 1.35 |
| 90d | 115 | 115 | 100.0 | 2 | 14 | 1.35 |
| 180d | 115 | 115 | 100.0 | 0 | 0 | 1.35 |

## Gas and water

The oil rows above are unchanged. Gas and water use the same model on the stream: modified Duong with a prior held out by well (5 folds, seed 4860), the same Bone Spring window rules, and a late-life EUR equal to the 36-month forecast times a held-out ratio. The economic limit stays 50 per day, in Mcf/d for gas and bbl/d for water. Modified Arps, Duong, and SEPD are the same baselines.

Texas oil leases contribute casinghead gas from `LEASE_CSGD_PROD_VOL`. The RRC lease-cycle table has no water column, so Texas water is not scored. North Dakota gas is the Oil-sheet `Gas` column (Mcf) and water is `Wtr` (bbl), from the same workbook row as the cached oil. Colorado gas is `GasProduced` and water is `WaterProduced`, summed the same way as the DJ oil cache. File hashes are the ones already in `source.json`. Volumes are `backtest/data/streams.csv`.

A well with no positive volume for the stream is left out. Gas: Wolfcamp 118 of 120, Eagle Ford 119 of 120.

### Gas

**36-month cum.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Bone Spring | 30d | current app | 120 | 120 | 57.5 | -17.4 |
| Bone Spring | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Bone Spring | 30d | Duong | 120 | 0 | n/a | n/a |
| Bone Spring | 30d | SEPD | 120 | 0 | n/a | n/a |
| Bone Spring | 60d | current app | 120 | 120 | 43.8 | -0.4 |
| Bone Spring | 60d | modified Arps | 120 | 114 | 47.6 | 1.8 |
| Bone Spring | 60d | Duong | 120 | 0 | n/a | n/a |
| Bone Spring | 60d | SEPD | 120 | 0 | n/a | n/a |
| Bone Spring | 90d | current app | 120 | 120 | 39.3 | -25.0 |
| Bone Spring | 90d | modified Arps | 120 | 119 | 52.5 | 0.7 |
| Bone Spring | 90d | Duong | 120 | 110 | 46.3 | -10.7 |
| Bone Spring | 90d | SEPD | 120 | 110 | 55.5 | 7.4 |
| Bone Spring | 180d | current app | 120 | 120 | 26.4 | 10.2 |
| Bone Spring | 180d | modified Arps | 120 | 120 | 40.9 | 7.8 |
| Bone Spring | 180d | Duong | 120 | 120 | 30.1 | -2.7 |
| Bone Spring | 180d | SEPD | 120 | 120 | 41.7 | 11.7 |
| Wolfcamp | 30d | current app | 118 | 118 | 48.3 | -6.1 |
| Wolfcamp | 30d | modified Arps | 118 | 0 | n/a | n/a |
| Wolfcamp | 30d | Duong | 118 | 0 | n/a | n/a |
| Wolfcamp | 30d | SEPD | 118 | 0 | n/a | n/a |
| Wolfcamp | 60d | current app | 118 | 118 | 46.7 | -24.9 |
| Wolfcamp | 60d | modified Arps | 118 | 109 | 77.3 | 48.1 |
| Wolfcamp | 60d | Duong | 118 | 0 | n/a | n/a |
| Wolfcamp | 60d | SEPD | 118 | 0 | n/a | n/a |
| Wolfcamp | 90d | current app | 118 | 118 | 37.3 | -15.2 |
| Wolfcamp | 90d | modified Arps | 118 | 112 | 68.9 | 52.1 |
| Wolfcamp | 90d | Duong | 118 | 108 | 59.3 | 22.7 |
| Wolfcamp | 90d | SEPD | 118 | 108 | 70.6 | 50.2 |
| Wolfcamp | 180d | current app | 118 | 118 | 26.3 | -15.9 |
| Wolfcamp | 180d | modified Arps | 118 | 118 | 40.8 | 17.2 |
| Wolfcamp | 180d | Duong | 118 | 117 | 30.5 | -2.1 |
| Wolfcamp | 180d | SEPD | 118 | 117 | 44.5 | 20.3 |
| Eagle Ford | 30d | current app | 119 | 119 | 45.5 | -15.9 |
| Eagle Ford | 30d | modified Arps | 119 | 0 | n/a | n/a |
| Eagle Ford | 30d | Duong | 119 | 0 | n/a | n/a |
| Eagle Ford | 30d | SEPD | 119 | 0 | n/a | n/a |
| Eagle Ford | 60d | current app | 119 | 119 | 41.5 | -18.8 |
| Eagle Ford | 60d | modified Arps | 119 | 118 | 66.5 | 25.9 |
| Eagle Ford | 60d | Duong | 119 | 0 | n/a | n/a |
| Eagle Ford | 60d | SEPD | 119 | 0 | n/a | n/a |
| Eagle Ford | 90d | current app | 119 | 119 | 36.2 | -14.2 |
| Eagle Ford | 90d | modified Arps | 119 | 118 | 56.2 | 31.0 |
| Eagle Ford | 90d | Duong | 119 | 113 | 52.9 | 0.3 |
| Eagle Ford | 90d | SEPD | 119 | 113 | 58.6 | 34.2 |
| Eagle Ford | 180d | current app | 119 | 119 | 28.7 | -6.9 |
| Eagle Ford | 180d | modified Arps | 119 | 119 | 34.0 | -1.1 |
| Eagle Ford | 180d | Duong | 119 | 117 | 28.3 | 0.3 |
| Eagle Ford | 180d | SEPD | 119 | 117 | 37.8 | 0.3 |
| Middle Bakken | 30d | current app | 68 | 68 | 47.5 | -24.0 |
| Middle Bakken | 30d | modified Arps | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | current app | 68 | 68 | 44.3 | -26.7 |
| Middle Bakken | 60d | modified Arps | 68 | 60 | 42.1 | -13.8 |
| Middle Bakken | 60d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 90d | current app | 68 | 68 | 43.7 | -8.4 |
| Middle Bakken | 90d | modified Arps | 68 | 64 | 44.8 | 2.4 |
| Middle Bakken | 90d | Duong | 68 | 60 | 52.5 | 2.5 |
| Middle Bakken | 90d | SEPD | 68 | 60 | 48.3 | 10.7 |
| Middle Bakken | 180d | current app | 68 | 68 | 35.8 | 16.3 |
| Middle Bakken | 180d | modified Arps | 68 | 68 | 44.2 | 16.7 |
| Middle Bakken | 180d | Duong | 68 | 68 | 49.2 | 17.4 |
| Middle Bakken | 180d | SEPD | 68 | 68 | 48.6 | 20.8 |
| Three Forks | 30d | current app | 47 | 47 | 41.5 | -23.9 |
| Three Forks | 30d | modified Arps | 47 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 60d | current app | 47 | 47 | 63.9 | -14.3 |
| Three Forks | 60d | modified Arps | 47 | 41 | 73.1 | 1.4 |
| Three Forks | 60d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 90d | current app | 47 | 47 | 46.9 | -7.3 |
| Three Forks | 90d | modified Arps | 47 | 45 | 53.0 | 9.8 |
| Three Forks | 90d | Duong | 47 | 41 | 59.0 | 19.6 |
| Three Forks | 90d | SEPD | 47 | 41 | 62.0 | 30.4 |
| Three Forks | 180d | current app | 47 | 47 | 39.6 | -6.3 |
| Three Forks | 180d | modified Arps | 47 | 47 | 38.5 | 9.8 |
| Three Forks | 180d | Duong | 47 | 46 | 43.2 | 34.1 |
| Three Forks | 180d | SEPD | 47 | 46 | 40.3 | 17.4 |
| Midland | 30d | current app | 120 | 120 | 54.5 | -37.7 |
| Midland | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Midland | 30d | Duong | 120 | 0 | n/a | n/a |
| Midland | 30d | SEPD | 120 | 0 | n/a | n/a |
| Midland | 60d | current app | 120 | 120 | 45.8 | 3.0 |
| Midland | 60d | modified Arps | 120 | 117 | 46.2 | 3.2 |
| Midland | 60d | Duong | 120 | 0 | n/a | n/a |
| Midland | 60d | SEPD | 120 | 0 | n/a | n/a |
| Midland | 90d | current app | 120 | 120 | 42.0 | 20.5 |
| Midland | 90d | modified Arps | 120 | 119 | 42.4 | 23.5 |
| Midland | 90d | Duong | 120 | 117 | 58.3 | 23.9 |
| Midland | 90d | SEPD | 120 | 117 | 42.5 | 24.4 |
| Midland | 180d | current app | 120 | 120 | 37.3 | 21.3 |
| Midland | 180d | modified Arps | 120 | 119 | 39.5 | 25.1 |
| Midland | 180d | Duong | 120 | 119 | 34.8 | 3.9 |
| Midland | 180d | SEPD | 120 | 119 | 42.7 | 31.3 |
| DJ Basin | 30d | current app | 120 | 120 | 41.8 | -7.5 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | current app | 120 | 120 | 47.5 | -7.9 |
| DJ Basin | 60d | modified Arps | 120 | 120 | 47.4 | -7.9 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 90d | current app | 120 | 120 | 38.5 | 13.0 |
| DJ Basin | 90d | modified Arps | 120 | 120 | 37.7 | 14.8 |
| DJ Basin | 90d | Duong | 120 | 118 | 91.6 | 91.6 |
| DJ Basin | 90d | SEPD | 120 | 118 | 40.4 | 14.6 |
| DJ Basin | 180d | current app | 120 | 120 | 40.0 | 31.2 |
| DJ Basin | 180d | modified Arps | 120 | 120 | 42.4 | 36.1 |
| DJ Basin | 180d | Duong | 120 | 118 | 48.7 | 48.7 |
| DJ Basin | 180d | SEPD | 120 | 118 | 43.3 | 40.2 |

**late-life EUR.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Bone Spring | 30d | current app | 120 | 113 | 55.5 | -22.9 |
| Bone Spring | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Bone Spring | 30d | Duong | 120 | 0 | n/a | n/a |
| Bone Spring | 30d | SEPD | 120 | 0 | n/a | n/a |
| Bone Spring | 60d | current app | 120 | 113 | 44.2 | -12.3 |
| Bone Spring | 60d | modified Arps | 120 | 108 | 98.5 | 57.3 |
| Bone Spring | 60d | Duong | 120 | 0 | n/a | n/a |
| Bone Spring | 60d | SEPD | 120 | 0 | n/a | n/a |
| Bone Spring | 90d | current app | 120 | 113 | 48.3 | -32.4 |
| Bone Spring | 90d | modified Arps | 120 | 112 | 96.4 | 14.0 |
| Bone Spring | 90d | Duong | 120 | 105 | 86.9 | -48.4 |
| Bone Spring | 90d | SEPD | 120 | 105 | 239.2 | 239.2 |
| Bone Spring | 180d | current app | 120 | 113 | 49.8 | 10.3 |
| Bone Spring | 180d | modified Arps | 120 | 113 | 88.0 | 11.9 |
| Bone Spring | 180d | Duong | 120 | 113 | 81.7 | -25.0 |
| Bone Spring | 180d | SEPD | 120 | 113 | 179.8 | 179.8 |
| Wolfcamp | 30d | current app | 118 | 110 | 51.9 | -11.0 |
| Wolfcamp | 30d | modified Arps | 118 | 0 | n/a | n/a |
| Wolfcamp | 30d | Duong | 118 | 0 | n/a | n/a |
| Wolfcamp | 30d | SEPD | 118 | 0 | n/a | n/a |
| Wolfcamp | 60d | current app | 118 | 110 | 60.6 | -33.4 |
| Wolfcamp | 60d | modified Arps | 118 | 101 | 143.6 | 143.6 |
| Wolfcamp | 60d | Duong | 118 | 0 | n/a | n/a |
| Wolfcamp | 60d | SEPD | 118 | 0 | n/a | n/a |
| Wolfcamp | 90d | current app | 118 | 110 | 51.9 | -23.3 |
| Wolfcamp | 90d | modified Arps | 118 | 104 | 178.0 | 178.0 |
| Wolfcamp | 90d | Duong | 118 | 100 | 83.5 | -20.8 |
| Wolfcamp | 90d | SEPD | 118 | 100 | 406.9 | 406.9 |
| Wolfcamp | 180d | current app | 118 | 110 | 39.4 | -20.5 |
| Wolfcamp | 180d | modified Arps | 118 | 110 | 84.9 | 34.4 |
| Wolfcamp | 180d | Duong | 118 | 109 | 75.8 | -33.8 |
| Wolfcamp | 180d | SEPD | 118 | 109 | 194.0 | 194.0 |
| Eagle Ford | 30d | current app | 119 | 111 | 42.0 | -14.2 |
| Eagle Ford | 30d | modified Arps | 119 | 0 | n/a | n/a |
| Eagle Ford | 30d | Duong | 119 | 0 | n/a | n/a |
| Eagle Ford | 30d | SEPD | 119 | 0 | n/a | n/a |
| Eagle Ford | 60d | current app | 119 | 111 | 40.4 | -8.0 |
| Eagle Ford | 60d | modified Arps | 119 | 110 | 100.0 | 81.9 |
| Eagle Ford | 60d | Duong | 119 | 0 | n/a | n/a |
| Eagle Ford | 60d | SEPD | 119 | 0 | n/a | n/a |
| Eagle Ford | 90d | current app | 119 | 111 | 37.7 | -6.6 |
| Eagle Ford | 90d | modified Arps | 119 | 110 | 100.0 | 13.3 |
| Eagle Ford | 90d | Duong | 119 | 107 | 82.8 | -48.5 |
| Eagle Ford | 90d | SEPD | 119 | 107 | 248.9 | 248.9 |
| Eagle Ford | 180d | current app | 119 | 111 | 31.1 | -6.8 |
| Eagle Ford | 180d | modified Arps | 119 | 111 | 76.1 | -48.9 |
| Eagle Ford | 180d | Duong | 119 | 111 | 73.0 | -56.1 |
| Eagle Ford | 180d | SEPD | 119 | 111 | 88.2 | -43.4 |
| Middle Bakken | 30d | current app | 68 | 68 | 57.7 | -39.3 |
| Middle Bakken | 30d | modified Arps | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | current app | 68 | 68 | 49.5 | -31.3 |
| Middle Bakken | 60d | modified Arps | 68 | 60 | 86.0 | -60.0 |
| Middle Bakken | 60d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 90d | current app | 68 | 68 | 53.1 | -25.7 |
| Middle Bakken | 90d | modified Arps | 68 | 64 | 86.0 | -34.9 |
| Middle Bakken | 90d | Duong | 68 | 60 | 95.6 | -47.3 |
| Middle Bakken | 90d | SEPD | 68 | 60 | 97.1 | 13.7 |
| Middle Bakken | 180d | current app | 68 | 68 | 49.6 | 9.8 |
| Middle Bakken | 180d | modified Arps | 68 | 68 | 88.5 | -31.4 |
| Middle Bakken | 180d | Duong | 68 | 68 | 86.0 | -34.3 |
| Middle Bakken | 180d | SEPD | 68 | 68 | 95.4 | 52.1 |
| Three Forks | 30d | current app | 47 | 47 | 52.5 | -38.6 |
| Three Forks | 30d | modified Arps | 47 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 60d | current app | 47 | 47 | 63.5 | -33.4 |
| Three Forks | 60d | modified Arps | 47 | 41 | 94.5 | -1.3 |
| Three Forks | 60d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 90d | current app | 47 | 47 | 61.8 | -37.1 |
| Three Forks | 90d | modified Arps | 47 | 45 | 93.4 | 17.7 |
| Three Forks | 90d | Duong | 47 | 41 | 92.5 | -32.4 |
| Three Forks | 90d | SEPD | 47 | 41 | 154.9 | 154.9 |
| Three Forks | 180d | current app | 47 | 47 | 51.9 | -26.2 |
| Three Forks | 180d | modified Arps | 47 | 47 | 79.3 | -35.7 |
| Three Forks | 180d | Duong | 47 | 46 | 80.1 | 8.7 |
| Three Forks | 180d | SEPD | 47 | 46 | 96.6 | 77.8 |
| Midland | 30d | current app | 120 | 118 | 61.3 | -44.5 |
| Midland | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Midland | 30d | Duong | 120 | 0 | n/a | n/a |
| Midland | 30d | SEPD | 120 | 0 | n/a | n/a |
| Midland | 60d | current app | 120 | 118 | 53.2 | -11.4 |
| Midland | 60d | modified Arps | 120 | 115 | 60.2 | 19.0 |
| Midland | 60d | Duong | 120 | 0 | n/a | n/a |
| Midland | 60d | SEPD | 120 | 0 | n/a | n/a |
| Midland | 90d | current app | 120 | 118 | 54.1 | -2.4 |
| Midland | 90d | modified Arps | 120 | 117 | 73.9 | 38.7 |
| Midland | 90d | Duong | 120 | 115 | 87.3 | -22.4 |
| Midland | 90d | SEPD | 120 | 115 | 163.3 | 163.3 |
| Midland | 180d | current app | 120 | 118 | 54.3 | 8.0 |
| Midland | 180d | modified Arps | 120 | 117 | 85.7 | 44.5 |
| Midland | 180d | Duong | 120 | 117 | 76.9 | -50.4 |
| Midland | 180d | SEPD | 120 | 117 | 185.9 | 185.9 |
| DJ Basin | 30d | current app | 120 | 108 | 62.2 | -20.7 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | current app | 120 | 108 | 55.8 | -20.7 |
| DJ Basin | 60d | modified Arps | 120 | 108 | 98.1 | 74.2 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 90d | current app | 120 | 108 | 46.0 | 1.0 |
| DJ Basin | 90d | modified Arps | 120 | 108 | 138.5 | 138.5 |
| DJ Basin | 90d | Duong | 120 | 106 | 449.8 | 449.8 |
| DJ Basin | 90d | SEPD | 120 | 106 | 345.0 | 345.0 |
| DJ Basin | 180d | current app | 120 | 108 | 36.0 | 7.7 |
| DJ Basin | 180d | modified Arps | 120 | 108 | 182.7 | 182.7 |
| DJ Basin | 180d | Duong | 120 | 106 | 123.2 | 123.2 |
| DJ Basin | 180d | SEPD | 120 | 106 | 435.2 | 435.2 |

### Water

**36-month cum.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Middle Bakken | 30d | current app | 68 | 68 | 37.7 | -1.7 |
| Middle Bakken | 30d | modified Arps | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | current app | 68 | 68 | 29.1 | -20.1 |
| Middle Bakken | 60d | modified Arps | 68 | 63 | 40.9 | -9.1 |
| Middle Bakken | 60d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 90d | current app | 68 | 68 | 24.8 | -14.9 |
| Middle Bakken | 90d | modified Arps | 68 | 66 | 40.7 | -6.7 |
| Middle Bakken | 90d | Duong | 68 | 60 | 37.4 | -8.5 |
| Middle Bakken | 90d | SEPD | 68 | 60 | 51.9 | -10.5 |
| Middle Bakken | 180d | current app | 68 | 68 | 15.0 | -1.6 |
| Middle Bakken | 180d | modified Arps | 68 | 68 | 22.7 | -2.4 |
| Middle Bakken | 180d | Duong | 68 | 68 | 24.6 | 17.1 |
| Middle Bakken | 180d | SEPD | 68 | 68 | 32.4 | -0.1 |
| Three Forks | 30d | current app | 47 | 47 | 20.6 | 0.1 |
| Three Forks | 30d | modified Arps | 47 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 60d | current app | 47 | 47 | 29.8 | -16.4 |
| Three Forks | 60d | modified Arps | 47 | 43 | 62.3 | 38.5 |
| Three Forks | 60d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 90d | current app | 47 | 47 | 26.8 | -13.9 |
| Three Forks | 90d | modified Arps | 47 | 46 | 47.2 | -12.5 |
| Three Forks | 90d | Duong | 47 | 42 | 35.9 | -12.3 |
| Three Forks | 90d | SEPD | 47 | 42 | 56.8 | -11.3 |
| Three Forks | 180d | current app | 47 | 47 | 21.1 | -4.7 |
| Three Forks | 180d | modified Arps | 47 | 47 | 33.9 | -9.3 |
| Three Forks | 180d | Duong | 47 | 46 | 24.1 | 11.1 |
| Three Forks | 180d | SEPD | 47 | 46 | 35.5 | -13.3 |
| DJ Basin | 30d | current app | 120 | 120 | 98.9 | 91.9 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | current app | 120 | 120 | 75.3 | 37.7 |
| DJ Basin | 60d | modified Arps | 120 | 110 | 63.5 | 42.3 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 90d | current app | 120 | 120 | 38.1 | 27.5 |
| DJ Basin | 90d | modified Arps | 120 | 119 | 38.7 | 29.2 |
| DJ Basin | 90d | Duong | 120 | 103 | 54.6 | 49.4 |
| DJ Basin | 90d | SEPD | 120 | 103 | 31.7 | 5.7 |
| DJ Basin | 180d | current app | 120 | 120 | 28.1 | 7.8 |
| DJ Basin | 180d | modified Arps | 120 | 120 | 28.6 | 9.9 |
| DJ Basin | 180d | Duong | 120 | 118 | 38.7 | 28.9 |
| DJ Basin | 180d | SEPD | 120 | 118 | 24.8 | -6.0 |

**late-life EUR.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Middle Bakken | 30d | current app | 68 | 68 | 44.2 | -4.5 |
| Middle Bakken | 30d | modified Arps | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | current app | 68 | 68 | 38.9 | -20.7 |
| Middle Bakken | 60d | modified Arps | 68 | 63 | 82.1 | -64.7 |
| Middle Bakken | 60d | Duong | 68 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 68 | 0 | n/a | n/a |
| Middle Bakken | 90d | current app | 68 | 68 | 36.1 | -9.3 |
| Middle Bakken | 90d | modified Arps | 68 | 66 | 77.5 | -63.8 |
| Middle Bakken | 90d | Duong | 68 | 60 | 81.4 | -61.0 |
| Middle Bakken | 90d | SEPD | 68 | 60 | 80.9 | -66.8 |
| Middle Bakken | 180d | current app | 68 | 68 | 25.7 | -3.3 |
| Middle Bakken | 180d | modified Arps | 68 | 68 | 71.7 | -53.0 |
| Middle Bakken | 180d | Duong | 68 | 68 | 67.8 | -41.7 |
| Middle Bakken | 180d | SEPD | 68 | 68 | 79.3 | -57.5 |
| Three Forks | 30d | current app | 47 | 47 | 30.0 | -9.1 |
| Three Forks | 30d | modified Arps | 47 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 60d | current app | 47 | 47 | 39.7 | -22.2 |
| Three Forks | 60d | modified Arps | 47 | 43 | 83.6 | -20.1 |
| Three Forks | 60d | Duong | 47 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 47 | 0 | n/a | n/a |
| Three Forks | 90d | current app | 47 | 47 | 42.2 | -20.0 |
| Three Forks | 90d | modified Arps | 47 | 46 | 75.1 | -58.8 |
| Three Forks | 90d | Duong | 47 | 42 | 73.7 | -59.0 |
| Three Forks | 90d | SEPD | 47 | 42 | 85.8 | -54.7 |
| Three Forks | 180d | current app | 47 | 47 | 31.7 | -4.7 |
| Three Forks | 180d | modified Arps | 47 | 47 | 67.6 | -48.5 |
| Three Forks | 180d | Duong | 47 | 46 | 76.8 | -21.1 |
| Three Forks | 180d | SEPD | 47 | 46 | 76.1 | -55.7 |
| DJ Basin | 30d | current app | 120 | 112 | 95.6 | 67.7 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | current app | 120 | 112 | 82.0 | 27.8 |
| DJ Basin | 60d | modified Arps | 120 | 102 | 78.1 | -36.8 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 90d | current app | 120 | 112 | 50.7 | 27.4 |
| DJ Basin | 90d | modified Arps | 120 | 111 | 61.2 | -38.1 |
| DJ Basin | 90d | Duong | 120 | 96 | 66.0 | -33.5 |
| DJ Basin | 90d | SEPD | 120 | 96 | 61.1 | -46.8 |
| DJ Basin | 180d | current app | 120 | 112 | 41.5 | 10.3 |
| DJ Basin | 180d | modified Arps | 120 | 112 | 57.5 | -44.4 |
| DJ Basin | 180d | Duong | 120 | 110 | 71.3 | -41.7 |
| DJ Basin | 180d | SEPD | 120 | 110 | 61.8 | -47.9 |

A GOR variant, the oil forecast times gas/oil over the fit window, was scored on the same wells. It beat the direct gas fit on 11 of 56 36-month and late-life cells, which is not a win, so it is not in the app or the scoreboard.
