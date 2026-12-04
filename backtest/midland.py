"""Midland Basin Spraberry and Wolfcamp horizontals from the public RRC dump.

Same files as the Delaware cache: the PDQ lease-cycle zip and the daf318
horizontal-permit file. An oil lease is kept only when the completion table
lists one API, that API sits in Midland, Martin, Howard, Glasscock, Upton,
or Reagan, and the horizontal permit validates that API to the same lease in
a Spraberry or Wolfcamp field. Clear Fork field names are not that play.
Nothing is allocated. Leases already in the Delaware cache are not repeated.

``python -m backtest.fetch_public --only midland`` rebuilds this cache and
does not rewrite ``wells.csv`` or ``production.csv``.
"""

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.fetch_public import (
    DATA_DIR,
    HORIZONTAL_MANUAL,
    HORIZONTAL_PAGE,
    PDQ_MANUAL,
    PDQ_PAGE,
    _days_in_month,
    _norm_api8,
    _norm_district,
    _norm_lease,
    _open_table,
    _pick_play,
    _to_float,
    download_godrive_file,
    parse_daf318_record,
    sha256,
)
from backtest.qualify import (
    NEW_PLAY_MIN_MONTHS,
    NEW_PLAY_PER_YEAR,
    NEW_PLAY_YEAR_MAX,
    NEW_PLAY_YEAR_MIN,
    qualify_history,
)

# Same vintage and history gates as the 120-well Midland sample. The longer
# fill is what the 812-well public pool can support. DJ Basin stays at 120.
MIDLAND_TARGET = 240

# API county code -> name. These six are the Midland Basin counties in the sample.
MIDLAND_COUNTIES = {
    "173": "GLASSCOCK",
    "227": "HOWARD",
    "317": "MARTIN",
    "329": "MIDLAND",
    "383": "REAGAN",
    "461": "UPTON",
}
# RRC internal numbers that cover those counties: 09 = 7C, 10 = 08, 11 = 8A.
MIDLAND_DISTRICTS = {"09", "10", "11"}
DISTRICT_NAME = {"09": "7C", "10": "08", "11": "8A"}
PLAY = "midland"


def classify_midland_field(field_name):
    """Spraberry, Wolfcamp, or both. Clear Fork and Bone Spring are not this play."""
    name = (field_name or "").upper()
    if "BONE SPRING" in name or "BONE SPRINGS" in name:
        return None
    if "CLEAR FORK" in name or "CLEARFORK" in name or "CL. FK" in name:
        return None
    spraberry = "SPRABERRY" in name
    wolfcamp = "WOLFCAMP" in name or "WLFCP" in name
    if spraberry and wolfcamp:
        return "spraberry_wolfcamp"
    if spraberry:
        return "spraberry"
    if wolfcamp:
        return "wolfcamp"
    return None


def _formations_match(permit_formation, production_formation):
    """True when both names are Spraberry and/or Wolfcamp and agree.

    ``None`` is an unclassified name (Clear Fork, Bone Spring, or anything
    else). A blank production field is handled by the caller and is not
    passed here. An unclassified name does not match.
    """
    if production_formation is None or permit_formation is None:
        return False
    if permit_formation == production_formation:
        return True
    # A combined Spraberry-Wolfcamp field name agrees with either bench.
    pair = {permit_formation, production_formation}
    return "spraberry_wolfcamp" in pair and pair <= {"spraberry", "wolfcamp", "spraberry_wolfcamp"}


def load_midland_permits(path: Path):
    """Latest validated oil horizontal permit per API8 in the six counties."""
    latest = {}
    with path.open("rb") as handle:
        for line in handle:
            record = parse_daf318_record(line.decode("latin1").rstrip("\r\n"))
            if record["oil_gas"] != "O":
                continue
            county = record["county"]
            if county not in set(MIDLAND_COUNTIES.values()):
                continue
            if record["district"] not in MIDLAND_DISTRICTS:
                continue
            lease = _norm_lease(record["lease_no"])
            api = _norm_api8(record["api8"])
            if lease is None or api is None:
                continue
            if api[:3] not in MIDLAND_COUNTIES:
                continue
            formation = classify_midland_field(record["validated_field"] or record["field"])
            if formation is None:
                continue
            stamp = (record["issued"], record["sequence"])
            previous = latest.get(api)
            if previous is not None and previous["_stamp"] >= stamp:
                continue
            record["formation"] = formation
            record["lease_no"] = lease
            record["api8"] = api
            record["field_name"] = record["validated_field"] or record["field"]
            record["_stamp"] = stamp
            latest[api] = record
    return latest


