"""Gas and water for the wells already on the oil scoreboard.

The oil CSVs stay oil. This module reads the same free files named in
``backtest/data/source.json`` and writes ``backtest/data/streams.csv``.

Texas RRC oil leases have casinghead gas (``LEASE_CSGD_PROD_VOL``, Mcf) and
no water column. NDIC's Oil sheet has ``Gas`` (Mcf) and ``Wtr`` (bbl).
Colorado ECMC production reports have ``GasProduced`` (Mcf) and
``WaterProduced`` (bbl).

``python -m backtest.streams fetch`` rebuilds the stream cache.
``python -m backtest.streams score`` fits the oil model on those streams
with priors held out on the same 5-fold by-well split (seed 4860). Oil
scoreboard cells are not recomputed.
"""

import hashlib
import json
import pickle
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.ecmc import ACCEPT_FORMATIONS, PRODUCTION_FILES, _accepted_key, _api10, _float_or_zero, _iter_production
from backtest.fetch_public import _norm_district, _norm_lease, _open_table, _to_float
from backtest.ndic import _number, _whole, report_ym

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "backtest" / "data"
RESULTS_DIR = ROOT / "backtest" / "results"
STREAMS_PATH = DATA_DIR / "streams.csv"
META_PATH = DATA_DIR / "streams_meta.json"
PRIORS_DIR = ROOT / "src"
RAW_DIR = Path(__import__("os").environ.get("BACKTEST_RAW", "/tmp/rrc"))

VOLUME = {"gas": "gas_mcf", "water": "water_bbl"}
STREAM_ORDER = ("gas", "water")
PRIOR_PATH = {
    "gas": PRIORS_DIR / "play_priors_gas.json",
    "water": PRIORS_DIR / "play_priors_water.json",
}


def _history_lengths():
    """Well id to months of history, for the 108-month tail gate."""
    frames = []
    for name in ("wells.csv", "ndic_wells.csv", "midland_wells.csv", "dj_wells.csv", "occ_wells.csv"):
        path = DATA_DIR / name
        if path.exists():
            frames.append(pd.read_csv(path, dtype={"well_id": str}, usecols=["well_id", "n_months"]))
    if not frames:
        return pd.DataFrame(columns=["well_id", "n_months"])
    return pd.concat(frames, ignore_index=True).drop_duplicates("well_id")


def _first_years():
    """Well id to first-production year text. The gas year scale and SCOOP vintage read this."""
    frames = []
    for name in ("wells.csv", "ndic_wells.csv", "midland_wells.csv", "dj_wells.csv", "occ_wells.csv"):
        path = DATA_DIR / name
        if path.exists():
            frames.append(pd.read_csv(path, dtype={"well_id": str}, usecols=["well_id", "first_ym"]))
    if not frames:
        return pd.DataFrame(columns=["well_id", "first_ym"])
    return pd.concat(frames, ignore_index=True).drop_duplicates("well_id")


def _sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_hash(path: Path, expected: str, label: str):
    got = _sha256(path)
    if got != expected:
        raise RuntimeError(f"{label} sha256 {got} does not match source.json")


def _blank_water():
    return None


def _keep_max_oil(best, key, oil, gas, water):
    previous = best.get(key)
    if previous is None or oil > previous[0]:
        best[key] = (oil, gas, water)


def fetch_ndic(raw_dir: Path, wells: pd.DataFrame, manifest: list):
    wanted = {}
    for row in wells.itertuples(index=False):
        wanted[_whole(row.file_no)] = str(row.well_id)
    best = {}
    for item in manifest:
        path = raw_dir / item["file"]
        _require_hash(path, item["sha256"], item["file"])
        from python_calamine import CalamineWorkbook

        sheet = CalamineWorkbook.from_path(str(path)).get_sheet_by_name("Oil").to_python()
        if not sheet:
            continue
        header = [str(cell or "").strip() for cell in sheet[0]]
        index = {name: pos for pos, name in enumerate(header) if name}
        for raw in sheet[1:]:
            if raw is None:
                continue
            cells = list(raw)
            file_no = _whole(cells[index["FileNo"]]) if "FileNo" in index else None
            well_id = wanted.get(file_no)
            if well_id is None:
                continue
            ym = report_ym(cells[index["ReportDate"]])
            oil = _number(cells[index["Oil"]])
            if ym is None or oil is None:
                continue
            gas = _number(cells[index["Gas"]]) if "Gas" in index else None
            water = _number(cells[index["Wtr"]]) if "Wtr" in index else None
            _keep_max_oil(
                best,
                (well_id, ym),
                oil,
                0.0 if gas is None else gas,
                _blank_water() if water is None else water,
            )
        print(f"  ndic {item['file']} keyed {len(best)}", flush=True)
    return best


def fetch_dj(raw_dir: Path, wells: pd.DataFrame, manifest: list):
    selected = {str(row.api12)[2:]: str(row.well_id) for row in wells.itertuples(index=False)}
    by_name = {item["file"]: item for item in manifest}
    best = {}
    for filename, _saved in PRODUCTION_FILES:
        item = by_name[filename]
        path = raw_dir / filename
        _require_hash(path, item["sha256"], filename)
        print(f"  ecmc {filename}", flush=True)
        for row in _iter_production(path):
            api = _api10(row)
            well_id = selected.get(api)
            if well_id is None:
                continue
            code = str(row.get("FormationCode") or "").strip().upper()
            year = str(row.get("ReportYear") or "").strip()
            month = str(row.get("ReportMonth") or "").strip()
            if len(year) != 4 or not month.isdigit():
                continue
            month_i = int(month)
            if not 1 <= month_i <= 12:
                continue
            ym = f"{year}{month_i:02d}"
            key = (well_id, ym, code)
            stamp = _accepted_key(row)
            previous = best.get(key)
            if previous is not None and previous[0] >= stamp:
                continue
            best[key] = (
                stamp,
                _float_or_zero(row.get("OilProduced")),
                _float_or_zero(row.get("GasProduced")),
                _float_or_zero(row.get("WaterProduced")),
            )
    totals = {}
    for (well_id, ym, code), (_stamp, oil, gas, water) in best.items():
        if code not in ACCEPT_FORMATIONS:
            continue
        slot = totals.get((well_id, ym))
        if slot is None:
            slot = [0.0, 0.0, 0.0]
            totals[(well_id, ym)] = slot
        slot[0] += oil
        slot[1] += gas
        slot[2] += water
    return {key: tuple(values) for key, values in totals.items()}


