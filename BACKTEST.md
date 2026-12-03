# Backtest scoreboard

Regenerate this file and `backtest/results/scoreboard.csv` from the cached wells with:

```bash
python -m backtest.run_scoreboard
```

Rebuild the cache from the public RRC and NDIC files with:

```bash
python -m backtest.fetch_public
```

The fetch downloads the PDQ dump and the horizontal-permit file into `$BACKTEST_RAW` (default `/tmp/rrc`), and the NDIC monthly workbooks into `$BACKTEST_RAW/ndic`. Those archives are not committed. The scoreboard command reads only `backtest/data/`. `python -m backtest.fetch_public --only ndic` rebuilds the Bakken files and leaves the Texas CSVs in place.

## Sample

wolfcamp 72, bone_spring 40 single-well oil leases. Sample rule: at least 108 continuous months from first oil, first production year 2012-2017, up to 12 wells per year by API, then the longest remaining histories until each play has 40 wells or the pool runs out.

| Play | Wells |
| --- | --- |
| Wolfcamp | 72 |
| Bone Spring | 40 |

Middle Bakken 68, Three Forks 47 horizontal wells from NDIC file numbers. The Bakken section records the operator, county, and vintage cut.

| Play | Wells |
| --- | --- |
| Middle Bakken | 68 |
| Three Forks | 47 |

## Where the data comes from

Oil volumes are lease-month `LEASE_OIL_PROD_VOL` from the RRC Production Data Query dump (`PDQ_DSV.zip`, table `OG_LEASE_CYCLE_DATA_TABLE`).

* Dump: https://mft.rrc.texas.gov/link/1f5ddb8d-329a-4459-b7f8-177b4f5ee60d
* Layout manual: https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf
* File bytes: 3734056883
* SHA-256: `08c4e2e2b5a3db94890b58714c7cf77ee21d61d3af6365a146d769996e7a2395`

A lease is kept only when `OG_WELL_COMPLETION` lists exactly one API and the RRC horizontal drilling permit file (`daf318`) validates that same API, on that same lease, as an oil well in a Wolfcamp or Bone Spring field. There is no allocation of multi-well leases. Spraberry field names, and field names that cite both Wolfcamp and Bone Spring, are excluded. Gas-well condensate is not in this scoreboard.

* Permits: https://mft.rrc.texas.gov/link/c725637f-6748-47b9-ad74-e0396879d88b
* Layout manual: https://www.rrc.texas.gov/media/yi0p3f3j/horizontaldrillingpermits.pdf
* File bytes: 62712604
* SHA-256: `e787fcbe25970428815943bbd9565d1c11c482184e9a273f9bfc059dd66a3102`

Districts are RRC District 08 and 8A (internal district numbers 10 and 11). Cache built at 2026-12-03T15:13:56Z.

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

Each producing month is placed at its calendar midpoint, in days since the start of the first producing month. Shut-in months (oil = 0) stay on that calendar so later midpoints keep the gap, and they are left out of the rate fit. Actual cumulative oil is the sum of reported monthly oil, including zeros. When a month reports days on production between 1 and the calendar length, the rate is monthly oil divided by that count. A missing count, a zero, or a longer count uses the calendar length. NDIC supplies that count. RRC does not, so RRC rates use the calendar length.

Targets are actual cumulative oil at 12, 24, and 36 months, and a late-life EUR reference. The reference is cumulative oil through the last reported month plus the remaining oil from an exponential decline fit to the last 24 months (at least 12 of them producing). The exponential stops at 50 bbl/d or 40 years. If the fitted tail is flatter than a 6% effective annual decline, or is still rising, the tail is replaced by that 6% floor. Across 112 Texas wells the median share of the late-life EUR reference already produced is 100.0% (P10 100.0%, P90 100.0%). 91.1% of the wells are already at or below 50 bbl/d, so for those wells the reference is the measured cumulative and the tail adds nothing. The 6% tail floor was applied on 33.0% of wells. This reference is not measured ultimate recovery. On a shale well that is still in transient flow, the floor cuts the tail and the exponential ignores a hyperbolic b, so the reference can sit below a real EUR.