def single_well_midland_leases(zf, permits):
    """Oil leases in 7C/08/8A whose only completion API is a selected Midland horizontal."""
    text, header = _open_table(zf, "OG_WELL_COMPLETION_DATA_TABLE.dsv")
    needed = ["OIL_GAS_CODE", "DISTRICT_NO", "LEASE_NO", "API_COUNTY_CODE", "API_UNIQUE_NO", "COUNTY_NAME", "DISTRICT_NAME"]
    missing = [name for name in needed if name not in header]
    if missing:
        raise RuntimeError("completion table missing columns " + ", ".join(missing))
    leases = {}
    rows = 0
    for line in text:
        rows += 1
        if rows % 2_000_000 == 0:
            print(f"  completion rows {rows}", flush=True)
        parts = line.rstrip("\r\n").split("}")
        if len(parts) <= max(header.values()):
            continue
        if parts[header["OIL_GAS_CODE"]].strip().upper() != "O":
            continue
        district = _norm_district(parts[header["DISTRICT_NO"]])
        if district not in MIDLAND_DISTRICTS:
            continue
        lease = _norm_lease(parts[header["LEASE_NO"]])
        if lease is None:
            continue
        county_code = re.sub(r"\D", "", parts[header["API_COUNTY_CODE"]])
        unique = re.sub(r"\D", "", parts[header["API_UNIQUE_NO"]])
        api = _norm_api8(county_code.zfill(3)[-3:] + unique.zfill(5)[-5:]) if county_code or unique else None
        key = (district, lease)
        slot = leases.get(key)
        if slot is None:
            slot = {
                "apis": set(),
                "county_code": "",
                "county_name": parts[header["COUNTY_NAME"]].strip().upper(),
                "district_name": parts[header["DISTRICT_NAME"]].strip() or DISTRICT_NAME.get(district, district),
            }
            leases[key] = slot
        if api:
            slot["apis"].add(api)
            if api[:3] in MIDLAND_COUNTIES:
                slot["county_code"] = api[:3]
                if not slot["county_name"]:
                    slot["county_name"] = MIDLAND_COUNTIES[api[:3]]
    print(f"  completion rows {rows}, district 7C/08/8A oil leases {len(leases)}", flush=True)
    selected = {}
    for key, slot in leases.items():
        apis = {api for api in slot["apis"] if api}
        if len(apis) != 1:
            continue
        api = next(iter(apis))
        if api[:3] not in MIDLAND_COUNTIES:
            continue
        permit = permits.get(api)
        if permit is None:
            continue
        if permit["district"] != key[0] or permit["lease_no"] != key[1]:
            continue
        selected[key] = {
            "api8": api,
            "formation": permit["formation"],
            "field_name": permit["field_name"],
            "county_code": api[:3],
            "county_name": slot["county_name"] or MIDLAND_COUNTIES[api[:3]],
            "district_name": slot["district_name"],
            "permit_issued": permit["issued"],
        }
    print(f"  single-well Midland horizontals {len(selected)}", flush=True)
    return selected


def extract_midland_production(zf, selected):
    text, header = _open_table(zf, "OG_LEASE_CYCLE_DATA_TABLE.dsv")
    needed = ["OIL_GAS_CODE", "DISTRICT_NO", "LEASE_NO", "CYCLE_YEAR", "CYCLE_MONTH", "LEASE_OIL_PROD_VOL", "FIELD_NAME", "LEASE_NAME", "OPERATOR_NAME"]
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
        if parts[header["OIL_GAS_CODE"]].strip().upper() != "O":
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
            "oil_bbl": _to_float(parts[header["LEASE_OIL_PROD_VOL"]]),
            "pdq_field_name": parts[header["FIELD_NAME"]].strip().upper(),
            "lease_name": parts[header["LEASE_NAME"]].strip().upper(),
            "operator_name": parts[header["OPERATOR_NAME"]].strip().upper(),
        })
        kept += 1
    print(f"  lease-cycle rows {rows}, kept {kept}, wells {len(series)}", flush=True)
    return series


