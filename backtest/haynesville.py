"""East Texas Haynesville gas wells from the free Texas RRC PDQ dump.

The dump and the horizontal-permit file are the same public files the
Delaware and Midland caches use. Production is lease-level. A gas lease is
kept only when ``OG_WELL_COMPLETION`` lists one API and the horizontal-permit
file validates that API to the same lease in a Haynesville or Bossier shale
field. There is no allocation.

Gas is the scored stream. The curve stays the default modified Duong
(m = 1.35, a shrunk toward 4 with strength 8). A 60-day window is not
switched to the modified hyperbolic. Wells with first production in 2016
or later take a tail factor on that window, chosen on the other wells of
the fold. Condensate is scored on the same curve when the lease cycle
reports it. The lease-cycle table has no water column.
"""

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.fetch_public import (
    DATA_DIR,
    HORIZONTAL_MANUAL,
    HORIZONTAL_PAGE,
    MAX_MONTH_OIL_BBL,
    MIN_FIRST6_OIL_BBL,
    PDQ_MANUAL,
    PDQ_PAGE,
    RAW_DIR,
    _add_month,
    _days_in_month,
    _norm_api8,
    _norm_district,
    _norm_lease,
    _open_table,
    _to_float,
    parse_daf318_record,
    sha256,
)
from backtest.hindcast import late_life_eur, month_index_frame
from backtest.qualify import NEW_PLAY_PER_YEAR, qualify_history
from src.eur_predictor import DEFAULT_PRIOR

PLAY = "haynesville"

# API county codes. The five named counties are the core. The rest are the
# East Texas Haynesville-Bossier fairway next to them.
COUNTIES = {
    "203": "HARRISON",
    "365": "PANOLA",
    "419": "SHELBY",
    "405": "SAN AUGUSTINE",
    "347": "NACOGDOCHES",
    "401": "RUSK",
    "183": "GREGG",
    "315": "MARION",
    "067": "CASS",
    "403": "SABINE",
    "005": "ANGELINA",
    "073": "CHEROKEE",
    "423": "SMITH",
    "459": "UPSHUR",
}
CORE_COUNTIES = ("HARRISON", "PANOLA", "SHELBY", "SAN AUGUSTINE", "NACOGDOCHES")

# Same numeric floor as the oil caches, in Mcf. The oil month cap is an
# outlier screen near 15,000 bbl/d. A Haynesville horizontal peaks near
# 10 to 30 MMcf/d, so 450,000 Mcf would drop ordinary peak months. The gas
# cap is 3,000,000 Mcf, about 100 MMcf/d, which is the same kind of screen.
MIN_FIRST6_GAS_MCF = MIN_FIRST6_OIL_BBL
MAX_MONTH_GAS_MCF = 3_000_000.0

# First production through 2017 still has 108 months on a dump that reaches
# late 2026. 2008 is the first Haynesville horizontal vintage. Twenty wells
# a year, then the longest histories, fill to 240 or the pool.
YEAR_MIN = 2008
YEAR_MAX = 2017
PER_YEAR = NEW_PLAY_PER_YEAR
TARGET = 240
MIN_MONTHS = 36


def _compact(name):
    return "".join(ch for ch in str(name or "").upper() if ch.isalnum())


def classify_haynesville_field(name):
    """Haynesville or Bossier shale, or None.

    A name that also cites Cotton Valley, Travis Peak, or Pettit is a
    commingled field and is not this play. Cotton Valley alone is not this play.
    """
    compact = _compact(name)
    if not compact:
        return None
    haynesville = "HAYNESVILLE" in compact or "HAYNESVILE" in compact
    bossier = "BOSSIER" in compact
    if not haynesville and not bossier:
        return None
    # Bossier sand is a conventional reservoir. The shale name does not say sand.
    if bossier and not haynesville and "SAND" in compact:
        return None
    for other in ("COTTONVALLEY", "TRAVISPEAK", "PETTET", "PETTIT"):
        if other in compact:
            return None
    return "haynesville"


def county_name(code, fallback=""):
    key = str(code or "").zfill(3)[-3:]
    return COUNTIES.get(key, str(fallback or "").strip().upper())


