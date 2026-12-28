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

wolfcamp 240, bone_spring 222, eagle_ford 240 single-well oil leases. Core sample, and those wells are kept: at least 108 continuous months from first oil, first production year 2012-2017, up to 12 wells per year by API, then the longest remaining histories until Wolfcamp and Bone Spring each have 40 wells or that pool runs out. Eagle Ford is cut with that same step. Expansion adds single-well horizontal oil leases from the same gates with at least 36 continuous months, first production year 2008-2023, up to 20 wells per year by API, then the longest remaining histories, until each play has 240 wells or the 36-month pool runs out.

| Play | Wells |
| --- | --- |
| Wolfcamp | 240 |
| Bone Spring | 222 |
| Eagle Ford | 240 |

Middle Bakken 120, Three Forks 120 horizontal wells from NDIC file numbers. The Bakken section records the operator, county, and vintage cut.

| Play | Wells |
| --- | --- |
| Middle Bakken | 120 |
| Three Forks | 120 |

Midland is 240 Spraberry and Wolfcamp single-well leases in six Midland Basin counties. DJ Basin is 120 horizontal Niobrara and Codell wells from the free Colorado ECMC downloads. Midland keeps at least 108 continuous months from first oil in 2012-2017, up to 20 wells per year, then the longest histories, until 240 wells or that pool runs out. DJ Basin keeps at least 108 continuous months from first oil in 2012-2017. The file hashes are `midland` and `dj` in `backtest/data/source.json`.

| Play | Wells |
| --- | --- |
| Midland | 240 |
| DJ Basin | 120 |

SCOOP/STACK is 240 horizontal Woodford and Meramec wells. The section at the end records the single-well PUN rule, the county round-robin, and the score against modified Arps.

| Play | Wells |
| --- | --- |
| SCOOP/STACK | 240 |

Haynesville is 240 single-well horizontal gas leases in East Texas, from the same free RRC PDQ dump. The Haynesville section records the county and field rules and the score against modified Arps.

| Play | Wells |
| --- | --- |
| Haynesville | 240 |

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

Wolfcamp and Bone Spring are RRC District 08 and 8A (internal district numbers 10 and 11). Eagle Ford is Districts 1, 2, 3, 4, and 5 (internal 01, 02, 03, 04, and 05), which is where the oil horizontal permits in `daf318` sit. Cache built at 2026-12-03T23:43:20Z.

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

Targets are actual cumulative oil at 12, 24, and 36 months, and a late-life EUR reference. The reference is cumulative oil through the last reported month plus the remaining oil from an exponential decline fit to the last 24 months (at least 12 of them producing). It does not require 108 months of measured cumulative. A well under 108 months still gets a reference when the 24-month tail has 12 producing months. The exponential stops at 50 bbl/d or 40 years. If the fitted tail is flatter than a 6% effective annual decline, or is still rising, the tail is replaced by that 6% floor. Across 702 Texas wells the median share of the late-life EUR reference already produced is 100.0% (P10 84.1%, P90 100.0%). 73.1% of the wells are already at or below 50 bbl/d, so for those wells the reference is the measured cumulative and the tail adds nothing. The 6% tail floor was applied on 29.6% of wells. This reference is not measured ultimate recovery. The published late-life EUR rows score every well that has a reference, including wells with fewer than 108 months. The reference on a short well is still measured cumulative plus that exponential tail, not 108 months of measured oil. Wells with at least 108 months: Wolfcamp 116 of 240; Bone Spring 62 of 222; Eagle Ford 141 of 240; Middle Bakken 120 of 120; Three Forks 120 of 120; Midland 240 of 240; DJ Basin 120 of 120; SCOOP/STACK 230 of 240. On a shale well that is still in transient flow, the floor cuts the tail and the exponential ignores a hyperbolic b, so the reference can sit below a real EUR.

Historical audit of the 227-well cache (Wolfcamp, Bone Spring, Middle Bakken, and Three Forks) that this scoreboard expands, checked once against the model EUR and left unchanged. These counts are not recomputed from whatever files the scoreboard loads, so a Texas-only cache still prints this paragraph and does not drop the Three Forks figures. The model uses the same 50 bbl/d limit and the same 6% terminal decline. Its time cap is 10949 days from first production. The reference cap is 40 years from the last producing month. Rebuilding the tail with only the days left until day 10949 changes 1 of those 227 wells, by 2.6% of that well's reference. Median remaining oil is zero: 89.4% of those wells are already at or below 50 bbl/d, so the reference is the measured cumulative, not an Arps tail. Oil reported after the last month still at or above 50 bbl/d is a median 8.5% of cumulative. The forecast does not count barrels below that limit. Dropping that oil and using the model's time cap would shrink the reference by about 9% and move current-app EUR bias by about 5 to 13 points (Wolfcamp 90-day -60.7 to -50.7, Bone Spring 90-day -84.1 to -73.0, Three Forks 180-day -35.3 to -26.1). The same change pushes high baselines further high (Wolfcamp 90-day modified Arps +284.5 to +301.4). The low bias would remain, and the dropped barrels were reported, so the reference stays the measured cumulative plus the exponential tail.

## Models


* **current app** — `EURPredictor.predict` in `src/eur_predictor.py`. With two or more rates this is a modified Duong curve, `q(t) = q1 * t^(-m) * exp(a/(1-m) * (t^(1-m) - 1))`, unless the held-out search keeps the legacy modified hyperbolic for that play. m, the shrinkage target for a, and the shrinkage strength are a play prior. They are not fit on the well being forecast. Bone Spring at the 90-day window is the exception that is neither curve alone: the rate is 0.75 times a modified Duong (m = 1.45, a shrunk toward 8 with strength 8) plus 0.25 times the modified hyperbolic. That is the 90-day cell on every fold. The 60-day Bone Spring window stays on the modified hyperbolic even when the play prior is Duong. SCOOP/STACK gas uses one structural prior for wells with first production in 2015 or earlier and another for later wells, each chosen on the other wells of the fold. A 60-day window on that play stays on the modified hyperbolic. A failed fit on that window is left unscored. A 60-day forecast can also be re-leveled through the last observed rate. The factor is that rate over the app's rate at the last fitted day, and it fades to 1 by a day chosen on the other wells (365 or 730). Bone Spring oil does not use that fade. Its 60-day prior holds the same last-rate factor through day 365, then gives those barrels back by day 730, so the integral there matches the unreanchored curve. When the second month is above the first, that pair is not a decline. The forecast is then the modified-hyperbolic type curve through the second rate. b and the decline are chosen on the other wells from the one-point grids. The decline is ``dmin_per_day`` of that grid value, which is the exponential conversion, so the shipped b = 0.8 and de = 0.90 hyperbola drops about 72.9% in its first year. The anchor blend and the year re-anchor are not applied to that pair. The rate stays at least 5% of the unreanchored rate. Gas and water do not use it. A candidate has to keep every training horizon within 2 points and cut the training 12-month error by more than 0.5 points. A partial first month makes the second month look like a rise, and a two-point Duong fit on that pair runs high. The hyperbolic is then blended with the 30-day anchored type curve, which uses only the first rate. The anchor share is chosen on the other wells of the fold. A share has to stay within 2 points of the unblended hyperbolic on every horizon, including late-life EUR. The lowest equal-weight sum of the 12-, 24-, 36-month, and EUR median absolute errors wins. At 180 days the same grid is scored on that window alone. Modified Duong replaces the hyperbolic there when the training 36-month error falls by more than 2 points without raising another horizon on that window by more than 2. A fold that fails the gate stays on the hyperbolic. That prior is not the 90-day blend. The modified Duong is then blended with an unconstrained Duong fit on the same window, the curve the Duong baseline fits. The unconstrained share is chosen on the other wells by the lowest training 12-month median absolute error, without raising any training horizon by more than 2 points. The tail scale stays on the modified piece. The unconstrained piece has no terminal decline. `blend_weight` on the result is the Duong share. On a blend, qi, di, and b stay the hyperbolic parameters, and q1, a, and m are the Duong parameters. The rate switches to exponential once its nominal decline flattens through a 6% effective annual minimum. On these wells that handoff is after the rate has already fallen through 50 bbl/d, so it does not move 36-month oil. After the last fitted day a multi-point forecast is multiplied by a play-and-window scale. The scale is chosen on the other folds. It is the training value that moves 36-month signed bias toward zero without raising any training horizon's median absolute error by more than 1 point. Oil and water then shrink that scale toward 1 by n/(n+8), where n is the number of months in the window. That is the weight an n-month Duong fit already gives its own a against a strength-8 prior. When the gas search pins a window to the top of the grid, that scale stays shrunk through day 365 and ramps to a late scale, chosen on the training wells, by day 730. Casinghead gas/oil rises after the fit window, and applying the capped scale from the fit day lifts month 12 on wells that are already high. An interior gas scale still shrinks from the fit day. Bone Spring gas can hold a further scale through day 365 and give that volume back by day 730. The scale and the first-production year are chosen on the training wells. It has to cut the training 12-month error by more than 2 points, and the 108-month subset cannot get worse. Wolfcamp wells with first production in 2018 or later take one more factor after the fitted day, on top of that scale. It is chosen on the other wells of that vintage and window. A candidate has to move those wells' training 36-month signed bias toward zero by more than 2 points. It cannot raise the training 12-month median absolute error by more than 0.5 points, or any other training horizon by more than 1 point, on those wells or on every training well of the window. Absolute bias on either set cannot grow by more than 10 points. Among the factors that pass, the smallest one whose 36-month absolute bias is within 1 point of the best factor is kept. The factor is not shrunk toward 1. On a 90-day window the n/(n+8) weight would keep about a quarter of it, which does not move this bias. One positive rate takes the vintage factor. The play tail scale still leaves a one-rate fit alone. An older Wolfcamp well, a well with no first-production year, and every other play stay at 1. One positive rate on a window of 60 days or longer is not given that tail scale. One positive rate on the 30-day window is a modified-hyperbolic type curve (b and a first-year effective decline from the same prior). Before the curve is anchored, the observed rate is multiplied by `s * (q_median / q) ** w`. `q_median` is the median first-month rate of the other wells. `s` and `w` are chosen on those wells from a fixed grid. DJ Basin water uses a 0.05 step for `s` from 0.80 to 1.20. Every other play uses a 0.10 step. A cell has to keep every training horizon's median absolute error within 1 point of the unanchored type curve, and the lowest 36-month median absolute error wins. The factor is clipped to 20. At `w = 0` this is a uniform play scale. That uniform scale does not survive the 1-point gate at a size that moves 36-month oil, because the same factor that lifts the low rates also lifts the high ones. Positive `w` pulls a low rate up and a high rate down. On Wolfcamp the rate after the fitted day is then multiplied by a county factor through day 365. Those barrels are given back by day 730, so months 24 and 36 match the curve without the factor. Late-life EUR keeps the factor in the tail after month 36. The factor is chosen on the other wells of that county, shrunk toward 1 by n/(n+8), and the shrunk factor has to pass on every training horizon and on the wells with at least 108 months. Other plays stay at 1. A missing county stays at 1. One positive rate on a window of 60 days or longer is a modified Duong type curve. m and a are the median rate profile of the other wells in the play, fit through month 36, and only q1 is scaled through the observed rate. The same profile was scored on the 30-day window and rejected; that comparison is below. When that month has fewer days on production than calendar days, the forecast rate during the month is multiplied by that ratio. The 12-, 24-, and 36-month forecasts are the integral of the rate, in barrels, through the last day of the target month, using `numpy.trapezoid` on days 1..T. Those horizons do not stop at the economic limit. The app EUR is the 36-month integral times a held-out per-play ratio of reference EUR to actual 36-month oil. The curve through month 36 is that integral's rate. The tail after month 36 starts at the month-36 rate and is extended so the drawn integral matches the EUR. See Late-life EUR below. MBO is the barrel total divided by 1,000. The rows below are 5-fold held out by well inside each play (hash order, seed 4860). A test well's prior is chosen on the other wells of that fold only. The Bone Spring 60-day share has to stay within 2 points of the unblended curve on every horizon, and the lowest equal-weight sum of the 12-, 24-, 36-month, and late-life EUR errors wins. Baselines are not held out. `src/play_priors.json` is the full-sample prior for the interactive app. Wolfcamp and Eagle Ford in that file are the retune fit on this well set. Every other play, and the gas and water files, are the priors shipped on main. This table does not read that file.* **modified Arps** — hyperbolic with b limited to [0.01, 1.2], then exponential once instantaneous nominal decline reaches a 6% effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Integral stops at 50 bbl/d or 10949 days. This is the modified hyperbolic PHDwin and ARIES expose. It does not use the app's one-point prior, so a window with one positive rate is unscored.* **Duong** — `q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )`, with m in (1.001, 1.70] and a in (0, 10]. Needs at least three positive rates.
* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.
* **flow regime** — transient linear flow `q(t) = q1 * t^(-n)` with n near 0.5, then exponential or low-b hyperbolic decline after `t_elf`. The early window sets q1 and n. `t_elf` and the post-boundary decline are a held-out per-play prior from training wells whose full history shows the regime change (5-fold by well, seed 4860). EUR is the integral to 50 per day or 30 years, not the 36-month ratio.
* **flow blend** — `(1 - w)` times the current app plus `w` times the flow regime. `w` for a fold is fit on the other folds only, and each training well's flow prior also excludes that well's own fold. A weight that raises 12-, 24-, or 36-month error at all, or grows absolute bias on those horizons at all, is dropped. Late-life EUR may rise by 2 points and its absolute bias may grow by 10. The page ships the same rule on every well of the play. `src/play_priors.json` is not that file and is left as the full-sample structural prior. The current app keeps a play and window only when the held-out late-life EUR falls by at least 2 points, no horizon is more than 2 points worse, held-out EUR absolute bias does not grow by more than 10 points, and a play that has wells under 108 months does not get worse on the 108-month subset. The reported blend EUR is that volume blend, not a second integral of the drawn curve.

Percent error is `(forecast - actual) / actual * 100`. Positive means the forecast is high. Median percent error in the tables is the median of the absolute percent errors. Bias is the median of the signed percent errors. P10 and P90 are the 10th and 90th percentiles of the signed errors. A well counts as scored only when that model returned a finite forecast and the actual is positive. `Wells` is every cached well in the play. `Scored` is the subset with a forecast.

The Duong cells above are not filtered. Separately, some of those scored fits are still rising at the last observation: nominal decline is negative there, or the fitted rate at the first observation is under 10% of that observed rate. q1 is the rate at day 1 and is not that comparison. Of the wells with at least three rates, that count is Bone Spring 93 of 211 at 90 days and 27 of 222 at 180 days, Wolfcamp 85 of 218 and 34 of 238, Eagle Ford 69 of 235 and 12 of 240, Middle Bakken 24 of 108 and 13 of 120, Three Forks 16 of 107 and 13 of 120, Midland 63 of 238 and 5 of 240, DJ Basin 51 of 120 and 3 of 120, and SCOOP/STACK 82 of 236 and 13 of 240.

## Late-life EUR

The 12-, 24-, and 36-month rows are the integral of the forecast rate. They do not use this ratio. The current-app late-life EUR is that 36-month forecast times a held-out per-play ratio. On the other wells of the fold, the ratio is reference EUR divided by actual 36-month oil. The play median is shrunk toward the median of the training wells in a fixed group by n/(n+k), where n is the number of training wells in the play. Wolfcamp, Bone Spring, Eagle Ford, Middle Bakken, and Three Forks share one group. Midland, the DJ Basin, and SCOOP/STACK oil each use only their own wells. SCOOP/STACK stays on the default curve. Oil holds a first-year scale through day 365 and gives that volume back by day 730. The scale is chosen on the other wells of the fold. Gas for that play is not in this ratio. k is chosen on the inner folds of that group's training wells (seed 4860), by the lowest EUR median absolute error. A k already stored for that region and fold is kept when no other k cuts that inner error by more than 0.5 points. A well outside the group is not in the pool and does not choose k. The page keeps the forecast through month 36 and extends the tail after that, starting at the month-36 rate, so the drawn integral matches this EUR.

| Play | Fold | k | Ratio | Test wells |
| --- | --- | --- | --- | --- |
| bone_spring | 0 | 32 | 1.472 | 45 |
| bone_spring | 1 | 128 | 1.509 | 45 |
| bone_spring | 2 | 128 | 1.474 | 44 |
| bone_spring | 3 | 64 | 1.483 | 44 |
| bone_spring | 4 | 64 | 1.472 | 44 |
| dj_basin | 0 | 0 | 1.440 | 24 |
| dj_basin | 1 | 0 | 1.435 | 24 |
| dj_basin | 2 | 0 | 1.429 | 24 |
| dj_basin | 3 | 0 | 1.429 | 24 |
| dj_basin | 4 | 0 | 1.433 | 24 |
| eagle_ford | 0 | 32 | 1.481 | 48 |
| eagle_ford | 1 | 128 | 1.505 | 48 |
| eagle_ford | 2 | 128 | 1.501 | 48 |
| eagle_ford | 3 | 64 | 1.481 | 48 |
| eagle_ford | 4 | 64 | 1.475 | 48 |
| middle_bakken | 0 | 32 | 1.587 | 24 |
| middle_bakken | 1 | 128 | 1.553 | 24 |
| middle_bakken | 2 | 128 | 1.559 | 24 |
| middle_bakken | 3 | 64 | 1.553 | 24 |
| middle_bakken | 4 | 64 | 1.561 | 24 |
| midland | 0 | 0 | 1.589 | 48 |
| midland | 1 | 0 | 1.570 | 48 |
| midland | 2 | 0 | 1.580 | 48 |
| midland | 3 | 0 | 1.577 | 48 |
| midland | 4 | 0 | 1.580 | 48 |
| scoop_stack | 0 | 0 | 1.404 | 48 |
| scoop_stack | 1 | 0 | 1.411 | 48 |
| scoop_stack | 2 | 0 | 1.398 | 48 |
| scoop_stack | 3 | 0 | 1.411 | 48 |
| scoop_stack | 4 | 0 | 1.401 | 48 |
| three_forks | 0 | 32 | 1.538 | 24 |
| three_forks | 1 | 128 | 1.542 | 24 |
| three_forks | 2 | 128 | 1.535 | 24 |
| three_forks | 3 | 64 | 1.533 | 24 |
| three_forks | 4 | 64 | 1.538 | 24 |
| wolfcamp | 0 | 32 | 1.539 | 48 |
| wolfcamp | 1 | 128 | 1.537 | 48 |
| wolfcamp | 2 | 128 | 1.563 | 48 |
| wolfcamp | 3 | 64 | 1.535 | 48 |
| wolfcamp | 4 | 64 | 1.598 | 48 |


## Headline: 36-month cumulative oil

Current app, held out by well, against modified Arps and Duong. Median absolute percent error, signed P10 and P90, and signed-median bias.

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 222 | 222 | 44.7 | -64.0 | 178.9 | -15.6 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 222 | 222 | 36.0 | -57.4 | 64.8 | -6.1 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 222 | 214 | 57.6 | -53.9 | 191.2 | 37.3 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 222 | 222 | 27.1 | -53.7 | 58.0 | -4.5 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 222 | 221 | 65.7 | -52.1 | 172.5 | 57.3 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 222 | 211 | 48.9 | -43.5 | 546.9 | 32.7 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 222 | 222 | 19.7 | -31.9 | 43.4 | 1.7 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 222 | 222 | 44.2 | -32.7 | 113.0 | 31.9 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 222 | 222 | 23.7 | -30.1 | 73.6 | 9.5 |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 39.3 | -58.0 | 130.6 | -2.9 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 36.2 | -74.1 | 59.4 | -11.4 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 240 | 220 | 70.6 | -52.4 | 188.8 | 48.3 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 29.7 | -61.0 | 42.7 | -13.5 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 240 | 230 | 68.0 | -33.7 | 170.5 | 62.9 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 240 | 218 | 46.2 | -39.1 | 496.1 | 31.7 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 15.7 | -42.4 | 23.2 | -8.0 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 240 | 239 | 53.7 | -33.3 | 109.8 | 50.4 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 240 | 238 | 23.2 | -28.8 | 123.2 | 6.9 |
| eagle_ford | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 37.0 | -68.1 | 79.5 | -10.8 |
| eagle_ford | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 24.9 | -54.7 | 34.8 | -6.6 |
| eagle_ford | 60d (2 mo) | 36-month cum | modified Arps | 240 | 235 | 88.2 | -19.9 | 230.9 | 86.9 |
| eagle_ford | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 17.5 | -49.6 | 21.7 | -7.7 |
| eagle_ford | 90d (3 mo) | 36-month cum | modified Arps | 240 | 240 | 82.9 | -32.9 | 190.2 | 78.8 |
| eagle_ford | 90d (3 mo) | 36-month cum | Duong | 240 | 235 | 36.0 | -34.1 | 184.8 | 18.0 |
| eagle_ford | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 10.1 | -27.7 | 19.7 | -1.9 |
| eagle_ford | 180d (6 mo) | 36-month cum | modified Arps | 240 | 240 | 28.5 | -30.5 | 104.6 | 11.7 |
| eagle_ford | 180d (6 mo) | 36-month cum | Duong | 240 | 240 | 17.2 | -21.4 | 53.0 | 5.6 |
| middle_bakken | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 28.0 | -50.1 | 86.2 | 0.3 |
| middle_bakken | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 29.3 | -70.6 | 29.6 | -19.8 |
| middle_bakken | 60d (2 mo) | 36-month cum | modified Arps | 120 | 109 | 50.7 | -61.8 | 158.6 | -3.2 |
| middle_bakken | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 23.9 | -59.8 | 23.2 | -16.2 |
| middle_bakken | 90d (3 mo) | 36-month cum | modified Arps | 120 | 115 | 50.0 | -56.3 | 179.2 | -1.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | Duong | 120 | 108 | 42.6 | -43.4 | 198.9 | 6.5 |
| middle_bakken | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 20.2 | -38.8 | 37.0 | -6.3 |
| middle_bakken | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 30.6 | -39.9 | 128.8 | 13.2 |
| middle_bakken | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 32.6 | -26.6 | 150.8 | 19.2 |
| three_forks | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 24.6 | -59.4 | 46.8 | -8.2 |
| three_forks | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 28.3 | -72.1 | 32.4 | -17.0 |
| three_forks | 60d (2 mo) | 36-month cum | modified Arps | 120 | 108 | 54.1 | -57.3 | 241.0 | 11.5 |
| three_forks | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 23.2 | -55.8 | 34.5 | -11.0 |
| three_forks | 90d (3 mo) | 36-month cum | modified Arps | 120 | 118 | 53.4 | -58.6 | 198.0 | 13.6 |
| three_forks | 90d (3 mo) | 36-month cum | Duong | 120 | 107 | 42.9 | -45.5 | 210.8 | 12.9 |
| three_forks | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 19.1 | -36.2 | 35.3 | 1.6 |
| three_forks | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 31.3 | -36.3 | 129.3 | 12.0 |
| three_forks | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 30.9 | -25.5 | 139.9 | 24.0 |
| midland | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 30.2 | -57.2 | 50.3 | -9.7 |
| midland | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 21.9 | -57.1 | 27.9 | -10.2 |
| midland | 60d (2 mo) | 36-month cum | modified Arps | 240 | 240 | 132.8 | -37.1 | 249.7 | 132.8 |
| midland | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 18.1 | -38.3 | 30.5 | -5.7 |
| midland | 90d (3 mo) | 36-month cum | modified Arps | 240 | 240 | 114.8 | -39.9 | 228.4 | 114.8 |
| midland | 90d (3 mo) | 36-month cum | Duong | 240 | 238 | 41.0 | -36.9 | 223.5 | 28.1 |
| midland | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 12.4 | -25.4 | 23.1 | -1.9 |
| midland | 180d (6 mo) | 36-month cum | modified Arps | 240 | 240 | 31.4 | -33.5 | 106.6 | 1.1 |
| midland | 180d (6 mo) | 36-month cum | Duong | 240 | 240 | 15.8 | -25.3 | 42.9 | 1.1 |
| dj_basin | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 40.9 | -55.4 | 104.3 | -13.8 |
| dj_basin | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 26.1 | -45.0 | 62.0 | -3.0 |
| dj_basin | 60d (2 mo) | 36-month cum | modified Arps | 120 | 120 | 101.6 | -10.4 | 261.9 | 101.6 |
| dj_basin | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 18.4 | -29.7 | 38.8 | 0.7 |
| dj_basin | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 113.9 | -7.2 | 232.1 | 113.9 |
| dj_basin | 90d (3 mo) | 36-month cum | Duong | 120 | 120 | 67.2 | -17.0 | 520.6 | 67.2 |
| dj_basin | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 18.0 | -12.3 | 35.3 | 14.9 |
| dj_basin | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 66.3 | -15.8 | 155.2 | 66.3 |
| dj_basin | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 31.8 | -4.0 | 95.1 | 31.8 |
| scoop_stack | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 69.7 | -97.0 | 102.6 | -43.8 |
| scoop_stack | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 30.1 | -72.4 | 23.9 | -24.6 |
| scoop_stack | 60d (2 mo) | 36-month cum | modified Arps | 240 | 237 | 103.1 | -32.6 | 222.8 | 103.1 |
| scoop_stack | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 21.2 | -57.6 | 25.8 | -9.7 |
| scoop_stack | 90d (3 mo) | 36-month cum | modified Arps | 240 | 239 | 108.0 | -32.7 | 217.4 | 108.0 |
| scoop_stack | 90d (3 mo) | 36-month cum | Duong | 240 | 236 | 45.9 | -36.1 | 269.6 | 33.4 |
| scoop_stack | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 16.1 | -37.8 | 29.5 | -4.7 |
| scoop_stack | 180d (6 mo) | 36-month cum | modified Arps | 240 | 239 | 35.6 | -26.6 | 130.0 | 29.1 |
| scoop_stack | 180d (6 mo) | 36-month cum | Duong | 240 | 240 | 20.1 | -25.1 | 59.0 | 8.2 |