Historical audit of the combined Texas and Bakken cache behind this scoreboard (227 wells: Wolfcamp, Bone Spring, Middle Bakken, and Three Forks), checked once against the model EUR and left unchanged. These counts are not recomputed from whatever files the scoreboard loads, so a Texas-only cache still prints this paragraph and does not drop the Three Forks figures. The model uses the same 50 bbl/d limit and the same 6% terminal decline. Its time cap is 10949 days from first production. The reference cap is 40 years from the last producing month. Rebuilding the tail with only the days left until day 10949 changes 1 of those 227 wells, by 2.6% of that well's reference. Median remaining oil is zero: 89.4% of those wells are already at or below 50 bbl/d, so the reference is the measured cumulative, not an Arps tail. Oil reported after the last month still at or above 50 bbl/d is a median 8.5% of cumulative. The forecast does not count barrels below that limit. Dropping that oil and using the model's time cap would shrink the reference by about 9% and move current-app EUR bias by about 5 to 13 points (Wolfcamp 90-day -60.7 to -50.7, Bone Spring 90-day -84.1 to -73.0, Three Forks 180-day -35.3 to -26.1). The same change pushes high baselines further high (Wolfcamp 90-day modified Arps +284.5 to +301.4). The low bias would remain, and the dropped barrels were reported, so the reference stays the measured cumulative plus the exponential tail.

## Models

* **current app** — `EURPredictor.predict` in `src/eur_predictor.py`. With two or more rates this is a modified Duong curve, `q(t) = q1 * t^(-m) * exp(a/(1-m) * (t^(1-m) - 1))`, unless the held-out search keeps the legacy modified hyperbolic for that play. m, the shrinkage target for a, and the shrinkage strength are a play prior. They are not fit on the well being forecast. Bone Spring at the 90-day window is the exception that is neither curve alone: the rate is 0.75 times a modified Duong (m = 1.45, a shrunk toward 8 with strength 8) plus 0.25 times the modified hyperbolic. That weight and that Duong prior are the cell every training fold picked. The 60-day Bone Spring window stays on the modified hyperbolic. At 180 days the same grid is scored on that window alone. Modified Duong replaces the hyperbolic there when the training 36-month error falls by more than 2 points without raising another horizon on that window by more than 2. A fold that fails the gate stays on the hyperbolic. That prior is not the 90-day blend. `blend_weight` on the result is the Duong share. On a blend, qi, di, and b stay the hyperbolic parameters, and q1, a, and m are the Duong parameters. The rate switches to exponential once its nominal decline flattens through a 6% effective annual minimum. On these wells that handoff is after the rate has already fallen through 50 bbl/d, so it does not move 36-month oil. After the last fitted day a multi-point forecast is multiplied by a play-and-window scale. The scale is chosen on the other folds. It is the training value that moves 36-month signed bias toward zero without raising any training horizon's median absolute error by more than 1 point, then shrunk toward 1 by n/(n+8), where n is the number of months in the window. That is the weight an n-month Duong fit already gives its own a against a strength-8 prior. One positive rate on a window of 60 days or longer is not given that tail scale. One positive rate on the 30-day window is a modified-hyperbolic type curve (b and a first-year effective decline from the same prior). Before the curve is anchored, the observed rate is multiplied by `s * (q_median / q) ** w`. `q_median` is the median first-month rate of the other wells. `s` and `w` are chosen on those wells from a fixed grid. A cell has to keep every training horizon's median absolute error within 1 point of the unanchored type curve, and the lowest 36-month median absolute error wins. The factor is clipped to 20. At `w = 0` this is a uniform play scale. That uniform scale does not survive the 1-point gate at a size that moves 36-month oil, because the same factor that lifts the low rates also lifts the high ones. Positive `w` pulls a low rate up and a high rate down. One positive rate on a window of 60 days or longer is a modified Duong type curve. m and a are the median rate profile of the other wells in the play, fit through month 36, and only q1 is scaled through the observed rate. The same profile was scored on the 30-day window and rejected; that comparison is below. When that month has fewer days on production than calendar days, the forecast rate during the month is multiplied by that ratio. The 12-, 24-, and 36-month forecasts are the integral of the rate, in barrels, through the last day of the target month, using `numpy.trapezoid` on days 1..T. Those horizons do not stop at the economic limit. The app EUR is the 36-month integral times a held-out per-play ratio of reference EUR to actual 36-month oil. The curve through month 36 is that integral's rate. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches the EUR. See Late-life EUR below. MBO is the barrel total divided by 1,000. The rows below are 5-fold held out by well inside each play (hash order, seed 4860). A well's prior is chosen on the other folds only, on a fixed grid, preferring a lower 36-month median absolute error without raising any training-window median absolute error by more than 2 points against the previous modified-hyperbolic app. A candidate replaces that previous curve only when the training 36-month error falls by more than 2 points. Baselines are not held out. `src/play_priors.json` is the same search fit on every well of a play, for the interactive app when a play is passed. This table does not use that file.* **modified Arps** — hyperbolic with b limited to [0.01, 1.2], then exponential once instantaneous nominal decline reaches a 6% effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Integral stops at 50 bbl/d or 10949 days. This is the modified hyperbolic PHDwin and ARIES expose. It does not use the app's one-point prior, so a window with one positive rate is unscored.
* **Duong** — `q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )`, with m in (1.001, 1.70] and a in (0, 10]. Needs at least three positive rates.
* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.