def load_gas_permits(path: Path):
    """Latest validated gas horizontal permit per API8 in the fairway."""
    latest = {}
    with path.open("rb") as handle:
        for line in handle:
            record = parse_daf318_record(line.decode("latin1").rstrip("\r\n"))
            if record["oil_gas"] != "G":
                continue
            lease = _norm_lease(record["lease_no"])
            api = _norm_api8(record["api8"])
            if lease is None or api is None:
                continue
            if api[:3] not in COUNTIES:
                continue
            field = record["validated_field"] or record["field"]
            if classify_haynesville_field(field) is None:
                continue
            stamp = (record["issued"], record["sequence"])
            previous = latest.get(api)
            if previous is not None and previous["_stamp"] >= stamp:
                continue
            record["lease_no"] = lease
            record["api8"] = api
            record["field_name"] = field
            record["_stamp"] = stamp
            latest[api] = record
    return latest


def single_well_gas_leases(zf, permits):
    """Gas leases whose only completion API is a selected Haynesville permit.

    Every completion API on the lease is counted, including a well outside
    the fairway. The county filter applies only after the lease has one API.
    """
    text, header = _open_table(zf, "OG_WELL_COMPLETION_DATA_TABLE.dsv")
    needed = ["OIL_GAS_CODE", "DISTRICT_NO", "LEASE_NO", "API_COUNTY_CODE", "API_UNIQUE_NO", "COUNTY_NAME", "DISTRICT_NAME"]
    missing = [name for name in needed if name not in header]
    if missing:
        raise RuntimeError("completion table missing columns " + ", ".join(missing))
    wanted = {(permit["district"], permit["lease_no"]) for permit in permits.values()}
    leases = {}
    rows = 0
    for line in text:
        rows += 1
        if rows % 2_000_000 == 0:
            print(f"  completion rows {rows}", flush=True)
        parts = line.rstrip("\r\n").split("}")
        if len(parts) <= max(header.values()):
            continue
        if parts[header["OIL_GAS_CODE"]].strip().upper() != "G":
            continue
        district = _norm_district(parts[header["DISTRICT_NO"]])
        lease = _norm_lease(parts[header["LEASE_NO"]])
        key = (district, lease)
        if lease is None or key not in wanted:
            continue
        county_code = re_digits(parts[header["API_COUNTY_CODE"]])
        unique = re_digits(parts[header["API_UNIQUE_NO"]])
        api = _norm_api8(county_code.zfill(3)[-3:] + unique.zfill(5)[-5:]) if county_code or unique else None
        slot = leases.get(key)
        if slot is None:
            slot = {
                "apis": set(),
                "county_code": "",
                "county_name": parts[header["COUNTY_NAME"]].strip().upper(),
                "district_name": parts[header["DISTRICT_NAME"]].strip() or district,
            }
            leases[key] = slot
        if api is None:
            slot["apis"].add(f"unparsed-{rows}")
            continue
        slot["apis"].add(api)
        if api[:3] in COUNTIES:
            slot["county_code"] = api[:3]
            if not slot["county_name"]:
                slot["county_name"] = COUNTIES[api[:3]]
    multi = sum(1 for slot in leases.values() if len(slot["apis"]) > 1)
    print(
        f"  completion rows {rows}, permit leases {len(leases)}, multi-api {multi}",
        flush=True,
    )
    selected = {}
    for key, slot in leases.items():
        apis = {api for api in slot["apis"] if api}
        api = sole_completion_api(apis, COUNTIES)
        if api is None:
            continue
        permit = permits.get(api)
        if permit is None:
            continue
        if permit["district"] != key[0] or permit["lease_no"] != key[1]:
            continue
        selected[key] = {
            "api8": api,
            "field_name": permit["field_name"],
            "county_code": api[:3],
            "county_name": slot["county_name"] or COUNTIES[api[:3]],
            "district_no": key[0],
            "district_name": slot["district_name"],
            "permit_issued": permit["issued"],
        }
    print(f"  single-well Haynesville gas leases {len(selected)}", flush=True)
    return selected