def build_midland_wells(selected, series, already_used):
    by_key = {info["api8"]: ((district, lease), info) for (district, lease), info in selected.items()}
    wells = []
    drops = Counter()
    for api, months in series.items():
        located = by_key.get(api)
        if located is None:
            drops["no_lease"] += 1
            continue
        if api in already_used:
            drops["already_in_delaware_cache"] += 1
            continue
        (district, lease), info = located
        by_ym = {}
        meta = []
        for row in months:
            previous = by_ym.get(row["ym"])
            if previous is None or row["oil_bbl"] > previous:
                by_ym[row["ym"]] = row["oil_bbl"]
            meta.append(row)
        record, reason = qualify_history(by_ym, min_months=NEW_PLAY_MIN_MONTHS)
        if reason is not None:
            drops[reason] += 1
            continue
        pdq_fields = [row["pdq_field_name"] for row in meta if row["pdq_field_name"]]
        pdq_field = Counter(pdq_fields).most_common(1)[0][0] if pdq_fields else ""
        production_formation = classify_midland_field(pdq_field) if pdq_field else None
        if pdq_field and not _formations_match(info["formation"], production_formation):
            drops["field_mismatch"] += 1
            continue
        named = [row for row in meta if row["lease_name"]]
        wells.append({
            "api8": api,
            "api10": "42" + api,
            "play": PLAY,
            "formation": info["formation"],
            "district_no": district,
            "district_name": info["district_name"],
            "lease_no": lease,
            "lease_name": named[0]["lease_name"] if named else "",
            "operator_name": meta[-1]["operator_name"] if meta else "",
            "county_name": info["county_name"],
            "field_name": pdq_field or info["field_name"],
            "permit_field_name": info["field_name"],
            "permit_issued": info["permit_issued"],
            "first_ym": record["first_ym"],
            "first_year": record["first_year"],
            "n_months": record["n_months"],
            "produced_fraction": record["produced_fraction"],
            "tail_was_floored": record["tail_was_floored"],
            "months": [(row["ym"], row["oil_bbl"]) for row in record["months"]],
        })
    print(f"  drop reasons: {dict(drops)}", flush=True)
    return wells, drops


def _existing_delaware_apis(data_dir: Path):
    path = data_dir / "wells.csv"
    if not path.exists():
        return set()
    frame = pd.read_csv(path, dtype={"well_id": str})
    return set(frame["well_id"].astype(str))


def _write_integer_frame(frame, path):
    out = frame.copy()
    for column in ("oil_bbl", "days_in_month", "n_months"):
        if column not in out.columns:
            continue
        numeric = pd.to_numeric(out[column], errors="coerce")
        if numeric.notna().all() and (numeric % 1 == 0).all():
            out[column] = numeric.astype("int64")
    out.to_csv(path, index=False)


def write_midland_cache(wells, source, data_dir: Path):
    data_dir.mkdir(parents=True, exist_ok=True)
    well_rows = []
    prod_rows = []
    for well in sorted(wells, key=lambda item: item["api8"]):
        well_rows.append({
            "well_id": well["api8"],
            "api10": well["api10"],
            "play": well["play"],
            "formation": well["formation"],
            "district_no": well["district_no"],
            "district_name": well["district_name"],
            "county_name": well["county_name"],
            "lease_no": well["lease_no"],
            "lease_name": well["lease_name"],
            "operator_name": well["operator_name"],
            "field_name": well["field_name"],
            "permit_field_name": well["permit_field_name"],
            "permit_issued": well["permit_issued"],
            "first_ym": well["first_ym"],
            "n_months": well["n_months"],
            "eur_ref_produced_fraction": round(well["produced_fraction"], 4),
            "allocation": "single_well_lease",
            "horizontal_source": "rrc_daf318_horizontal_drilling_permits",
        })
        for ym, oil in well["months"]:
            prod_rows.append({
                "well_id": well["api8"],
                "play": well["play"],
                "ym": ym,
                "oil_bbl": oil,
                "days_in_month": _days_in_month(ym),
            })
    wells_path = data_dir / "midland_wells.csv"
    prod_path = data_dir / "midland_production.csv"
    _write_integer_frame(pd.DataFrame(well_rows), wells_path)
    _write_integer_frame(pd.DataFrame(prod_rows), prod_path)
    source["wells_csv"] = "backtest/data/midland_wells.csv"
    source["production_csv"] = "backtest/data/midland_production.csv"
    source["n_wells"] = len(well_rows)
    source["n_production_rows"] = len(prod_rows)
    source_path = data_dir / "source.json"
    existing = json.loads(source_path.read_text()) if source_path.exists() else {}
    existing["midland"] = source
    source_path.write_text(json.dumps(existing, indent=2) + "\n")
    print(f"wrote {wells_path} ({len(well_rows)} wells) and {prod_path} ({len(prod_rows)} rows)", flush=True)


def _merge_source_counts(wells):
    by_formation = Counter(well["formation"] for well in wells)
    by_county = Counter(well["county_name"] for well in wells)
    by_year = Counter(str(well["first_year"]) for well in wells)
    return {
        "by_formation": dict(sorted(by_formation.items())),
        "by_county": dict(sorted(by_county.items())),
        "by_year": dict(sorted(by_year.items())),
    }