Percent error is `(forecast - actual) / actual * 100`. Positive means the forecast is high. Median percent error in the tables is the median of the absolute percent errors. Bias is the median of the signed percent errors. P10 and P90 are the 10th and 90th percentiles of the signed errors. A well counts as scored only when that model returned a finite forecast and the actual is positive. `Wells` is every cached well in the play. `Scored` is the subset with a forecast.

## Late-life EUR

The 12-, 24-, and 36-month rows are the integral of the forecast rate. They do not use this ratio. The current-app late-life EUR is that 36-month forecast times a held-out per-play ratio. On the other wells of the fold, the ratio is reference EUR divided by actual 36-month oil. The play median is shrunk toward the all-play median by n/(n+k), where n is the number of training wells in the play. k is chosen on the inner folds of that training set (seed 4860), by the lowest EUR median absolute error. The page keeps the forecast through month 36 and extends the tail after that, starting at the month-36 rate, so the drawn integral matches this EUR.

| Play | Fold | k | Ratio | Test wells |
| --- | --- | --- | --- | --- |
| bone_spring | 0 | 16 | 1.942 | 8 |
| bone_spring | 1 | 256 | 1.723 | 8 |
| bone_spring | 2 | 0 | 2.100 | 8 |
| bone_spring | 3 | 4 | 2.033 | 8 |
| bone_spring | 4 | 4 | 2.047 | 8 |
| middle_bakken | 0 | 16 | 1.570 | 14 |
| middle_bakken | 1 | 256 | 1.658 | 14 |
| middle_bakken | 2 | 0 | 1.543 | 14 |
| middle_bakken | 3 | 4 | 1.599 | 13 |
| middle_bakken | 4 | 4 | 1.552 | 13 |
| three_forks | 0 | 16 | 1.610 | 10 |
| three_forks | 1 | 256 | 1.663 | 10 |
| three_forks | 2 | 0 | 1.547 | 9 |
| three_forks | 3 | 4 | 1.541 | 9 |
| three_forks | 4 | 4 | 1.549 | 9 |
| wolfcamp | 0 | 16 | 1.732 | 15 |
| wolfcamp | 1 | 256 | 1.692 | 15 |
| wolfcamp | 2 | 0 | 1.705 | 14 |
| wolfcamp | 3 | 4 | 1.791 | 14 |
| wolfcamp | 4 | 4 | 1.737 | 14 |


## Headline: 36-month cumulative oil

Current app (held out) against modified Arps and Duong. Median absolute percent error, signed P10 and P90, and signed-median bias.

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 40 | 40 | 28.8 | -76.8 | 19.8 | -22.2 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 40 | 40 | 56.1 | -80.2 | 137.3 | 5.2 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 40 | 37 | 57.8 | -82.1 | 140.5 | 7.0 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 40 | 40 | 35.8 | -73.7 | 33.6 | -20.1 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 40 | 39 | 65.7 | -68.4 | 130.8 | 3.7 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 40 | 36 | 51.9 | -53.5 | 269.4 | 14.4 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 40 | 40 | 19.7 | -40.0 | 84.2 | 8.7 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 40 | 40 | 29.1 | -45.5 | 85.8 | 1.3 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 40 | 40 | 25.1 | -36.2 | 54.1 | 4.6 |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 72 | 72 | 38.2 | -57.9 | 127.5 | -3.6 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 72 | 72 | 28.1 | -74.8 | 17.5 | -26.5 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 72 | 64 | 83.3 | -27.3 | 213.8 | 80.9 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 72 | 72 | 23.6 | -60.9 | 19.2 | -17.3 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 72 | 67 | 70.8 | -46.7 | 195.3 | 67.3 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 72 | 63 | 51.6 | -44.8 | 226.0 | 11.6 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 72 | 72 | 14.7 | -51.2 | 19.1 | -7.1 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 72 | 72 | 47.9 | -38.9 | 124.5 | 33.2 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 72 | 71 | 25.6 | -33.0 | 120.8 | -0.4 |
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

## Full scoreboard