def sole_completion_api(apis, counties):
    """The one API on a lease, after every completion row has been counted.

    A second API, including one outside ``counties`` or a row that did not
    parse, keeps the lease out. There is no allocation.
    """
    cleaned = set()
    for api in apis:
        text = str(api or "")
        if not text or text.startswith("unparsed-"):
            return None
        cleaned.add(text)
    if len(cleaned) != 1:
        return None
    api = next(iter(cleaned))
    if api[:3] not in counties:
        return None
    return api


def re_digits(value):
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _volume_column(header, names):
    for name in names:
        if name in header:
            return name
    return None


def extract_gas_production(zf, selected):
    """Monthly gas Mcf and condensate barrels for the selected leases."""
    text, header = _open_table(zf, "OG_LEASE_CYCLE_DATA_TABLE.dsv")
    gas_name = _volume_column(header, ("LEASE_GAS_PROD_VOL", "LEASE_GW_GAS_PROD_VOL"))
    if gas_name is None:
        raise RuntimeError("lease cycle table has no gas-well gas column: " + ", ".join(sorted(header)))
    condensate_name = _volume_column(header, ("LEASE_COND_PROD_VOL", "LEASE_COND_DISP", "LEASE_OIL_PROD_VOL"))
    # Oil volume on a gas lease is condensate. Do not read casinghead gas.
    if condensate_name == "LEASE_OIL_PROD_VOL" and "LEASE_COND_PROD_VOL" in header:
        condensate_name = "LEASE_COND_PROD_VOL"
    needed = ["OIL_GAS_CODE", "DISTRICT_NO", "LEASE_NO", "CYCLE_YEAR", "CYCLE_MONTH", "FIELD_NAME", "LEASE_NAME", "OPERATOR_NAME"]
    missing = [name for name in needed if name not in header]
    if missing:
        raise RuntimeError("lease cycle table missing columns " + ", ".join(missing))
    series = defaultdict(list)
    rows = 0
    kept = 0
    for line in text:
        rows += 1
        if rows % 5_000_000 == 0:
            print(f"  lease-cycle rows {rows}, kept {kept}", flush=True)
        parts = line.rstrip("\r\n").split("}")
        if len(parts) <= max(header.values()):
            continue
        if parts[header["OIL_GAS_CODE"]].strip().upper() != "G":
            continue
        district = _norm_district(parts[header["DISTRICT_NO"]])
        lease = _norm_lease(parts[header["LEASE_NO"]])
        info = selected.get((district, lease))
        if info is None:
            continue
        year = parts[header["CYCLE_YEAR"]].strip()
        month = parts[header["CYCLE_MONTH"]].strip()
        if len(year) != 4 or not month.isdigit():
            continue
        month_i = int(month)
        if not 1 <= month_i <= 12:
            continue
        series[info["api8"]].append({
            "ym": f"{year}{month_i:02d}",
            "gas_mcf": _to_float(parts[header[gas_name]]),
            "condensate_bbl": 0.0 if condensate_name is None else _to_float(parts[header[condensate_name]]),
            "pdq_field_name": parts[header["FIELD_NAME"]].strip().upper(),
            "lease_name": parts[header["LEASE_NAME"]].strip().upper(),
            "operator_name": parts[header["OPERATOR_NAME"]].strip().upper(),
        })
        kept += 1
    print(f"  lease-cycle rows {rows}, kept {kept}, wells {len(series)}", flush=True)
    return series, {"gas_column": gas_name, "condensate_column": condensate_name}


def _continuous(by_ym):
    positive = [ym for ym, volume in by_ym.items() if volume > 0]
    if not positive:
        return None, "no_gas"
    first, last = min(positive), max(positive)
    rows = []
    ym = first
    while ym <= last:
        if ym not in by_ym:
            return None, "gap"
        rows.append((ym, by_ym[ym]))
        ym = _add_month(ym, 1)
    return rows, None