On this scoreboard the current app does not lose to modified Arps, Duong, or SEPD in any scored cell.


## Wolfcamp by first-production year

Wolfcamp wells with first production in 2018 or later, against wells with first production before 2018. Current app, held out by well. Median absolute percent error and signed-median bias. The newer bucket is the only one multiplied by the vintage factor.

| Vintage | Wells | Window | Target | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- |
| before 2018 | 130 | 30d | 12-month cum | 39.3 | 3.6 |
| before 2018 | 130 | 30d | 24-month cum | 45.4 | 8.5 |
| before 2018 | 130 | 30d | 36-month cum | 41.3 | 9.3 |
| before 2018 | 130 | 30d | late-life EUR | 36.3 | 13.1 |
| before 2018 | 130 | 60d | 12-month cum | 31.7 | 11.2 |
| before 2018 | 130 | 60d | 24-month cum | 36.5 | 3.7 |
| before 2018 | 130 | 60d | 36-month cum | 37.6 | 2.6 |
| before 2018 | 130 | 60d | late-life EUR | 39.0 | -8.9 |
| before 2018 | 130 | 90d | 12-month cum | 25.2 | -1.3 |
| before 2018 | 130 | 90d | 24-month cum | 30.1 | -6.0 |
| before 2018 | 130 | 90d | 36-month cum | 31.5 | -11.7 |
| before 2018 | 130 | 90d | late-life EUR | 37.2 | -22.1 |
| before 2018 | 130 | 180d | 12-month cum | 7.0 | -1.1 |
| before 2018 | 130 | 180d | 24-month cum | 12.5 | -3.5 |
| before 2018 | 130 | 180d | 36-month cum | 15.4 | -7.9 |
| before 2018 | 130 | 180d | late-life EUR | 29.7 | -19.9 |
| 2018 or later | 110 | 30d | 12-month cum | 34.3 | -17.6 |
| 2018 or later | 110 | 30d | 24-month cum | 38.4 | -22.5 |
| 2018 or later | 110 | 30d | 36-month cum | 38.0 | -17.3 |
| 2018 or later | 110 | 30d | late-life EUR | 47.0 | 2.5 |
| 2018 or later | 110 | 60d | 12-month cum | 24.2 | -10.3 |
| 2018 or later | 110 | 60d | 24-month cum | 29.7 | -16.6 |
| 2018 or later | 110 | 60d | 36-month cum | 31.8 | -22.6 |
| 2018 or later | 110 | 60d | late-life EUR | 37.7 | -16.6 |
| 2018 or later | 110 | 90d | 12-month cum | 18.6 | -8.9 |
| 2018 or later | 110 | 90d | 24-month cum | 25.5 | -11.4 |
| 2018 or later | 110 | 90d | 36-month cum | 25.5 | -13.7 |
| 2018 or later | 110 | 90d | late-life EUR | 34.8 | -6.1 |
| 2018 or later | 110 | 180d | 12-month cum | 9.5 | -6.2 |
| 2018 or later | 110 | 180d | 24-month cum | 14.8 | -5.6 |
| 2018 or later | 110 | 180d | 36-month cum | 16.2 | -8.1 |
| 2018 or later | 110 | 180d | late-life EUR | 31.7 | 3.4 |

The factor chosen on each training fold, in fold order, is 30d 1.12, 1.22, 1.20, 1.12, 1.18; 60d 1.12, 1.00, 1.00, 1.00, 1.00; 90d 1.18, 1.04, 1.22, 1.00, 1.00; 180d 1.00, 1.00, 1.04, 1.00, 1.00. The shipped prior uses the same rule on every Wolfcamp well.

A Wolfcamp 30-day forecast takes a county factor after the fitted day. The factor holds through day 365 and those barrels are given back by day 730, so the 24-month and 36-month integrals match the curve without it. Late-life EUR keeps the factor in the tail after month 36. It is chosen on the other wells of that county. A county needs at least 12 training wells. A grid point is shrunk toward 1 by n/(n+8), and that shrunk factor is what has to pass. It has to move that county's training 12-month absolute bias toward zero by more than 2 points, without raising any training horizon's median absolute error by more than 0.5 points at 12 months or 1 point otherwise, on the county wells or on every 30-day training well. Wells with at least 108 months must not get worse at any horizon. A well with no county stays at 1 and is still in that play check and in the ratio. Absolute bias on either set cannot grow by more than 10 points. Among the factors that pass, the one closest to 1 whose 12-month absolute bias is within 1 point of the best factor is kept. The counties are applied together, and the smallest move is dropped until every chosen county, the whole play, and the 108-month wells still pass. Other plays stay at 1. The late-life ratio's shrinkage is chosen on the 36-month integral, which no longer carries the county factor. The published EUR multiplies that integral by the ratio and then by the county factor. Gas and water priors do not carry the factor.
The shipped prior, fit on every Wolfcamp well, is FISHER 1.033, LOVING 1.206, REEVES 0.739.
The factor chosen on each training fold, in fold order:
* Fold 0: LOVING=1.147, REEVES=0.745.
* Fold 1: GLASSCOCK=0.953, LOVING=1.147, REEVES=0.760.
* Fold 2: LOVING=1.240.
* Fold 3: LOVING=1.147, REEVES=0.760.
* Fold 4: LOVING=1.259.

The late-life EUR rows in the scoreboard include every well with a reference. Where a play also has wells under 108 months, the same EUR restricted to wells with at least 108 months is:

| Play | Window | All wells | Abs % | 108+ wells | Abs % |
| --- | --- | --- | --- | --- | --- |
| Wolfcamp | 30d | 240 | 40.1 | 116 | 35.7 |
| Wolfcamp | 60d | 240 | 38.9 | 116 | 38.2 |
| Wolfcamp | 90d | 240 | 36.5 | 116 | 37.2 |
| Wolfcamp | 180d | 240 | 30.7 | 116 | 30.2 |
| Bone Spring | 30d | 222 | 42.1 | 62 | 55.5 |
| Bone Spring | 60d | 222 | 35.1 | 62 | 34.5 |
| Bone Spring | 90d | 222 | 40.9 | 62 | 53.8 |
| Bone Spring | 180d | 222 | 33.1 | 62 | 49.2 |
| Eagle Ford | 30d | 240 | 32.9 | 141 | 41.0 |
| Eagle Ford | 60d | 240 | 27.3 | 141 | 29.1 |
| Eagle Ford | 90d | 240 | 24.5 | 141 | 22.5 |
| Eagle Ford | 180d | 240 | 16.4 | 141 | 15.2 |

## Full scoreboard