### Wolfcamp

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wolfcamp | 30d (1 mo) | 12-month cum | current app | 72 | 72 | 38.0 | -60.3 | 175.2 | -15.2 |
| wolfcamp | 30d (1 mo) | 12-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | current app | 72 | 72 | 35.6 | -57.8 | 161.4 | -5.9 |
| wolfcamp | 30d (1 mo) | 24-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 72 | 72 | 38.2 | -57.9 | 127.5 | -3.6 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | current app | 72 | 72 | 33.4 | -60.1 | 173.1 | -7.9 |
| wolfcamp | 30d (1 mo) | late-life EUR | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | current app | 72 | 72 | 27.8 | -72.3 | 25.1 | -23.9 |
| wolfcamp | 60d (2 mo) | 12-month cum | modified Arps | 72 | 64 | 32.0 | -51.5 | 89.2 | 19.0 |
| wolfcamp | 60d (2 mo) | 12-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | current app | 72 | 72 | 26.6 | -73.1 | 22.9 | -21.6 |
| wolfcamp | 60d (2 mo) | 24-month cum | modified Arps | 72 | 64 | 59.5 | -36.9 | 164.7 | 51.0 |
| wolfcamp | 60d (2 mo) | 24-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 72 | 72 | 28.1 | -74.8 | 17.5 | -26.5 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 72 | 64 | 83.3 | -27.3 | 213.8 | 80.9 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | current app | 72 | 72 | 33.3 | -74.9 | 23.7 | -26.8 |
| wolfcamp | 60d (2 mo) | late-life EUR | modified Arps | 72 | 64 | 325.8 | -81.8 | 818.8 | 325.8 |
| wolfcamp | 60d (2 mo) | late-life EUR | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 12-month cum | current app | 72 | 72 | 19.4 | -56.4 | 16.5 | -10.5 |
| wolfcamp | 90d (3 mo) | 12-month cum | modified Arps | 72 | 67 | 32.8 | -29.0 | 65.2 | 24.9 |
| wolfcamp | 90d (3 mo) | 12-month cum | Duong | 72 | 63 | 31.3 | -26.2 | 121.9 | 17.9 |
| wolfcamp | 90d (3 mo) | 12-month cum | SEPD | 72 | 63 | 33.0 | -29.4 | 73.0 | 25.5 |
| wolfcamp | 90d (3 mo) | 24-month cum | current app | 72 | 72 | 22.7 | -57.8 | 17.6 | -14.3 |
| wolfcamp | 90d (3 mo) | 24-month cum | modified Arps | 72 | 67 | 56.3 | -44.9 | 143.4 | 44.5 |
| wolfcamp | 90d (3 mo) | 24-month cum | Duong | 72 | 63 | 41.1 | -35.4 | 201.6 | 15.2 |
| wolfcamp | 90d (3 mo) | 24-month cum | SEPD | 72 | 63 | 56.8 | -40.8 | 152.0 | 52.0 |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 72 | 72 | 23.6 | -60.9 | 19.2 | -17.3 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 72 | 67 | 70.8 | -46.7 | 195.3 | 67.3 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 72 | 63 | 51.6 | -44.8 | 226.0 | 11.6 |
| wolfcamp | 90d (3 mo) | 36-month cum | SEPD | 72 | 63 | 79.9 | -43.6 | 212.8 | 76.4 |
| wolfcamp | 90d (3 mo) | late-life EUR | current app | 72 | 72 | 30.1 | -63.6 | 30.1 | -22.8 |
| wolfcamp | 90d (3 mo) | late-life EUR | modified Arps | 72 | 67 | 284.5 | -80.0 | 775.5 | 284.5 |
| wolfcamp | 90d (3 mo) | late-life EUR | Duong | 72 | 63 | 75.8 | -81.3 | 1167.1 | -25.3 |
| wolfcamp | 90d (3 mo) | late-life EUR | SEPD | 72 | 63 | 687.5 | -77.0 | 1520.4 | 687.5 |
| wolfcamp | 180d (6 mo) | 12-month cum | current app | 72 | 72 | 6.8 | -35.7 | 4.6 | -4.8 |
| wolfcamp | 180d (6 mo) | 12-month cum | modified Arps | 72 | 72 | 15.1 | -12.2 | 32.8 | 12.6 |
| wolfcamp | 180d (6 mo) | 12-month cum | Duong | 72 | 71 | 12.2 | -9.9 | 36.6 | 7.3 |
| wolfcamp | 180d (6 mo) | 12-month cum | SEPD | 72 | 71 | 16.1 | -13.2 | 34.9 | 12.8 |
| wolfcamp | 180d (6 mo) | 24-month cum | current app | 72 | 72 | 12.1 | -44.6 | 13.8 | -5.0 |
| wolfcamp | 180d (6 mo) | 24-month cum | modified Arps | 72 | 72 | 35.8 | -28.7 | 81.2 | 23.2 |
| wolfcamp | 180d (6 mo) | 24-month cum | Duong | 72 | 71 | 18.4 | -25.6 | 74.8 | 5.8 |
| wolfcamp | 180d (6 mo) | 24-month cum | SEPD | 72 | 71 | 38.4 | -27.1 | 81.1 | 30.8 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 72 | 72 | 14.7 | -51.2 | 19.1 | -7.1 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 72 | 72 | 47.9 | -38.9 | 124.5 | 33.2 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 72 | 71 | 25.6 | -33.0 | 120.8 | -0.4 |
| wolfcamp | 180d (6 mo) | 36-month cum | SEPD | 72 | 71 | 56.3 | -37.5 | 128.2 | 37.5 |
| wolfcamp | 180d (6 mo) | late-life EUR | current app | 72 | 72 | 26.3 | -46.9 | 39.9 | -13.1 |
| wolfcamp | 180d (6 mo) | late-life EUR | modified Arps | 72 | 72 | 86.9 | -77.8 | 561.0 | 73.0 |
| wolfcamp | 180d (6 mo) | late-life EUR | Duong | 72 | 71 | 61.8 | -77.8 | 795.8 | -38.9 |
| wolfcamp | 180d (6 mo) | late-life EUR | SEPD | 72 | 71 | 276.2 | -78.2 | 1152.9 | 276.2 |