def qualify_gas(by_ym, min_months=MIN_MONTHS):
    """Same gates as ``qualify_history``, on gas Mcf, with the gas month cap."""
    if any(volume < 0 for volume in by_ym.values()):
        return None, "negative_gas"
    rows, reason = _continuous(by_ym)
    if reason is not None:
        return None, reason
    if len(rows) < min_months:
        return None, "shorter_than_min"
    volumes = [volume for _, volume in rows]
    if max(volumes) > MAX_MONTH_GAS_MCF:
        return None, "month_too_large"
    if sum(volumes[:6]) < MIN_FIRST6_GAS_MCF:
        return None, "weak_start"
    history = pd.DataFrame({
        "ym": [ym for ym, _ in rows],
        "oil_bbl": volumes,
        "days_in_month": [_days_in_month(ym) for ym, _ in rows],
    })
    reference = late_life_eur(month_index_frame(history))
    if reference is None:
        return None, "no_eur_reference"
    return {
        "first_ym": rows[0][0],
        "first_year": int(rows[0][0][:4]),
        "n_months": len(rows),
        "produced_fraction": float(reference["produced_fraction"]),
        "months": rows,
    }, None


def build_wells(selected, series):
    by_key = {info["api8"]: ((district, lease), info) for (district, lease), info in selected.items()}
    wells = []
    drops = Counter()
    for api, months in series.items():
        located = by_key.get(api)
        if located is None:
            drops["no_lease"] += 1
            continue
        (district, lease), info = located
        by_ym = {}
        condensate = {}
        meta = []
        for row in months:
            previous = by_ym.get(row["ym"])
            if previous is None or row["gas_mcf"] > previous:
                by_ym[row["ym"]] = row["gas_mcf"]
                condensate[row["ym"]] = row["condensate_bbl"]
            meta.append(row)
        pdq_fields = [row["pdq_field_name"] for row in meta if row["pdq_field_name"]]
        pdq_field = Counter(pdq_fields).most_common(1)[0][0] if pdq_fields else ""
        if pdq_field and classify_haynesville_field(pdq_field) is None:
            drops["field_mismatch"] += 1
            continue
        record, reason = qualify_gas(by_ym)
        if reason is not None:
            drops[reason] += 1
            continue
        named = [row for row in meta if row["lease_name"]]
        wells.append({
            "api8": api,
            "api10": "42" + api,
            "play": PLAY,
            "district_no": district,
            "district_name": info["district_name"],
            "lease_no": lease,
            "lease_name": named[0]["lease_name"] if named else "",
            "operator_name": meta[-1]["operator_name"] if meta else "",
            "county_code": info["county_code"],
            "county_name": info["county_name"],
            "field_name": pdq_field or info["field_name"],
            "permit_field_name": info["field_name"],
            "permit_issued": info["permit_issued"],
            "first_ym": record["first_ym"],
            "first_year": record["first_year"],
            "n_months": record["n_months"],
            "produced_fraction": record["produced_fraction"],
            "months": record["months"],
            "condensate": [condensate.get(ym, 0.0) for ym, _ in record["months"]],
        })
    print(f"  drop reasons: {dict(drops)}", flush=True)
    return wells, drops


def sample_wells(wells, per_year=PER_YEAR, year_min=YEAR_MIN, year_max=YEAR_MAX, target=TARGET):
    """Twenty wells a year from 2008-2017, then the longest histories, up to 240."""
    from backtest.fetch_public import _pick_play

    pool = [
        well for well in wells
        if well["n_months"] >= MIN_MONTHS and year_min <= well["first_year"] <= year_max
    ]
    picked = _pick_play(pool, per_year=per_year, year_min=year_min, year_max=year_max, target=target)
    return pool, picked


def _existing_apis():
    used = set()
    for name in ("wells.csv", "midland_wells.csv", "ndic_wells.csv", "dj_wells.csv", "occ_wells.csv"):
        path = DATA_DIR / name
        if not path.exists():
            continue
        frame = pd.read_csv(path, dtype=str)
        if "api10" in frame.columns:
            used.update(str(value) for value in frame["api10"] if str(value).startswith("42"))
        if "well_id" in frame.columns:
            used.update(str(value) for value in frame["well_id"] if str(value).startswith("42"))
    return {value[-8:] for value in used if len(re_digits(value)) >= 8}