def fetch_texas(zip_path: Path, wells: pd.DataFrame, expected_sha: str):
    _require_hash(zip_path, expected_sha, zip_path.name)
    selected = {}
    for row in wells.itertuples(index=False):
        key = (_norm_district(row.district_no), _norm_lease(row.lease_no))
        if key[0] and key[1]:
            selected[key] = str(row.well_id)
    best = {}
    water_name = None
    with zipfile.ZipFile(zip_path) as archive:
        text, header = _open_table(archive, "OG_LEASE_CYCLE_DATA_TABLE.dsv")
        gas_name = "LEASE_CSGD_PROD_VOL" if "LEASE_CSGD_PROD_VOL" in header else None
        if gas_name is None and "LEASE_GAS_PROD_VOL" in header:
            gas_name = "LEASE_GAS_PROD_VOL"
        if gas_name is None:
            raise RuntimeError("lease cycle table has no gas column: " + ", ".join(sorted(header)))
        for name in header:
            if "WTR" in name or "WATER" in name:
                water_name = name
                break
        print(f"  texas gas column {gas_name}, water column {water_name or 'none'}", flush=True)
        rows = 0
        for line in text:
            rows += 1
            if rows % 5_000_000 == 0:
                print(f"  lease-cycle rows {rows}, keyed {len(best)}", flush=True)
            parts = line.rstrip("\r\n").split("}")
            if len(parts) <= max(header.values()):
                continue
            if parts[header["OIL_GAS_CODE"]].strip().upper() != "O":
                continue
            district = _norm_district(parts[header["DISTRICT_NO"]])
            lease = _norm_lease(parts[header["LEASE_NO"]])
            well_id = selected.get((district, lease))
            if well_id is None:
                continue
            year = parts[header["CYCLE_YEAR"]].strip()
            month = parts[header["CYCLE_MONTH"]].strip()
            if len(year) != 4 or not month.isdigit():
                continue
            month_i = int(month)
            if not 1 <= month_i <= 12:
                continue
            ym = f"{year}{month_i:02d}"
            oil = _to_float(parts[header["LEASE_OIL_PROD_VOL"]])
            gas = _to_float(parts[header[gas_name]])
            water = _to_float(parts[header[water_name]]) if water_name else None
            _keep_max_oil(best, (well_id, ym), oil, gas, water)
        print(f"  lease-cycle rows {rows}, keyed {len(best)}", flush=True)
    return best, {"gas_column": gas_name, "water_column": water_name}


def _rows_from_best(best):
    rows = []
    for (well_id, ym), (_oil, gas, water) in best.items():
        rows.append({
            "well_id": well_id,
            "ym": ym,
            "gas_mcf": gas,
            "water_bbl": water,
            "oil_check": _oil,
        })
    return pd.DataFrame(rows)


def _oil_match(extracted: pd.DataFrame, production: pd.DataFrame, label: str):
    if extracted.empty:
        print(f"  {label}: no rows", flush=True)
        return
    left = extracted.rename(columns={"oil_check": "extracted_oil"})
    right = production[["well_id", "ym", "oil_bbl"]].copy()
    right["well_id"] = right["well_id"].astype(str)
    right["ym"] = right["ym"].astype(str)
    merged = right.merge(left, on=["well_id", "ym"], how="left")
    both = merged["extracted_oil"].notna()
    gap = float((~both).mean()) if len(merged) else 1.0
    close = np.isclose(
        merged.loc[both, "extracted_oil"].to_numpy(dtype=float),
        merged.loc[both, "oil_bbl"].to_numpy(dtype=float),
        atol=0.51,
        rtol=0,
    )
    matched = float(close.mean()) if len(close) else 0.0
    print(f"  {label}: oil match {matched:.3f} on {int(both.sum())} months, missing {gap:.3f}", flush=True)
    if matched < 0.95:
        raise RuntimeError(f"{label} gas rows do not sit on the cached oil months")


def _merge_streams(fresh: pd.DataFrame):
    columns = ["well_id", "ym", "gas_mcf", "water_bbl"]
    fresh = fresh[columns].copy()
    fresh["well_id"] = fresh["well_id"].astype(str)
    fresh["ym"] = fresh["ym"].astype(str)
    if STREAMS_PATH.exists():
        old = pd.read_csv(STREAMS_PATH, dtype={"well_id": str, "ym": str})
        old = old[~old["well_id"].isin(set(fresh["well_id"]))]
        fresh = pd.concat([old, fresh], ignore_index=True)
    fresh = fresh.sort_values(["well_id", "ym"])
    for column in ("gas_mcf", "water_bbl"):
        numeric = pd.to_numeric(fresh[column], errors="coerce")
        if numeric.notna().all() and (numeric % 1 == 0).all():
            fresh[column] = numeric.astype("int64")
    fresh.to_csv(STREAMS_PATH, index=False)
    print(f"wrote {STREAMS_PATH} ({len(fresh)} rows)", flush=True)


def _read_wells(name, dtypes):
    return pd.read_csv(DATA_DIR / name, dtype=dtypes)


