# Backtest scoreboard

Regenerate this file and `backtest/results/scoreboard.csv` from the cached wells with:

```bash
python -m backtest.run_scoreboard
```

Rebuild the cache from the Texas Railroad Commission public files with:

```bash
python -m backtest.fetch_public
```

The fetch downloads the PDQ dump and the horizontal-permit file into `$BACKTEST_RAW` (default `/tmp/rrc`). Those archives are not committed. The scoreboard command reads only `backtest/data/`.

## Sample

wolfcamp 72, bone_spring 40 single-well oil leases. Sample rule: at least 108 continuous months from first oil, first production year 2012-2017, up to 12 wells per year by API, then the longest remaining histories until each play has 40 wells or the pool runs out.

| Play | Wells |
| --- | --- |
| Wolfcamp | 72 |
| Bone Spring | 40 |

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

North Dakota NDIC / DMR Bakken production is not in this cache. The free public series is one monthly workbook at a time ([monthly production report index](https://www.dmr.nd.gov/oilgas/mprindex.asp)), not a single well-history file. A Bakken set is the next play to add, not part of this scoreboard.

## Hindcast

Months are counted from the first month with oil greater than zero. Nominal day windows use the nearest month count, because the source is monthly:

| Nominal window | Months fit | Why |
| --- | --- | --- |
| 30 days | 1 | one calendar month is the closest bin RRC reports |
| 60 days | 2 | two calendar months |
| 90 days | 3 | three calendar months |
| 180 days | 6 | six calendar months |

Each producing month is placed at its calendar midpoint, in days since the start of the first producing month. Shut-in months (oil = 0) stay on that calendar so later midpoints keep the gap, and they are left out of the rate fit. Actual cumulative oil is the sum of reported monthly oil, including zeros.

Targets are actual cumulative oil at 12, 24, and 36 months, and a late-life EUR reference. The reference is cumulative oil through the last reported month plus the remaining oil from an exponential decline fit to the last 24 months (at least 12 of them producing). The exponential stops at 50 bbl/d or 40 years. If the fitted tail is flatter than a 6% effective annual decline, or is still rising, the tail is replaced by that 6% floor. Across 112 wells the median share of the late-life EUR reference already produced is 100.0% (P10 100.0%, P90 100.0%). 91.1% of the wells are already at or below 50 bbl/d, so for those wells the reference is the measured cumulative and the tail adds nothing. The 6% tail floor was applied on 33.0% of wells. This reference is not measured ultimate recovery. On a shale well that is still in transient flow, the floor cuts the tail and the exponential ignores a hyperbolic b, so the reference can sit below a real EUR.

## Models

* **current app** — `EURPredictor.predict` in `src/eur_predictor.py`. Modified hyperbolic fit of qi, di, and b, with b in [0.01, 1.2]. The rate switches to exponential once instantaneous nominal decline reaches a 6% effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Fewer than 2 positive rates do not identify that curve. The app then scales a fixed type curve through the observed rate and labels it as a prior: b = 1.2, first-year effective decline = 70%, then the same terminal decline. The prior was not adjusted to this sample. The 12-, 24-, and 36-month forecasts are the integral of the rate, in barrels, through the last day of the target month, using `numpy.trapezoid` on days 1..T. Those horizons do not stop at the economic limit. The app EUR is that integral out to 10949 days or until the rate falls below 50 bbl/d, whichever comes first. MBO is the barrel total divided by 1,000.
* **modified Arps** — hyperbolic with b limited to [0.01, 1.2], then exponential once instantaneous nominal decline reaches a 6% effective annual minimum (`Dmin = -ln(1 - 0.06) / 365` per day). Integral stops at 50 bbl/d or 10949 days. This is the modified hyperbolic PHDwin and ARIES expose. It does not use the app's one-point prior, so a window with one positive rate is unscored.
* **Duong** — `q(t) = q1 * t^(-m) * exp( a/(1-m) * (t^(1-m) - 1) )`, with m in (1.001, 1.70] and a in (0, 10]. Needs at least three positive rates.
* **SEPD** — stretched exponential `q(t) = qi * exp(-(t/tau)^n)`, with n in [0.05, 1]. Needs at least three positive rates.

Percent error is `(forecast - actual) / actual * 100`. Positive means the forecast is high. Median percent error in the tables is the median of the absolute percent errors. Bias is the median of the signed percent errors. P10 and P90 are the 10th and 90th percentiles of the signed errors. A well counts as scored only when that model returned a finite forecast and the actual is positive. `Wells` is every cached well in the play. `Scored` is the subset with a forecast.

## Headline: 36-month cumulative oil

Current app against modified Arps. Median absolute percent error, signed P10 and P90, and signed-median bias.

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 40 | 40 | 55.8 | -88.4 | 72.5 | -32.4 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 40 | 40 | 63.6 | -86.3 | 139.0 | 6.2 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 40 | 37 | 57.8 | -82.1 | 140.5 | 7.0 |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 40 | 40 | 65.7 | -79.9 | 129.8 | 3.4 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 40 | 39 | 65.7 | -68.4 | 130.8 | 3.7 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 40 | 40 | 29.1 | -45.5 | 85.8 | 1.3 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 40 | 40 | 29.1 | -45.5 | 85.8 | 1.3 |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 72 | 72 | 58.4 | -88.9 | 54.8 | -48.4 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 72 | 72 | 79.7 | -54.5 | 208.9 | 55.3 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 72 | 64 | 83.3 | -27.3 | 213.8 | 80.9 |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 72 | 72 | 70.5 | -52.4 | 190.7 | 56.6 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 72 | 67 | 70.8 | -46.7 | 195.3 | 67.3 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 72 | 72 | 47.9 | -38.9 | 124.5 | 33.2 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 72 | 72 | 47.9 | -38.9 | 124.5 | 33.2 |

## Full scoreboard

### Wolfcamp

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wolfcamp | 30d (1 mo) | 12-month cum | current app | 72 | 72 | 60.5 | -89.6 | 40.6 | -53.0 |
| wolfcamp | 30d (1 mo) | 12-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 12-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | current app | 72 | 72 | 58.8 | -88.8 | 48.4 | -48.7 |
| wolfcamp | 30d (1 mo) | 24-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 24-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | current app | 72 | 72 | 58.4 | -88.9 | 54.8 | -48.4 |
| wolfcamp | 30d (1 mo) | 36-month cum | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | 36-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | current app | 72 | 72 | 81.9 | -100.0 | 37.8 | -79.4 |
| wolfcamp | 30d (1 mo) | late-life EUR | modified Arps | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 30d (1 mo) | late-life EUR | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | current app | 72 | 72 | 42.6 | -65.5 | 91.7 | 10.4 |
| wolfcamp | 60d (2 mo) | 12-month cum | modified Arps | 72 | 64 | 32.0 | -51.5 | 89.2 | 19.0 |
| wolfcamp | 60d (2 mo) | 12-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 12-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | current app | 72 | 72 | 58.5 | -58.9 | 161.1 | 35.0 |
| wolfcamp | 60d (2 mo) | 24-month cum | modified Arps | 72 | 64 | 59.5 | -36.9 | 164.7 | 51.0 |
| wolfcamp | 60d (2 mo) | 24-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 24-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | current app | 72 | 72 | 79.7 | -54.5 | 208.9 | 55.3 |
| wolfcamp | 60d (2 mo) | 36-month cum | modified Arps | 72 | 64 | 83.3 | -27.3 | 213.8 | 80.9 |
| wolfcamp | 60d (2 mo) | 36-month cum | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | 36-month cum | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | current app | 72 | 72 | 284.9 | -88.2 | 814.9 | 284.9 |
| wolfcamp | 60d (2 mo) | late-life EUR | modified Arps | 72 | 64 | 325.8 | -81.8 | 818.8 | 325.8 |
| wolfcamp | 60d (2 mo) | late-life EUR | Duong | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 60d (2 mo) | late-life EUR | SEPD | 72 | 0 | n/a | n/a | n/a | n/a |
| wolfcamp | 90d (3 mo) | 12-month cum | current app | 72 | 72 | 33.0 | -41.8 | 69.3 | 19.9 |
| wolfcamp | 90d (3 mo) | 12-month cum | modified Arps | 72 | 67 | 32.8 | -29.0 | 65.2 | 24.9 |
| wolfcamp | 90d (3 mo) | 12-month cum | Duong | 72 | 63 | 31.3 | -26.2 | 121.9 | 17.9 |
| wolfcamp | 90d (3 mo) | 12-month cum | SEPD | 72 | 63 | 33.0 | -29.4 | 73.0 | 25.5 |
| wolfcamp | 90d (3 mo) | 24-month cum | current app | 72 | 72 | 56.1 | -46.8 | 140.0 | 38.5 |
| wolfcamp | 90d (3 mo) | 24-month cum | modified Arps | 72 | 67 | 56.3 | -44.9 | 143.4 | 44.5 |
| wolfcamp | 90d (3 mo) | 24-month cum | Duong | 72 | 63 | 41.1 | -35.4 | 201.6 | 15.2 |
| wolfcamp | 90d (3 mo) | 24-month cum | SEPD | 72 | 63 | 56.8 | -40.8 | 152.0 | 52.0 |
| wolfcamp | 90d (3 mo) | 36-month cum | current app | 72 | 72 | 70.5 | -52.4 | 190.7 | 56.6 |
| wolfcamp | 90d (3 mo) | 36-month cum | modified Arps | 72 | 67 | 70.8 | -46.7 | 195.3 | 67.3 |
| wolfcamp | 90d (3 mo) | 36-month cum | Duong | 72 | 63 | 51.6 | -44.8 | 226.0 | 11.6 |
| wolfcamp | 90d (3 mo) | 36-month cum | SEPD | 72 | 63 | 79.9 | -43.6 | 212.8 | 76.4 |
| wolfcamp | 90d (3 mo) | late-life EUR | current app | 72 | 72 | 262.8 | -86.8 | 763.7 | 262.8 |
| wolfcamp | 90d (3 mo) | late-life EUR | modified Arps | 72 | 67 | 284.5 | -80.0 | 775.5 | 284.5 |
| wolfcamp | 90d (3 mo) | late-life EUR | Duong | 72 | 63 | 75.8 | -81.3 | 1167.1 | -25.3 |
| wolfcamp | 90d (3 mo) | late-life EUR | SEPD | 72 | 63 | 687.5 | -77.0 | 1520.4 | 687.5 |
| wolfcamp | 180d (6 mo) | 12-month cum | current app | 72 | 72 | 15.1 | -12.2 | 32.8 | 12.6 |
| wolfcamp | 180d (6 mo) | 12-month cum | modified Arps | 72 | 72 | 15.1 | -12.2 | 32.8 | 12.6 |
| wolfcamp | 180d (6 mo) | 12-month cum | Duong | 72 | 71 | 12.2 | -9.9 | 36.6 | 7.3 |
| wolfcamp | 180d (6 mo) | 12-month cum | SEPD | 72 | 71 | 16.1 | -13.2 | 34.9 | 12.8 |
| wolfcamp | 180d (6 mo) | 24-month cum | current app | 72 | 72 | 35.8 | -28.7 | 81.2 | 23.2 |
| wolfcamp | 180d (6 mo) | 24-month cum | modified Arps | 72 | 72 | 35.8 | -28.7 | 81.2 | 23.2 |
| wolfcamp | 180d (6 mo) | 24-month cum | Duong | 72 | 71 | 18.4 | -25.6 | 74.8 | 5.8 |
| wolfcamp | 180d (6 mo) | 24-month cum | SEPD | 72 | 71 | 38.4 | -27.1 | 81.1 | 30.8 |
| wolfcamp | 180d (6 mo) | 36-month cum | current app | 72 | 72 | 47.9 | -38.9 | 124.5 | 33.2 |
| wolfcamp | 180d (6 mo) | 36-month cum | modified Arps | 72 | 72 | 47.9 | -38.9 | 124.5 | 33.2 |
| wolfcamp | 180d (6 mo) | 36-month cum | Duong | 72 | 71 | 25.6 | -33.0 | 120.8 | -0.4 |
| wolfcamp | 180d (6 mo) | 36-month cum | SEPD | 72 | 71 | 56.3 | -37.5 | 128.2 | 37.5 |
| wolfcamp | 180d (6 mo) | late-life EUR | current app | 72 | 72 | 86.9 | -77.8 | 561.0 | 73.0 |
| wolfcamp | 180d (6 mo) | late-life EUR | modified Arps | 72 | 72 | 86.9 | -77.8 | 561.0 | 73.0 |
| wolfcamp | 180d (6 mo) | late-life EUR | Duong | 72 | 71 | 61.8 | -77.8 | 795.8 | -38.9 |
| wolfcamp | 180d (6 mo) | late-life EUR | SEPD | 72 | 71 | 276.2 | -78.2 | 1152.9 | 276.2 |

### Bone Spring

| Play | Fit window | Target | Model | Wells | Scored | Median abs % | P10 % | P90 % | Bias % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bone_spring | 30d (1 mo) | 12-month cum | current app | 40 | 40 | 46.2 | -87.3 | 69.2 | -27.2 |
| bone_spring | 30d (1 mo) | 12-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 12-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | current app | 40 | 40 | 51.8 | -88.3 | 68.8 | -29.3 |
| bone_spring | 30d (1 mo) | 24-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 24-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | current app | 40 | 40 | 55.8 | -88.4 | 72.5 | -32.4 |
| bone_spring | 30d (1 mo) | 36-month cum | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | 36-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | current app | 40 | 40 | 86.1 | -100.0 | 30.6 | -85.7 |
| bone_spring | 30d (1 mo) | late-life EUR | modified Arps | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 30d (1 mo) | late-life EUR | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | current app | 40 | 40 | 28.1 | -70.4 | 55.8 | -6.6 |
| bone_spring | 60d (2 mo) | 12-month cum | modified Arps | 40 | 37 | 27.7 | -58.8 | 57.5 | 0.6 |
| bone_spring | 60d (2 mo) | 12-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 12-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | current app | 40 | 40 | 54.4 | -82.5 | 99.8 | 2.7 |
| bone_spring | 60d (2 mo) | 24-month cum | modified Arps | 40 | 37 | 50.7 | -72.5 | 104.0 | 8.4 |
| bone_spring | 60d (2 mo) | 24-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 24-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | current app | 40 | 40 | 63.6 | -86.3 | 139.0 | 6.2 |
| bone_spring | 60d (2 mo) | 36-month cum | modified Arps | 40 | 37 | 57.8 | -82.1 | 140.5 | 7.0 |
| bone_spring | 60d (2 mo) | 36-month cum | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | 36-month cum | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | current app | 40 | 40 | 97.5 | -99.8 | 568.6 | -60.1 |
| bone_spring | 60d (2 mo) | late-life EUR | modified Arps | 40 | 37 | 96.1 | -99.3 | 585.7 | -51.7 |
| bone_spring | 60d (2 mo) | late-life EUR | Duong | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 60d (2 mo) | late-life EUR | SEPD | 40 | 0 | n/a | n/a | n/a | n/a |
| bone_spring | 90d (3 mo) | 12-month cum | current app | 40 | 40 | 31.3 | -65.8 | 49.1 | 2.0 |
| bone_spring | 90d (3 mo) | 12-month cum | modified Arps | 40 | 39 | 30.3 | -63.0 | 50.6 | 4.2 |
| bone_spring | 90d (3 mo) | 12-month cum | Duong | 40 | 36 | 30.9 | -38.1 | 121.0 | 15.1 |
| bone_spring | 90d (3 mo) | 12-month cum | SEPD | 40 | 36 | 24.4 | -45.7 | 53.4 | 9.9 |
| bone_spring | 90d (3 mo) | 24-month cum | current app | 40 | 40 | 58.1 | -75.6 | 97.7 | 0.3 |
| bone_spring | 90d (3 mo) | 24-month cum | modified Arps | 40 | 39 | 58.0 | -66.8 | 98.9 | 0.9 |
| bone_spring | 90d (3 mo) | 24-month cum | Duong | 40 | 36 | 49.3 | -49.7 | 209.7 | 16.6 |
| bone_spring | 90d (3 mo) | 24-month cum | SEPD | 40 | 36 | 53.9 | -61.8 | 104.2 | 10.7 |
| bone_spring | 90d (3 mo) | 36-month cum | current app | 40 | 40 | 65.7 | -79.9 | 129.8 | 3.4 |
| bone_spring | 90d (3 mo) | 36-month cum | modified Arps | 40 | 39 | 65.7 | -68.4 | 130.8 | 3.7 |
| bone_spring | 90d (3 mo) | 36-month cum | Duong | 40 | 36 | 51.9 | -53.5 | 269.4 | 14.4 |
| bone_spring | 90d (3 mo) | 36-month cum | SEPD | 40 | 36 | 66.0 | -66.0 | 138.4 | 13.2 |
| bone_spring | 90d (3 mo) | late-life EUR | current app | 40 | 40 | 98.6 | -99.9 | 615.0 | -74.9 |
| bone_spring | 90d (3 mo) | late-life EUR | modified Arps | 40 | 39 | 97.9 | -99.4 | 615.9 | -73.3 |
| bone_spring | 90d (3 mo) | late-life EUR | Duong | 40 | 36 | 93.4 | -93.5 | 1240.2 | -36.1 |
| bone_spring | 90d (3 mo) | late-life EUR | SEPD | 40 | 36 | 100.0 | -97.2 | 1210.2 | -10.4 |
| bone_spring | 180d (6 mo) | 12-month cum | current app | 40 | 40 | 11.0 | -12.8 | 27.4 | 2.8 |
| bone_spring | 180d (6 mo) | 12-month cum | modified Arps | 40 | 40 | 11.0 | -12.8 | 27.4 | 2.8 |
| bone_spring | 180d (6 mo) | 12-month cum | Duong | 40 | 40 | 9.2 | -12.3 | 28.1 | 4.2 |
| bone_spring | 180d (6 mo) | 12-month cum | SEPD | 40 | 40 | 9.5 | -14.9 | 28.0 | 4.2 |
| bone_spring | 180d (6 mo) | 24-month cum | current app | 40 | 40 | 21.3 | -32.9 | 70.2 | 4.0 |
| bone_spring | 180d (6 mo) | 24-month cum | modified Arps | 40 | 40 | 21.3 | -32.9 | 70.2 | 4.0 |
| bone_spring | 180d (6 mo) | 24-month cum | Duong | 40 | 40 | 19.8 | -31.3 | 31.5 | 6.1 |
| bone_spring | 180d (6 mo) | 24-month cum | SEPD | 40 | 40 | 23.2 | -33.2 | 70.2 | 2.7 |
| bone_spring | 180d (6 mo) | 36-month cum | current app | 40 | 40 | 29.1 | -45.5 | 85.8 | 1.3 |
| bone_spring | 180d (6 mo) | 36-month cum | modified Arps | 40 | 40 | 29.1 | -45.5 | 85.8 | 1.3 |
| bone_spring | 180d (6 mo) | 36-month cum | Duong | 40 | 40 | 25.1 | -36.2 | 54.1 | 4.6 |
| bone_spring | 180d (6 mo) | 36-month cum | SEPD | 40 | 40 | 34.2 | -45.8 | 86.0 | 0.1 |
| bone_spring | 180d (6 mo) | late-life EUR | current app | 40 | 40 | 80.9 | -87.6 | 382.1 | -54.1 |
| bone_spring | 180d (6 mo) | late-life EUR | modified Arps | 40 | 40 | 80.9 | -87.6 | 382.1 | -54.1 |
| bone_spring | 180d (6 mo) | late-life EUR | Duong | 40 | 40 | 80.1 | -89.5 | 560.9 | -58.4 |
| bone_spring | 180d (6 mo) | late-life EUR | SEPD | 40 | 40 | 84.0 | -87.6 | 776.8 | -34.0 |

## Current app fit coverage

The app fits qi, di, and b when it has at least 2 positive rates. One positive rate is the type-curve prior described above. Those rows are scored, because that is what the app produces, and they are counted below as prior and as underdetermined (`n_fit_points` < 3). b is capped at 1.2, and short fits can pin on that cap. Duong and SEPD are not fit on fewer than three positive rates. Modified Arps is not fit on fewer than two and does not use the prior.

| Fit window | Wells | Fits | Fit rate % | Prior | Underdetermined | b at cap |
| --- | --- | --- | --- | --- | --- | --- |
| 30d | 112 | 112 | 100.0 | 112 | 112 | 0 |
| 60d | 112 | 112 | 100.0 | 11 | 112 | 25 |
| 90d | 112 | 112 | 100.0 | 6 | 13 | 60 |
| 180d | 112 | 112 | 100.0 | 0 | 1 | 43 |

## Bakken

Not scored. Next data source: North Dakota DMR monthly production reports, well-level oil from the free workbooks linked at https://www.dmr.nd.gov/oilgas/mprindex.asp .