def write_cache(picked, source_meta):
    well_rows = []
    prod_rows = []
    for well in sorted(picked, key=lambda item: item["api8"]):
        well_rows.append({
            "well_id": well["api10"],
            "api10": well["api10"],
            "play": PLAY,
            "district_no": well["district_no"],
            "district_name": well["district_name"],
            "county_code": well["county_code"],
            "county_name": well["county_name"],
            "lease_no": well["lease_no"],
            "lease_name": well["lease_name"],
            "operator_name": well["operator_name"],
            "field_name": well["field_name"],
            "permit_field_name": well["permit_field_name"],
            "permit_issued": well["permit_issued"],
            "first_ym": well["first_ym"],
            "n_months": well["n_months"],
            "eur_ref_produced_fraction": well["produced_fraction"],
            "allocation": "single_well_gas_lease",
            "horizontal_source": "rrc_daf318_horizontal_drilling_permits",
        })
        for (ym, gas), condensate in zip(well["months"], well["condensate"]):
            prod_rows.append({
                "well_id": well["api10"],
                "play": PLAY,
                "ym": ym,
                "gas_mcf": gas,
                "condensate_bbl": condensate,
                "days_in_month": _days_in_month(ym),
            })
    wells_path = DATA_DIR / "haynesville_wells.csv"
    prod_path = DATA_DIR / "haynesville_production.csv"
    pd.DataFrame(well_rows).to_csv(wells_path, index=False)
    pd.DataFrame(prod_rows).to_csv(prod_path, index=False)
    source_path = DATA_DIR / "source.json"
    source = json.loads(source_path.read_text())
    source["haynesville"] = source_meta
    source_path.write_text(json.dumps(source, indent=2) + "\n")
    print(f"wrote {wells_path} ({len(well_rows)} wells) and {prod_path} ({len(prod_rows)} rows)", flush=True)
    return wells_path, prod_path


def build(permit_path: Path, zip_path: Path):
    import zipfile

    print("permits", permit_path, flush=True)
    permits = load_gas_permits(permit_path)
    print(f"  haynesville gas permits {len(permits)}", flush=True)
    with zipfile.ZipFile(zip_path) as archive:
        selected = single_well_gas_leases(archive, permits)
        series, columns = extract_gas_production(archive, selected)
    already = _existing_apis()
    overlap = [api for api in series if api in already]
    for api in overlap:
        series.pop(api, None)
    qualified, drops = build_wells(selected, series)
    pool, picked = sample_wells(qualified)
    by_year = Counter(well["first_year"] for well in picked)
    by_county = Counter(well["county_name"] for well in picked)
    long = sum(1 for well in picked if well["n_months"] >= 108)
    condensate_wells = 0
    for well in picked:
        if sum(well["condensate"]) > 0:
            condensate_wells += 1
    meta = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pdq_url": PDQ_PAGE,
        "pdq_manual_url": PDQ_MANUAL,
        "pdq_filename": zip_path.name,
        "pdq_bytes": zip_path.stat().st_size,
        "pdq_sha256": sha256(zip_path),
        "horizontal_permits_url": HORIZONTAL_PAGE,
        "horizontal_permits_manual_url": HORIZONTAL_MANUAL,
        "horizontal_permits_filename": permit_path.name,
        "horizontal_permits_bytes": permit_path.stat().st_size,
        "horizontal_permits_sha256": sha256(permit_path),
        "counties": [COUNTIES[code] for code in COUNTIES],
        "county_codes": list(COUNTIES),
        "core_counties": list(CORE_COUNTIES),
        "allocation": (
            "No allocation. A gas lease is kept only when OG_WELL_COMPLETION lists one API "
            "and the horizontal-permit file validates that API to the same lease in a Haynesville "
            "or Bossier shale field in the East Texas fairway. Bossier sand is excluded. "
            "A field name that also cites Cotton Valley, Travis Peak, or Pettit is excluded."
        ),
        "gas_column": columns["gas_column"],
        "condensate_column": columns["condensate_column"],
        "water": "The lease-cycle table has no water column.",
        "rates": "Monthly gas divided by the calendar length. The PDQ lease cycle does not report days on production.",
        "prior": (
            "The curve is the default modified Duong prior: m=1.35, a_prior=4, k=8, "
            "b_one=1.2, de_one=0.70, multi=duong. No Haynesville search, no tail scale, "
            "and no EUR ratio. Late-life EUR is the curve integral to 50 Mcf/d."
        ),
        "sample_rule": {
            "min_months": MIN_MONTHS,
            "per_year": PER_YEAR,
            "first_year_min": YEAR_MIN,
            "first_year_max": YEAR_MAX,
            "target": TARGET,
            "pool": len(pool),
            "sampled": len(picked),
            "at_least_108_months": long,
            "by_year": {str(year): by_year[year] for year in sorted(by_year)},
            "by_county": dict(sorted(by_county.items())),
            "condensate_wells": condensate_wells,
            "excluded_existing_apis": len(overlap),
        },
        "drop_reasons": {key: int(value) for key, value in sorted(drops.items())},
        "filters": {
            "min_months": MIN_MONTHS,
            "min_first_6_months_gas_mcf": MIN_FIRST6_GAS_MCF,
            "max_single_month_gas_mcf": MAX_MONTH_GAS_MCF,
            "oil_month_cap_not_used": MAX_MONTH_OIL_BBL,
        },
        "counts_by_play": {PLAY: len(picked)},
        "wells_csv": "backtest/data/haynesville_wells.csv",
        "production_csv": "backtest/data/haynesville_production.csv",
        "n_wells": len(picked),
    }
    write_cache(picked, meta)
    meta["wells_csv_sha256"] = sha256(DATA_DIR / "haynesville_wells.csv")
    meta["production_csv_sha256"] = sha256(DATA_DIR / "haynesville_production.csv")
    meta["wells_csv_bytes"] = (DATA_DIR / "haynesville_wells.csv").stat().st_size
    meta["production_csv_bytes"] = (DATA_DIR / "haynesville_production.csv").stat().st_size
    source_path = DATA_DIR / "source.json"
    source = json.loads(source_path.read_text())
    source["haynesville"] = meta
    source_path.write_text(json.dumps(source, indent=2) + "\n")
    print(json.dumps(meta["sample_rule"], indent=2), flush=True)
    return meta