### Bone Spring

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 12-month cum | current app | 40 | 40 | 42.2 | -78.8 | 38.6 | -12.6 |
| bone_spring | 30d (1 mo) | 12-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | current app | 40 | 40 | 34.7 | -77.1 | 19.6 | -14.6 |
| bone_spring | 30d (1 mo) | 24-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 40 | 40 | 28.8 | -76.8 | 19.8 | -22.2 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | current app | 40 | 40 | 35.0 | -73.7 | 4.1 | -26.2 |
| bone_spring | 30d (1 mo) | late-life EUR | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | current app | 40 | 40 | 27.5 | -70.5 | 55.8 | -7.1 |
| bone_spring | 60d (2 mo) | 12-month cum | modified Arps | 40 | 37 | 27.7 | -58.8 | 57.5 | 0.6 |
| bone_spring | 60d (2 mo) | 12-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | current app | 40 | 40 | 49.9 | -80.9 | 98.9 | 1.6 |
| bone_spring | 60d (2 mo) | 24-month cum | modified Arps | 40 | 37 | 50.7 | -72.5 | 104.0 | 8.4 |
| bone_spring | 60d (2 mo) | 24-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 40 | 40 | 56.1 | -80.2 | 137.3 | 5.2 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 40 | 37 | 57.8 | -82.1 | 140.5 | 7.0 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | current app | 40 | 40 | 63.9 | -84.1 | 174.1 | -2.2 |
| bone_spring | 60d (2 mo) | late-life EUR | modified Arps | 40 | 37 | 96.1 | -99.3 | 585.7 | -51.7 |
| bone_spring | 60d (2 mo) | late-life EUR | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 12-month cum | current app | 40 | 40 | 20.9 | -58.3 | 23.7 | -13.3 |
| bone_spring | 90d (3 mo) | 12-month cum | modified Arps | 40 | 39 | 30.3 | -63.0 | 50.6 | 4.2 |
| bone_spring | 90d (3 mo) | 12-month cum | Duong | 40 | 36 | 30.9 | -38.1 | 121.0 | 15.1 |
| bone_spring | 90d (3 mo) | 12-month cum | SEPD | 40 | 36 | 24.4 | -45.7 | 53.4 | 9.9 |
| bone_spring | 90d (3 mo) | 24-month cum | current app | 40 | 40 | 32.2 | -69.7 | 33.6 | -25.0 |
| bone_spring | 90d (3 mo) | 24-month cum | modified Arps | 40 | 39 | 58.0 | -66.8 | 98.9 | 0.9 |
| bone_spring | 90d (3 mo) | 24-month cum | Duong | 40 | 36 | 49.3 | -49.7 | 209.7 | 16.6 |
| bone_spring | 90d (3 mo) | 24-month cum | SEPD | 40 | 36 | 53.9 | -61.8 | 104.2 | 10.7 |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 40 | 40 | 35.8 | -73.7 | 33.6 | -20.1 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 40 | 39 | 65.7 | -68.4 | 130.8 | 3.7 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 40 | 36 | 51.9 | -53.5 | 269.4 | 14.4 |
| bone_spring | 90d (3 mo) | 36-month cum | SEPD | 40 | 36 | 66.0 | -66.0 | 138.4 | 13.2 |
| bone_spring | 90d (3 mo) | late-life EUR | current app | 40 | 40 | 52.6 | -77.8 | 73.8 | -33.7 |
| bone_spring | 90d (3 mo) | late-life EUR | modified Arps | 40 | 39 | 97.9 | -99.4 | 615.9 | -73.3 |
| bone_spring | 90d (3 mo) | late-life EUR | Duong | 40 | 36 | 93.4 | -93.5 | 1240.2 | -36.1 |
| bone_spring | 90d (3 mo) | late-life EUR | SEPD | 40 | 36 | 100.0 | -97.2 | 1210.2 | -10.4 |
| bone_spring | 180d (6 mo) | 12-month cum | current app | 40 | 40 | 8.6 | -13.2 | 19.1 | 0.7 |
| bone_spring | 180d (6 mo) | 12-month cum | modified Arps | 40 | 40 | 11.0 | -12.8 | 27.4 | 2.8 |
| bone_spring | 180d (6 mo) | 12-month cum | Duong | 40 | 40 | 9.2 | -12.3 | 28.1 | 4.2 |
| bone_spring | 180d (6 mo) | 12-month cum | SEPD | 40 | 40 | 9.5 | -14.9 | 28.0 | 4.2 |
| bone_spring | 180d (6 mo) | 24-month cum | current app | 40 | 40 | 21.7 | -33.6 | 58.2 | 7.9 |
| bone_spring | 180d (6 mo) | 24-month cum | modified Arps | 40 | 40 | 21.3 | -32.9 | 70.2 | 4.0 |
| bone_spring | 180d (6 mo) | 24-month cum | Duong | 40 | 40 | 19.8 | -31.3 | 31.5 | 6.1 |
| bone_spring | 180d (6 mo) | 24-month cum | SEPD | 40 | 40 | 23.2 | -33.2 | 70.2 | 2.7 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 40 | 40 | 19.7 | -40.0 | 84.2 | 8.7 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 40 | 40 | 29.1 | -45.5 | 85.8 | 1.3 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 40 | 40 | 25.1 | -36.2 | 54.1 | 4.6 |
| bone_spring | 180d (6 mo) | 36-month cum | SEPD | 40 | 40 | 34.2 | -45.8 | 86.0 | 0.1 |
| bone_spring | 180d (6 mo) | late-life EUR | current app | 40 | 40 | 24.0 | -35.5 | 134.3 | -4.8 |
| bone_spring | 180d (6 mo) | late-life EUR | modified Arps | 40 | 40 | 80.9 | -87.6 | 382.1 | -54.1 |
| bone_spring | 180d (6 mo) | late-life EUR | Duong | 40 | 40 | 80.1 | -89.5 | 560.9 | -58.4 |
| bone_spring | 180d (6 mo) | late-life EUR | SEPD | 40 | 40 | 84.0 | -87.6 | 776.8 | -34.0 |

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
| middle_bakken | 30d (1 mo) | late-life EUR | current app | 68 | 68 | 33.6 | -50.5 | 68.2 | -6.8 |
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
| middle_bakken | 60d (2 mo) | late-life EUR | current app | 68 | 68 | 45.5 | -77.0 | 68.8 | -20.3 |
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
| middle_bakken | 90d (3 mo) | late-life EUR | current app | 68 | 68 | 44.7 | -69.6 | 60.8 | -18.4 |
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
| middle_bakken | 180d (6 mo) | late-life EUR | current app | 68 | 68 | 36.7 | -58.2 | 72.0 | -6.6 |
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
| three_forks | 30d (1 mo) | late-life EUR | current app | 47 | 47 | 34.5 | -64.1 | 45.5 | -10.5 |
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
| three_forks | 60d (2 mo) | late-life EUR | current app | 47 | 47 | 44.4 | -78.0 | 69.7 | -15.3 |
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
| three_forks | 90d (3 mo) | late-life EUR | current app | 47 | 47 | 40.3 | -63.8 | 69.2 | -9.5 |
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
| three_forks | 180d (6 mo) | late-life EUR | current app | 47 | 47 | 25.9 | -53.6 | 49.3 | 2.9 |
| three_forks | 180d (6 mo) | late-life EUR | modified Arps | 47 | 47 | 52.5 | -60.7 | 521.8 | 1.9 |
| three_forks | 180d (6 mo) | late-life EUR | Duong | 47 | 47 | 67.2 | -62.6 | 1346.6 | 21.7 |
| three_forks | 180d (6 mo) | late-life EUR | SEPD | 47 | 47 | 82.7 | -61.9 | 1234.5 | 3.9 |