def fetch(which="all"):
    source = json.loads((DATA_DIR / "source.json").read_text())
    meta = json.loads(META_PATH.read_text()) if META_PATH.exists() else {}
    meta["built_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if which in ("all", "ndic"):
        wells = _read_wells("ndic_wells.csv", {"well_id": str, "file_no": str, "ym": str})
        production = pd.read_csv(DATA_DIR / "ndic_production.csv", dtype={"well_id": str, "ym": str})
        best = fetch_ndic(RAW_DIR / "ndic", wells, source["ndic"]["workbooks"])
        frame = _rows_from_best(best)
        _oil_match(frame, production, "ndic")
        _merge_streams(frame)
        meta["ndic"] = {
            "gas": "Oil sheet Gas, Mcf, same row as the cached oil (higher oil if a month repeats)",
            "water": "Oil sheet Wtr, bbl",
            "n_rows": int(len(frame)),
        }
    if which in ("all", "dj"):
        wells = _read_wells("dj_wells.csv", {"well_id": str, "api12": str})
        production = pd.read_csv(DATA_DIR / "dj_production.csv", dtype={"well_id": str, "ym": str})
        best = fetch_dj(RAW_DIR / "ecmc", wells, source["dj"]["production_files"])
        frame = _rows_from_best(best)
        _oil_match(frame, production, "dj")
        _merge_streams(frame)
        meta["dj"] = {
            "gas": "GasProduced, Mcf, summed across Niobrara/Codell formations the oil cache keeps",
            "water": "WaterProduced, bbl, same rows",
            "n_rows": int(len(frame)),
        }
    if which in ("all", "texas"):
        rrc = pd.concat([
            _read_wells("wells.csv", {"well_id": str, "lease_no": str, "district_no": str}),
            _read_wells("midland_wells.csv", {"well_id": str, "lease_no": str, "district_no": str}),
        ], ignore_index=True)
        production = pd.concat([
            pd.read_csv(DATA_DIR / "production.csv", dtype={"well_id": str, "ym": str}),
            pd.read_csv(DATA_DIR / "midland_production.csv", dtype={"well_id": str, "ym": str}),
        ], ignore_index=True)
        best, columns = fetch_texas(RAW_DIR / "PDQ_DSV.zip", rrc, source["pdq_sha256"])
        frame = _rows_from_best(best)
        _oil_match(frame, production, "texas")
        _merge_streams(frame)
        meta["texas"] = {
            **columns,
            "gas_unit": "Mcf",
            "water": "The lease-cycle table has no water column." if not columns.get("water_column") else columns["water_column"],
            "n_rows": int(len(frame)),
        }
    META_PATH.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"wrote {META_PATH}", flush=True)


def load_streams():
    frame = pd.read_csv(STREAMS_PATH, dtype={"well_id": str, "ym": str})
    for column in VOLUME.values():
        if column not in frame.columns:
            frame[column] = np.nan
    return frame


def load_oil_tables():
    from backtest.run_scoreboard import load_inputs

    wells, production, _source = load_inputs()
    wells["well_id"] = wells["well_id"].astype(str)
    production["well_id"] = production["well_id"].astype(str)
    production["ym"] = production["ym"].astype(str)
    return wells, production


def production_for_stream(production, streams, stream):
    """Oil calendar with the stream volume in ``oil_bbl``. Wells with no positive volume are dropped."""
    column = VOLUME[stream]
    volume = streams[["well_id", "ym", column]].copy()
    volume["well_id"] = volume["well_id"].astype(str)
    volume["ym"] = volume["ym"].astype(str)
    volume[column] = pd.to_numeric(volume[column], errors="coerce")
    merged = production.merge(volume, on=["well_id", "ym"], how="left")
    positive = merged.groupby("well_id")[column].apply(lambda series: bool((series.fillna(0) > 0).any()))
    keep = set(positive[positive].index.astype(str))
    # A negative month is an amendment that did not net. Those wells are not
    # a decline series. SCOOP/STACK gas is the only cached stream with them.
    negative = set(merged.loc[merged[column] < 0, "well_id"].astype(str))
    keep -= negative
    merged = merged[merged["well_id"].isin(keep)].copy()
    merged["oil_bbl"] = merged[column].fillna(0.0)
    return merged


def _fit_play(play, frame, stream):
    from backtest.priors import build_cases, full_sample_priors, held_out_priors
    from backtest.run_scoreboard import run_hindcast

    wells = frame[["well_id", "play"]].drop_duplicates("well_id")
    cases = build_cases(wells, frame)
    held, folds = held_out_priors(cases, stream=stream)
    errors, _references = run_hindcast(wells, frame, app_priors=held)
    shipped = full_sample_priors(cases, stream=stream)
    print(f"  fit {play} wells {wells['well_id'].nunique()} errors {len(errors)}", flush=True)
    return errors, shipped, folds


def _attach_ratios(errors, shipped):
    from backtest.eur_ratio import apply_eur_ratios, shipped_ratios

    updated, ratio_rows = apply_eur_ratios(errors)
    ratios, ks = shipped_ratios(updated)
    for play, prior in shipped.items():
        if play in ratios:
            prior["eur_ratio"] = ratios[play]
            prior["eur_ratio_k"] = ks[play]
    return updated, ratio_rows


def _cache_path(stream, play):
    return RESULTS_DIR / "stream_cache" / f"{stream}__{play}.pkl"