def rebuild_midland_cache(raw_dir: Path, data_dir: Path = DATA_DIR):
    import zipfile

    raw_dir.mkdir(parents=True, exist_ok=True)
    pdq_path = raw_dir / "PDQ_DSV.zip"
    permits_path = raw_dir / "daf318"
    download_godrive_file(HORIZONTAL_PAGE, permits_path)
    download_godrive_file(PDQ_PAGE, pdq_path)
    print("indexing Midland horizontal permits", flush=True)
    permits = load_midland_permits(permits_path)
    print(f"  validated Midland horizontal oil APIs {len(permits)}", flush=True)
    print("reading PDQ completion table", flush=True)
    with zipfile.ZipFile(pdq_path) as zf:
        selected = single_well_midland_leases(zf, permits)
        print("reading PDQ lease-cycle production", flush=True)
        series = extract_midland_production(zf, selected)
    already = _existing_delaware_apis(data_dir)
    print("building monthly series", flush=True)
    wells, drops = build_midland_wells(selected, series, already)
    pool = [
        well for well in wells
        if well["n_months"] >= NEW_PLAY_MIN_MONTHS
        and NEW_PLAY_YEAR_MIN <= well["first_year"] <= NEW_PLAY_YEAR_MAX
    ]
    print(f"  qualified {len(wells)}, vintage pool {len(pool)}", flush=True)
    from backtest.fetch_public import _cached_well_ids, _retain_cached_wells

    previous_ids = _cached_well_ids(data_dir / "midland_wells.csv")
    sample = _pick_play(
        pool,
        NEW_PLAY_PER_YEAR,
        NEW_PLAY_YEAR_MIN,
        NEW_PLAY_YEAR_MAX,
        target=MIDLAND_TARGET,
    )
    sample, forced, missing = _retain_cached_wells(sample, pool, previous_ids, "api8")
    if forced:
        print(f"  kept {len(forced)} previous Midland wells the fill would have dropped", flush=True)
    if missing:
        print(f"  previous Midland wells no longer in the vintage pool: {missing}", flush=True)
    counts = _merge_source_counts(sample)
    pool_years = Counter(str(well["first_year"]) for well in pool)
    print(f"  sample {len(sample)} {counts}", flush=True)
    floored = sum(1 for well in sample if well["tail_was_floored"])
    source = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pdq_url": PDQ_PAGE,
        "pdq_manual_url": PDQ_MANUAL,
        "pdq_filename": "PDQ_DSV.zip",
        "pdq_bytes": pdq_path.stat().st_size,
        "pdq_sha256": sha256(pdq_path),
        "horizontal_permits_url": HORIZONTAL_PAGE,
        "horizontal_permits_manual_url": HORIZONTAL_MANUAL,
        "horizontal_permits_filename": "daf318",
        "horizontal_permits_bytes": permits_path.stat().st_size,
        "horizontal_permits_sha256": sha256(permits_path),
        "counties": [MIDLAND_COUNTIES[code] for code in ("329", "317", "227", "173", "461", "383")],
        "county_codes": ["329", "317", "227", "173", "461", "383"],
        "districts_scanned": "RRC internal 09 (District 7C), 10 (District 08), and 11 (District 8A)",
        "allocation": (
            "No allocation. An oil lease is kept only when OG_WELL_COMPLETION lists one API "
            "and the horizontal-permit file validates that same API to the same lease in a "
            "Spraberry or Wolfcamp field in Midland, Martin, Howard, Glasscock, Upton, or Reagan. "
            "Clear Fork field names are excluded. An API already in the Delaware cache is not repeated."
        ),
        "sample_rule": {
            "min_months": NEW_PLAY_MIN_MONTHS,
            "per_year": NEW_PLAY_PER_YEAR,
            "first_year_min": NEW_PLAY_YEAR_MIN,
            "first_year_max": NEW_PLAY_YEAR_MAX,
            "target": MIDLAND_TARGET,
            "retained_previous_ids": len(previous_ids),
            "forced_back": forced,
            "missing_from_qualified_pool": missing,
            "pool": len(pool),
            "pool_by_year": dict(sorted(pool_years.items())),
            "sampled": len(sample),
            **counts,
        },
        "counts_by_play": {PLAY: len(sample)},
        "drop_reasons": dict(drops),
        "qualified_before_vintage": len(wells),
        "tail_floor_wells": floored,
        "filters": {
            "min_months": NEW_PLAY_MIN_MONTHS,
            "min_first_6_months_oil_bbl": 8000.0,
            "max_single_month_oil_bbl": 450000.0,
            "excluded_field_names": "Clear Fork and Bone Spring. Names that cite Spraberry or Wolfcamp stay.",
            "excluded_existing_delaware_apis": "well ids already in backtest/data/wells.csv",
        },
    }
    write_midland_cache(sample, source, data_dir)
    return sample