## Current app fit coverage

The app returns a forecast for every well with a positive rate. One positive rate is the type-curve prior and is counted below as prior and as underdetermined (`n_fit_points` < 3). `Median m or b` is the median of the value stored as `b`: Duong m on a multi-point fit or on a 60-day-and-longer one-point profile, or the hyperbolic b on a 30-day one-point prior. Duong and SEPD are not fit on fewer than three positive rates. Modified Arps is not fit on fewer than two and does not use the prior.

| Fit window | Wells | Fits | Fit rate % | Prior | Underdetermined | Median m or b |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 112 | 112 | 100.0 | 112 | 112 | 1.20 |
| 60d | 112 | 112 | 100.0 | 11 | 112 | 1.35 |
| 90d | 112 | 112 | 100.0 | 6 | 13 | 1.35 |
| 180d | 112 | 112 | 100.0 | 0 | 1 | 1.35 |

## Held-out priors

Each row is the prior fit on the other folds and then applied to the test wells. `Multi` is `duong` or `legacy`. `De one` is the 30-day one-point first-year effective decline. `60d+ a` and `60d+ m` are the modified Duong profile for a single rate on a window of 60 days or longer. Bone Spring also uses the 90-day blend described above. That blend is the same on every fold, so it is not a column in this table. `180d m`, `180d a prior`, and `180d k` are the modified Duong prior for the Bone Spring 180-day window on that fold. n/a means the fold kept the hyperbolic there, or the play has no separate 180-day prior. `60d scale`, `90d scale`, and `180d scale` multiply the rate after the last fitted day. They are the shrunk training scales described above. `30d s`, `30d w`, and `30d q med` are the 30-day one-rate anchor described above. `30d q med` is barrels per day.