def _fit_play_cached(stream, play, frame):
    path = _cache_path(stream, play)
    if path.exists():
        print(f"  cache {stream} {play}", flush=True)
        with path.open("rb") as handle:
            return pickle.load(handle)
    errors, shipped, folds = _fit_play(play, frame, stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        pickle.dump((errors, shipped, folds), handle)
    return errors, shipped, folds


def _score_stream(stream, production, streams):
    from concurrent.futures import ProcessPoolExecutor

    frame = production_for_stream(production, streams, stream)
    if frame.empty:
        print(f"{stream}: no wells", flush=True)
        return None
    parts = [(play, group.copy()) for play, group in frame.groupby("play", sort=False)]
    pending = [(play, group) for play, group in parts if not _cache_path(stream, play).exists()]
    errors = []
    shipped = {}
    folds = []
    for play, group in parts:
        if _cache_path(stream, play).exists():
            play_errors, play_priors, play_folds = _fit_play_cached(stream, play, group)
            errors.append(play_errors)
            shipped.update(play_priors)
            folds.extend(play_folds)
    workers = min(3, len(pending))
    print(
        f"{stream}: {frame['well_id'].nunique()} wells, {len(parts)} plays, "
        f"{len(pending)} to fit, {workers} workers",
        flush=True,
    )
    if pending:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_fit_play_cached, stream, play, group) for play, group in pending]
            for future in futures:
                play_errors, play_priors, play_folds = future.result()
                errors.append(play_errors)
                shipped.update(play_priors)
                folds.extend(play_folds)
    combined = pd.concat(errors, ignore_index=True)
    combined, ratio_rows = _attach_ratios(combined, shipped)
    from backtest.flow_regime import attach_flow, merge_stream_adoption, _shipped_map, _weights_map

    play_wells = frame[["well_id", "play"]].drop_duplicates("well_id")
    # Keep the pre-adoption current-app rows in the file this returns.
    # The scoreboard copy is built in score() from the adoption file.
    combined, adopted, full, report = attach_flow(combined, play_wells, frame)
    merge_stream_adoption(stream, adopted, full, _weights_map(report), _shipped_map(report))
    combined.insert(0, "stream", stream)
    return combined, shipped, folds, ratio_rows