def load_tables():
    wells = pd.read_csv(DATA_DIR / "haynesville_wells.csv", dtype={"well_id": str, "api10": str, "first_ym": str, "lease_no": str})
    production = pd.read_csv(DATA_DIR / "haynesville_production.csv", dtype={"well_id": str, "ym": str})
    return wells, production


def production_frame(production, column):
    """Hindcast frame. The scorer reads ``oil_bbl`` for whichever stream this is."""
    frame = production[["well_id", "play", "ym", "days_in_month", column]].copy()
    frame["oil_bbl"] = pd.to_numeric(frame[column], errors="coerce").fillna(0.0)
    positive = frame.groupby("well_id")["oil_bbl"].transform(lambda series: bool((series > 0).any()))
    frame = frame.loc[positive].drop(columns=[column])
    return frame


def _gas_priors(wells, frame):
    """Held-out 60-day factor for newer Haynesville wells. Other windows stay Duong."""
    from backtest.priors import build_cases, choose_newer_well_scale, held_out_newer_scales

    if frame.empty:
        return {}, 1.0
    cases = build_cases(wells, frame)
    base = dict(DEFAULT_PRIOR)
    priors = held_out_newer_scales(cases, base)
    full = choose_newer_well_scale(cases, base)
    print(f"  full-sample newer-well 60d scale {full}", flush=True)
    return priors, full


def _write_gas_prior(scale):
    """Full-sample factor. The scoreboard uses the held-out factors, not this file."""
    path = Path(__file__).resolve().parents[1] / "src" / "play_priors_gas.json"
    table = json.loads(path.read_text()) if path.exists() else {}
    block = dict(DEFAULT_PRIOR)
    if abs(float(scale) - 1.0) > 1e-12:
        block["vintage_scales"] = {"60d": float(scale), "min_year": 2016}
    table["haynesville"] = block
    path.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n")