The same Duong profile was applied to the 30-day window, held out on this split, and rejected. 36-month median absolute error and bias moved from 58.4 / -46.7 to 64.0 / +7.9 on Wolfcamp, from 55.8 / -32.4 to 56.5 / -1.3 on Bone Spring, from 53.2 / -20.5 to 59.0 / +0.7 on Middle Bakken, and from 47.7 / -25.4 to 59.2 / +1.1 on Three Forks. Twelve- and 24-month median absolute errors rose by more than 2 points on Wolfcamp, Bone Spring, and Three Forks. Middle Bakken's 12-month error fell, and its 24- and 36-month errors rose by more than 2. The 30-day window keeps the hyperbolic type curve.

A uniform multiplicative scale on that same type curve was also rejected. Chosen on the other folds to cut 36-month bias without raising any training horizon's median absolute error by more than 1 point, then shrunk by 1/(1+8), it left 36-month median absolute error at 58.4 on Wolfcamp, moved Bone Spring from 55.8 to 57.4, Middle Bakken from 53.2 to 53.0, and left Three Forks at 47.7. The largest move was Wolfcamp 24-month, from 56.6 to 58.5. Dropping the shrinkage made it worse: Wolfcamp 36-month went to 68.6 and Wolfcamp 24-month rose by 11.9 points. The raw scale the slack would allow is too small to matter, and a scale large enough to center the bias widens the spread.

Refitting b and the first-year decline on a wider grid, held out, with the same 1-point slack, missed the bar. The largest regression was Middle Bakken late-life EUR, 70.8 to 75.2. Wolfcamp 36-month went from 58.4 to 59.6. Subtracting a held-out cleanup allowance from Bakken days-on (and leaving a full month alone) improved Middle Bakken 36-month from 53.2 to 44.4 and did not move the other plays, because Texas has no days-on column and Three Forks' folds kept an allowance of zero. That is smaller than the rate anchor, and the anchor already lifts the short months, which are the low-rate months. Shifting the Bakken clock so production starts at the end of a partial month changed Middle Bakken 36-month from 53.2 to 53.2 and raised the 12-month error by 0.6. A median analog proportional to the first-month rate, with no damping, centered the bias and raised every play's 36-month error: Wolfcamp 58.4 to 65.8, Bone Spring 55.8 to 60.2, Middle Bakken 53.2 to 58.5, Three Forks 47.7 to 52.4. Wolfcamp 24-month rose by 12.2 points. The anchor keeps the type curve and damps the first-month rate toward that median, so one noisy month does not set the whole forecast.