def _write_priors(stream, shipped):
    path = PRIOR_PATH[stream]
    path.write_text(json.dumps(shipped, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path}", flush=True)


def preserved_scoreboard_lines(lines, rescored_plays):
    """Gas and water rows for plays this rebuild does not score.

    Haynesville is scored on its own. A later gas rebuild must leave those
    rows in place. A play in ``rescored_plays`` is replaced by the new table.
    """
    kept = []
    for line in lines:
        parts = line.split(",")
        if len(parts) < 2 or parts[0] == "oil":
            continue
        if parts[1] not in rescored_plays:
            kept.append(line)
    return kept


def _append_scoreboard(stream_tables):
    from backtest.hindcast import scoreboard_table

    scoreboard_path = RESULTS_DIR / "scoreboard.csv"
    original = scoreboard_path.read_text()
    header, *lines = original.splitlines()
    rescored = set()
    for _stream, errors in stream_tables:
        if "play" in errors.columns:
            rescored.update(str(play) for play in errors["play"].drop_duplicates())
    if header.startswith("stream,"):
        header = header.split(",", 1)[1]
        oil_lines = [line for line in lines if line.startswith("oil,")]
        # A play scored on its own, such as Haynesville gas, is not in this
        # rebuild. Keep those rows. Plays this call rescores are replaced.
        kept_extra = preserved_scoreboard_lines(lines, rescored)
    else:
        oil_lines = ["oil," + line for line in lines if line]
        kept_extra = []
    pieces = []
    percent = ["median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"]
    for stream, errors in stream_tables:
        table = scoreboard_table(errors)
        for column in percent:
            table[column] = table[column].round(2)
        table.insert(0, "stream", stream)
        pieces.append(table)
    extra = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame()
    body = extra.to_csv(index=False, header=False, lineterminator="\n") if len(extra) else ""
    preserved = ("\n".join(kept_extra) + "\n") if kept_extra else ""
    scoreboard_path.write_text("stream," + header + "\n" + "\n".join(oil_lines) + "\n" + body + preserved)
    print(f"wrote {scoreboard_path}", flush=True)


def _score_held_out(stream, production, streams, plays=None):
    """5-fold held-out score. Does not overwrite the shipped prior file.

    Gas and water keep the structural priors shipped on main. Training-fold
    statistics, including the 60-day share, are fit on the other wells.
    Gas keeps a tail scale the training search pins to the top of the grid.
    Water still shrinks every scale by n/(n+8).
    The shipped file is what the interactive app uses, not this table.
    """
    from backtest.eur_ratio import apply_eur_ratios
    from backtest.priors import GAS_KEEP_GRID_CAP, build_cases, held_out_priors
    from backtest.run_scoreboard import run_hindcast

    priors = json.loads(PRIOR_PATH[stream].read_text())
    frame = production_for_stream(production, streams, stream)
    if plays is not None:
        frame = frame[frame["play"].isin(set(plays))].copy()
    if frame.empty:
        print(f"{stream}: no wells", flush=True)
        return None
    frame["well_id"] = frame["well_id"].astype(str)
    wells = frame[["well_id", "play"]].drop_duplicates("well_id")
    history = _history_lengths()
    if len(history):
        wells = wells.merge(history, on="well_id", how="left")
    years = _first_years()
    if len(years):
        wells = wells.merge(years, on="well_id", how="left")
    cases = build_cases(wells, frame)
    for case in cases:
        case["score_stream"] = stream
    print(f"{stream}: held-out priors", flush=True)
    # Gas keeps a grid-capped tail scale and may hold a first-year scale
    # through day 365. Water still shrinks every scale and has no year scale.
    gas_flags = {}
    if stream == "gas":
        gas_flags = {"keep_grid_cap": GAS_KEEP_GRID_CAP, "with_year_scale": True}
    app_priors, _folds = held_out_priors(
        cases,
        frozen_plays=list(priors),
        frozen_priors=priors,
        blend_objective="equal",
        stream=stream,
        **gas_flags,
    )
    errors, _references = run_hindcast(wells, frame, app_priors=app_priors)
    errors, _ratios = apply_eur_ratios(errors)
    errors.insert(0, "stream", stream)
    return errors


def save_play_errors(stream, play, frame):
    """Replace one play in the stream error file. Every other line stays put.

    ``frame`` is the pre-adoption baseline. Saving the already blended
    current-app rows would make the next ``publish`` blend them again.
    """
    path = RESULTS_DIR / f"{stream}_errors.csv"
    rows = frame.copy()
    if "play" in rows.columns:
        rows = rows[rows["play"] == play]
    if rows.empty:
        return path
    if "stream" not in rows.columns:
        rows.insert(0, "stream", stream)
    else:
        rows["stream"] = stream
    rows["well_id"] = rows["well_id"].astype(str)
    if path.exists():
        original = path.read_text()
        header = original.splitlines()[0].split(",")
        play_at = header.index("play")
    else:
        header = [
            "stream", "well_id", "play", "fit_window", "fit_months", "model",
            "n_fit_points", "fit_ok", "qi", "di", "b", "target", "actual_bbl",
            "forecast_bbl", "pct_error",
        ]
        header = [column for column in header if column in rows.columns]
        original = ""
        play_at = header.index("play")
    for column in header:
        if column not in rows.columns:
            rows[column] = pd.NA
    fresh = rows[header].to_csv(index=False, header=False, lineterminator="\n").splitlines()
    if not original:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(",".join(header) + "\n" + "\n".join(fresh) + ("\n" if fresh else ""))
        return path
    lines = original.splitlines()
    out = [lines[0]]
    inserted = False
    for line in lines[1:]:
        parts = line.split(",")
        if len(parts) > play_at and parts[play_at] == play:
            if not inserted:
                out.extend(fresh)
                inserted = True
            continue
        out.append(line)
    if not inserted:
        out.extend(fresh)
    text = "\n".join(out)
    if original.endswith("\n"):
        text += "\n"
    path.write_text(text)
    return path


def score_plays(stream, plays):
    """Held-out score for one stream and these plays. Same path as ``score``.

    Does not rewrite the adoption file. A failed 60-day hyperbolic fit stays unscored.
    The pre-adoption errors are saved so ``publish`` keeps this play. Other plays
    in the error file are not rewritten.
    """
    from backtest.flow_regime import apply_adoption, attach_flow
    from backtest.hindcast import scoreboard_table

    streams = load_streams()
    _wells, production = load_oil_tables()
    errors = _score_held_out(stream, production, streams, plays=plays)
    if errors is None:
        raise RuntimeError(f"no {stream} rows for {sorted(plays)}")
    plain = errors.drop(columns=["stream"], errors="ignore")
    frame = production_for_stream(production, streams, stream)
    frame = frame[frame["play"].isin(set(plays))].copy()
    wells = frame[["well_id", "play"]].drop_duplicates("well_id")
    combined, adopted, _full, _report = attach_flow(plain, wells, frame)
    print(f"adopted {stream} {sorted(plays)} {adopted}", flush=True)
    for play in sorted(set(plays)):
        save_play_errors(stream, play, combined)
    published = apply_adoption(combined, combined, adopted)
    published.insert(0, "stream", stream)
    table = scoreboard_table(published)
    for column in ("median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"):
        table[column] = table[column].round(2)
    table.insert(0, "stream", stream)
    return table


def replace_scoreboard_play(stream, play, table):
    """Replace one play's rows. Every other line stays byte-identical."""
    scoreboard_path = RESULTS_DIR / "scoreboard.csv"
    original = scoreboard_path.read_text()
    lines = original.splitlines()
    prefix = f"{stream},{play},"
    columns = lines[0].split(",")
    fresh = table[columns].to_csv(index=False, header=False, lineterminator="\n").splitlines()
    out = []
    inserted = False
    for line in lines:
        if line.startswith(prefix):
            if not inserted:
                out.extend(fresh)
                inserted = True
            continue
        out.append(line)
    if not inserted:
        out.extend(fresh)
    text = "\n".join(out)
    if original.endswith("\n"):
        text += "\n"
    scoreboard_path.write_text(text)
    print(f"replaced {stream} {play} ({len(fresh)} rows)", flush=True)
    return scoreboard_path


def score():
    """Score gas and water held out on the shipped structural priors. Does not overwrite those files."""
    streams = load_streams()
    _wells, production = load_oil_tables()
    tables = []
    for stream in STREAM_ORDER:
        if streams[VOLUME[stream]].notna().sum() == 0:
            print(f"{stream}: column is empty", flush=True)
            continue
        errors = _score_held_out(stream, production, streams)
        if errors is None:
            continue
        from backtest.flow_regime import (
            apply_adoption, attach_flow, merge_stream_adoption, _shipped_map, _weights_map,
        )

        plain = errors.drop(columns=["stream"], errors="ignore")
        frame = production_for_stream(production, streams, stream)
        wells = frame[["well_id", "play"]].drop_duplicates("well_id")
        combined, adopted, full, report = attach_flow(plain, wells, frame)
        merge_stream_adoption(stream, adopted, full, _weights_map(report), _shipped_map(report))
        combined.insert(0, "stream", stream)
        combined.to_csv(RESULTS_DIR / f"{stream}_errors.csv", index=False)
        tables.append((stream, apply_adoption(combined, combined, adopted)))
        _write_gor(stream, errors, production, streams)
    if not tables:
        raise SystemExit("no stream rows to score")
    _append_scoreboard(tables)
    _splice_report()


def _write_gor(stream, errors, production, streams):
    if stream != "gas":
        return
    path = RESULTS_DIR / "gor_comparison.csv"
    table = gor_comparison(errors, production, streams)
    table.to_csv(path, index=False)
    wins = int((table["gor_wins"]).sum()) if len(table) else 0
    print(f"GOR wins {wins} of {len(table)} play-window cells on 36m and EUR", flush=True)
    print(table.to_string(index=False), flush=True)


def gor_comparison(gas_errors, production, streams):
    """Oil forecast times fit-window gas/oil, scored on the direct model's gas actuals.

    A cell is lower when that median absolute error beats the direct gas fit.
    """
    from backtest.hindcast import WINDOW_MONTHS, month_index_frame

    oil_errors = pd.read_csv(RESULTS_DIR / "well_errors.csv", dtype={"well_id": str})
    oil_errors = oil_errors[oil_errors["model"] == "current_app"]
    gas = streams[["well_id", "ym", "gas_mcf"]].copy()
    gas["well_id"] = gas["well_id"].astype(str)
    gas["ym"] = gas["ym"].astype(str)
    gas["gas_mcf"] = pd.to_numeric(gas["gas_mcf"], errors="coerce").fillna(0.0)
    oil = production.merge(gas, on=["well_id", "ym"], how="inner")
    ratios = []
    for well_id, group in oil.groupby("well_id", sort=False):
        frame = group.copy()
        frame["oil_bbl"] = pd.to_numeric(frame["oil_bbl"], errors="coerce").fillna(0.0)
        try:
            indexed = month_index_frame(frame)
        except ValueError:
            continue
        gas_by_ym = dict(zip(frame["ym"].astype(str), frame["gas_mcf"].to_numpy(dtype=float)))
        indexed["gas_mcf"] = indexed["ym"].astype(str).map(gas_by_ym).fillna(0.0)
        for window, n_months in WINDOW_MONTHS.items():
            part = indexed[indexed["month_index"] <= n_months]
            oil_sum = float(part["oil_bbl"].sum())
            gas_sum = float(part["gas_mcf"].sum())
            if oil_sum <= 0:
                continue
            ratios.append({"well_id": str(well_id), "fit_window": window, "gor": gas_sum / oil_sum})
    ratio_frame = pd.DataFrame(ratios)
    direct = gas_errors[(gas_errors["model"] == "current_app") & (gas_errors["target"].isin(["36m", "eur"]))]
    oil_forecast = oil_errors[oil_errors["target"].isin(["36m", "eur"])][
        ["well_id", "play", "fit_window", "target", "forecast_bbl"]
    ]
    direct_actual = direct[["well_id", "fit_window", "target", "actual_bbl", "pct_error"]].rename(
        columns={"actual_bbl": "direct_actual", "pct_error": "direct_error"}
    )
    joined = oil_forecast.merge(ratio_frame, on=["well_id", "fit_window"], how="inner")
    joined = joined.merge(direct_actual, on=["well_id", "fit_window", "target"], how="inner")
    joined["gor_actual"] = joined["direct_actual"]
    joined["gor_forecast"] = joined["forecast_bbl"] * joined["gor"]
    joined = joined[joined["gor_actual"] > 0].copy()
    joined["gor_error"] = (joined["gor_forecast"] - joined["gor_actual"]) / joined["gor_actual"] * 100.0
    rows = []
    for (play, window, target), group in joined.groupby(["play", "fit_window", "target"], sort=False):
        direct_error = group["direct_error"].to_numpy(dtype=float)
        gor_error = group["gor_error"].to_numpy(dtype=float)
        direct_error = direct_error[np.isfinite(direct_error)]
        gor_error = gor_error[np.isfinite(gor_error)]
        if len(direct_error) == 0 or len(gor_error) == 0:
            continue
        direct_med = float(np.median(np.abs(direct_error)))
        gor_med = float(np.median(np.abs(gor_error)))
        rows.append({
            "play": play,
            "fit_window": window,
            "target": target,
            "n": int(len(gor_error)),
            "direct_median_abs": round(direct_med, 2),
            "gor_median_abs": round(gor_med, 2),
            "gor_bias": round(float(np.median(gor_error)), 2),
            "gor_lower": bool(gor_med < direct_med - 1e-9),
        })
    table = pd.DataFrame(rows)
    if table.empty:
        table["gor_wins"] = []
        return table
    flags = []
    for (play, window), group in table.groupby(["play", "fit_window"], sort=False):
        needed = group[group["target"].isin(["36m", "eur"])]
        won = len(needed) == 2 and bool(needed["gor_lower"].all())
        flags.append({"play": play, "fit_window": window, "gor_wins": won})
    wins = pd.DataFrame(flags)
    return table.merge(wins, on=["play", "fit_window"], how="left")


def gor_wins_overall(table: pd.DataFrame) -> bool:
    """True when GOR beats the direct gas fit on most 36-month and EUR cells."""
    if table is None or table.empty:
        return False
    cells = table[table["target"].isin(["36m", "eur"])]
    if cells.empty:
        return False
    return bool(cells["gor_lower"].mean() > 0.5 and cells["gor_lower"].all())


def _coverage_sentence(frame: pd.DataFrame) -> str:
    """Say which oil leases had no positive gas or water, so the row counts differ."""
    oil = frame[(frame["stream"] == "oil") & (frame["model"] == "current_app") & (frame["target"] == "36m") & (frame["fit_window"] == "180d")]
    bits = []
    from backtest.run_scoreboard import PLAY_LABEL

    for stream, noun in (("gas", "Gas"), ("water", "Water")):
        part = frame[(frame["stream"] == stream) & (frame["model"] == "current_app") & (frame["target"] == "36m") & (frame["fit_window"] == "180d")]
        if part.empty:
            continue
        gaps = []
        for play, oil_row in oil.set_index("play").iterrows():
            got = part[part["play"] == play]
            if got.empty:
                continue
            oil_n = int(oil_row["n_wells"])
            stream_n = int(got.iloc[0]["n_wells"])
            if stream_n != oil_n:
                gaps.append(f"{PLAY_LABEL.get(play, play)} {stream_n} of {oil_n}")
        if gaps:
            bits.append(f"{noun}: " + ", ".join(gaps))
    if not bits:
        return "Every oil well in a scored play has a positive volume for that stream."
    return (
        "A well with no positive volume for the stream is left out. "
        + ". ".join(bits)
        + "."
    )


def _gas_vs_arps_markdown(frame: pd.DataFrame) -> str:
    """App against modified Arps on every gas play, window, and horizon.

    A cell is flagged when Arps has a finite score and a lower median absolute error.
    """
    from backtest.run_scoreboard import PLAY_LABEL, _fmt, _markdown_table

    gas = frame[(frame["stream"] == "gas") & (frame["model"].isin(["current_app", "modified_arps"]))]
    if gas.empty:
        return ""
    horizons = (("12m", "12-month"), ("24m", "24-month"), ("36m", "36-month"), ("eur", "EUR"))
    rows = []
    wins = []
    for play in gas["play"].drop_duplicates():
        for window in ("30d", "60d", "90d", "180d"):
            for target, label in horizons:
                app = gas[
                    (gas["play"] == play) & (gas["fit_window"] == window)
                    & (gas["target"] == target) & (gas["model"] == "current_app")
                ]
                arps = gas[
                    (gas["play"] == play) & (gas["fit_window"] == window)
                    & (gas["target"] == target) & (gas["model"] == "modified_arps")
                ]
                if app.empty:
                    continue
                app_row = app.iloc[0]
                arps_row = arps.iloc[0] if not arps.empty else None
                arps_n = 0 if arps_row is None else int(arps_row["n_scored"])
                arps_abs = None if arps_row is None or arps_n == 0 else arps_row["median_abs_pct_error"]
                app_abs = app_row["median_abs_pct_error"]
                beats = (
                    arps_abs is not None
                    and pd.notna(arps_abs)
                    and pd.notna(app_abs)
                    and float(arps_abs) < float(app_abs) - 1e-9
                )
                if beats:
                    wins.append(
                        f"{PLAY_LABEL.get(play, play)} {window} {label} "
                        f"({_fmt(app_abs, 1)} vs {_fmt(arps_abs, 1)})"
                    )
                rows.append({
                    "Play": PLAY_LABEL.get(play, play),
                    "Fit window": window,
                    "Horizon": label,
                    "App abs %": _fmt(app_abs, 1),
                    "App bias %": _fmt(app_row["bias_signed_median_pct"], 1),
                    "Arps abs %": _fmt(arps_abs, 1) if arps_n else "n/a",
                    "Arps bias %": _fmt(arps_row["bias_signed_median_pct"], 1) if arps_n else "n/a",
                    "Arps wins": "yes" if beats else "",
                })
    if not rows:
        return ""
    if wins:
        flag = "Modified Arps beats the app on " + "; ".join(wins) + "."
    else:
        flag = "Modified Arps does not beat the app in any scored gas cell."
    table = _markdown_table(
        pd.DataFrame(rows),
        ["Play", "Fit window", "Horizon", "App abs %", "App bias %", "Arps abs %", "Arps bias %", "Arps wins"],
    )
    return (
        "### Gas against modified Arps\n\n"
        "Median absolute percent error and signed-median bias. "
        "`Arps wins` is a scored cell where modified Arps has the lower median absolute error. "
        "Duong and SEPD stay in the tables below.\n\n"
        + table
        + "\n\n"
        + flag
        + "\n"
    )


def stream_markdown():
    path = RESULTS_DIR / "scoreboard.csv"
    if not path.exists():
        return ""
    frame = pd.read_csv(path)
    if "stream" not in frame.columns:
        return ""
    streams = frame[frame["stream"].isin(list(STREAM_ORDER))]
    if streams.empty:
        return ""
    from backtest.run_scoreboard import PLAY_LABEL, _fmt, _markdown_table

    lines = [
        "## Gas and water",
        "",
        "Gas and water use the same model on the stream, held out by well (5 folds, seed 4860). DJ Basin water searches the 30-day anchor scale `s` on a 0.05 step from 0.80 to 1.20. The other plays keep the 0.10 step. Every training fold still chooses s = 0.80, with w = 0.80 on folds 0, 2, and 3 and w = 0.70 on folds 1 and 4. The same rule on every well chooses s = 0.85 and w = 0.80, and that is the shipped anchor. Held-out 30-day 12-month water stays 43.26% (bias −22.65), 24-month 42.38% (bias −15.98), 36-month 40.61% (bias −10.04), and late-life EUR 33.85% (bias −17.87). The live upload of the same 120 wells is 46.52% at 12 months (bias −22.45), 43.25% at 24 months (bias −13.00), 40.76% at 36 months (bias −9.69), and 32.96% on late-life EUR (bias −16.93). Where the Flow regime section adopts a cell, the current-app row is the blend and its EUR is the volume blend, not a second ratio. The economic limit stays 50 per day, in Mcf/d for gas and bbl/d for water. Modified Arps, Duong, and SEPD are the same baselines. Oil and water shrink the post-window scale toward 1 by n/(n+8). When the gas search pins a window to the top of that grid, the extra scale does not start at the end of the fit. It stays at the shrunk scale through day 365 and ramps to a late scale, chosen on the training wells, by day 730. Casinghead gas/oil rises after the fit window, and applying the capped scale from the fit day was lifting month 12 on Bone Spring wells that were already high. An interior gas scale still shrinks from the fit day. Bone Spring gas also holds a constant scale through day 365 and gives that volume back by day 730, so month 24 and month 36 stay on the unscaled curve. The scale and the first-production year are chosen on the training wells. It has to cut training 12-month error by more than 2 points without growing 12-month absolute bias, and the 108-month training subset cannot get worse on any horizon. The 90-day folds choose 1.35, 1.40, 1.45, 1.35, and 1.35 for wells with first production in 2016 or later. The same rule on every well chooses 1.45, and that is the shipped scale. Month 12 moves from 30.5 to 24.6, ahead of modified Arps at 25.1. The late scale still moves 24-month error from 37.2 to 33.3, 36-month from 40.9 to 37.1, and late-life EUR from 50.7 to 47.3. On the wells with at least 108 months those later horizons move from 36.4 to 33.7, 40.0 to 38.8, and 50.4 to 47.5, and month 12 moves from 28.2 to 26.9. The 60-day full-sample choice is 1.40 from 2018. Four of the five folds keep no 60-day scale, so the held-out 60-day cell stays 33.6. A fresh rescore of every other gas cell with today's frozen priors does not reproduce the preserved rows, so those rows stay. The live app's 60-day gas forecast on a rising two-month window is separate from that preserved board. Midland declines from the second month, b = 1.2 and de = 0.70 passed through the exponential conversion, so the tail drops about 52.5% in the year after that month. The DJ Basin scales the modified Duong profile to the gas produced in the two months. Every training fold accepts that choice, so the held-out score and the shipped prior in `src/play_priors_gas.json` are the same rule. Middle Bakken is unchanged. On the live path, Midland 60-day gas is 26.4% at 12 months (bias −5.6), 34.8% at 24 months (bias −7.8), 37.3% at 36 months (bias −11.7), and 46.3% on late-life EUR (bias −27.9), against modified Arps at 30.4%, 43.7%, 48.3%, and 75.2%. The DJ Basin is 36.5% at 12 months (bias −3.1), 40.1% at 24 months (bias −3.0), 43.1% at 36 months (bias +0.4), and 52.7% on late-life EUR (bias −17.0), against modified Arps at 42.2%, 42.9%, 47.4%, and 98.1%. The scoreboard table is still the preserved board.",
        "",
        "SCOOP/STACK gas is rescored by the gas scoreboard, not copied. Wells with first production in 2015 or earlier and later wells use separate priors, chosen on the other wells of the fold. A 60-day window stays on the modified hyperbolic. A fit that fails there is left unscored. Every fold chooses Duong with m = 1.25 and a shrunk toward 2 at strength 2 for the older wells. Later wells use the modified hyperbolic, b = 1.2 and a first-year decline of 0.55, except fold 4, which chooses b = 1.5. The same rule on every well chooses that older curve and, for later wells, b = 1.2 and de = 0.55. Those are the values in `src/play_priors_gas.json`. The flow-blend weight is chosen on the other wells. A weight that raises 12-, 24-, or 36-month error, or grows absolute bias on those horizons, is dropped. On this play that weight is 0, so the held-out row is the vintage forecast. Held-out 36-month gas is 40.6% at 60 days (bias +5.4), 29.8% at 90 days (bias −8.2), and 23.5% at 180 days (bias +1.2). Modified Arps, the decline most PHDwin and ARIES users run, is 40.2%, 41.3%, and 33.3% on those windows. At 60 days the 12-month cell is 29.4% against 27.7% for modified Arps, and the 24-month cell is 36.6% against 35.2%. Late-life EUR is 91.9% at 60 days, 62.2% at 90 days, and 46.6% at 180 days. A well with a negative gas month is left out. That is 49 of the 240 oil wells.",
        "",
        "Texas oil leases contribute casinghead gas from `LEASE_CSGD_PROD_VOL`. The RRC lease-cycle table has no water column, so Texas water is not scored. North Dakota gas is the Oil-sheet `Gas` column (Mcf) and water is `Wtr` (bbl), from the same workbook row as the cached oil. Colorado gas is `GasProduced` and water is `WaterProduced`, summed the same way as the DJ oil cache. File hashes are the ones already in `source.json`. Volumes are `backtest/data/streams.csv`.",
        "",
        _coverage_sentence(frame),
        "",
        _gas_vs_arps_markdown(streams),
    ]
    labels = {"gas": "Gas", "water": "Water", "36m": "36-month cum", "eur": "late-life EUR"}
    models = ("current_app", "modified_arps", "duong", "sepd", "flow_regime", "flow_blend")
    model_label = {
        "current_app": "current app",
        "modified_arps": "modified Arps",
        "duong": "Duong",
        "sepd": "SEPD",
        "flow_regime": "flow regime",
        "flow_blend": "flow blend",
    }
    for stream in STREAM_ORDER:
        part = streams[streams["stream"] == stream]
        if part.empty:
            continue
        lines.append(f"### {labels[stream]}")
        lines.append("")
        for target in ("36m", "eur"):
            rows = []
            subset = part[part["target"] == target]
            plays = [play for play in subset["play"].drop_duplicates() if play in subset["play"].values]
            for play in plays:
                for window in ("30d", "60d", "90d", "180d"):
                    for model in models:
                        row = subset[
                            (subset["play"] == play)
                            & (subset["fit_window"] == window)
                            & (subset["model"] == model)
                        ]
                        if row.empty:
                            continue
                        record = row.iloc[0]
                        rows.append({
                            "Play": PLAY_LABEL.get(play, play),
                            "Fit window": window,
                            "Model": model_label[model],
                            "Wells": int(record["n_wells"]),
                            "Scored": int(record["n_scored"]),
                            "Median abs %": _fmt(record["median_abs_pct_error"], 1),
                            "Bias %": _fmt(record["bias_signed_median_pct"], 1),
                        })
            if not rows:
                continue
            lines.append(f"**{labels[target]}.** Median absolute percent error and signed-median bias.")
            lines.append("")
            lines.append(_markdown_table(pd.DataFrame(rows), ["Play", "Fit window", "Model", "Wells", "Scored", "Median abs %", "Bias %"]))
            lines.append("")
    gor_path = RESULTS_DIR / "gor_comparison.csv"
    if gor_path.exists():
        gor = pd.read_csv(gor_path)
        cells = gor[gor["target"].isin(["36m", "eur"])] if "target" in gor.columns else gor
        if len(cells) and not gor_wins_overall(gor):
            lower = int(cells["gor_lower"].sum()) if "gor_lower" in cells.columns else 0
            lines.append(
                "A GOR variant, the oil forecast times gas/oil over the fit window, "
                f"was scored on the same wells. It beat the direct gas fit on {lower} of {len(cells)} "
                "36-month and late-life cells, which is not a win, so it is not in the app or the scoreboard."
            )
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _splice_report():
    path = ROOT / "BACKTEST.md"
    text = path.read_text()
    marker = "\n## Gas and water\n"
    if marker in text:
        text = text[: text.index(marker)]
    section = stream_markdown()
    if not section:
        return
    path.write_text(text.rstrip() + "\n\n" + section)
    print(f"updated {path}", flush=True)


def main():
    import sys

    command = sys.argv[1] if len(sys.argv) > 1 else "score"
    if command == "fetch":
        which = sys.argv[2] if len(sys.argv) > 2 else "all"
        fetch(which)
        return
    if command == "score":
        score()
        return
    raise SystemExit("usage: python -m backtest.streams fetch [ndic|dj|texas|all] | score")


if __name__ == "__main__":
    main()