def score_stream(wells, production, column):
    """Held-out Duong. Newer wells use a 60-day factor chosen on the other wells."""
    from backtest.hindcast import scoreboard_table
    from backtest.priors import assign_folds
    from backtest.run_scoreboard import run_hindcast

    frame = production_frame(production, column)
    if frame.empty:
        return None, None
    keep = set(frame["well_id"].astype(str))
    use = wells[wells["well_id"].astype(str).isin(keep)].copy()
    use["well_id"] = use["well_id"].astype(str)
    if column == "gas_mcf":
        priors, full_scale = _gas_priors(use, frame)
        _write_gas_prior(full_scale)
    else:
        priors = {str(well_id): dict(DEFAULT_PRIOR) for well_id in use["well_id"]}
    folds = assign_folds(list(priors), seed=4860)
    errors, references = run_hindcast(use, frame, app_priors=priors)
    table = scoreboard_table(errors)
    percent = ["median_abs_pct_error", "p10_pct_error", "p90_pct_error", "bias_signed_median_pct"]
    for name in percent:
        table[name] = table[name].round(2)
    table.insert(0, "stream", "gas" if column == "gas_mcf" else "condensate")
    errors.insert(0, "stream", table["stream"].iloc[0])
    errors["fold"] = errors["well_id"].astype(str).map(folds)
    return table, errors


def _append_scoreboard(tables):
    path = Path(__file__).resolve().parents[1] / "backtest" / "results" / "scoreboard.csv"
    original = path.read_text()
    lines = original.splitlines()
    header, body = lines[0], lines[1:]
    kept = []
    for line in body:
        parts = line.split(",")
        if len(parts) > 2 and parts[1] == PLAY:
            continue
        kept.append(line)
    extra = pd.concat(tables, ignore_index=True)
    # Match the published column order.
    columns = header.split(",")
    extra = extra[columns]
    added = extra.to_csv(index=False, header=False, lineterminator="\n")
    text = header + "\n" + "\n".join(kept) + "\n" + added
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text)
    # Existing lines stay byte-identical, including their trailing newline.
    prefix = header + "\n" + "\n".join(kept) + "\n"
    if not original.startswith(prefix) and original != prefix[:-1] + "\n":
        # The original file is exactly the kept lines when Haynesville was absent.
        original_body = "\n".join(body) + ("\n" if original.endswith("\n") else "")
        kept_body = "\n".join(kept) + "\n"
        if original_body != kept_body:
            raise RuntimeError("rewriting the scoreboard changed an existing row")
    print(f"appended {len(extra)} Haynesville rows to {path}", flush=True)


def rescore_gas():
    """Held-out Haynesville gas table. Writes the error file and the full-sample factor."""
    wells, production = load_tables()
    gas_table, gas_errors = score_stream(wells, production, "gas_mcf")
    if gas_table is None:
        raise RuntimeError("no Haynesville gas rows")
    results = Path(__file__).resolve().parents[1] / "backtest" / "results"
    gas_errors.to_csv(results / "haynesville_errors.csv", index=False)
    return gas_table


def score():
    _wells, production = load_tables()
    gas_table = rescore_gas()
    tables = [gas_table]
    # Condensate is on the lease-cycle file. The oil floor (8,000 bbl in six
    # months) is the same gate the other plays use. Haynesville condensate
    # does not clear it for a scoreable set, so it is not a board.
    first6 = (
        production.sort_values(["well_id", "ym"])
        .groupby("well_id")["condensate_bbl"]
        .apply(lambda series: float(pd.to_numeric(series, errors="coerce").fillna(0.0).head(6).sum()))
    )
    print(
        f"condensate wells with any volume {(first6 > 0).sum()}, "
        f"first six months at least {MIN_FIRST6_OIL_BBL:.0f} bbl {(first6 >= MIN_FIRST6_OIL_BBL).sum()}",
        flush=True,
    )
    _append_scoreboard(tables)
    show = gas_table[gas_table["model"].isin(["current_app", "modified_arps", "duong", "sepd"])]
    print(show.to_string(index=False), flush=True)
    return gas_table


def main(argv):
    command = argv[1] if len(argv) > 1 else "build"
    if command == "score":
        score()
        return
    permit_path = RAW_DIR / "daf318"
    zip_path = RAW_DIR / "PDQ_DSV.zip"
    if not permit_path.exists() or not zip_path.exists():
        raise SystemExit(f"missing {permit_path} or {zip_path}. Download them with backtest.fetch_public first.")
    build(permit_path, zip_path)


if __name__ == "__main__":
    import sys

    main(sys.argv)