### Wolfcamp

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wolfcamp | 30d (1 mo) | 12-month cum | current app | 240 | 240 | 37.8 | -55.6 | 120.7 | -7.4 |
| wolfcamp | 30d (1 mo) | 12-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | current app | 240 | 240 | 40.5 | -57.7 | 140.2 | -8.4 |
| wolfcamp | 30d (1 mo) | 24-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 39.3 | -58.0 | 130.6 | -2.9 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | current app | 240 | 240 | 40.1 | -59.4 | 165.9 | 4.1 |
| wolfcamp | 30d (1 mo) | late-life EUR | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | current app | 240 | 240 | 29.6 | -71.2 | 50.9 | -0.1 |
| wolfcamp | 60d (2 mo) | 12-month cum | modified Arps | 240 | 220 | 32.5 | -61.1 | 66.8 | 5.5 |
| wolfcamp | 60d (2 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | current app | 240 | 240 | 33.9 | -69.5 | 60.7 | -9.7 |
| wolfcamp | 60d (2 mo) | 24-month cum | modified Arps | 240 | 220 | 50.4 | -53.7 | 133.6 | 30.2 |
| wolfcamp | 60d (2 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 36.2 | -74.1 | 59.4 | -11.4 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 240 | 220 | 70.6 | -52.4 | 188.8 | 48.3 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | current app | 240 | 240 | 38.9 | -73.8 | 64.6 | -12.7 |
| wolfcamp | 60d (2 mo) | late-life EUR | modified Arps | 240 | 220 | 304.8 | -77.8 | 844.8 | 304.8 |
| wolfcamp | 60d (2 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 12-month cum | current app | 240 | 240 | 21.2 | -54.2 | 35.3 | -3.8 |
| wolfcamp | 90d (3 mo) | 12-month cum | modified Arps | 240 | 230 | 26.7 | -31.2 | 57.3 | 15.0 |
| wolfcamp | 90d (3 mo) | 12-month cum | Duong | 240 | 218 | 30.1 | -22.6 | 143.6 | 21.5 |
| wolfcamp | 90d (3 mo) | 12-month cum | SEPD | 240 | 218 | 26.9 | -29.9 | 55.7 | 13.3 |
| wolfcamp | 90d (3 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 24-month cum | current app | 240 | 240 | 27.9 | -57.2 | 43.8 | -8.3 |
| wolfcamp | 90d (3 mo) | 24-month cum | modified Arps | 240 | 230 | 50.6 | -31.5 | 122.4 | 40.3 |
| wolfcamp | 90d (3 mo) | 24-month cum | Duong | 240 | 218 | 40.5 | -32.2 | 349.9 | 27.6 |
| wolfcamp | 90d (3 mo) | 24-month cum | SEPD | 240 | 218 | 50.2 | -29.0 | 125.9 | 44.2 |
| wolfcamp | 90d (3 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 29.7 | -61.0 | 42.7 | -13.5 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 240 | 230 | 68.0 | -33.7 | 170.5 | 62.9 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 240 | 218 | 46.2 | -39.1 | 496.1 | 31.7 |
| wolfcamp | 90d (3 mo) | 36-month cum | SEPD | 240 | 218 | 72.6 | -29.5 | 187.2 | 69.1 |
| wolfcamp | 90d (3 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | late-life EUR | current app | 240 | 240 | 36.5 | -64.0 | 63.0 | -14.3 |
| wolfcamp | 90d (3 mo) | late-life EUR | modified Arps | 240 | 230 | 328.1 | -56.5 | 864.8 | 328.1 |
| wolfcamp | 90d (3 mo) | late-life EUR | Duong | 240 | 218 | 72.4 | -76.1 | 2987.2 | 1.6 |
| wolfcamp | 90d (3 mo) | late-life EUR | SEPD | 240 | 218 | 825.3 | -52.1 | 1724.6 | 825.3 |
| wolfcamp | 90d (3 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | 12-month cum | current app | 240 | 240 | 8.3 | -31.1 | 10.5 | -2.9 |
| wolfcamp | 180d (6 mo) | 12-month cum | modified Arps | 240 | 239 | 12.9 | -9.8 | 28.3 | 11.1 |
| wolfcamp | 180d (6 mo) | 12-month cum | Duong | 240 | 238 | 10.8 | -9.9 | 40.5 | 7.4 |
| wolfcamp | 180d (6 mo) | 12-month cum | SEPD | 240 | 238 | 13.4 | -10.1 | 31.4 | 11.3 |
| wolfcamp | 180d (6 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | 24-month cum | current app | 240 | 240 | 13.0 | -37.4 | 20.4 | -4.0 |
| wolfcamp | 180d (6 mo) | 24-month cum | modified Arps | 240 | 239 | 35.9 | -21.9 | 73.2 | 32.5 |
| wolfcamp | 180d (6 mo) | 24-month cum | Duong | 240 | 238 | 16.9 | -20.7 | 80.5 | 8.5 |
| wolfcamp | 180d (6 mo) | 24-month cum | SEPD | 240 | 238 | 38.0 | -22.3 | 74.8 | 35.2 |
| wolfcamp | 180d (6 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 15.7 | -42.4 | 23.2 | -8.0 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 240 | 239 | 53.7 | -33.3 | 109.8 | 50.4 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 240 | 238 | 23.2 | -28.8 | 123.2 | 6.9 |
| wolfcamp | 180d (6 mo) | 36-month cum | SEPD | 240 | 238 | 58.4 | -34.0 | 117.2 | 56.7 |
| wolfcamp | 180d (6 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | late-life EUR | current app | 240 | 240 | 30.7 | -50.6 | 50.8 | -12.0 |
| wolfcamp | 180d (6 mo) | late-life EUR | modified Arps | 240 | 239 | 192.5 | -71.0 | 664.7 | 192.5 |
| wolfcamp | 180d (6 mo) | late-life EUR | Duong | 240 | 238 | 57.2 | -71.3 | 852.3 | -17.4 |
| wolfcamp | 180d (6 mo) | late-life EUR | SEPD | 240 | 238 | 518.6 | -71.2 | 1373.9 | 518.6 |
| wolfcamp | 180d (6 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 180d (6 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |

### Bone Spring

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 12-month cum | current app | 222 | 222 | 52.4 | -68.2 | 195.5 | -30.3 |
| bone_spring | 30d (1 mo) | 12-month cum | modified Arps | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | current app | 222 | 222 | 45.6 | -66.4 | 171.2 | -19.5 |
| bone_spring | 30d (1 mo) | 24-month cum | modified Arps | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 222 | 222 | 44.7 | -64.0 | 178.9 | -15.6 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | current app | 222 | 222 | 42.0 | -69.6 | 104.8 | -10.3 |
| bone_spring | 30d (1 mo) | late-life EUR | modified Arps | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | current app | 222 | 222 | 27.1 | -47.8 | 65.2 | -2.6 |
| bone_spring | 60d (2 mo) | 12-month cum | modified Arps | 222 | 214 | 29.9 | -51.5 | 72.8 | 0.7 |
| bone_spring | 60d (2 mo) | 12-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | current app | 222 | 222 | 33.1 | -54.1 | 69.7 | -3.1 |
| bone_spring | 60d (2 mo) | 24-month cum | modified Arps | 222 | 214 | 47.2 | -54.0 | 140.8 | 19.4 |
| bone_spring | 60d (2 mo) | 24-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 222 | 222 | 36.0 | -57.4 | 64.8 | -6.1 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 222 | 214 | 57.6 | -53.9 | 191.2 | 37.3 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | current app | 222 | 222 | 35.1 | -66.5 | 63.2 | -13.2 |
| bone_spring | 60d (2 mo) | late-life EUR | modified Arps | 222 | 214 | 262.9 | -88.6 | 919.4 | 262.9 |
| bone_spring | 60d (2 mo) | late-life EUR | Duong | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | SEPD | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 12-month cum | current app | 222 | 222 | 21.9 | -50.9 | 33.6 | -10.3 |
| bone_spring | 90d (3 mo) | 12-month cum | modified Arps | 222 | 221 | 24.0 | -34.6 | 68.0 | 6.6 |
| bone_spring | 90d (3 mo) | 12-month cum | Duong | 222 | 211 | 27.9 | -23.7 | 187.0 | 21.7 |
| bone_spring | 90d (3 mo) | 12-month cum | SEPD | 222 | 211 | 24.2 | -30.4 | 70.2 | 9.6 |
| bone_spring | 90d (3 mo) | 12-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 12-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 24-month cum | current app | 222 | 222 | 29.1 | -50.3 | 44.7 | -6.8 |
| bone_spring | 90d (3 mo) | 24-month cum | modified Arps | 222 | 221 | 46.3 | -42.8 | 122.6 | 31.9 |
| bone_spring | 90d (3 mo) | 24-month cum | Duong | 222 | 211 | 42.7 | -36.1 | 414.8 | 28.6 |
| bone_spring | 90d (3 mo) | 24-month cum | SEPD | 222 | 211 | 48.9 | -37.2 | 129.8 | 38.0 |
| bone_spring | 90d (3 mo) | 24-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 24-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 222 | 222 | 27.1 | -53.7 | 58.0 | -4.5 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 222 | 221 | 65.7 | -52.1 | 172.5 | 57.3 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 222 | 211 | 48.9 | -43.5 | 546.9 | 32.7 |
| bone_spring | 90d (3 mo) | 36-month cum | SEPD | 222 | 211 | 70.9 | -48.1 | 178.9 | 63.5 |
| bone_spring | 90d (3 mo) | 36-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 36-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | late-life EUR | current app | 222 | 222 | 40.9 | -66.8 | 78.2 | -11.1 |
| bone_spring | 90d (3 mo) | late-life EUR | modified Arps | 222 | 221 | 328.8 | -87.6 | 899.6 | 328.8 |
| bone_spring | 90d (3 mo) | late-life EUR | Duong | 222 | 211 | 89.1 | -85.7 | 4606.6 | 38.0 |
| bone_spring | 90d (3 mo) | late-life EUR | SEPD | 222 | 211 | 800.7 | -85.4 | 1777.4 | 800.7 |
| bone_spring | 90d (3 mo) | late-life EUR | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | late-life EUR | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | 12-month cum | current app | 222 | 222 | 8.0 | -14.8 | 15.0 | -0.6 |
| bone_spring | 180d (6 mo) | 12-month cum | modified Arps | 222 | 222 | 11.2 | -10.8 | 28.7 | 7.3 |
| bone_spring | 180d (6 mo) | 12-month cum | Duong | 222 | 222 | 11.0 | -11.0 | 31.1 | 6.1 |
| bone_spring | 180d (6 mo) | 12-month cum | SEPD | 222 | 222 | 11.3 | -9.7 | 30.6 | 7.5 |
| bone_spring | 180d (6 mo) | 12-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | 12-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | 24-month cum | current app | 222 | 222 | 15.5 | -26.6 | 33.5 | 1.7 |
| bone_spring | 180d (6 mo) | 24-month cum | modified Arps | 222 | 222 | 30.0 | -25.2 | 76.5 | 21.4 |
| bone_spring | 180d (6 mo) | 24-month cum | Duong | 222 | 222 | 19.7 | -22.0 | 54.9 | 9.8 |
| bone_spring | 180d (6 mo) | 24-month cum | SEPD | 222 | 222 | 31.1 | -25.0 | 80.5 | 23.0 |
| bone_spring | 180d (6 mo) | 24-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | 24-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 222 | 222 | 19.7 | -31.9 | 43.4 | 1.7 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 222 | 222 | 44.2 | -32.7 | 113.0 | 31.9 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 222 | 222 | 23.7 | -30.1 | 73.6 | 9.5 |
| bone_spring | 180d (6 mo) | 36-month cum | SEPD | 222 | 222 | 47.4 | -34.0 | 128.4 | 39.6 |
| bone_spring | 180d (6 mo) | 36-month cum | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | 36-month cum | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | late-life EUR | current app | 222 | 222 | 33.1 | -53.9 | 76.3 | 2.9 |
| bone_spring | 180d (6 mo) | late-life EUR | modified Arps | 222 | 222 | 100.0 | -81.9 | 722.7 | 43.5 |
| bone_spring | 180d (6 mo) | late-life EUR | Duong | 222 | 222 | 63.3 | -82.0 | 456.6 | -4.3 |
| bone_spring | 180d (6 mo) | late-life EUR | SEPD | 222 | 222 | 387.9 | -81.1 | 1450.6 | 387.9 |
| bone_spring | 180d (6 mo) | late-life EUR | flow regime | 222 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 180d (6 mo) | late-life EUR | flow blend | 222 | 0 | n/a | n/a | n/a | n/a |

### Eagle Ford

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| eagle_ford | 30d (1 mo) | 12-month cum | current app | 240 | 240 | 36.4 | -72.1 | 78.7 | -20.5 |
| eagle_ford | 30d (1 mo) | 12-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | current app | 240 | 240 | 36.4 | -69.8 | 70.5 | -15.0 |
| eagle_ford | 30d (1 mo) | 24-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 37.0 | -68.1 | 79.5 | -10.8 |
| eagle_ford | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | current app | 240 | 240 | 32.9 | -72.9 | 60.4 | -7.3 |
| eagle_ford | 30d (1 mo) | late-life EUR | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 30d (1 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 12-month cum | current app | 240 | 240 | 18.3 | -43.2 | 33.6 | 0.5 |
| eagle_ford | 60d (2 mo) | 12-month cum | modified Arps | 240 | 235 | 37.5 | -31.2 | 80.9 | 28.0 |
| eagle_ford | 60d (2 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 24-month cum | current app | 240 | 240 | 22.2 | -52.3 | 36.3 | -4.8 |
| eagle_ford | 60d (2 mo) | 24-month cum | modified Arps | 240 | 235 | 62.8 | -29.1 | 163.6 | 59.1 |
| eagle_ford | 60d (2 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 24.9 | -54.7 | 34.8 | -6.6 |
| eagle_ford | 60d (2 mo) | 36-month cum | modified Arps | 240 | 235 | 88.2 | -19.9 | 230.9 | 86.9 |
| eagle_ford | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | late-life EUR | current app | 240 | 240 | 27.3 | -61.2 | 51.9 | -9.2 |
| eagle_ford | 60d (2 mo) | late-life EUR | modified Arps | 240 | 235 | 438.7 | -62.7 | 1048.4 | 438.7 |
| eagle_ford | 60d (2 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 60d (2 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 12-month cum | current app | 240 | 240 | 14.4 | -57.7 | 13.9 | -10.2 |
| eagle_ford | 90d (3 mo) | 12-month cum | modified Arps | 240 | 240 | 32.2 | -22.5 | 65.0 | 19.3 |
| eagle_ford | 90d (3 mo) | 12-month cum | Duong | 240 | 235 | 23.0 | -21.3 | 87.5 | 15.6 |
| eagle_ford | 90d (3 mo) | 12-month cum | SEPD | 240 | 235 | 30.9 | -23.5 | 65.4 | 22.5 |
| eagle_ford | 90d (3 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 24-month cum | current app | 240 | 240 | 18.5 | -52.1 | 19.7 | -8.6 |
| eagle_ford | 90d (3 mo) | 24-month cum | modified Arps | 240 | 240 | 60.6 | -25.1 | 134.2 | 52.9 |
| eagle_ford | 90d (3 mo) | 24-month cum | Duong | 240 | 235 | 32.9 | -30.8 | 139.0 | 18.7 |
| eagle_ford | 90d (3 mo) | 24-month cum | SEPD | 240 | 235 | 59.7 | -24.8 | 134.2 | 55.5 |
| eagle_ford | 90d (3 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 17.5 | -49.6 | 21.7 | -7.7 |
| eagle_ford | 90d (3 mo) | 36-month cum | modified Arps | 240 | 240 | 82.9 | -32.9 | 190.2 | 78.8 |
| eagle_ford | 90d (3 mo) | 36-month cum | Duong | 240 | 235 | 36.0 | -34.1 | 184.8 | 18.0 |
| eagle_ford | 90d (3 mo) | 36-month cum | SEPD | 240 | 235 | 86.8 | -32.2 | 202.0 | 85.9 |
| eagle_ford | 90d (3 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | late-life EUR | current app | 240 | 240 | 24.5 | -55.4 | 42.6 | -11.8 |
| eagle_ford | 90d (3 mo) | late-life EUR | modified Arps | 240 | 240 | 396.8 | -71.4 | 935.6 | 396.8 |
| eagle_ford | 90d (3 mo) | late-life EUR | Duong | 240 | 235 | 61.7 | -69.2 | 1259.7 | -0.6 |
| eagle_ford | 90d (3 mo) | late-life EUR | SEPD | 240 | 235 | 889.2 | -60.9 | 1785.6 | 889.2 |
| eagle_ford | 90d (3 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 90d (3 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | 12-month cum | current app | 240 | 240 | 6.8 | -30.0 | 3.5 | -6.1 |
| eagle_ford | 180d (6 mo) | 12-month cum | modified Arps | 240 | 240 | 9.1 | -9.1 | 25.4 | 6.4 |
| eagle_ford | 180d (6 mo) | 12-month cum | Duong | 240 | 240 | 7.9 | -10.2 | 19.9 | 4.7 |
| eagle_ford | 180d (6 mo) | 12-month cum | SEPD | 240 | 240 | 9.7 | -9.4 | 27.9 | 6.5 |
| eagle_ford | 180d (6 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | 24-month cum | current app | 240 | 240 | 8.6 | -27.4 | 11.0 | -2.8 |
| eagle_ford | 180d (6 mo) | 24-month cum | modified Arps | 240 | 240 | 20.9 | -21.1 | 68.2 | 9.8 |
| eagle_ford | 180d (6 mo) | 24-month cum | Duong | 240 | 240 | 14.5 | -17.3 | 38.4 | 5.9 |
| eagle_ford | 180d (6 mo) | 24-month cum | SEPD | 240 | 240 | 22.3 | -21.3 | 74.2 | 11.3 |
| eagle_ford | 180d (6 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 10.1 | -27.7 | 19.7 | -1.9 |
| eagle_ford | 180d (6 mo) | 36-month cum | modified Arps | 240 | 240 | 28.5 | -30.5 | 104.6 | 11.7 |
| eagle_ford | 180d (6 mo) | 36-month cum | Duong | 240 | 240 | 17.2 | -21.4 | 53.0 | 5.6 |
| eagle_ford | 180d (6 mo) | 36-month cum | SEPD | 240 | 240 | 31.8 | -30.9 | 118.2 | 16.7 |
| eagle_ford | 180d (6 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | late-life EUR | current app | 240 | 240 | 16.4 | -36.4 | 35.4 | -2.8 |
| eagle_ford | 180d (6 mo) | late-life EUR | modified Arps | 240 | 240 | 58.7 | -61.5 | 518.7 | -15.1 |
| eagle_ford | 180d (6 mo) | late-life EUR | Duong | 240 | 240 | 43.2 | -62.0 | 126.2 | -30.1 |
| eagle_ford | 180d (6 mo) | late-life EUR | SEPD | 240 | 240 | 62.9 | -62.5 | 1196.5 | -20.1 |
| eagle_ford | 180d (6 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| eagle_ford | 180d (6 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |

### Middle Bakken

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| middle_bakken | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 34.0 | -49.9 | 107.1 | 10.5 |
| middle_bakken | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 30.9 | -51.5 | 99.0 | 1.8 |
| middle_bakken | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 28.0 | -50.1 | 86.2 | 0.3 |
| middle_bakken | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 31.3 | -56.1 | 72.1 | -9.6 |
| middle_bakken | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 23.1 | -65.6 | 45.4 | -7.7 |
| middle_bakken | 60d (2 mo) | 12-month cum | modified Arps | 120 | 109 | 30.7 | -42.9 | 70.7 | 0.0 |
| middle_bakken | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 25.9 | -68.3 | 30.5 | -15.5 |
| middle_bakken | 60d (2 mo) | 24-month cum | modified Arps | 120 | 109 | 44.8 | -57.8 | 114.9 | -2.3 |
| middle_bakken | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 29.3 | -70.6 | 29.6 | -19.8 |
| middle_bakken | 60d (2 mo) | 36-month cum | modified Arps | 120 | 109 | 50.7 | -61.8 | 158.6 | -3.2 |
| middle_bakken | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 38.7 | -80.2 | 46.2 | -24.9 |
| middle_bakken | 60d (2 mo) | late-life EUR | modified Arps | 120 | 109 | 79.6 | -92.5 | 730.6 | -41.3 |
| middle_bakken | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 19.6 | -45.8 | 28.9 | -6.7 |
| middle_bakken | 90d (3 mo) | 12-month cum | modified Arps | 120 | 115 | 21.5 | -27.7 | 71.5 | 1.6 |
| middle_bakken | 90d (3 mo) | 12-month cum | Duong | 120 | 108 | 27.4 | -27.4 | 99.1 | 10.4 |
| middle_bakken | 90d (3 mo) | 12-month cum | SEPD | 120 | 108 | 24.0 | -27.5 | 72.5 | 2.0 |
| middle_bakken | 90d (3 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 22.8 | -57.1 | 23.9 | -13.0 |
| middle_bakken | 90d (3 mo) | 24-month cum | modified Arps | 120 | 115 | 34.1 | -46.5 | 128.3 | -1.1 |
| middle_bakken | 90d (3 mo) | 24-month cum | Duong | 120 | 108 | 35.3 | -36.9 | 134.0 | 6.3 |
| middle_bakken | 90d (3 mo) | 24-month cum | SEPD | 120 | 108 | 37.4 | -47.7 | 123.6 | -3.0 |
| middle_bakken | 90d (3 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 23.9 | -59.8 | 23.2 | -16.2 |
| middle_bakken | 90d (3 mo) | 36-month cum | modified Arps | 120 | 115 | 50.0 | -56.3 | 179.2 | -1.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | Duong | 120 | 108 | 42.6 | -43.4 | 198.9 | 6.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | SEPD | 120 | 108 | 51.6 | -58.5 | 193.9 | 0.3 |
| middle_bakken | 90d (3 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 34.1 | -71.3 | 33.9 | -18.1 |
| middle_bakken | 90d (3 mo) | late-life EUR | modified Arps | 120 | 115 | 74.9 | -82.9 | 744.0 | -33.9 |
| middle_bakken | 90d (3 mo) | late-life EUR | Duong | 120 | 108 | 77.2 | -79.5 | 1478.0 | -25.3 |
| middle_bakken | 90d (3 mo) | late-life EUR | SEPD | 120 | 108 | 81.3 | -81.5 | 1439.2 | -32.6 |
| middle_bakken | 90d (3 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 12.9 | -19.6 | 36.9 | 1.3 |
| middle_bakken | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 16.8 | -7.2 | 73.3 | 14.5 |
| middle_bakken | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 20.4 | -4.9 | 91.5 | 19.6 |
| middle_bakken | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 17.4 | -7.6 | 74.2 | 15.8 |
| middle_bakken | 180d (6 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 18.2 | -34.4 | 45.0 | -3.4 |
| middle_bakken | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 27.0 | -31.0 | 90.7 | 13.1 |
| middle_bakken | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 24.2 | -20.4 | 116.8 | 16.7 |
| middle_bakken | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 31.4 | -32.5 | 102.0 | 12.9 |
| middle_bakken | 180d (6 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 20.2 | -38.8 | 37.0 | -6.3 |
| middle_bakken | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 30.6 | -39.9 | 128.8 | 13.2 |
| middle_bakken | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 32.6 | -26.6 | 150.8 | 19.2 |
| middle_bakken | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 38.2 | -44.0 | 145.0 | 15.5 |
| middle_bakken | 180d (6 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 31.3 | -57.9 | 43.8 | -10.2 |
| middle_bakken | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 55.2 | -77.4 | 507.3 | -20.3 |
| middle_bakken | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 73.2 | -78.7 | 864.4 | 4.0 |
| middle_bakken | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 72.0 | -78.5 | 1248.2 | -20.6 |
| middle_bakken | 180d (6 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |

### Three Forks

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| three_forks | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 28.5 | -52.9 | 69.1 | -2.0 |
| three_forks | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 29.8 | -54.8 | 50.0 | -6.6 |
| three_forks | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 24.6 | -59.4 | 46.8 | -8.2 |
| three_forks | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 31.2 | -64.6 | 47.2 | -9.9 |
| three_forks | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 22.6 | -66.2 | 29.1 | -9.5 |
| three_forks | 60d (2 mo) | 12-month cum | modified Arps | 120 | 108 | 38.3 | -42.7 | 100.7 | 17.6 |
| three_forks | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 26.6 | -72.6 | 29.7 | -13.8 |
| three_forks | 60d (2 mo) | 24-month cum | modified Arps | 120 | 108 | 48.7 | -49.0 | 169.4 | 11.8 |
| three_forks | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 28.3 | -72.1 | 32.4 | -17.0 |
| three_forks | 60d (2 mo) | 36-month cum | modified Arps | 120 | 108 | 54.1 | -57.3 | 241.0 | 11.5 |
| three_forks | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 33.9 | -79.8 | 36.3 | -21.8 |
| three_forks | 60d (2 mo) | late-life EUR | modified Arps | 120 | 108 | 88.1 | -86.5 | 1018.5 | -23.7 |
| three_forks | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 19.1 | -45.2 | 26.2 | -3.2 |
| three_forks | 90d (3 mo) | 12-month cum | modified Arps | 120 | 118 | 30.8 | -34.9 | 90.0 | 10.2 |
| three_forks | 90d (3 mo) | 12-month cum | Duong | 120 | 107 | 25.2 | -26.8 | 118.8 | 12.6 |
| three_forks | 90d (3 mo) | 12-month cum | SEPD | 120 | 107 | 29.6 | -28.9 | 90.6 | 16.2 |
| three_forks | 90d (3 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 22.2 | -54.2 | 33.2 | -5.9 |
| three_forks | 90d (3 mo) | 24-month cum | modified Arps | 120 | 118 | 45.7 | -52.6 | 140.6 | 12.1 |
| three_forks | 90d (3 mo) | 24-month cum | Duong | 120 | 107 | 36.5 | -38.0 | 173.6 | 10.8 |
| three_forks | 90d (3 mo) | 24-month cum | SEPD | 120 | 107 | 54.0 | -52.4 | 157.2 | 28.6 |
| three_forks | 90d (3 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 23.2 | -55.8 | 34.5 | -11.0 |
| three_forks | 90d (3 mo) | 36-month cum | modified Arps | 120 | 118 | 53.4 | -58.6 | 198.0 | 13.6 |
| three_forks | 90d (3 mo) | 36-month cum | Duong | 120 | 107 | 42.9 | -45.5 | 210.8 | 12.9 |
| three_forks | 90d (3 mo) | 36-month cum | SEPD | 120 | 107 | 66.6 | -60.5 | 209.3 | 43.4 |
| three_forks | 90d (3 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 32.2 | -65.0 | 43.9 | -15.4 |
| three_forks | 90d (3 mo) | late-life EUR | modified Arps | 120 | 118 | 83.8 | -83.0 | 851.9 | 2.1 |
| three_forks | 90d (3 mo) | late-life EUR | Duong | 120 | 107 | 72.4 | -77.0 | 1640.9 | -4.3 |
| three_forks | 90d (3 mo) | late-life EUR | SEPD | 120 | 107 | 95.4 | -80.3 | 1754.3 | 71.7 |
| three_forks | 90d (3 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 11.7 | -18.2 | 37.3 | 6.0 |
| three_forks | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 15.3 | -4.7 | 64.8 | 13.6 |
| three_forks | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 17.6 | -4.1 | 71.3 | 16.4 |
| three_forks | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 16.0 | -4.6 | 65.8 | 14.6 |
| three_forks | 180d (6 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 16.4 | -28.3 | 36.9 | 3.2 |
| three_forks | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 23.8 | -24.0 | 93.0 | 14.5 |
| three_forks | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 28.6 | -17.7 | 113.6 | 18.6 |
| three_forks | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 26.9 | -27.3 | 96.5 | 15.7 |
| three_forks | 180d (6 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 19.1 | -36.2 | 35.3 | 1.6 |
| three_forks | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 31.3 | -36.3 | 129.3 | 12.0 |
| three_forks | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 30.9 | -25.5 | 139.9 | 24.0 |
| three_forks | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 39.6 | -40.1 | 142.9 | 11.3 |
| three_forks | 180d (6 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 25.8 | -49.6 | 42.8 | 1.1 |
| three_forks | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 58.0 | -74.3 | 511.1 | -22.1 |
| three_forks | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 65.6 | -72.5 | 884.1 | -0.7 |
| three_forks | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 67.3 | -71.2 | 1215.4 | -18.6 |
| three_forks | 180d (6 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |

### Midland

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| midland | 30d (1 mo) | 12-month cum | current app | 240 | 240 | 34.3 | -62.6 | 34.6 | -24.9 |
| midland | 30d (1 mo) | 12-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | current app | 240 | 240 | 30.0 | -59.4 | 46.0 | -16.1 |
| midland | 30d (1 mo) | 24-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 30.2 | -57.2 | 50.3 | -9.7 |
| midland | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | current app | 240 | 240 | 27.6 | -55.2 | 53.0 | -11.7 |
| midland | 30d (1 mo) | late-life EUR | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 30d (1 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 12-month cum | current app | 240 | 240 | 17.8 | -61.1 | 19.3 | -7.9 |
| midland | 60d (2 mo) | 12-month cum | modified Arps | 240 | 240 | 44.9 | -38.9 | 95.6 | 38.0 |
| midland | 60d (2 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 24-month cum | current app | 240 | 240 | 20.9 | -58.1 | 24.5 | -7.4 |
| midland | 60d (2 mo) | 24-month cum | modified Arps | 240 | 240 | 89.2 | -35.8 | 178.4 | 89.2 |
| midland | 60d (2 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 21.9 | -57.1 | 27.9 | -10.2 |
| midland | 60d (2 mo) | 36-month cum | modified Arps | 240 | 240 | 132.8 | -37.1 | 249.7 | 132.8 |
| midland | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | late-life EUR | current app | 240 | 240 | 27.3 | -62.1 | 45.6 | -10.7 |
| midland | 60d (2 mo) | late-life EUR | modified Arps | 240 | 240 | 598.7 | -62.0 | 1118.1 | 598.7 |
| midland | 60d (2 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 60d (2 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 12-month cum | current app | 240 | 240 | 12.9 | -42.6 | 19.1 | -3.8 |
| midland | 90d (3 mo) | 12-month cum | modified Arps | 240 | 240 | 39.1 | -17.9 | 81.2 | 34.3 |
| midland | 90d (3 mo) | 12-month cum | Duong | 240 | 238 | 25.8 | -19.9 | 106.4 | 22.5 |
| midland | 90d (3 mo) | 12-month cum | SEPD | 240 | 238 | 38.2 | -17.3 | 83.9 | 35.6 |
| midland | 90d (3 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 24-month cum | current app | 240 | 240 | 16.3 | -40.4 | 27.2 | -2.9 |
| midland | 90d (3 mo) | 24-month cum | modified Arps | 240 | 240 | 81.8 | -32.8 | 164.1 | 80.7 |
| midland | 90d (3 mo) | 24-month cum | Duong | 240 | 238 | 36.2 | -30.6 | 184.3 | 28.4 |
| midland | 90d (3 mo) | 24-month cum | SEPD | 240 | 238 | 82.7 | -33.4 | 170.8 | 82.7 |
| midland | 90d (3 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 18.1 | -38.3 | 30.5 | -5.7 |
| midland | 90d (3 mo) | 36-month cum | modified Arps | 240 | 240 | 114.8 | -39.9 | 228.4 | 114.8 |
| midland | 90d (3 mo) | 36-month cum | Duong | 240 | 238 | 41.0 | -36.9 | 223.5 | 28.1 |
| midland | 90d (3 mo) | 36-month cum | SEPD | 240 | 238 | 122.1 | -42.6 | 243.8 | 122.1 |
| midland | 90d (3 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | late-life EUR | current app | 240 | 240 | 26.6 | -45.3 | 50.9 | -6.0 |
| midland | 90d (3 mo) | late-life EUR | modified Arps | 240 | 240 | 508.4 | -69.7 | 1074.0 | 508.4 |
| midland | 90d (3 mo) | late-life EUR | Duong | 240 | 238 | 59.6 | -68.7 | 1078.5 | -0.2 |
| midland | 90d (3 mo) | late-life EUR | SEPD | 240 | 238 | 1050.1 | -70.0 | 2035.0 | 1050.1 |
| midland | 90d (3 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 90d (3 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | 12-month cum | current app | 240 | 240 | 6.2 | -23.1 | 6.4 | -3.9 |
| midland | 180d (6 mo) | 12-month cum | modified Arps | 240 | 240 | 12.4 | -9.3 | 29.2 | 8.7 |
| midland | 180d (6 mo) | 12-month cum | Duong | 240 | 240 | 8.1 | -9.3 | 23.1 | 5.2 |
| midland | 180d (6 mo) | 12-month cum | SEPD | 240 | 240 | 12.9 | -10.7 | 29.8 | 8.7 |
| midland | 180d (6 mo) | 12-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | 12-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | 24-month cum | current app | 240 | 240 | 9.2 | -22.2 | 15.8 | -1.6 |
| midland | 180d (6 mo) | 24-month cum | modified Arps | 240 | 240 | 24.3 | -24.1 | 76.0 | 6.0 |
| midland | 180d (6 mo) | 24-month cum | Duong | 240 | 240 | 12.8 | -18.1 | 33.9 | 4.8 |
| midland | 180d (6 mo) | 24-month cum | SEPD | 240 | 240 | 26.1 | -25.9 | 78.4 | 7.9 |
| midland | 180d (6 mo) | 24-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | 24-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 12.4 | -25.4 | 23.1 | -1.9 |
| midland | 180d (6 mo) | 36-month cum | modified Arps | 240 | 240 | 31.4 | -33.5 | 106.6 | 1.1 |
| midland | 180d (6 mo) | 36-month cum | Duong | 240 | 240 | 15.8 | -25.3 | 42.9 | 1.1 |
| midland | 180d (6 mo) | 36-month cum | SEPD | 240 | 240 | 33.6 | -36.5 | 117.8 | 0.8 |
| midland | 180d (6 mo) | 36-month cum | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | 36-month cum | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | late-life EUR | current app | 240 | 240 | 19.3 | -37.7 | 42.7 | -2.4 |
| midland | 180d (6 mo) | late-life EUR | modified Arps | 240 | 240 | 62.1 | -67.6 | 526.0 | -34.3 |
| midland | 180d (6 mo) | late-life EUR | Duong | 240 | 240 | 44.2 | -67.3 | 41.0 | -35.1 |
| midland | 180d (6 mo) | late-life EUR | SEPD | 240 | 240 | 63.2 | -68.5 | 1129.6 | -35.4 |
| midland | 180d (6 mo) | late-life EUR | flow regime | 240 | 0 | n/a | n/a | n/a | n/a |
| midland | 180d (6 mo) | late-life EUR | flow blend | 240 | 0 | n/a | n/a | n/a | n/a |

### DJ Basin

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dj_basin | 30d (1 mo) | 12-month cum | current app | 120 | 120 | 40.7 | -59.9 | 76.6 | -24.2 |
| dj_basin | 30d (1 mo) | 12-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | current app | 120 | 120 | 40.5 | -56.2 | 85.0 | -18.9 |
| dj_basin | 30d (1 mo) | 24-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 40.9 | -55.4 | 104.3 | -13.8 |
| dj_basin | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | current app | 120 | 120 | 38.5 | -58.0 | 100.4 | -15.9 |
| dj_basin | 30d (1 mo) | late-life EUR | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 30d (1 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 12-month cum | current app | 120 | 120 | 24.1 | -40.1 | 52.8 | -1.0 |
| dj_basin | 60d (2 mo) | 12-month cum | modified Arps | 120 | 120 | 34.2 | -29.3 | 100.5 | 21.3 |
| dj_basin | 60d (2 mo) | 12-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 12-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 24-month cum | current app | 120 | 120 | 25.6 | -46.4 | 56.6 | -4.0 |
| dj_basin | 60d (2 mo) | 24-month cum | modified Arps | 120 | 120 | 61.1 | -14.5 | 171.6 | 61.1 |
| dj_basin | 60d (2 mo) | 24-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 24-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 26.1 | -45.0 | 62.0 | -3.0 |
| dj_basin | 60d (2 mo) | 36-month cum | modified Arps | 120 | 120 | 101.6 | -10.4 | 261.9 | 101.6 |
| dj_basin | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | late-life EUR | current app | 120 | 120 | 25.4 | -45.8 | 62.8 | -5.0 |
| dj_basin | 60d (2 mo) | late-life EUR | modified Arps | 120 | 120 | 500.2 | -44.4 | 1194.1 | 500.2 |
| dj_basin | 60d (2 mo) | late-life EUR | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | late-life EUR | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 60d (2 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 12-month cum | current app | 120 | 120 | 17.4 | -34.7 | 27.5 | -5.5 |
| dj_basin | 90d (3 mo) | 12-month cum | modified Arps | 120 | 120 | 30.3 | -8.2 | 80.1 | 30.3 |
| dj_basin | 90d (3 mo) | 12-month cum | Duong | 120 | 120 | 45.5 | -7.3 | 127.7 | 45.5 |
| dj_basin | 90d (3 mo) | 12-month cum | SEPD | 120 | 120 | 30.0 | -9.2 | 84.7 | 30.0 |
| dj_basin | 90d (3 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 24-month cum | current app | 120 | 120 | 17.3 | -34.2 | 31.5 | -2.0 |
| dj_basin | 90d (3 mo) | 24-month cum | modified Arps | 120 | 120 | 70.5 | -6.8 | 152.0 | 70.5 |
| dj_basin | 90d (3 mo) | 24-month cum | Duong | 120 | 120 | 60.8 | -12.8 | 314.6 | 60.8 |
| dj_basin | 90d (3 mo) | 24-month cum | SEPD | 120 | 120 | 73.6 | -14.9 | 163.5 | 73.6 |
| dj_basin | 90d (3 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 18.4 | -29.7 | 38.8 | 0.7 |
| dj_basin | 90d (3 mo) | 36-month cum | modified Arps | 120 | 120 | 113.9 | -7.2 | 232.1 | 113.9 |
| dj_basin | 90d (3 mo) | 36-month cum | Duong | 120 | 120 | 67.2 | -17.0 | 520.6 | 67.2 |
| dj_basin | 90d (3 mo) | 36-month cum | SEPD | 120 | 120 | 121.4 | -24.6 | 256.5 | 121.4 |
| dj_basin | 90d (3 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | late-life EUR | current app | 120 | 120 | 18.6 | -31.3 | 47.3 | -2.1 |
| dj_basin | 90d (3 mo) | late-life EUR | modified Arps | 120 | 120 | 601.8 | -49.5 | 1035.5 | 601.8 |
| dj_basin | 90d (3 mo) | late-life EUR | Duong | 120 | 120 | 62.3 | -54.4 | 9556.8 | 20.5 |
| dj_basin | 90d (3 mo) | late-life EUR | SEPD | 120 | 120 | 1250.1 | -52.1 | 2026.3 | 1250.1 |
| dj_basin | 90d (3 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 90d (3 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | 12-month cum | current app | 120 | 120 | 8.5 | -9.9 | 20.8 | 5.1 |
| dj_basin | 180d (6 mo) | 12-month cum | modified Arps | 120 | 120 | 22.8 | 2.1 | 52.4 | 22.8 |
| dj_basin | 180d (6 mo) | 12-month cum | Duong | 120 | 120 | 17.2 | -1.6 | 45.1 | 17.2 |
| dj_basin | 180d (6 mo) | 12-month cum | SEPD | 120 | 120 | 23.6 | 1.2 | 52.4 | 23.6 |
| dj_basin | 180d (6 mo) | 12-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | 12-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | 24-month cum | current app | 120 | 120 | 12.8 | -10.6 | 33.2 | 11.2 |
| dj_basin | 180d (6 mo) | 24-month cum | modified Arps | 120 | 120 | 48.2 | -6.5 | 103.6 | 48.2 |
| dj_basin | 180d (6 mo) | 24-month cum | Duong | 120 | 120 | 27.5 | -2.1 | 77.5 | 27.5 |
| dj_basin | 180d (6 mo) | 24-month cum | SEPD | 120 | 120 | 51.4 | -7.8 | 111.3 | 51.4 |
| dj_basin | 180d (6 mo) | 24-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | 24-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 18.0 | -12.3 | 35.3 | 14.9 |
| dj_basin | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 66.3 | -15.8 | 155.2 | 66.3 |
| dj_basin | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 31.8 | -4.0 | 95.1 | 31.8 |
| dj_basin | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 79.5 | -18.0 | 175.2 | 79.5 |
| dj_basin | 180d (6 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | late-life EUR | current app | 120 | 120 | 16.5 | -10.3 | 50.3 | 13.7 |
| dj_basin | 180d (6 mo) | late-life EUR | modified Arps | 120 | 120 | 78.9 | -52.6 | 775.1 | 71.2 |
| dj_basin | 180d (6 mo) | late-life EUR | Duong | 120 | 120 | 41.2 | -50.8 | 163.6 | -11.7 |
| dj_basin | 180d (6 mo) | late-life EUR | SEPD | 120 | 120 | 169.8 | -55.1 | 1685.4 | 169.8 |
| dj_basin | 180d (6 mo) | late-life EUR | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| dj_basin | 180d (6 mo) | late-life EUR | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |

### SCOOP/STACK

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| scoop_stack | 30d (1 mo) | 12-month cum | current app | 240 | 240 | 64.0 | -97.2 | 52.2 | -51.5 |
| scoop_stack | 30d (1 mo) | 12-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 24-month cum | current app | 240 | 240 | 69.9 | -97.2 | 84.1 | -46.7 |
| scoop_stack | 30d (1 mo) | 24-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 36-month cum | current app | 240 | 240 | 69.7 | -97.0 | 102.6 | -43.8 |
| scoop_stack | 30d (1 mo) | 36-month cum | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | late-life EUR | current app | 240 | 240 | 70.3 | -96.8 | 112.0 | -45.0 |
| scoop_stack | 30d (1 mo) | late-life EUR | modified Arps | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 30d (1 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 12-month cum | current app | 240 | 240 | 25.8 | -63.9 | 35.4 | -12.2 |
| scoop_stack | 60d (2 mo) | 12-month cum | modified Arps | 240 | 237 | 32.7 | -32.6 | 77.4 | 24.0 |
| scoop_stack | 60d (2 mo) | 12-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 12-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 24-month cum | current app | 240 | 240 | 31.1 | -72.0 | 15.2 | -26.5 |
| scoop_stack | 60d (2 mo) | 24-month cum | modified Arps | 240 | 237 | 69.2 | -31.7 | 154.1 | 66.9 |
| scoop_stack | 60d (2 mo) | 24-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 24-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 36-month cum | current app | 240 | 240 | 30.1 | -72.4 | 23.9 | -24.6 |
| scoop_stack | 60d (2 mo) | 36-month cum | modified Arps | 240 | 237 | 103.1 | -32.6 | 222.8 | 103.1 |
| scoop_stack | 60d (2 mo) | 36-month cum | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | 36-month cum | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | late-life EUR | current app | 240 | 240 | 34.3 | -75.8 | 34.2 | -26.2 |
| scoop_stack | 60d (2 mo) | late-life EUR | modified Arps | 240 | 237 | 305.3 | -84.9 | 1041.0 | 305.3 |
| scoop_stack | 60d (2 mo) | late-life EUR | Duong | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 60d (2 mo) | late-life EUR | SEPD | 240 | 0 | n/a | n/a | n/a | n/a |
| scoop_stack | 90d (3 mo) | 12-month cum | current app | 240 | 240 | 17.3 | -48.0 | 23.5 | -3.2 |
| scoop_stack | 90d (3 mo) | 12-month cum | modified Arps | 240 | 239 | 34.1 | -20.6 | 68.4 | 29.9 |
| scoop_stack | 90d (3 mo) | 12-month cum | Duong | 240 | 236 | 28.9 | -18.4 | 134.6 | 22.4 |
| scoop_stack | 90d (3 mo) | 12-month cum | SEPD | 240 | 236 | 33.4 | -21.5 | 71.6 | 27.9 |
| scoop_stack | 90d (3 mo) | 24-month cum | current app | 240 | 240 | 19.9 | -53.4 | 21.8 | -11.6 |
| scoop_stack | 90d (3 mo) | 24-month cum | modified Arps | 240 | 239 | 72.6 | -29.0 | 145.3 | 70.9 |
| scoop_stack | 90d (3 mo) | 24-month cum | Duong | 240 | 236 | 40.7 | -28.7 | 213.6 | 31.1 |
| scoop_stack | 90d (3 mo) | 24-month cum | SEPD | 240 | 236 | 76.2 | -30.4 | 150.5 | 74.7 |
| scoop_stack | 90d (3 mo) | 36-month cum | current app | 240 | 240 | 21.2 | -57.6 | 25.8 | -9.7 |
| scoop_stack | 90d (3 mo) | 36-month cum | modified Arps | 240 | 239 | 108.0 | -32.7 | 217.4 | 108.0 |
| scoop_stack | 90d (3 mo) | 36-month cum | Duong | 240 | 236 | 45.9 | -36.1 | 269.6 | 33.4 |
| scoop_stack | 90d (3 mo) | 36-month cum | SEPD | 240 | 236 | 114.6 | -37.4 | 230.8 | 114.6 |
| scoop_stack | 90d (3 mo) | late-life EUR | current app | 240 | 240 | 26.3 | -62.7 | 38.2 | -13.3 |
| scoop_stack | 90d (3 mo) | late-life EUR | modified Arps | 240 | 239 | 257.4 | -81.0 | 976.4 | 257.4 |
| scoop_stack | 90d (3 mo) | late-life EUR | Duong | 240 | 236 | 68.5 | -83.5 | 935.9 | -13.6 |
| scoop_stack | 90d (3 mo) | late-life EUR | SEPD | 240 | 236 | 1049.7 | -80.5 | 2117.6 | 1049.7 |
| scoop_stack | 180d (6 mo) | 12-month cum | current app | 240 | 240 | 8.4 | -27.4 | 14.6 | 0.2 |
| scoop_stack | 180d (6 mo) | 12-month cum | modified Arps | 240 | 239 | 12.4 | -8.8 | 31.0 | 10.6 |
| scoop_stack | 180d (6 mo) | 12-month cum | Duong | 240 | 240 | 8.7 | -9.2 | 24.5 | 4.4 |
| scoop_stack | 180d (6 mo) | 12-month cum | SEPD | 240 | 240 | 13.8 | -8.6 | 32.6 | 11.3 |
| scoop_stack | 180d (6 mo) | 24-month cum | current app | 240 | 240 | 14.5 | -33.3 | 19.8 | -6.2 |
| scoop_stack | 180d (6 mo) | 24-month cum | modified Arps | 240 | 239 | 27.0 | -18.5 | 83.3 | 23.3 |
| scoop_stack | 180d (6 mo) | 24-month cum | Duong | 240 | 240 | 16.2 | -19.5 | 47.5 | 5.5 |
| scoop_stack | 180d (6 mo) | 24-month cum | SEPD | 240 | 240 | 30.6 | -19.1 | 92.0 | 27.0 |
| scoop_stack | 180d (6 mo) | 36-month cum | current app | 240 | 240 | 16.1 | -37.8 | 29.5 | -4.7 |
| scoop_stack | 180d (6 mo) | 36-month cum | modified Arps | 240 | 239 | 35.6 | -26.6 | 130.0 | 29.1 |
| scoop_stack | 180d (6 mo) | 36-month cum | Duong | 240 | 240 | 20.1 | -25.1 | 59.0 | 8.2 |
| scoop_stack | 180d (6 mo) | 36-month cum | SEPD | 240 | 240 | 40.8 | -28.3 | 147.7 | 34.9 |
| scoop_stack | 180d (6 mo) | late-life EUR | current app | 240 | 240 | 23.9 | -44.6 | 40.8 | -4.1 |
| scoop_stack | 180d (6 mo) | late-life EUR | modified Arps | 240 | 239 | 80.0 | -83.6 | 638.0 | -21.1 |
| scoop_stack | 180d (6 mo) | late-life EUR | Duong | 240 | 240 | 54.2 | -81.8 | 69.7 | -40.7 |
| scoop_stack | 180d (6 mo) | late-life EUR | SEPD | 240 | 240 | 86.1 | -83.3 | 1475.2 | -12.3 |

## Current app fit coverage

The app returns a forecast for every well with a positive rate. One positive rate is the type-curve prior and is counted below as prior and as underdetermined (`n_fit_points` < 3). `Median m or b` is the median of the value stored as `b`: Duong m on a multi-point fit or on a 60-day-and-longer one-point profile, or the hyperbolic b on a 30-day one-point prior. Duong and SEPD are not fit on fewer than three positive rates. Modified Arps is not fit on fewer than two and does not use the prior.

| Sample | Fit window | Wells | Fits | Fit rate % | Prior | Underdetermined | Median m or b |
| --- | --- | --- | --- | --- | --- | --- | --- |
| texas | 30d | 462 | 462 | 100.0 | 462 | 462 | 1.20 |
| texas | 60d | 462 | 462 | 100.0 | 28 | 462 | 1.44 |
| texas | 90d | 462 | 462 | 100.0 | 11 | 33 | 1.45 |
| texas | 180d | 462 | 462 | 100.0 | 1 | 2 | 1.45 |
| eagle_ford | 30d | 240 | 240 | 100.0 | 240 | 240 | 1.00 |
| eagle_ford | 60d | 240 | 240 | 100.0 | 4 | 240 | 1.35 |
| eagle_ford | 90d | 240 | 240 | 100.0 | 0 | 5 | 1.35 |
| eagle_ford | 180d | 240 | 240 | 100.0 | 0 | 0 | 1.35 |

## Held-out priors

Each row is the prior fit on the other folds and then applied to the test wells. Bone Spring's 30-day anchor is re-chosen on that fold. Keeping the anchor from the original wells (s = 1.3, w = 0.5, median first-month rate 118 bbl/d) is why Bone Spring 30-day 36-month error moved from 48.0 to 53.5 with bias −46: the 102 added wells have a median first-month rate of 159, and that old anchor under-forecasts them. Re-choosing the anchor (s = 2.4, w = 0.8) brings the cell to 44.7 with bias −15.6. The 60-day share shipped for the app is 0.20, the equal-weight choice on every Bone Spring well once that anchor is in place. `Multi` is `duong` or `legacy`. `De one` is the 30-day one-point first-year effective decline. `60d+ a` and `60d+ m` are the modified Duong profile for a single rate on a window of 60 days or longer. `60d anchor w` is the 30-day anchor share in the Bone Spring 60-day blend, chosen on the training wells by the equal-weight sum of 12-, 24-, 36-month, and late-life EUR error. This file is a re-run of that search. An earlier board tracked the full-sample 0.20 share on every Bone Spring 60-day well. The folds are 0, 0.10, 0.20, 0.20, and 0.20. Fold 0 stays at 0 because every positive share raises its training 12-month error by more than 2 points. Oil cells that moved by more than 0.5 points on the re-run: Bone Spring 60-day 36-month 48.62 to 38.23 and EUR 49.22 to 43.99, Bone Spring 60-day 12-month 31.54 to 32.54, Middle Bakken 30-day 36-month 27.06 to 27.99, 60-day 12-month 21.31 to 23.12, 60-day 24-month 26.78 to 25.92, 60-day 36-month 29.88 to 29.31, 60-day EUR 37.09 to 38.66, 90-day 12-month 18.91 to 19.60, 90-day 36-month 25.47 to 23.89, 90-day EUR 34.76 to 33.77, 180-day 24-month 19.44 to 18.25, 180-day 36-month 23.57 to 20.20, and 180-day EUR 32.30 to 30.39. The last-rate re-level is on top of that board. It moves Wolfcamp 60-day 36-month oil from 38.56 to 36.53, Eagle Ford from 25.83 to 24.87, and the DJ Basin from 30.18 to 26.07. The largest step the other way is Middle Bakken 180-day EUR, 30.39 to 31.28.

| Play | Fold | Test wells | Multi | m | a prior | k | b one | De one | 180d m | 180d a prior | 180d k | 60d+ a | 60d+ m | 60d scale | 90d scale | 180d scale | 30d s | 30d w | 30d q med | 60d anchor w | 90d duong w | 90d m | 90d a prior | 90d k | 180d duong w | peak b | peak de |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| eagle_ford | 0 | 48 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.90 | n/a | n/a | n/a | 7.11 | 1.42 | 1.000 | 1.016 | 1.026 | 1.80 | 0.80 | 234.4 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| eagle_ford | 1 | 48 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.90 | n/a | n/a | n/a | 6.75 | 1.41 | 1.004 | 1.022 | 1.026 | 2.00 | 0.80 | 215.1 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| eagle_ford | 2 | 48 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.80 | n/a | n/a | n/a | 6.53 | 1.41 | 1.008 | 1.022 | 1.017 | 1.30 | 0.70 | 239.2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| eagle_ford | 3 | 48 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 6.48 | 1.41 | 1.004 | 1.033 | 1.009 | 1.30 | 0.60 | 245.8 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| eagle_ford | 4 | 48 | duong | 1.35 | 4.0 | 8 | 1.0 | 0.80 | n/a | n/a | n/a | 6.42 | 1.41 | 1.016 | 1.022 | 1.026 | 1.40 | 0.70 | 257.9 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dj_basin | 0 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 9.97 | 1.50 | 1.024 | 1.000 | 1.000 | 1.20 | 0.50 | 192.2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dj_basin | 1 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 9.27 | 1.48 | 1.036 | 1.000 | 1.000 | 1.80 | 0.80 | 185.8 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dj_basin | 2 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 8.63 | 1.46 | 1.040 | 1.000 | 1.000 | 1.20 | 0.50 | 192.2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dj_basin | 3 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 8.31 | 1.46 | 1.024 | 1.000 | 0.983 | 1.20 | 0.50 | 185.5 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| dj_basin | 4 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.80 | n/a | n/a | n/a | 9.22 | 1.47 | 1.040 | 1.000 | 1.000 | 1.80 | 0.60 | 176.1 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| bone_spring | 0 | 45 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.45 | 8.00 | 2 | 7.64 | 1.40 | 0.980 | 1.000 | 1.009 | 2.40 | 0.70 | 135.4 | 0.00 | 0.75 | 1.45 | 8.0 | 8 | 0.45 | 0.8 | 0.90 |
| bone_spring | 1 | 45 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.45 | 8.00 | 2 | 6.71 | 1.38 | 0.980 | 1.005 | 1.017 | 2.40 | 0.80 | 141.4 | 0.10 | 0.75 | 1.45 | 8.0 | 8 | 0.60 | 0.8 | 0.90 |
| bone_spring | 2 | 44 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.45 | 8.00 | 2 | 7.95 | 1.41 | 0.980 | 1.000 | 1.009 | 2.40 | 0.80 | 143.9 | 0.20 | 0.75 | 1.45 | 8.0 | 8 | 0.50 | 0.8 | 0.90 |
| bone_spring | 3 | 44 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.45 | 8.00 | 8 | 9.34 | 1.44 | 0.980 | 1.005 | 1.026 | 2.40 | 0.70 | 127.5 | 0.20 | 0.75 | 1.45 | 8.0 | 8 | 0.45 | 0.8 | 0.90 |
| bone_spring | 4 | 44 | legacy | 1.35 | 4.0 | 8 | 1.2 | 0.70 | 1.45 | 8.00 | 8 | 8.52 | 1.42 | 0.980 | 1.000 | 1.026 | 2.40 | 0.80 | 138.4 | 0.20 | 0.75 | 1.45 | 8.0 | 8 | 0.50 | 0.8 | 0.90 |
| wolfcamp | 0 | 48 | duong | 1.45 | 8.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 9.11 | 1.44 | 1.024 | 1.033 | 1.086 | 2.40 | 0.70 | 142.6 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| wolfcamp | 1 | 48 | duong | 1.45 | 8.0 | 2 | 1.2 | 0.70 | n/a | n/a | n/a | 9.14 | 1.44 | 1.004 | 1.005 | 1.051 | 2.40 | 0.70 | 140.1 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| wolfcamp | 2 | 48 | duong | 1.45 | 8.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | 10.13 | 1.46 | 1.036 | 1.044 | 1.086 | 2.40 | 0.70 | 137.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| wolfcamp | 3 | 48 | duong | 1.45 | 8.0 | 2 | 1.2 | 0.70 | n/a | n/a | n/a | 9.25 | 1.44 | 1.004 | 1.000 | 1.043 | 2.40 | 0.70 | 142.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| wolfcamp | 4 | 48 | duong | 1.45 | 8.0 | 2 | 1.2 | 0.70 | n/a | n/a | n/a | 9.18 | 1.43 | 1.000 | 1.005 | 1.034 | 2.40 | 0.70 | 137.8 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| midland | 0 | 48 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 8.31 | 1.46 | 1.016 | 1.016 | 1.034 | 1.40 | 0.80 | 256.7 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| midland | 1 | 48 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 8.13 | 1.45 | 1.004 | 1.005 | 1.017 | 1.20 | 0.80 | 264.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| midland | 2 | 48 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 8.19 | 1.45 | 1.016 | 1.011 | 1.026 | 1.20 | 0.80 | 261.7 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| midland | 3 | 48 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 8.11 | 1.45 | 1.000 | 1.016 | 1.026 | 1.20 | 0.80 | 265.6 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| midland | 4 | 48 | duong | 1.35 | 4.0 | 8 | 1.5 | 0.90 | n/a | n/a | n/a | 8.59 | 1.46 | 1.000 | 1.016 | 1.017 | 1.20 | 0.70 | 273.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| middle_bakken | 0 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.48 | 1.23 | 1.020 | 1.011 | 1.069 | 1.30 | 0.60 | 415.9 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| middle_bakken | 1 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.55 | 1.23 | 1.024 | 1.016 | 1.017 | 1.30 | 0.60 | 368.2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| middle_bakken | 2 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.49 | 1.23 | 1.036 | 1.027 | 1.034 | 1.30 | 0.60 | 415.3 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| middle_bakken | 3 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.61 | 1.24 | 1.012 | 1.055 | 1.069 | 1.30 | 0.60 | 405.2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| middle_bakken | 4 | 24 | duong | 1.35 | 4.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.58 | 1.24 | 1.032 | 1.011 | 1.034 | 1.30 | 0.60 | 405.2 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| three_forks | 0 | 24 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.76 | 1.26 | 1.032 | 1.005 | 1.009 | 1.00 | 0.40 | 476.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| three_forks | 1 | 24 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.83 | 1.26 | 1.008 | 1.000 | 1.000 | 1.00 | 0.50 | 461.8 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| three_forks | 2 | 24 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.87 | 1.27 | 1.024 | 1.000 | 0.991 | 1.00 | 0.40 | 461.8 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| three_forks | 3 | 24 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.86 | 1.26 | 1.020 | 1.000 | 1.000 | 1.00 | 0.50 | 492.4 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| three_forks | 4 | 24 | duong | 1.25 | 2.0 | 8 | 0.8 | 0.90 | n/a | n/a | n/a | 2.72 | 1.25 | 1.024 | 1.005 | 1.000 | 1.10 | 0.50 | 438.4 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| scoop_stack | 0 | 48 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| scoop_stack | 1 | 48 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| scoop_stack | 2 | 48 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| scoop_stack | 3 | 48 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| scoop_stack | 4 | 48 | duong | 1.35 | 4.0 | 8 | 1.2 | 0.70 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |

The same Duong profile was applied to the 30-day window on the previous sample (120 wells in each Texas play, 68 Middle Bakken, 47 Three Forks), held out on that split, and rejected. 36-month median absolute error and bias moved from 38.0 / -3.4 to 70.7 / -0.5 on Wolfcamp, from 48.7 / -31.6 to 74.1 / -3.8 on Bone Spring, from 41.9 / -17.8 to 77.1 / +6.3 on Eagle Ford, from 33.2 / -4.3 to 59.0 / +0.7 on Middle Bakken, and from 26.7 / -9.1 to 59.2 / +1.1 on Three Forks. Twelve- and 24-month median absolute errors rose by more than 2 points on every play. The 30-day window keeps the anchored hyperbolic type curve.

On the 227-well cache, before this expansion, a uniform multiplicative scale on that same unanchored type curve was also rejected. Chosen on the other folds to cut 36-month bias without raising any training horizon's median absolute error by more than 1 point, then shrunk by 1/(1+8), it left 36-month median absolute error at 58.4 on Wolfcamp, moved Bone Spring from 55.8 to 57.4, Middle Bakken from 53.2 to 53.0, and left Three Forks at 47.7. The largest move was Wolfcamp 24-month, from 56.6 to 58.5. Dropping the shrinkage made it worse: Wolfcamp 36-month went to 68.6 and Wolfcamp 24-month rose by 11.9 points. The raw scale the slack would allow is too small to matter, and a scale large enough to center the bias widens the spread.

On that same 227-well cache, refitting b and the first-year decline on a wider grid, held out, with the same 1-point slack, missed the bar. The largest regression was Middle Bakken late-life EUR, 70.8 to 75.2. Wolfcamp 36-month went from 58.4 to 59.6. Subtracting a held-out cleanup allowance from Bakken days-on (and leaving a full month alone) improved Middle Bakken 36-month from 53.2 to 44.4 and did not move the other plays, because Texas has no days-on column and Three Forks' folds kept an allowance of zero. That is smaller than the rate anchor, and the anchor already lifts the short months, which are the low-rate months. Shifting the Bakken clock so production starts at the end of a partial month changed Middle Bakken 36-month from 53.2 to 53.2 and raised the 12-month error by 0.6. A median analog proportional to the first-month rate, with no damping, centered the bias and raised every play's 36-month error: Wolfcamp 58.4 to 65.8, Bone Spring 55.8 to 60.2, Middle Bakken 53.2 to 58.5, Three Forks 47.7 to 52.4. Wolfcamp 24-month rose by 12.2 points. The anchor keeps the type curve and damps the first-month rate toward that median, so one noisy month does not set the whole forecast.

## Bakken

Middle Bakken and Three Forks, from the free NDIC monthly production workbooks.

Oil and days on production come from the Oil sheet of one workbook per month. The index that names the files is https://www.dmr.nd.gov/oilgas/mprindex.asp. Each file is `https://www.dmr.nd.gov/oilgas/mpr/YYYY_MM.xlsx`. This cache uses 137 workbooks, 2015_05.xlsx through 2026_09.xlsx, 375872729 bytes in total. Per-file byte counts and SHA-256 are `ndic.workbooks` in `backtest/data/source.json`. The PDF on the same index is the typeset copy of the month. The xlsx is the public workbook. No subscription well-search is used.

The Oil sheet is one row per NDIC file number, which is one well. `Oil` is barrels. `Days` is the number of days the well produced. There is no lease allocation.

Rate. Monthly oil is divided by `Days` when that count is from 1 through the calendar length of the month, inclusive. A missing count, a zero, or a count longer than the month uses the calendar length. RRC rows have no `Days` column, so every RRC rate uses the calendar length. The fit point stays at the calendar midpoint either way. A shut-in month (oil = 0) keeps its place on that calendar and stays out of the rate fit. Cumulative oil, including the 12-, 24-, and 36-month targets, is the sum of monthly barrels. Modified Arps, Duong, and SEPD integrate that producing-day rate across every calendar day, including a partial first month. The app's one-point forecast multiplies the first month by days on production over the calendar length when that ratio is below one, and leaves later months at full uptime.

On this sample the first producing month has a median of 22.5 days on production and a median calendar length of 31.0 days (240 wells). Across 27746 producing months, 32.8% have fewer days on than calendar days.

Selection. The pool is BAKKEN, BAKKEN/THREE FORKS, or THREE FORKS. Sanish is a separate NDIC pool and is not included. The bench comes from the last token of the well name. Three Forks tokens are TFH, HTF, TF, and the Hess-style T or T2 (`43-35T`, `11T2`). Middle Bakken tokens are MBH, MB, the Hess-style B or B2, and a horizontal H, H2, or HS. One trailing `-R` or `R` is a re-entry marker and is ignored (`1H-R`, `7TFH-R`). A generic H in the THREE FORKS pool is labeled Three Forks. A name with no horizontal designator is dropped. A well whose months disagree on the bench is dropped.

First oil in the first workbook month is dropped. That month is the start of the xlsx record (2015_05.xlsx), so a well already producing then may have started earlier. From the first oil month through the last oil month, every calendar month has to be present in the workbooks. A zero between two oil months is a shut-in and stays. Months after the last oil month are not history. The well needs at least 108 of those months, at least 8000 bbl in the first six, and no month above 450000 bbl. 1682 wells pass those gates. Drop counts are `ndic.drop_reasons` in `source.json`.

The sample keeps Dunn, McKenzie, Mountrail, Williams. Each bench keeps the published stratum, then adds wells until it has 120 or the qualified pool in those counties runs out. The stratum is the 8 operators with the most eligible wells in the four core counties, and 1 well per operator, per county, per first-production year, the lowest API10. Widening adds operators, then more wells in a cell, then Burke and Divide. The ladder those first steps come from is 6, 8, 10 operators in the four core counties; 8, 12 operators in the four core counties plus Burke and Divide. Cache built at 2026-12-03T23:09:54Z.

* Middle Bakken: 1327 eligible, 120 sampled. Operators: HESS BAKKEN INVESTMENTS II, LLC, CONTINENTAL RESOURCES, INC., WHITING OIL AND GAS CORPORATION, EOG RESOURCES, INC., HRC OPERATING, LLC, BURLINGTON RESOURCES OIL & GAS COMPANY LP, STATOIL OIL & GAS LP, OASIS PETROLEUM NORTH AMERICA LLC, QEP ENERGY COMPANY, XTO ENERGY INC., PETRO-HUNT, L.L.C., NEWFIELD PRODUCTION COMPANY, SLAWSON EXPLORATION COMPANY, INC., MARATHON OIL COMPANY, ENERPLUS RESOURCES USA CORPORATION, TRIANGLE USA PETROLEUM CORPORATION, ABRAXAS PETROLEUM CORP., EMERALD OIL, INC, SINCLAIR OIL & GAS COMPANY, SM ENERGY COMPANY, SINCLAIR OIL AND GAS COMPANY.
* Three Forks: 286 eligible, 120 sampled. Operators: OASIS PETROLEUM NORTH AMERICA LLC, BURLINGTON RESOURCES OIL & GAS COMPANY LP, STATOIL OIL & GAS LP, WHITING OIL AND GAS CORPORATION, MARATHON OIL COMPANY, SLAWSON EXPLORATION COMPANY, INC., ZAVANNA, LLC, LIBERTY RESOURCES MANAGEMENT COMPANY, LLC, TRIANGLE USA PETROLEUM CORPORATION, ENERPLUS RESOURCES USA CORPORATION, MISSOURI RIVER RESOURCES ND, LLC, SINCLAIR OIL & GAS COMPANY.

First-production years: Middle Bakken 2015: 46, 2016: 38, 2017: 36; Three Forks 2015: 47, 2016: 36, 2017: 37.

Counties: Middle Bakken Dunn 30, McKenzie 48, Mountrail 23, Williams 19; Three Forks Dunn 19, McKenzie 42, Mountrail 30, Williams 29.

Across 240 Bakken wells the median share of the late-life EUR reference already produced is 100.0% (P10 100.0%, P90 100.0%). 90.4% of the wells are already at or below 50 bbl/d, so for those wells the reference is the measured cumulative and the tail adds nothing. The 6% tail floor was applied on 36.2% of wells.

### 36-month cumulative oil

All four models. Median absolute percent error, signed P10 and P90, and signed-median bias.

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| middle_bakken | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 28.0 | -50.1 | 86.2 | 0.3 |
| middle_bakken | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 30d (1 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 29.3 | -70.6 | 29.6 | -19.8 |
| middle_bakken | 60d (2 mo) | 36-month cum | modified Arps | 120 | 109 | 50.7 | -61.8 | 158.6 | -3.2 |
| middle_bakken | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 60d (2 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 23.9 | -59.8 | 23.2 | -16.2 |
| middle_bakken | 90d (3 mo) | 36-month cum | modified Arps | 120 | 115 | 50.0 | -56.3 | 179.2 | -1.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | Duong | 120 | 108 | 42.6 | -43.4 | 198.9 | 6.5 |
| middle_bakken | 90d (3 mo) | 36-month cum | SEPD | 120 | 108 | 51.6 | -58.5 | 193.9 | 0.3 |
| middle_bakken | 90d (3 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 90d (3 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 20.2 | -38.8 | 37.0 | -6.3 |
| middle_bakken | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 30.6 | -39.9 | 128.8 | 13.2 |
| middle_bakken | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 32.6 | -26.6 | 150.8 | 19.2 |
| middle_bakken | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 38.2 | -44.0 | 145.0 | 15.5 |
| middle_bakken | 180d (6 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| middle_bakken | 180d (6 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | current app | 120 | 120 | 24.6 | -59.4 | 46.8 | -8.2 |
| three_forks | 30d (1 mo) | 36-month cum | modified Arps | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 30d (1 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | current app | 120 | 120 | 28.3 | -72.1 | 32.4 | -17.0 |
| three_forks | 60d (2 mo) | 36-month cum | modified Arps | 120 | 108 | 54.1 | -57.3 | 241.0 | 11.5 |
| three_forks | 60d (2 mo) | 36-month cum | Duong | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | SEPD | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 60d (2 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | current app | 120 | 120 | 23.2 | -55.8 | 34.5 | -11.0 |
| three_forks | 90d (3 mo) | 36-month cum | modified Arps | 120 | 118 | 53.4 | -58.6 | 198.0 | 13.6 |
| three_forks | 90d (3 mo) | 36-month cum | Duong | 120 | 107 | 42.9 | -45.5 | 210.8 | 12.9 |
| three_forks | 90d (3 mo) | 36-month cum | SEPD | 120 | 107 | 66.6 | -60.5 | 209.3 | 43.4 |
| three_forks | 90d (3 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 90d (3 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 36-month cum | current app | 120 | 120 | 19.1 | -36.2 | 35.3 | 1.6 |
| three_forks | 180d (6 mo) | 36-month cum | modified Arps | 120 | 120 | 31.3 | -36.3 | 129.3 | 12.0 |
| three_forks | 180d (6 mo) | 36-month cum | Duong | 120 | 120 | 30.9 | -25.5 | 139.9 | 24.0 |
| three_forks | 180d (6 mo) | 36-month cum | SEPD | 120 | 120 | 39.6 | -40.1 | 142.9 | 11.3 |
| three_forks | 180d (6 mo) | 36-month cum | flow regime | 120 | 0 | n/a | n/a | n/a | n/a |
| three_forks | 180d (6 mo) | 36-month cum | flow blend | 120 | 0 | n/a | n/a | n/a | n/a |


### Bakken fit coverage

| Fit window | Wells | Fits | Fit rate % | Prior | Underdetermined | Median m or b |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 240 | 240 | 100.0 | 240 | 240 | 0.80 |
| 60d | 240 | 240 | 100.0 | 22 | 240 | 1.25 |
| 90d | 240 | 240 | 100.0 | 7 | 25 | 1.25 |
| 180d | 240 | 240 | 100.0 | 0 | 0 | 1.30 |


## Gas and water

Gas and water use the same model on the stream, held out by well (5 folds, seed 4860). DJ Basin water searches the 30-day anchor scale `s` on a 0.05 step from 0.80 to 1.20. The other plays keep the 0.10 step. Every training fold still chooses s = 0.80, with w = 0.80 on folds 0, 2, and 3 and w = 0.70 on folds 1 and 4. The same rule on every well chooses s = 0.85 and w = 0.80, and that is the shipped anchor. Held-out 30-day 12-month water stays 43.26% (bias −22.65), 24-month 42.38% (bias −15.98), 36-month 40.61% (bias −10.04), and late-life EUR 33.85% (bias −17.87). The live upload of the same 120 wells is 46.52% at 12 months (bias −22.45), 43.25% at 24 months (bias −13.00), 40.76% at 36 months (bias −9.69), and 32.96% on late-life EUR (bias −16.93). Where the Flow regime section adopts a cell, the current-app row is the blend and its EUR is the volume blend, not a second ratio. The economic limit stays 50 per day, in Mcf/d for gas and bbl/d for water. Modified Arps, Duong, and SEPD are the same baselines. Oil and water shrink the post-window scale toward 1 by n/(n+8). When the gas search pins a window to the top of that grid, the extra scale does not start at the end of the fit. It stays at the shrunk scale through day 365 and ramps to a late scale, chosen on the training wells, by day 730. Casinghead gas/oil rises after the fit window, and applying the capped scale from the fit day was lifting month 12 on Bone Spring wells that were already high. An interior gas scale still shrinks from the fit day. Bone Spring gas also holds a constant scale through day 365 and gives that volume back by day 730, so month 24 and month 36 stay on the unscaled curve. The scale and the first-production year are chosen on the training wells. It has to cut training 12-month error by more than 2 points without growing 12-month absolute bias, and the 108-month training subset cannot get worse on any horizon. The 90-day folds choose 1.35, 1.40, 1.45, 1.35, and 1.35 for wells with first production in 2016 or later. The same rule on every well chooses 1.45, and that is the shipped scale. Month 12 moves from 30.5 to 24.6, ahead of modified Arps at 25.1. The late scale still moves 24-month error from 37.2 to 33.3, 36-month from 40.9 to 37.1, and late-life EUR from 50.7 to 47.3. On the wells with at least 108 months those later horizons move from 36.4 to 33.7, 40.0 to 38.8, and 50.4 to 47.5, and month 12 moves from 28.2 to 26.9. The 60-day full-sample choice is 1.40 from 2018. Four of the five folds keep no 60-day scale, so the held-out 60-day cell stays 33.6. A fresh rescore of every other gas cell with today's frozen priors does not reproduce the preserved rows, so those rows stay. The live app's 60-day gas forecast on a rising two-month window is separate from that preserved board. Midland declines from the second month, b = 1.2 and de = 0.70 passed through the exponential conversion, so the tail drops about 52.5% in the year after that month. The DJ Basin scales the modified Duong profile to the gas produced in the two months. Every training fold accepts that choice, so the held-out score and the shipped prior in `src/play_priors_gas.json` are the same rule. Middle Bakken is unchanged. On the live path, Midland 60-day gas is 26.4% at 12 months (bias −5.6), 34.8% at 24 months (bias −7.8), 37.3% at 36 months (bias −11.7), and 46.3% on late-life EUR (bias −27.9), against modified Arps at 30.4%, 43.7%, 48.3%, and 75.2%. The DJ Basin is 36.5% at 12 months (bias −3.1), 40.1% at 24 months (bias −3.0), 43.1% at 36 months (bias +0.4), and 52.7% on late-life EUR (bias −17.0), against modified Arps at 42.2%, 42.9%, 47.4%, and 98.1%. The scoreboard table is still the preserved board.

SCOOP/STACK gas is rescored by the gas scoreboard, not copied. Wells with first production in 2015 or earlier and later wells use separate priors, chosen on the other wells of the fold. A 60-day window stays on the modified hyperbolic. A fit that fails there is left unscored. Every fold chooses Duong with m = 1.25 and a shrunk toward 2 at strength 2 for the older wells. Later wells use the modified hyperbolic, b = 1.2 and a first-year decline of 0.55, except fold 4, which chooses b = 1.5. The same rule on every well chooses that older curve and, for later wells, b = 1.2 and de = 0.55. Those are the values in `src/play_priors_gas.json`. The flow-blend weight is chosen on the other wells. A weight that raises 12-, 24-, or 36-month error, or grows absolute bias on those horizons, is dropped. On this play that weight is 0, so the held-out row is the vintage forecast. Held-out 36-month gas is 40.6% at 60 days (bias +5.4), 29.8% at 90 days (bias −8.2), and 23.5% at 180 days (bias +1.2). Modified Arps, the decline most PHDwin and ARIES users run, is 40.2%, 41.3%, and 33.3% on those windows. At 60 days the 12-month cell is 29.4% against 27.7% for modified Arps, and the 24-month cell is 36.6% against 35.2%. Late-life EUR is 91.9% at 60 days, 62.2% at 90 days, and 46.6% at 180 days. A well with a negative gas month is left out. That is 49 of the 240 oil wells.

Texas oil leases contribute casinghead gas from `LEASE_CSGD_PROD_VOL`. The RRC lease-cycle table has no water column, so Texas water is not scored. North Dakota gas is the Oil-sheet `Gas` column (Mcf) and water is `Wtr` (bbl), from the same workbook row as the cached oil. Colorado gas is `GasProduced` and water is `WaterProduced`, summed the same way as the DJ oil cache. File hashes are the ones already in `source.json`. Volumes are `backtest/data/streams.csv`.

A well with no positive volume for the stream is left out. Gas: Wolfcamp 238 of 240, Eagle Ford 239 of 240, SCOOP/STACK 191 of 240.

### Gas against modified Arps

Median absolute percent error and signed-median bias. `Arps wins` is a scored cell where modified Arps has the lower median absolute error. Duong and SEPD stay in the tables below.

| Play | Fit window | Horizon | App abs % | App bias % | Arps abs % | Arps bias % | Arps wins |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Bone Spring | 30d | 12-month | 55.7 | -17.9 | n/a | n/a |  |
| Bone Spring | 30d | 24-month | 57.7 | -20.1 | n/a | n/a |  |
| Bone Spring | 30d | 36-month | 56.8 | -20.9 | n/a | n/a |  |
| Bone Spring | 30d | EUR | 61.4 | -34.6 | n/a | n/a |  |
| Bone Spring | 60d | 12-month | 33.6 | -12.2 | 32.8 | -14.6 | yes |
| Bone Spring | 60d | 24-month | 40.1 | -5.9 | 39.7 | -6.5 | yes |
| Bone Spring | 60d | 36-month | 43.8 | 0.1 | 42.8 | -1.2 | yes |
| Bone Spring | 60d | EUR | 52.1 | -12.6 | 99.5 | 76.5 |  |
| Bone Spring | 90d | 12-month | 24.6 | -3.3 | 25.1 | -6.5 |  |
| Bone Spring | 90d | 24-month | 33.3 | -21.6 | 36.3 | -4.5 |  |
| Bone Spring | 90d | 36-month | 37.1 | -16.9 | 46.0 | 3.5 |  |
| Bone Spring | 90d | EUR | 47.4 | -26.8 | 103.4 | 103.4 |  |
| Bone Spring | 180d | 12-month | 11.2 | -3.9 | 13.1 | -0.8 |  |
| Bone Spring | 180d | 24-month | 22.0 | -3.6 | 29.0 | 4.3 |  |
| Bone Spring | 180d | 36-month | 28.4 | -5.2 | 37.8 | 10.3 |  |
| Bone Spring | 180d | EUR | 48.0 | -13.4 | 91.9 | 39.5 |  |
| Wolfcamp | 30d | 12-month | 50.3 | -22.8 | n/a | n/a |  |
| Wolfcamp | 30d | 24-month | 46.9 | -21.3 | n/a | n/a |  |
| Wolfcamp | 30d | 36-month | 45.8 | -19.9 | n/a | n/a |  |
| Wolfcamp | 30d | EUR | 54.9 | -23.0 | n/a | n/a |  |
| Wolfcamp | 60d | 12-month | 38.1 | -23.1 | 41.7 | -9.8 |  |
| Wolfcamp | 60d | 24-month | 45.8 | -25.4 | 50.6 | 3.0 |  |
| Wolfcamp | 60d | 36-month | 50.5 | -25.8 | 56.7 | 13.8 |  |
| Wolfcamp | 60d | EUR | 61.6 | -38.2 | 104.0 | 104.0 |  |
| Wolfcamp | 90d | 12-month | 28.5 | -8.8 | 27.3 | -0.4 | yes |
| Wolfcamp | 90d | 24-month | 36.3 | -11.4 | 37.8 | 12.4 |  |
| Wolfcamp | 90d | 36-month | 40.3 | -14.3 | 49.1 | 24.5 |  |
| Wolfcamp | 90d | EUR | 53.3 | -15.0 | 118.0 | 118.0 |  |
| Wolfcamp | 180d | 12-month | 15.3 | -5.6 | 14.0 | 4.1 | yes |
| Wolfcamp | 180d | 24-month | 25.4 | -7.5 | 27.8 | 12.1 |  |
| Wolfcamp | 180d | 36-month | 34.2 | -9.2 | 36.8 | 19.3 |  |
| Wolfcamp | 180d | EUR | 45.6 | -13.2 | 94.2 | 83.6 |  |
| Eagle Ford | 30d | 12-month | 41.1 | -20.5 | n/a | n/a |  |
| Eagle Ford | 30d | 24-month | 44.6 | -21.8 | n/a | n/a |  |
| Eagle Ford | 30d | 36-month | 44.0 | -20.5 | n/a | n/a |  |
| Eagle Ford | 30d | EUR | 42.5 | -19.1 | n/a | n/a |  |
| Eagle Ford | 60d | 12-month | 26.8 | -11.2 | 33.9 | 7.9 |  |
| Eagle Ford | 60d | 24-month | 29.4 | -16.2 | 55.4 | 31.0 |  |
| Eagle Ford | 60d | 36-month | 33.9 | -19.0 | 69.8 | 45.2 |  |
| Eagle Ford | 60d | EUR | 37.4 | -23.9 | 167.9 | 167.9 |  |
| Eagle Ford | 90d | 12-month | 18.5 | -7.7 | 31.0 | 11.6 |  |
| Eagle Ford | 90d | 24-month | 21.9 | -15.2 | 51.0 | 29.3 |  |
| Eagle Ford | 90d | 36-month | 26.9 | -21.0 | 59.9 | 37.6 |  |
| Eagle Ford | 90d | EUR | 35.1 | -24.2 | 146.2 | 146.2 |  |
| Eagle Ford | 180d | 12-month | 10.7 | -6.1 | 13.2 | 2.6 |  |
| Eagle Ford | 180d | 24-month | 22.0 | -11.7 | 30.0 | 5.0 |  |
| Eagle Ford | 180d | 36-month | 24.1 | -18.2 | 39.6 | 9.5 |  |
| Eagle Ford | 180d | EUR | 29.9 | -20.1 | 81.0 | -0.1 |  |
| Middle Bakken | 30d | 12-month | 41.5 | -14.8 | n/a | n/a |  |
| Middle Bakken | 30d | 24-month | 44.0 | -21.9 | n/a | n/a |  |
| Middle Bakken | 30d | 36-month | 45.3 | -22.7 | n/a | n/a |  |
| Middle Bakken | 30d | EUR | 51.1 | -37.7 | n/a | n/a |  |
| Middle Bakken | 60d | 12-month | 26.0 | -12.0 | 27.3 | -4.4 |  |
| Middle Bakken | 60d | 24-month | 39.9 | -27.1 | 40.0 | -9.0 |  |
| Middle Bakken | 60d | 36-month | 44.2 | -31.8 | 46.9 | -10.4 |  |
| Middle Bakken | 60d | EUR | 49.5 | -35.5 | 87.6 | -55.1 |  |
| Middle Bakken | 90d | 12-month | 25.5 | -5.3 | 26.1 | 1.7 |  |
| Middle Bakken | 90d | 24-month | 34.5 | -21.3 | 39.2 | 1.6 |  |
| Middle Bakken | 90d | 36-month | 40.2 | -28.4 | 46.4 | -2.0 |  |
| Middle Bakken | 90d | EUR | 49.3 | -35.2 | 83.6 | -43.5 |  |
| Middle Bakken | 180d | 12-month | 12.9 | 1.1 | 15.3 | 10.0 |  |
| Middle Bakken | 180d | 24-month | 26.9 | -6.5 | 31.7 | 9.0 |  |
| Middle Bakken | 180d | 36-month | 31.4 | -12.5 | 42.0 | 7.8 |  |
| Middle Bakken | 180d | EUR | 43.2 | -20.3 | 82.8 | -44.9 |  |
| Three Forks | 30d | 12-month | 45.1 | -11.4 | n/a | n/a |  |
| Three Forks | 30d | 24-month | 47.7 | -15.4 | n/a | n/a |  |
| Three Forks | 30d | 36-month | 43.1 | -13.0 | n/a | n/a |  |
| Three Forks | 30d | EUR | 50.9 | -25.9 | n/a | n/a |  |
| Three Forks | 60d | 12-month | 33.6 | -5.9 | 38.5 | 6.4 |  |
| Three Forks | 60d | 24-month | 39.4 | -22.4 | 61.1 | 8.3 |  |
| Three Forks | 60d | 36-month | 43.4 | -33.4 | 65.6 | 4.6 |  |
| Three Forks | 60d | EUR | 50.5 | -38.1 | 92.2 | -3.8 |  |
| Three Forks | 90d | 12-month | 31.5 | -2.5 | 37.0 | 19.0 |  |
| Three Forks | 90d | 24-month | 34.9 | -19.5 | 43.0 | 10.1 |  |
| Three Forks | 90d | 36-month | 37.8 | -31.7 | 50.4 | 6.9 |  |
| Three Forks | 90d | EUR | 47.6 | -41.8 | 86.4 | -17.2 |  |
| Three Forks | 180d | 12-month | 16.4 | -0.8 | 16.7 | 13.1 |  |
| Three Forks | 180d | 24-month | 24.4 | -14.8 | 27.2 | 13.4 |  |
| Three Forks | 180d | 36-month | 26.0 | -19.5 | 37.1 | 12.1 |  |
| Three Forks | 180d | EUR | 41.9 | -29.2 | 80.2 | -27.7 |  |
| Midland | 30d | 12-month | 41.0 | -17.6 | n/a | n/a |  |
| Midland | 30d | 24-month | 42.8 | -13.1 | n/a | n/a |  |
| Midland | 30d | 36-month | 44.0 | -16.1 | n/a | n/a |  |
| Midland | 30d | EUR | 57.4 | -21.6 | n/a | n/a |  |
| Midland | 60d | 12-month | 32.0 | -11.0 | 30.4 | -10.6 | yes |
| Midland | 60d | 24-month | 42.0 | -4.3 | 43.8 | 4.8 |  |
| Midland | 60d | 36-month | 46.9 | 2.2 | 48.3 | 16.5 |  |
| Midland | 60d | EUR | 54.4 | -3.0 | 75.2 | 27.3 |  |
| Midland | 90d | 12-month | 22.4 | -8.7 | 22.0 | 0.8 | yes |
| Midland | 90d | 24-month | 32.3 | 3.1 | 40.0 | 19.7 |  |
| Midland | 90d | 36-month | 40.2 | 8.5 | 47.1 | 26.3 |  |
| Midland | 90d | EUR | 51.5 | -6.4 | 82.2 | 33.9 |  |
| Midland | 180d | 12-month | 12.7 | -1.3 | 14.1 | 3.3 |  |
| Midland | 180d | 24-month | 26.7 | 9.2 | 31.6 | 17.5 |  |
| Midland | 180d | 36-month | 35.5 | 14.1 | 41.7 | 24.6 |  |
| Midland | 180d | EUR | 53.0 | 2.9 | 85.1 | 7.1 |  |
| DJ Basin | 30d | 12-month | 42.2 | -23.0 | n/a | n/a |  |
| DJ Basin | 30d | 24-month | 42.8 | -12.4 | n/a | n/a |  |
| DJ Basin | 30d | 36-month | 41.8 | -7.5 | n/a | n/a |  |
| DJ Basin | 30d | EUR | 62.2 | -20.7 | n/a | n/a |  |
| DJ Basin | 60d | 12-month | 42.1 | -27.7 | 42.1 | -27.7 |  |
| DJ Basin | 60d | 24-month | 42.9 | -15.5 | 42.9 | -15.5 |  |
| DJ Basin | 60d | 36-month | 47.5 | -7.9 | 47.4 | -7.9 | yes |
| DJ Basin | 60d | EUR | 55.8 | -20.7 | 98.1 | 74.2 |  |
| DJ Basin | 90d | 12-month | 28.1 | -12.3 | 27.1 | -11.1 | yes |
| DJ Basin | 90d | 24-month | 30.2 | 0.7 | 30.7 | 0.9 |  |
| DJ Basin | 90d | 36-month | 38.5 | 13.0 | 37.7 | 14.8 | yes |
| DJ Basin | 90d | EUR | 46.0 | 1.0 | 138.5 | 138.5 |  |
| DJ Basin | 180d | 12-month | 15.3 | 2.5 | 14.7 | 4.5 | yes |
| DJ Basin | 180d | 24-month | 31.9 | 16.9 | 31.4 | 20.8 | yes |
| DJ Basin | 180d | 36-month | 40.0 | 31.2 | 42.4 | 36.1 |  |
| DJ Basin | 180d | EUR | 36.0 | 7.7 | 182.7 | 182.7 |  |
| SCOOP/STACK | 30d | 12-month | 66.1 | -61.5 | n/a | n/a |  |
| SCOOP/STACK | 30d | 24-month | 69.0 | -64.6 | n/a | n/a |  |
| SCOOP/STACK | 30d | 36-month | 69.5 | -64.0 | n/a | n/a |  |
| SCOOP/STACK | 30d | EUR | 74.7 | -64.3 | n/a | n/a |  |
| SCOOP/STACK | 60d | 12-month | 29.4 | -9.1 | 27.7 | -9.8 | yes |
| SCOOP/STACK | 60d | 24-month | 36.5 | -1.3 | 35.2 | -4.1 | yes |
| SCOOP/STACK | 60d | 36-month | 40.6 | 5.4 | 40.2 | 3.0 | yes |
| SCOOP/STACK | 60d | EUR | 91.9 | 78.2 | 94.2 | 91.8 |  |
| SCOOP/STACK | 90d | 12-month | 19.5 | -7.5 | 24.0 | 0.3 |  |
| SCOOP/STACK | 90d | 24-month | 28.7 | -6.2 | 33.6 | 5.6 |  |
| SCOOP/STACK | 90d | 36-month | 29.8 | -8.2 | 41.3 | 11.4 |  |
| SCOOP/STACK | 90d | EUR | 62.2 | -9.6 | 94.5 | 82.7 |  |
| SCOOP/STACK | 180d | 12-month | 10.8 | -0.3 | 11.7 | 3.5 |  |
| SCOOP/STACK | 180d | 24-month | 20.6 | -0.1 | 23.6 | 8.0 |  |
| SCOOP/STACK | 180d | 36-month | 23.5 | 1.2 | 33.3 | 12.9 |  |
| SCOOP/STACK | 180d | EUR | 46.6 | -4.5 | 78.8 | 51.6 |  |
| Haynesville | 30d | 12-month | 50.7 | -44.3 | n/a | n/a |  |
| Haynesville | 30d | 24-month | 52.2 | -41.4 | n/a | n/a |  |
| Haynesville | 30d | 36-month | 53.9 | -37.6 | n/a | n/a |  |
| Haynesville | 30d | EUR | 57.9 | -0.9 | n/a | n/a |  |
| Haynesville | 60d | 12-month | 27.4 | -21.4 | 25.8 | 13.4 | yes |
| Haynesville | 60d | 24-month | 30.2 | -23.3 | 50.9 | 47.2 |  |
| Haynesville | 60d | 36-month | 29.5 | -21.6 | 81.0 | 80.8 |  |
| Haynesville | 60d | EUR | 32.2 | -20.9 | 401.5 | 401.5 |  |
| Haynesville | 90d | 12-month | 20.2 | -20.0 | 20.6 | 15.7 |  |
| Haynesville | 90d | 24-month | 22.6 | -21.1 | 54.7 | 52.4 |  |
| Haynesville | 90d | 36-month | 22.3 | -19.2 | 85.8 | 85.0 |  |
| Haynesville | 90d | EUR | 25.3 | -15.8 | 421.4 | 421.4 |  |
| Haynesville | 180d | 12-month | 9.5 | -9.4 | 9.6 | 7.1 |  |
| Haynesville | 180d | 24-month | 9.5 | -8.5 | 27.3 | 19.7 |  |
| Haynesville | 180d | 36-month | 10.1 | -7.3 | 38.8 | 31.2 |  |
| Haynesville | 180d | EUR | 20.4 | 1.3 | 101.8 | 101.8 |  |

Modified Arps beats the app on Bone Spring 60d 12-month (33.6 vs 32.8); Bone Spring 60d 24-month (40.1 vs 39.7); Bone Spring 60d 36-month (43.8 vs 42.8); Wolfcamp 90d 12-month (28.5 vs 27.3); Wolfcamp 180d 12-month (15.3 vs 14.0); Midland 60d 12-month (32.0 vs 30.4); Midland 90d 12-month (22.4 vs 22.0); DJ Basin 60d 36-month (47.5 vs 47.4); DJ Basin 90d 12-month (28.1 vs 27.1); DJ Basin 90d 36-month (38.5 vs 37.7); DJ Basin 180d 12-month (15.3 vs 14.7); DJ Basin 180d 24-month (31.9 vs 31.4); SCOOP/STACK 60d 12-month (29.4 vs 27.7); SCOOP/STACK 60d 24-month (36.5 vs 35.2); SCOOP/STACK 60d 36-month (40.6 vs 40.2); Haynesville 60d 12-month (27.4 vs 25.8).

### Gas

**36-month cum.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Bone Spring | 30d | current app | 222 | 222 | 56.8 | -20.9 |
| Bone Spring | 30d | modified Arps | 222 | 0 | n/a | n/a |
| Bone Spring | 30d | Duong | 222 | 0 | n/a | n/a |
| Bone Spring | 30d | SEPD | 222 | 0 | n/a | n/a |
| Bone Spring | 30d | flow regime | 222 | 222 | 81.8 | -81.3 |
| Bone Spring | 30d | flow blend | 222 | 222 | 56.6 | -25.7 |
| Bone Spring | 60d | current app | 222 | 222 | 43.8 | 0.1 |
| Bone Spring | 60d | modified Arps | 222 | 214 | 42.8 | -1.2 |
| Bone Spring | 60d | Duong | 222 | 0 | n/a | n/a |
| Bone Spring | 60d | SEPD | 222 | 0 | n/a | n/a |
| Bone Spring | 60d | flow regime | 222 | 222 | 58.6 | -54.2 |
| Bone Spring | 60d | flow blend | 222 | 222 | 43.4 | -5.5 |
| Bone Spring | 90d | current app | 222 | 222 | 37.1 | -16.9 |
| Bone Spring | 90d | modified Arps | 222 | 221 | 46.0 | 3.5 |
| Bone Spring | 90d | Duong | 222 | 209 | 46.8 | -5.9 |
| Bone Spring | 90d | SEPD | 222 | 209 | 46.9 | 11.1 |
| Bone Spring | 90d | flow regime | 222 | 222 | 47.4 | -45.1 |
| Bone Spring | 90d | flow blend | 222 | 222 | 37.1 | -16.9 |
| Bone Spring | 180d | current app | 222 | 222 | 28.4 | -5.2 |
| Bone Spring | 180d | modified Arps | 222 | 222 | 37.8 | 10.3 |
| Bone Spring | 180d | Duong | 222 | 222 | 30.6 | -0.1 |
| Bone Spring | 180d | SEPD | 222 | 222 | 39.8 | 15.6 |
| Bone Spring | 180d | flow regime | 222 | 222 | 27.9 | -22.2 |
| Bone Spring | 180d | flow blend | 222 | 222 | 25.7 | -7.0 |
| Wolfcamp | 30d | current app | 238 | 238 | 45.8 | -19.9 |
| Wolfcamp | 30d | modified Arps | 238 | 0 | n/a | n/a |
| Wolfcamp | 30d | Duong | 238 | 0 | n/a | n/a |
| Wolfcamp | 30d | SEPD | 238 | 0 | n/a | n/a |
| Wolfcamp | 30d | flow regime | 238 | 238 | 83.2 | -83.2 |
| Wolfcamp | 30d | flow blend | 238 | 238 | 46.7 | -19.9 |
| Wolfcamp | 60d | current app | 238 | 238 | 50.5 | -25.8 |
| Wolfcamp | 60d | modified Arps | 238 | 217 | 56.7 | 13.8 |
| Wolfcamp | 60d | Duong | 238 | 0 | n/a | n/a |
| Wolfcamp | 60d | SEPD | 238 | 0 | n/a | n/a |
| Wolfcamp | 60d | flow regime | 238 | 238 | 62.1 | -60.6 |
| Wolfcamp | 60d | flow blend | 238 | 238 | 50.5 | -25.8 |
| Wolfcamp | 90d | current app | 238 | 238 | 40.3 | -14.3 |
| Wolfcamp | 90d | modified Arps | 238 | 228 | 49.1 | 24.5 |
| Wolfcamp | 90d | Duong | 238 | 215 | 51.2 | 19.4 |
| Wolfcamp | 90d | SEPD | 238 | 215 | 50.0 | 30.8 |
| Wolfcamp | 90d | flow regime | 238 | 238 | 48.1 | -41.5 |
| Wolfcamp | 90d | flow blend | 238 | 238 | 41.3 | -15.4 |
| Wolfcamp | 180d | current app | 238 | 238 | 34.2 | -9.2 |
| Wolfcamp | 180d | modified Arps | 238 | 237 | 36.8 | 19.3 |
| Wolfcamp | 180d | Duong | 238 | 235 | 32.9 | 7.7 |
| Wolfcamp | 180d | SEPD | 238 | 235 | 39.5 | 21.6 |
| Wolfcamp | 180d | flow regime | 238 | 238 | 27.1 | -17.6 |
| Wolfcamp | 180d | flow blend | 238 | 238 | 31.9 | -9.7 |
| Eagle Ford | 30d | current app | 239 | 239 | 44.0 | -20.5 |
| Eagle Ford | 30d | modified Arps | 239 | 0 | n/a | n/a |
| Eagle Ford | 30d | Duong | 239 | 0 | n/a | n/a |
| Eagle Ford | 30d | SEPD | 239 | 0 | n/a | n/a |
| Eagle Ford | 30d | flow regime | 239 | 239 | 69.1 | -69.1 |
| Eagle Ford | 30d | flow blend | 239 | 239 | 43.0 | -23.0 |
| Eagle Ford | 60d | current app | 239 | 239 | 33.9 | -19.0 |
| Eagle Ford | 60d | modified Arps | 239 | 238 | 69.8 | 45.2 |
| Eagle Ford | 60d | Duong | 239 | 0 | n/a | n/a |
| Eagle Ford | 60d | SEPD | 239 | 0 | n/a | n/a |
| Eagle Ford | 60d | flow regime | 239 | 239 | 42.4 | -27.1 |
| Eagle Ford | 60d | flow blend | 239 | 239 | 33.9 | -19.0 |
| Eagle Ford | 90d | current app | 239 | 239 | 26.9 | -21.0 |
| Eagle Ford | 90d | modified Arps | 239 | 238 | 59.9 | 37.6 |
| Eagle Ford | 90d | Duong | 239 | 230 | 43.1 | -1.2 |
| Eagle Ford | 90d | SEPD | 239 | 230 | 63.5 | 47.8 |
| Eagle Ford | 90d | flow regime | 239 | 239 | 33.9 | -14.9 |
| Eagle Ford | 90d | flow blend | 239 | 239 | 26.9 | -21.0 |
| Eagle Ford | 180d | current app | 239 | 239 | 24.1 | -18.2 |
| Eagle Ford | 180d | modified Arps | 239 | 239 | 39.6 | 9.5 |
| Eagle Ford | 180d | Duong | 239 | 237 | 30.3 | 0.5 |
| Eagle Ford | 180d | SEPD | 239 | 237 | 40.8 | 10.8 |
| Eagle Ford | 180d | flow regime | 239 | 239 | 29.2 | -2.8 |
| Eagle Ford | 180d | flow blend | 239 | 239 | 24.1 | -18.2 |
| Middle Bakken | 30d | current app | 120 | 120 | 45.3 | -22.7 |
| Middle Bakken | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | flow regime | 120 | 120 | 59.3 | -57.7 |
| Middle Bakken | 30d | flow blend | 120 | 120 | 44.3 | -24.1 |
| Middle Bakken | 60d | current app | 120 | 120 | 44.2 | -31.8 |
| Middle Bakken | 60d | modified Arps | 120 | 110 | 46.9 | -10.4 |
| Middle Bakken | 60d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | flow regime | 120 | 120 | 43.4 | -31.0 |
| Middle Bakken | 60d | flow blend | 120 | 120 | 44.2 | -31.8 |
| Middle Bakken | 90d | current app | 120 | 120 | 40.2 | -28.4 |
| Middle Bakken | 90d | modified Arps | 120 | 114 | 46.4 | -2.0 |
| Middle Bakken | 90d | Duong | 120 | 110 | 49.5 | -4.4 |
| Middle Bakken | 90d | SEPD | 120 | 110 | 55.1 | -0.4 |
| Middle Bakken | 90d | flow regime | 120 | 120 | 34.5 | -21.3 |
| Middle Bakken | 90d | flow blend | 120 | 120 | 37.6 | -27.8 |
| Middle Bakken | 180d | current app | 120 | 120 | 31.4 | -12.5 |
| Middle Bakken | 180d | modified Arps | 120 | 120 | 42.0 | 7.8 |
| Middle Bakken | 180d | Duong | 120 | 120 | 40.0 | 13.3 |
| Middle Bakken | 180d | SEPD | 120 | 120 | 47.0 | 11.6 |
| Middle Bakken | 180d | flow regime | 120 | 120 | 27.8 | -9.3 |
| Middle Bakken | 180d | flow blend | 120 | 120 | 31.4 | -12.5 |
| Three Forks | 30d | current app | 120 | 120 | 43.1 | -13.0 |
| Three Forks | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 30d | flow regime | 120 | 120 | 62.4 | -61.0 |
| Three Forks | 30d | flow blend | 120 | 120 | 42.6 | -19.6 |
| Three Forks | 60d | current app | 120 | 120 | 43.4 | -33.4 |
| Three Forks | 60d | modified Arps | 120 | 110 | 65.6 | 4.6 |
| Three Forks | 60d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 60d | flow regime | 120 | 120 | 44.6 | -25.0 |
| Three Forks | 60d | flow blend | 120 | 120 | 42.5 | -33.1 |
| Three Forks | 90d | current app | 120 | 120 | 37.8 | -31.7 |
| Three Forks | 90d | modified Arps | 120 | 115 | 50.4 | 6.9 |
| Three Forks | 90d | Duong | 120 | 108 | 41.9 | 18.8 |
| Three Forks | 90d | SEPD | 120 | 108 | 53.3 | 23.5 |
| Three Forks | 90d | flow regime | 120 | 120 | 34.9 | -12.5 |
| Three Forks | 90d | flow blend | 120 | 120 | 37.8 | -31.7 |
| Three Forks | 180d | current app | 120 | 120 | 26.0 | -19.5 |
| Three Forks | 180d | modified Arps | 120 | 120 | 37.1 | 12.1 |
| Three Forks | 180d | Duong | 120 | 119 | 42.7 | 24.1 |
| Three Forks | 180d | SEPD | 120 | 119 | 44.8 | 17.6 |
| Three Forks | 180d | flow regime | 120 | 120 | 30.4 | -2.4 |
| Three Forks | 180d | flow blend | 120 | 120 | 28.4 | -18.6 |
| Midland | 30d | current app | 240 | 240 | 44.0 | -16.1 |
| Midland | 30d | modified Arps | 240 | 0 | n/a | n/a |
| Midland | 30d | Duong | 240 | 0 | n/a | n/a |
| Midland | 30d | SEPD | 240 | 0 | n/a | n/a |
| Midland | 30d | flow regime | 240 | 240 | 81.0 | -80.8 |
| Midland | 30d | flow blend | 240 | 240 | 44.3 | -17.3 |
| Midland | 60d | current app | 240 | 240 | 46.9 | 2.2 |
| Midland | 60d | modified Arps | 240 | 237 | 48.3 | 16.5 |
| Midland | 60d | Duong | 240 | 0 | n/a | n/a |
| Midland | 60d | SEPD | 240 | 0 | n/a | n/a |
| Midland | 60d | flow regime | 240 | 240 | 53.7 | -50.5 |
| Midland | 60d | flow blend | 240 | 240 | 46.9 | 2.2 |
| Midland | 90d | current app | 240 | 240 | 40.2 | 8.5 |
| Midland | 90d | modified Arps | 240 | 239 | 47.1 | 26.3 |
| Midland | 90d | Duong | 240 | 237 | 52.5 | 8.0 |
| Midland | 90d | SEPD | 240 | 237 | 50.0 | 28.9 |
| Midland | 90d | flow regime | 240 | 240 | 40.1 | -35.8 |
| Midland | 90d | flow blend | 240 | 240 | 40.2 | 8.5 |
| Midland | 180d | current app | 240 | 240 | 35.5 | 14.1 |
| Midland | 180d | modified Arps | 240 | 239 | 41.7 | 24.6 |
| Midland | 180d | Duong | 240 | 239 | 32.1 | -4.1 |
| Midland | 180d | SEPD | 240 | 239 | 46.6 | 30.8 |
| Midland | 180d | flow regime | 240 | 240 | 26.0 | -17.0 |
| Midland | 180d | flow blend | 240 | 240 | 30.1 | 6.0 |
| DJ Basin | 30d | current app | 120 | 120 | 41.8 | -7.5 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | flow regime | 120 | 120 | 79.8 | -79.4 |
| DJ Basin | 30d | flow blend | 120 | 120 | 41.8 | -7.5 |
| DJ Basin | 60d | current app | 120 | 120 | 47.5 | -7.9 |
| DJ Basin | 60d | modified Arps | 120 | 120 | 47.4 | -7.9 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | flow regime | 120 | 120 | 54.2 | -52.5 |
| DJ Basin | 60d | flow blend | 120 | 120 | 47.5 | -7.9 |
| DJ Basin | 90d | current app | 120 | 120 | 38.5 | 13.0 |
| DJ Basin | 90d | modified Arps | 120 | 120 | 37.7 | 14.8 |
| DJ Basin | 90d | Duong | 120 | 118 | 91.6 | 91.6 |
| DJ Basin | 90d | SEPD | 120 | 118 | 40.4 | 14.6 |
| DJ Basin | 90d | flow regime | 120 | 120 | 45.4 | -32.9 |
| DJ Basin | 90d | flow blend | 120 | 120 | 38.5 | 13.0 |
| DJ Basin | 180d | current app | 120 | 120 | 40.0 | 31.2 |
| DJ Basin | 180d | modified Arps | 120 | 120 | 42.4 | 36.1 |
| DJ Basin | 180d | Duong | 120 | 118 | 48.7 | 48.7 |
| DJ Basin | 180d | SEPD | 120 | 118 | 43.3 | 40.2 |
| DJ Basin | 180d | flow regime | 120 | 120 | 25.0 | -9.4 |
| DJ Basin | 180d | flow blend | 120 | 120 | 34.5 | 15.8 |
| SCOOP/STACK | 30d | current app | 191 | 191 | 69.5 | -64.0 |
| SCOOP/STACK | 30d | modified Arps | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 30d | Duong | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 30d | SEPD | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 30d | flow regime | 191 | 191 | 83.5 | -83.5 |
| SCOOP/STACK | 30d | flow blend | 191 | 191 | 69.5 | -64.0 |
| SCOOP/STACK | 60d | current app | 191 | 190 | 40.6 | 5.4 |
| SCOOP/STACK | 60d | modified Arps | 191 | 174 | 40.2 | 3.0 |
| SCOOP/STACK | 60d | Duong | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 60d | SEPD | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 60d | flow regime | 191 | 190 | 53.6 | -53.5 |
| SCOOP/STACK | 60d | flow blend | 191 | 190 | 40.6 | 5.4 |
| SCOOP/STACK | 90d | current app | 191 | 191 | 29.8 | -8.2 |
| SCOOP/STACK | 90d | modified Arps | 191 | 191 | 41.3 | 11.4 |
| SCOOP/STACK | 90d | Duong | 191 | 173 | 36.4 | -15.5 |
| SCOOP/STACK | 90d | SEPD | 191 | 173 | 44.2 | 14.6 |
| SCOOP/STACK | 90d | flow regime | 191 | 191 | 42.8 | -38.2 |
| SCOOP/STACK | 90d | flow blend | 191 | 191 | 29.8 | -8.2 |
| SCOOP/STACK | 180d | current app | 191 | 191 | 23.5 | 1.2 |
| SCOOP/STACK | 180d | modified Arps | 191 | 191 | 33.3 | 12.9 |
| SCOOP/STACK | 180d | Duong | 191 | 191 | 27.4 | -13.9 |
| SCOOP/STACK | 180d | SEPD | 191 | 191 | 34.0 | 17.9 |
| SCOOP/STACK | 180d | flow regime | 191 | 191 | 29.9 | -18.2 |
| SCOOP/STACK | 180d | flow blend | 191 | 191 | 23.5 | 1.2 |
| Haynesville | 30d | current app | 240 | 240 | 53.9 | -37.6 |
| Haynesville | 30d | modified Arps | 240 | 0 | n/a | n/a |
| Haynesville | 30d | Duong | 240 | 0 | n/a | n/a |
| Haynesville | 30d | SEPD | 240 | 0 | n/a | n/a |
| Haynesville | 30d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 30d | flow blend | 240 | 0 | n/a | n/a |
| Haynesville | 60d | current app | 240 | 240 | 29.5 | -21.6 |
| Haynesville | 60d | modified Arps | 240 | 237 | 81.0 | 80.8 |
| Haynesville | 60d | Duong | 240 | 0 | n/a | n/a |
| Haynesville | 60d | SEPD | 240 | 0 | n/a | n/a |
| Haynesville | 60d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 60d | flow blend | 240 | 0 | n/a | n/a |
| Haynesville | 90d | current app | 240 | 240 | 22.3 | -19.2 |
| Haynesville | 90d | modified Arps | 240 | 240 | 85.8 | 85.0 |
| Haynesville | 90d | Duong | 240 | 238 | 26.4 | 10.2 |
| Haynesville | 90d | SEPD | 240 | 238 | 92.0 | 91.3 |
| Haynesville | 90d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 90d | flow blend | 240 | 0 | n/a | n/a |
| Haynesville | 180d | current app | 240 | 240 | 10.1 | -7.3 |
| Haynesville | 180d | modified Arps | 240 | 240 | 38.8 | 31.2 |
| Haynesville | 180d | Duong | 240 | 240 | 13.1 | -0.1 |
| Haynesville | 180d | SEPD | 240 | 240 | 41.1 | 37.5 |
| Haynesville | 180d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 180d | flow blend | 240 | 0 | n/a | n/a |

**late-life EUR.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Bone Spring | 30d | current app | 222 | 215 | 61.4 | -34.6 |
| Bone Spring | 30d | modified Arps | 222 | 0 | n/a | n/a |
| Bone Spring | 30d | Duong | 222 | 0 | n/a | n/a |
| Bone Spring | 30d | SEPD | 222 | 0 | n/a | n/a |
| Bone Spring | 30d | flow regime | 222 | 215 | 96.8 | -96.8 |
| Bone Spring | 30d | flow blend | 222 | 215 | 64.7 | -38.8 |
| Bone Spring | 60d | current app | 222 | 215 | 52.1 | -12.6 |
| Bone Spring | 60d | modified Arps | 222 | 208 | 99.5 | 76.5 |
| Bone Spring | 60d | Duong | 222 | 0 | n/a | n/a |
| Bone Spring | 60d | SEPD | 222 | 0 | n/a | n/a |
| Bone Spring | 60d | flow regime | 222 | 215 | 83.8 | -83.8 |
| Bone Spring | 60d | flow blend | 222 | 215 | 49.3 | -18.0 |
| Bone Spring | 90d | current app | 222 | 215 | 47.4 | -26.8 |
| Bone Spring | 90d | modified Arps | 222 | 214 | 103.4 | 103.4 |
| Bone Spring | 90d | Duong | 222 | 204 | 87.2 | -33.1 |
| Bone Spring | 90d | SEPD | 222 | 204 | 302.8 | 302.8 |
| Bone Spring | 90d | flow regime | 222 | 215 | 76.0 | -75.7 |
| Bone Spring | 90d | flow blend | 222 | 215 | 47.4 | -26.8 |
| Bone Spring | 180d | current app | 222 | 215 | 48.0 | -13.4 |
| Bone Spring | 180d | modified Arps | 222 | 215 | 91.9 | 39.5 |
| Bone Spring | 180d | Duong | 222 | 215 | 78.7 | -14.2 |
| Bone Spring | 180d | SEPD | 222 | 215 | 237.0 | 237.0 |
| Bone Spring | 180d | flow regime | 222 | 215 | 61.7 | -61.7 |
| Bone Spring | 180d | flow blend | 222 | 215 | 45.2 | -21.0 |
| Wolfcamp | 30d | current app | 238 | 229 | 54.9 | -23.0 |
| Wolfcamp | 30d | modified Arps | 238 | 0 | n/a | n/a |
| Wolfcamp | 30d | Duong | 238 | 0 | n/a | n/a |
| Wolfcamp | 30d | SEPD | 238 | 0 | n/a | n/a |
| Wolfcamp | 30d | flow regime | 238 | 229 | 96.5 | -96.5 |
| Wolfcamp | 30d | flow blend | 238 | 229 | 55.9 | -23.5 |
| Wolfcamp | 60d | current app | 238 | 229 | 61.6 | -38.2 |
| Wolfcamp | 60d | modified Arps | 238 | 209 | 104.0 | 104.0 |
| Wolfcamp | 60d | Duong | 238 | 0 | n/a | n/a |
| Wolfcamp | 60d | SEPD | 238 | 0 | n/a | n/a |
| Wolfcamp | 60d | flow regime | 238 | 229 | 82.6 | -81.6 |
| Wolfcamp | 60d | flow blend | 238 | 229 | 61.6 | -38.2 |
| Wolfcamp | 90d | current app | 238 | 229 | 53.3 | -15.0 |
| Wolfcamp | 90d | modified Arps | 238 | 219 | 118.0 | 118.0 |
| Wolfcamp | 90d | Duong | 238 | 207 | 86.8 | -7.1 |
| Wolfcamp | 90d | SEPD | 238 | 207 | 327.9 | 327.9 |
| Wolfcamp | 90d | flow regime | 238 | 229 | 73.8 | -72.9 |
| Wolfcamp | 90d | flow blend | 238 | 229 | 55.2 | -18.1 |
| Wolfcamp | 180d | current app | 238 | 229 | 45.6 | -13.2 |
| Wolfcamp | 180d | modified Arps | 238 | 228 | 94.2 | 83.6 |
| Wolfcamp | 180d | Duong | 238 | 226 | 76.4 | -15.5 |
| Wolfcamp | 180d | SEPD | 238 | 226 | 256.8 | 256.8 |
| Wolfcamp | 180d | flow regime | 238 | 229 | 54.7 | -52.9 |
| Wolfcamp | 180d | flow blend | 238 | 229 | 43.1 | -19.8 |
| Eagle Ford | 30d | current app | 239 | 227 | 42.5 | -19.1 |
| Eagle Ford | 30d | modified Arps | 239 | 0 | n/a | n/a |
| Eagle Ford | 30d | Duong | 239 | 0 | n/a | n/a |
| Eagle Ford | 30d | SEPD | 239 | 0 | n/a | n/a |
| Eagle Ford | 30d | flow regime | 239 | 227 | 94.6 | -94.6 |
| Eagle Ford | 30d | flow blend | 239 | 227 | 42.4 | -25.1 |
| Eagle Ford | 60d | current app | 239 | 227 | 37.4 | -23.9 |
| Eagle Ford | 60d | modified Arps | 239 | 226 | 167.9 | 167.9 |
| Eagle Ford | 60d | Duong | 239 | 0 | n/a | n/a |
| Eagle Ford | 60d | SEPD | 239 | 0 | n/a | n/a |
| Eagle Ford | 60d | flow regime | 239 | 227 | 76.5 | -72.6 |
| Eagle Ford | 60d | flow blend | 239 | 227 | 38.2 | -25.4 |
| Eagle Ford | 90d | current app | 239 | 227 | 35.1 | -24.2 |
| Eagle Ford | 90d | modified Arps | 239 | 226 | 146.2 | 146.2 |
| Eagle Ford | 90d | Duong | 239 | 220 | 79.2 | -27.2 |
| Eagle Ford | 90d | SEPD | 239 | 220 | 565.5 | 565.5 |
| Eagle Ford | 90d | flow regime | 239 | 227 | 69.2 | -64.1 |
| Eagle Ford | 90d | flow blend | 239 | 227 | 35.1 | -24.2 |
| Eagle Ford | 180d | current app | 239 | 227 | 29.9 | -20.1 |
| Eagle Ford | 180d | modified Arps | 239 | 227 | 81.0 | -0.1 |
| Eagle Ford | 180d | Duong | 239 | 227 | 71.3 | -41.5 |
| Eagle Ford | 180d | SEPD | 239 | 227 | 92.3 | 48.1 |
| Eagle Ford | 180d | flow regime | 239 | 227 | 54.0 | -44.5 |
| Eagle Ford | 180d | flow blend | 239 | 227 | 29.9 | -20.1 |
| Middle Bakken | 30d | current app | 120 | 120 | 51.1 | -37.7 |
| Middle Bakken | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | flow regime | 120 | 120 | 88.3 | -88.3 |
| Middle Bakken | 30d | flow blend | 120 | 120 | 53.4 | -39.7 |
| Middle Bakken | 60d | current app | 120 | 120 | 49.5 | -35.5 |
| Middle Bakken | 60d | modified Arps | 120 | 110 | 87.6 | -55.1 |
| Middle Bakken | 60d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | flow regime | 120 | 120 | 70.2 | -69.4 |
| Middle Bakken | 60d | flow blend | 120 | 120 | 49.5 | -35.5 |
| Middle Bakken | 90d | current app | 120 | 120 | 49.3 | -35.2 |
| Middle Bakken | 90d | modified Arps | 120 | 114 | 83.6 | -43.5 |
| Middle Bakken | 90d | Duong | 120 | 110 | 89.9 | -56.3 |
| Middle Bakken | 90d | SEPD | 120 | 110 | 95.6 | -22.2 |
| Middle Bakken | 90d | flow regime | 120 | 120 | 61.2 | -60.1 |
| Middle Bakken | 90d | flow blend | 120 | 120 | 49.6 | -35.5 |
| Middle Bakken | 180d | current app | 120 | 120 | 43.2 | -20.3 |
| Middle Bakken | 180d | modified Arps | 120 | 120 | 82.8 | -44.9 |
| Middle Bakken | 180d | Duong | 120 | 120 | 84.1 | -34.4 |
| Middle Bakken | 180d | SEPD | 120 | 120 | 91.7 | 5.8 |
| Middle Bakken | 180d | flow regime | 120 | 120 | 56.8 | -54.5 |
| Middle Bakken | 180d | flow blend | 120 | 120 | 43.2 | -20.3 |
| Three Forks | 30d | current app | 120 | 120 | 50.9 | -25.9 |
| Three Forks | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 30d | flow regime | 120 | 120 | 87.2 | -87.2 |
| Three Forks | 30d | flow blend | 120 | 120 | 50.5 | -32.5 |
| Three Forks | 60d | current app | 120 | 120 | 50.5 | -38.1 |
| Three Forks | 60d | modified Arps | 120 | 110 | 92.2 | -3.8 |
| Three Forks | 60d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 60d | flow regime | 120 | 120 | 73.2 | -69.1 |
| Three Forks | 60d | flow blend | 120 | 120 | 50.5 | -39.8 |
| Three Forks | 90d | current app | 120 | 120 | 47.6 | -41.8 |
| Three Forks | 90d | modified Arps | 120 | 115 | 86.4 | -17.2 |
| Three Forks | 90d | Duong | 120 | 108 | 88.5 | -47.2 |
| Three Forks | 90d | SEPD | 120 | 108 | 125.8 | 125.8 |
| Three Forks | 90d | flow regime | 120 | 120 | 65.0 | -61.3 |
| Three Forks | 90d | flow blend | 120 | 120 | 47.6 | -41.8 |
| Three Forks | 180d | current app | 120 | 120 | 41.9 | -29.2 |
| Three Forks | 180d | modified Arps | 120 | 120 | 80.2 | -27.7 |
| Three Forks | 180d | Duong | 120 | 119 | 84.5 | -23.6 |
| Three Forks | 180d | SEPD | 120 | 119 | 94.9 | 48.8 |
| Three Forks | 180d | flow regime | 120 | 120 | 53.9 | -50.8 |
| Three Forks | 180d | flow blend | 120 | 120 | 43.2 | -30.7 |
| Midland | 30d | current app | 240 | 237 | 57.4 | -21.6 |
| Midland | 30d | modified Arps | 240 | 0 | n/a | n/a |
| Midland | 30d | Duong | 240 | 0 | n/a | n/a |
| Midland | 30d | SEPD | 240 | 0 | n/a | n/a |
| Midland | 30d | flow regime | 240 | 237 | 97.5 | -97.5 |
| Midland | 30d | flow blend | 240 | 237 | 57.4 | -22.3 |
| Midland | 60d | current app | 240 | 237 | 54.4 | -3.0 |
| Midland | 60d | modified Arps | 240 | 234 | 75.2 | 27.3 |
| Midland | 60d | Duong | 240 | 0 | n/a | n/a |
| Midland | 60d | SEPD | 240 | 0 | n/a | n/a |
| Midland | 60d | flow regime | 240 | 237 | 81.0 | -80.1 |
| Midland | 60d | flow blend | 240 | 237 | 54.4 | -3.0 |
| Midland | 90d | current app | 240 | 237 | 51.5 | -6.4 |
| Midland | 90d | modified Arps | 240 | 236 | 82.2 | 33.9 |
| Midland | 90d | Duong | 240 | 234 | 85.5 | -53.9 |
| Midland | 90d | SEPD | 240 | 234 | 151.7 | 151.7 |
| Midland | 90d | flow regime | 240 | 237 | 74.0 | -73.7 |
| Midland | 90d | flow blend | 240 | 237 | 51.5 | -6.4 |
| Midland | 180d | current app | 240 | 237 | 53.0 | 2.9 |
| Midland | 180d | modified Arps | 240 | 236 | 85.1 | 7.1 |
| Midland | 180d | Duong | 240 | 236 | 78.3 | -61.9 |
| Midland | 180d | SEPD | 240 | 236 | 113.4 | 113.4 |
| Midland | 180d | flow regime | 240 | 237 | 62.9 | -62.0 |
| Midland | 180d | flow blend | 240 | 237 | 54.1 | -8.2 |
| DJ Basin | 30d | current app | 120 | 108 | 62.2 | -20.7 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | flow regime | 120 | 108 | 93.5 | -93.5 |
| DJ Basin | 30d | flow blend | 120 | 108 | 62.2 | -20.7 |
| DJ Basin | 60d | current app | 120 | 108 | 55.8 | -20.7 |
| DJ Basin | 60d | modified Arps | 120 | 108 | 98.1 | 74.2 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | flow regime | 120 | 108 | 73.1 | -72.3 |
| DJ Basin | 60d | flow blend | 120 | 108 | 55.8 | -20.7 |
| DJ Basin | 90d | current app | 120 | 108 | 46.0 | 1.0 |
| DJ Basin | 90d | modified Arps | 120 | 108 | 138.5 | 138.5 |
| DJ Basin | 90d | Duong | 120 | 106 | 449.8 | 449.8 |
| DJ Basin | 90d | SEPD | 120 | 106 | 345.0 | 345.0 |
| DJ Basin | 90d | flow regime | 120 | 108 | 65.4 | -63.9 |
| DJ Basin | 90d | flow blend | 120 | 108 | 46.0 | 1.0 |
| DJ Basin | 180d | current app | 120 | 108 | 36.0 | 7.7 |
| DJ Basin | 180d | modified Arps | 120 | 108 | 182.7 | 182.7 |
| DJ Basin | 180d | Duong | 120 | 106 | 123.2 | 123.2 |
| DJ Basin | 180d | SEPD | 120 | 106 | 435.2 | 435.2 |
| DJ Basin | 180d | flow regime | 120 | 108 | 46.0 | -36.2 |
| DJ Basin | 180d | flow blend | 120 | 108 | 41.0 | -2.3 |
| SCOOP/STACK | 30d | current app | 191 | 190 | 74.7 | -64.3 |
| SCOOP/STACK | 30d | modified Arps | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 30d | Duong | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 30d | SEPD | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 30d | flow regime | 191 | 190 | 89.4 | -89.4 |
| SCOOP/STACK | 30d | flow blend | 191 | 190 | 74.7 | -64.3 |
| SCOOP/STACK | 60d | current app | 191 | 189 | 91.9 | 78.2 |
| SCOOP/STACK | 60d | modified Arps | 191 | 173 | 94.2 | 91.8 |
| SCOOP/STACK | 60d | Duong | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 60d | SEPD | 191 | 0 | n/a | n/a |
| SCOOP/STACK | 60d | flow regime | 191 | 189 | 67.7 | -66.7 |
| SCOOP/STACK | 60d | flow blend | 191 | 189 | 91.9 | 78.2 |
| SCOOP/STACK | 90d | current app | 191 | 190 | 62.2 | -9.6 |
| SCOOP/STACK | 90d | modified Arps | 191 | 190 | 94.5 | 82.7 |
| SCOOP/STACK | 90d | Duong | 191 | 172 | 68.3 | -41.7 |
| SCOOP/STACK | 90d | SEPD | 191 | 172 | 259.1 | 259.1 |
| SCOOP/STACK | 90d | flow regime | 191 | 190 | 57.6 | -57.4 |
| SCOOP/STACK | 90d | flow blend | 191 | 190 | 62.2 | -9.6 |
| SCOOP/STACK | 180d | current app | 191 | 190 | 46.6 | -4.5 |
| SCOOP/STACK | 180d | modified Arps | 191 | 190 | 78.8 | 51.6 |
| SCOOP/STACK | 180d | Duong | 191 | 190 | 62.9 | -38.5 |
| SCOOP/STACK | 180d | SEPD | 191 | 190 | 187.7 | 187.7 |
| SCOOP/STACK | 180d | flow regime | 191 | 190 | 43.8 | -41.2 |
| SCOOP/STACK | 180d | flow blend | 191 | 190 | 46.6 | -4.5 |
| Haynesville | 30d | current app | 240 | 240 | 57.9 | -0.9 |
| Haynesville | 30d | modified Arps | 240 | 0 | n/a | n/a |
| Haynesville | 30d | Duong | 240 | 0 | n/a | n/a |
| Haynesville | 30d | SEPD | 240 | 0 | n/a | n/a |
| Haynesville | 30d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 30d | flow blend | 240 | 0 | n/a | n/a |
| Haynesville | 60d | current app | 240 | 240 | 32.2 | -20.9 |
| Haynesville | 60d | modified Arps | 240 | 237 | 401.5 | 401.5 |
| Haynesville | 60d | Duong | 240 | 0 | n/a | n/a |
| Haynesville | 60d | SEPD | 240 | 0 | n/a | n/a |
| Haynesville | 60d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 60d | flow blend | 240 | 0 | n/a | n/a |
| Haynesville | 90d | current app | 240 | 240 | 25.3 | -15.8 |
| Haynesville | 90d | modified Arps | 240 | 240 | 421.4 | 421.4 |
| Haynesville | 90d | Duong | 240 | 238 | 53.9 | 14.2 |
| Haynesville | 90d | SEPD | 240 | 238 | 838.1 | 838.1 |
| Haynesville | 90d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 90d | flow blend | 240 | 0 | n/a | n/a |
| Haynesville | 180d | current app | 240 | 240 | 20.4 | 1.3 |
| Haynesville | 180d | modified Arps | 240 | 240 | 101.8 | 101.8 |
| Haynesville | 180d | Duong | 240 | 240 | 32.4 | 5.0 |
| Haynesville | 180d | SEPD | 240 | 240 | 127.5 | 127.5 |
| Haynesville | 180d | flow regime | 240 | 0 | n/a | n/a |
| Haynesville | 180d | flow blend | 240 | 0 | n/a | n/a |

### Water

**36-month cum.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Middle Bakken | 30d | current app | 120 | 120 | 34.0 | -7.1 |
| Middle Bakken | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | current app | 120 | 120 | 32.4 | -21.2 |
| Middle Bakken | 60d | modified Arps | 120 | 112 | 45.1 | -22.0 |
| Middle Bakken | 60d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 90d | current app | 120 | 120 | 26.5 | -12.4 |
| Middle Bakken | 90d | modified Arps | 120 | 115 | 42.5 | -18.1 |
| Middle Bakken | 90d | Duong | 120 | 108 | 39.1 | -14.9 |
| Middle Bakken | 90d | SEPD | 120 | 108 | 51.9 | -30.5 |
| Middle Bakken | 180d | current app | 120 | 120 | 20.3 | 0.1 |
| Middle Bakken | 180d | modified Arps | 120 | 120 | 24.1 | -2.9 |
| Middle Bakken | 180d | Duong | 120 | 120 | 23.1 | 11.6 |
| Middle Bakken | 180d | SEPD | 120 | 120 | 32.7 | -1.6 |
| Three Forks | 30d | current app | 120 | 120 | 31.6 | -2.6 |
| Three Forks | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 60d | current app | 120 | 120 | 27.1 | -0.8 |
| Three Forks | 60d | modified Arps | 120 | 113 | 65.1 | 3.1 |
| Three Forks | 60d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 90d | current app | 120 | 120 | 25.8 | -10.0 |
| Three Forks | 90d | modified Arps | 120 | 116 | 49.6 | 5.9 |
| Three Forks | 90d | Duong | 120 | 109 | 40.7 | 1.7 |
| Three Forks | 90d | SEPD | 120 | 109 | 57.5 | 18.2 |
| Three Forks | 180d | current app | 120 | 120 | 19.6 | -10.8 |
| Three Forks | 180d | modified Arps | 120 | 120 | 35.1 | -3.8 |
| Three Forks | 180d | Duong | 120 | 119 | 24.2 | 9.0 |
| Three Forks | 180d | SEPD | 120 | 119 | 36.8 | -8.6 |
| DJ Basin | 30d | current app | 120 | 120 | 40.6 | -10.0 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | current app | 120 | 120 | 44.8 | -26.7 |
| DJ Basin | 60d | modified Arps | 120 | 110 | 63.5 | 42.3 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 90d | current app | 120 | 120 | 34.5 | -6.9 |
| DJ Basin | 90d | modified Arps | 120 | 119 | 38.7 | 29.2 |
| DJ Basin | 90d | Duong | 120 | 103 | 54.6 | 49.4 |
| DJ Basin | 90d | SEPD | 120 | 103 | 31.7 | 5.7 |
| DJ Basin | 180d | current app | 120 | 120 | 27.1 | -14.3 |
| DJ Basin | 180d | modified Arps | 120 | 120 | 28.6 | 9.9 |
| DJ Basin | 180d | Duong | 120 | 118 | 38.7 | 28.9 |
| DJ Basin | 180d | SEPD | 120 | 118 | 24.8 | -6.0 |

**late-life EUR.** Median absolute percent error and signed-median bias.

| Play | Fit window | Model | Wells | Scored | Median abs % | Bias % |
| --- | --- | --- | --- | --- | --- | --- |
| Middle Bakken | 30d | current app | 120 | 120 | 39.3 | -16.0 |
| Middle Bakken | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 30d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | current app | 120 | 120 | 47.4 | -19.2 |
| Middle Bakken | 60d | modified Arps | 120 | 112 | 84.5 | -69.7 |
| Middle Bakken | 60d | Duong | 120 | 0 | n/a | n/a |
| Middle Bakken | 60d | SEPD | 120 | 0 | n/a | n/a |
| Middle Bakken | 90d | current app | 120 | 120 | 39.6 | -9.5 |
| Middle Bakken | 90d | modified Arps | 120 | 115 | 79.5 | -68.3 |
| Middle Bakken | 90d | Duong | 120 | 108 | 81.1 | -63.7 |
| Middle Bakken | 90d | SEPD | 120 | 108 | 82.7 | -72.3 |
| Middle Bakken | 180d | current app | 120 | 120 | 29.4 | -2.2 |
| Middle Bakken | 180d | modified Arps | 120 | 120 | 70.5 | -55.5 |
| Middle Bakken | 180d | Duong | 120 | 120 | 69.0 | -43.0 |
| Middle Bakken | 180d | SEPD | 120 | 120 | 75.6 | -59.7 |
| Three Forks | 30d | current app | 120 | 120 | 35.7 | -6.1 |
| Three Forks | 30d | modified Arps | 120 | 0 | n/a | n/a |
| Three Forks | 30d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 30d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 60d | current app | 120 | 120 | 42.0 | -0.2 |
| Three Forks | 60d | modified Arps | 120 | 113 | 87.7 | -26.5 |
| Three Forks | 60d | Duong | 120 | 0 | n/a | n/a |
| Three Forks | 60d | SEPD | 120 | 0 | n/a | n/a |
| Three Forks | 90d | current app | 120 | 120 | 34.4 | -16.2 |
| Three Forks | 90d | modified Arps | 120 | 116 | 80.8 | -46.5 |
| Three Forks | 90d | Duong | 120 | 109 | 77.3 | -46.7 |
| Three Forks | 90d | SEPD | 120 | 109 | 87.8 | -29.4 |
| Three Forks | 180d | current app | 120 | 120 | 31.0 | -8.7 |
| Three Forks | 180d | modified Arps | 120 | 120 | 69.5 | -50.9 |
| Three Forks | 180d | Duong | 120 | 119 | 67.0 | -29.2 |
| Three Forks | 180d | SEPD | 120 | 119 | 77.3 | -52.7 |
| DJ Basin | 30d | current app | 120 | 112 | 33.9 | -17.9 |
| DJ Basin | 30d | modified Arps | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 30d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | current app | 120 | 112 | 51.7 | -30.6 |
| DJ Basin | 60d | modified Arps | 120 | 102 | 78.1 | -36.8 |
| DJ Basin | 60d | Duong | 120 | 0 | n/a | n/a |
| DJ Basin | 60d | SEPD | 120 | 0 | n/a | n/a |
| DJ Basin | 90d | current app | 120 | 112 | 43.0 | -1.6 |
| DJ Basin | 90d | modified Arps | 120 | 111 | 61.2 | -38.1 |
| DJ Basin | 90d | Duong | 120 | 96 | 66.0 | -33.5 |
| DJ Basin | 90d | SEPD | 120 | 96 | 61.1 | -46.8 |
| DJ Basin | 180d | current app | 120 | 112 | 33.5 | -11.4 |
| DJ Basin | 180d | modified Arps | 120 | 112 | 57.5 | -44.4 |
| DJ Basin | 180d | Duong | 120 | 110 | 71.3 | -41.7 |
| DJ Basin | 180d | SEPD | 120 | 110 | 61.8 | -47.9 |

A GOR variant, the oil forecast times gas/oil over the fit window, was scored on the same wells. It beat the direct gas fit on 7 of 56 36-month and late-life cells, which is not a win, so it is not in the app or the scoreboard.
## SCOOP/STACK

Oklahoma reports oil and gas by PUN, a lease number, not by well. A PUN is kept only when the Oklahoma Corporation Commission completion file lists exactly one API on it. There is no allocation of a multi-well PUN. That is the same rule Texas uses for a single-well lease.

Wells are horizontal (`Drill_Type` contains `HORIZONTAL HOLE`) in Blaine, Canadian, Carter, Custer, Dewey, Garvin, Grady, Kingfisher, McClain, and Stephens. Every named formation on the completion is Woodford or Meramec. A bare Mississippian name is not treated as Meramec. Sycamore, Springer, and Hunton are out, including a Woodford commingle. OCC files most STACK laterals as Mississippian, so this cell is Woodford plus the wells OCC actually named Meramec: 239 Woodford and 1 Meramec.

Monthly volumes are the Oklahoma Tax Commission public report `PUN Filing History` (OkTAP, no login). Product 1 is oil, barrels. Product 5 is gas, Mcf. Reclaimed oil and natural-gas liquids are not used. The export repeats each filing once with the producer and purchaser names blank and once with the names filled. Named rows are kept. A filing with no named twin is kept from the blank row. Purchaser lines in the same month are summed, and so are amendment reversals. The Tax Commission file has no days-on column, so the rate uses the calendar length of the month.

A 14-digit PUN is kept when it starts with the well's county code. A 13-digit value gains a leading zero when that makes the county match. A 9-digit value (county plus sequence) gains the suffix `0-0000`, which is the suffix on the complete PUNs in the same completion file. Anything else is dropped.

The oil gates are the ones already used for a new play: no negative month, no gap, at least 8,000 bbl in the first six months, no month over 450,000 bbl, a late-life EUR reference, and at least 36 months. First oil is 2012 through 2017. Of 981 single-well candidates, 393 passed. Within each first-oil year the counties are taken in name order, lowest API first, one well at a time, up to 40 wells. The longest remaining histories then fill to 240, and the Meramec well is kept. Dewey and Custer had horizontal Woodford wells in the completion file and none of them passed the oil gates. 230 of the 240 wells have at least 108 months. The shortest has 37.

Files, hashes, and the pull date are `occ` in `backtest/data/source.json`.

* Completions: https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/completions-wells-formations-base.xlsx
* Completions dictionary: https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/completions-wells-formations-data-dictionary.xlsx
* OCC data page: https://oklahoma.gov/occ/divisions/oil-gas/oil-gas-data.html
* OTC gross production: https://oklahoma.gov/tax/businesses/gross-production.html
* Public PUN search: https://oktap.tax.ok.gov/OkTAP/web?link=PUBLICPUNLKP
* Completions SHA-256: `be5371c1b771f43741bd831787267374612815dd462f644f3c0d0edb65c98c79`

The curve is the default modified-Duong prior: m = 1.35, a shrunk toward 4 with strength 8, one-rate b = 1.2 and first-year effective decline 0.70. There is no tail scale and no county factor. The score does not search a replacement curve. From 60 days on, oil holds a scale through day 365 and gives that volume back by day 730, so months 24 and 36 and late-life EUR stay on the unscaled curve. On the training wells the scale has to cut 12-month median absolute error by more than 0.5 points, keep later horizons within 0.5 points, and not make the 108-month wells worse on any horizon. The scale whose 12-month signed bias is closest to zero wins. The five folds choose 1.25, 1.25, 1.30, 1.30, and 1.30 at 60 days, 1.20, 1.15, 1.20, 1.20, and 1.15 at 90 days, and 1.25, 1.20, 1.20, 1.25, and 1.25 at 180 days. The same rule on every well chooses 1.25, 1.15, and 1.25, and those are the shipped scales. Held-out 12-month oil moves from 28.49% to 25.76% at 60 days (bias −25.49 to −12.17), from 18.11% to 17.32% at 90 days (bias −15.16 to −3.20), and from 10.24% to 8.42% at 180 days (bias −9.07 to +0.20). Oil late-life EUR is the 36-month forecast times this play's own ratio of reference EUR to actual 36-month oil, times a first-production year factor. The play is its own group, so the ratio is the training-fold median and every fold chooses k = 0. The year factor is that year's median ratio divided by the play median, shrunk toward 1 by n/(n+k). Fold 0 chooses k = 8, folds 1 and 2 choose k = 16, fold 4 chooses k = 4, and fold 3 stays at 1. The full-sample ratio in `src/play_priors.json` is 1.404, and the full-sample year factors use k = 8. Months 12, 24, and 36 stay the curve integral. Oil scores all 240 wells at 12, 24, and 36 months and on late-life EUR. Modified Arps cannot fit a 30-day window, and it skips 3 wells at 60 days and 1 well at 90 and 180 days. Gas is not on this ratio.

On oil, modified Arps does not win a cell. Where Arps has a score, the app is ahead, and Arps runs high: 60-day 36-month oil is 30.1% against 103.1%, and 180-day 36-month oil is 16.1% against 35.6%. 180-day bias is −4.7% at 36 months and −4.1% on late-life EUR. Duong, which is only scored from 90 days, is behind the app at 180 days on 12-month oil (8.7% vs 8.4%). The app is ahead of Duong on late-life EUR at 90 days (26.3% vs 68.5%) and at 180 days (23.9% vs 54.2%).

On the 230 wells with at least 108 months, 24- and 36-month oil are the same forecasts as before the first-year scale. Late-life EUR also carries the year factor. 12-month median absolute error on that subset moves from 28.6% to 25.9% at 60 days, from 18.2% to 17.3% at 90 days, and from 10.3% to 8.4% at 180 days. Late-life EUR median absolute error on that subset is 68.4% at 30 days, 33.5% at 60 days, 26.1% at 90 days, and 23.9% at 180 days (bias −46.7%, −26.7%, −15.1%, and −4.9%).

Gas is the same prior on the 191 wells whose netted gas stays non-negative. Forty-nine wells have a negative gas month after the reversals are summed, and they are not in the gas score: 3501724312, 3501724483, 3501724504, 3501724506, 3501724510, 3501724517, 3501724519, 3501724520, 3501724521, 3501724544, 3501724545, 3501724556, 3501724571, 3501724572, 3501724585, 3501724586, 3501724587, 3501724588, 3501724589, 3501724702, 3501925637, 3501925649, 3501925661, 3501925662, 3501925667, 3501925669, 3501925748, 3501925789, 3501925866, 3501925867, 3501925868, 3501925869, 3501925872, 3501925882, 3501925883, 3501925910, 3501925954, 3501926006, 3501926048, 3501926050, 3501926070, 3501926131, 3501926132, 3501926133, 3501926180, 3501926182, 3501926184, 3501926188, 3505123641. One of the 191 has no late-life gas reference, so gas EUR scores 190. Modified Arps wins the 60-day and 90-day gas cells at 12, 24, and 36 months, and the 180-day cells at 12 and 24 months. The app is ahead of Arps on 180-day 36-month gas (31.8% vs 33.3%) and on late-life gas EUR at 60, 90, and 180 days. The default prior has no gas tail scale, so those losses are a low forecast against an Arps fit that is closer to flat.

### Oil against modified Arps

| Fit window | Horizon | App abs % | App bias % | Arps abs % | Arps bias % | Arps wins |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 12-month | 64.0 | -51.5 | n/a | n/a |  |
| 30d | 24-month | 69.9 | -46.7 | n/a | n/a |  |
| 30d | 36-month | 69.7 | -43.8 | n/a | n/a |  |
| 30d | EUR | 70.3 | -45.0 | n/a | n/a |  |
| 60d | 12-month | 25.8 | -12.2 | 32.8 | 24.0 |  |
| 60d | 24-month | 31.1 | -26.5 | 69.2 | 66.9 |  |
| 60d | 36-month | 30.1 | -24.6 | 103.1 | 103.1 |  |
| 60d | EUR | 34.3 | -26.2 | 305.3 | 305.3 |  |
| 90d | 12-month | 17.3 | -3.2 | 34.1 | 29.9 |  |
| 90d | 24-month | 19.9 | -11.6 | 72.6 | 70.9 |  |
| 90d | 36-month | 21.2 | -9.7 | 108.0 | 108.0 |  |
| 90d | EUR | 26.3 | -13.3 | 257.4 | 257.4 |  |
| 180d | 12-month | 8.4 | 0.2 | 12.4 | 10.6 |  |
| 180d | 24-month | 14.5 | -6.2 | 27.0 | 23.3 |  |
| 180d | 36-month | 16.1 | -4.7 | 35.6 | 29.1 |  |
| 180d | EUR | 23.9 | -4.1 | 80.0 | -21.1 |  |

### Gas against modified Arps

| Fit window | Horizon | App abs % | App bias % | Arps abs % | Arps bias % | Arps wins |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 12-month | 66.2 | -64.0 | n/a | n/a |  |
| 30d | 24-month | 70.7 | -64.8 | n/a | n/a |  |
| 30d | 36-month | 70.3 | -66.2 | n/a | n/a |  |
| 30d | EUR | 74.7 | -66.3 | n/a | n/a |  |
| 60d | 12-month | 43.4 | -41.0 | 27.5 | -9.6 | yes |
| 60d | 24-month | 54.7 | -52.4 | 35.4 | -3.9 | yes |
| 60d | 36-month | 59.0 | -57.9 | 40.4 | 3.7 | yes |
| 60d | EUR | 75.6 | -74.9 | 94.6 | 92.0 |  |
| 90d | 12-month | 31.4 | -31.3 | 24.0 | 0.3 | yes |
| 90d | 24-month | 41.5 | -41.5 | 33.6 | 5.6 | yes |
| 90d | 36-month | 46.2 | -46.2 | 41.3 | 11.4 | yes |
| 90d | EUR | 67.8 | -67.8 | 94.5 | 82.7 |  |
| 180d | 12-month | 19.1 | -17.6 | 11.7 | 3.5 | yes |
| 180d | 24-month | 28.4 | -27.2 | 23.6 | 8.0 | yes |
| 180d | 36-month | 31.8 | -31.8 | 33.3 | 12.9 |  |
| 180d | EUR | 58.8 | -57.9 | 78.8 | 51.6 |  |

## Haynesville

East Texas Haynesville gas is in the same free RRC Production Data Query dump the oil caches use. Louisiana SONRIS is not in this sample. A gas lease is kept only when `OG_WELL_COMPLETION` lists one API and the horizontal-permit file (`daf318`) validates that API, on that same lease, as a gas well in a Haynesville or Bossier shale field. Every completion API on the lease is counted, including a well outside the fairway, so a lease with one fairway well and one other well is not kept. There is no allocation. Bossier sand is out. A field name that also cites Cotton Valley, Travis Peak, or Pettit is out.

The fairway counties are Harrison, Panola, Shelby, San Augustine, and Nacogdoches, plus Angelina, Cass, Cherokee, Gregg, Marion, Rusk, Sabine, Smith, and Upshur. The permit file put every matching gas horizontal in RRC district 06. Of 2,589 permits, 2,269 are single-well leases. The gas column is `LEASE_GAS_PROD_VOL` (Mcf). Condensate is `LEASE_COND_PROD_VOL`. The lease-cycle table has no water column, and it has no days-on count, so the rate is monthly gas divided by the calendar length.

The gates match the other plays, with one gas-specific month cap. No negative month, no gap, at least 8,000 Mcf in the first six months, a late-life EUR reference, and at least 36 months. The oil month cap of 450,000 would be about 15 MMcf/d and would drop ordinary Haynesville peaks, so the gas cap is 3,000,000 Mcf, about 100 MMcf/d. No qualified well hit it. First gas is 2008 through 2017, which is the vintage that still has 108 months on this dump. Up to 20 wells per year by API, then the longest histories, until 240. 2008 had only 10 qualified wells, so the longest-history fill added 50 more 2009 wells. 893 leases passed. 227 of the 240 have at least 108 months. The shortest has 45. All 240 sampled leases are `CARTHAGE (HAYNESVILLE SHALE)`. Carthage North Bossier Shale is in the permit file and did not enter this 240. Sample counties: Harrison 111, Panola 80, Nacogdoches 28, San Augustine 8, Angelina 8, Shelby 3, Rusk 2.

Condensate is reported and is not a second board. The first-six-month median is 0 bbl. One well clears the 8,000 bbl gate the oil plays use.

Files and hashes are `haynesville` in `backtest/data/source.json`. The dump SHA-256 matches the oil cache: `08c4e2e2b5a3db94890b58714c7cf77ee21d61d3af6365a146d769996e7a2395`.

* Dump: https://mft.rrc.texas.gov/link/1f5ddb8d-329a-4459-b7f8-177b4f5ee60d
* Layout: https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf
* Permits: https://mft.rrc.texas.gov/link/c725637f-6748-47b9-ad74-e0396879d88b

The curve is the default modified Duong prior: m = 1.35, a shrunk toward 4 with strength 8, one-rate b = 1.2 and first-year effective decline 0.70. A 60-day window stays on that Duong curve. Wells with first production in 2016 or later take a tail factor on that window only, chosen on the other wells of the fold. A factor that raises any training horizon's median absolute error, or grows absolute bias at 12, 24, or 36 months, is dropped. The smallest 12-month absolute bias wins. The five folds choose 2.75, 2.70, 2.75, 2.70, and 2.45. The same rule on every well chooses 2.75, the factor in `src/play_priors_gas.json`. The flow-regime rows do not score, so no blend weight is applied. There is no EUR ratio. Late-life EUR is the curve integral to 50 Mcf/d. Folds are the usual 5-fold by well, SHA-256, seed 4860, 48 wells each. Gas scores all 240 wells at 12, 24, and 36 months and on late-life EUR. Modified Arps is not scored at 30 days and skips 3 wells at 60 days. Duong and SEPD need three rates, so they start at 90 days and skip 2 wells there.

Modified Arps beats the app at 60 days and 12 months: 25.8% against 27.4%, bias +13.4 against −21.4. That is the only scored cell where Arps has the lower median absolute error. The app is ahead on 60-day 24-month (30.2% against 50.9%), 36-month (29.5% against 81.0%), and late-life EUR (32.2% against 401.5%), and on every 90-day and 180-day horizon. 36-month gas is 53.9% at 30 days, 29.5% at 60 days against Arps 81.0%, 22.3% at 90 days against Arps 85.8%, and 10.1% at 180 days against Arps 38.8%. The app's bias on those 36-month cells is −37.6, −21.6, −19.2, and −7.3. Arps runs high. Duong beats the app at 12 months once it is scored: 14.8% against 20.2% at 90 days, and 5.7% against 9.5% at 180 days. The app is ahead of Duong at 24 months, 36 months, and late-life EUR on both of those windows.

On the 227 wells with at least 108 months, Arps still wins 60-day 12-month gas, 25.8% against 27.3%. 180-day 36-month gas on that subset is 9.4% against Arps 39.5%, and late-life EUR is 20.1% against Arps 96.0%.

### Gas against modified Arps

| Fit window | Horizon | App abs % | App bias % | Arps abs % | Arps bias % | Arps wins |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 12-month | 50.7 | -44.3 | n/a | n/a |  |
| 30d | 24-month | 52.2 | -41.4 | n/a | n/a |  |
| 30d | 36-month | 53.9 | -37.6 | n/a | n/a |  |
| 30d | EUR | 57.9 | -0.9 | n/a | n/a |  |
| 60d | 12-month | 30.3 | -30.2 | 25.8 | 13.1 | yes |
| 60d | 24-month | 33.5 | -33.0 | 50.7 | 47.2 |  |
| 60d | 36-month | 34.2 | -33.1 | 80.9 | 80.7 |  |
| 60d | EUR | 34.2 | -30.8 | 396.3 | 396.3 |  |
| 90d | 12-month | 20.2 | -20.0 | 20.6 | 15.7 |  |
| 90d | 24-month | 22.6 | -21.2 | 54.7 | 52.4 |  |
| 90d | 36-month | 22.3 | -19.2 | 85.8 | 85.0 |  |
| 90d | EUR | 25.3 | -15.8 | 421.4 | 421.4 |  |
| 180d | 12-month | 9.5 | -9.4 | 9.6 | 7.1 |  |
| 180d | 24-month | 9.5 | -8.5 | 27.3 | 19.7 |  |
| 180d | 36-month | 10.1 | -7.3 | 38.8 | 31.2 |  |
| 180d | EUR | 20.4 | 1.3 | 101.8 | 101.8 |  |