| Play | Fold | Test wells | Multi | m | a prior | k | b one | De one | 180d m | 180d a prior | 180d k | 60d+ a | 60d+ m | 60d scale | 90d scale | 180d scale | 30d s | 30d w | 30d q med |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 0 | 8 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 1.72 | 1.12 | 0.992 | 1.011 | 0.991 | 1.30 | 0.80 | 95.1 |
| bone_spring | 1 | 8 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.25 | 4.00 | 8 | 1.78 | 1.12 | 0.988 | 1.027 | 1.000 | 1.20 | 0.70 | 95.1 |
| bone_spring | 2 | 8 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.15 | 2.00 | 8 | 1.62 | 1.12 | 1.000 | 1.044 | 1.000 | 1.10 | 0.70 | 107.6 |
| bone_spring | 3 | 8 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.25 | 4.00 | 8 | 1.77 | 1.13 | 0.988 | 1.005 | 0.966 | 1.10 | 0.80 | 106.7 |
| bone_spring | 4 | 8 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.25 | 4.00 | 8 | 1.36 | 1.07 | 1.000 | 1.016 | 0.966 | 1.10 | 0.80 | 114.5 |
| wolfcamp | 0 | 15 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 9.37 | 1.45 | 1.004 | 1.000 | 1.086 | 2.00 | 0.80 | 145.5 |
| wolfcamp | 1 | 15 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 8.71 | 1.43 | 1.004 | 1.016 | 1.086 | 2.00 | 0.70 | 140.7 |
| wolfcamp | 2 | 14 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 9.80 | 1.46 | 1.024 | 1.016 | 1.077 | 2.00 | 0.70 | 143.1 |
| wolfcamp | 3 | 14 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.55 | n/a | n/a | n/a | 9.02 | 1.44 | 1.012 | 1.011 | 1.086 | 2.40 | 0.80 | 127.5 |
| wolfcamp | 4 | 14 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.55 | n/a | n/a | n/a | 9.32 | 1.44 | 1.020 | 1.055 | 1.017 | 1.80 | 0.80 | 143.1 |
| middle_bakken | 0 | 14 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 3.19 | 1.27 | 1.004 | 1.000 | 1.043 | 1.30 | 0.70 | 368.2 |
| middle_bakken | 1 | 14 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.62 | 1.23 | 1.040 | 1.005 | 1.026 | 1.40 | 0.70 | 302.4 |
| middle_bakken | 2 | 14 | duong | 1.45 | 8.0 | 2 | 0.8 | 0.55 | n/a | n/a | n/a | 2.61 | 1.23 | 1.004 | 1.000 | 1.017 | 0.80 | 0.60 | 386.1 |
| middle_bakken | 3 | 13 | duong | 1.35 | 4.0 | 2 | 0.8 | 0.90 | n/a | n/a | n/a | 2.59 | 1.24 | 1.036 | 1.005 | 1.000 | 1.20 | 0.80 | 403.6 |
| middle_bakken | 4 | 13 | duong | 1.45 | 8.0 | 2 | 0.8 | 0.90 | n/a | n/a | n/a | 3.00 | 1.26 | 1.000 | 1.000 | 1.017 | 1.40 | 0.70 | 333.3 |
| three_forks | 0 | 10 | duong | 1.45 | 8.0 | 2 | 1.2 | 0.90 | n/a | n/a | n/a | 2.69 | 1.25 | 1.000 | 1.055 | 1.051 | 0.80 | 0.50 | 470.8 |
| three_forks | 1 | 10 | duong | 1.25 | 2.0 | 8 | 1.0 | 0.90 | n/a | n/a | n/a | 2.36 | 1.21 | 1.004 | 1.016 | 1.009 | 1.10 | 0.60 | 370.2 |
| three_forks | 2 | 9 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.84 | 1.25 | 1.004 | 1.055 | 1.000 | 1.20 | 0.50 | 351.2 |
| three_forks | 3 | 9 | duong | 1.35 | 4.0 | 2 | 0.8 | 0.90 | n/a | n/a | n/a | 2.60 | 1.23 | 1.000 | 1.005 | 0.966 | 1.10 | 0.50 | 420.5 |
| three_forks | 4 | 9 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 3.44 | 1.29 | 1.000 | 1.000 | 1.000 | 1.30 | 0.60 | 289.3 |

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
