# Engineering workstation

The default historical sample loads automatically. Use the CSV uploader or paste a tab-separated Excel table with headers. Interactive charts support zoom, pan, hover, legend toggles, and log or linear rate axes. CSV and PDF exports remain on the early-life forecast tab.

The mature-well preview is OFF by default. Set EUR_ENABLE_MATURE_PREVIEW=1 only in a development or validation environment. It must not be enabled in production until mature-well scoreboard evidence is published. The preview is an independent recent-history exponential screening calculation. It requires about a year of history and six positive observations spanning at least 150 days. It rejects a zero latest rate or a nondeclining fit. Produced volume is carried forward separately, and forecast recovery begins after the last reporting period. The early-life validation, priors, and uncertainty ranges do not apply. The preview is not a validated reserves estimate. Future work: chronological mature-well holdouts, intervention handling, alternative decline models, uncertainty calibration, and portfolio workflows.

No changes to the early-life numerical engine, priors, or backtest scoreboard.

The parser retains latest reporting status independently of its early-life trimmed frame. Sparse daily observations contribute only their observed daily volumes. Plotly y-axis limits use only the selected chart range. Public error messages are fixed short strings; diagnostic details are logged server-side.
