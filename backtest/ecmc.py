"""DJ Basin horizontal Niobrara and Codell wells from free Colorado ECMC files.

ECMC was the Colorado Oil and Gas Conservation Commission. The files are the
public production reports, the well-spots shapefile, and the directional
bottom-hole shapefile. No login. Production is one API and sidetrack, so
nothing is allocated across wells.

A well is in the pool when the bottom-hole file calls the wellbore Horizontal
and Actual, the well-spots class is OW (oil), the county is in the Colorado
DJ Basin, and every month with oil is a Niobrara/Codell formation code.
Fort Hays and Carlile are kept when they are named with Niobrara or Codell.
J Sand, Sussex, Dakota, Shannon, and Greenhorn are not.

``python -m backtest.fetch_public --only dj`` rebuilds this cache.
"""

import csv
import io
import json
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.fetch_public import _pick_play, sha256
from backtest.qualify import (
    NEW_PLAY_MIN_MONTHS,
    NEW_PLAY_PER_YEAR,
    NEW_PLAY_TARGET,
    NEW_PLAY_YEAR_MAX,
    NEW_PLAY_YEAR_MIN,
    qualify_history,
)

PAGE_URL = "https://ecmc.colorado.gov/data-maps-reports/downloadable-data-documents"
WELLS_URL = "https://ecmc.state.co.us/documents/data/downloads/gis/WELLS_SHP.ZIP"
BHL_URL = "https://ecmc.state.co.us/documents/data/downloads/gis/DIRECTIONAL_BOTTOMHOLE_LOCATIONS_SHP.ZIP"
FORMATION_LIST_URL = "https://ecmc.state.co.us/documents/about/COGIS_Help/formation_list.pdf"
PRODUCTION_URL = "https://ecmc.state.co.us/documents/data/downloads/production/{name}"
PLAY = "dj_basin"

# Colorado DJ Basin counties, API county code to name.
DJ_COUNTIES = {
    "001": "ADAMS",
    "005": "ARAPAHOE",
    "013": "BOULDER",
    "014": "BROOMFIELD",
    "031": "DENVER",
    "039": "ELBERT",
    "069": "LARIMER",
    "075": "LOGAN",
    "087": "MORGAN",
    "121": "WASHINGTON",
    "123": "WELD",
}

# Niobrara, Codell, and the Fort Hays / Carlile names operators use for that
# same horizontal package. Codes that also name J Sand, Sussex, Dakota,
# Shannon, or Greenhorn are not in this set.
ACCEPT_FORMATIONS = {
    "NBRR": "NIOBRARA",
    "CODL": "CODELL",
    "NB-CD": "NIOBRARA-CODELL",
    "NB-FH": "NIOBRARA-FT HAYS",
    "NBFHC": "NIOBRARA-FT HAYS-CODELL",
    "CD-FH": "CODELL-FORT HAYS",
    "CD-CRL": "CODELL-CARLILE",
    "CLCDFH": "CARLILE-CODELL-FORT HAYS",
    "CLNBFH": "CARLILE-NIOBRARA-FORT HAYS",
    "NFCC": "NIOBRARA-FORT HAYS-CODELL-CARLILE",
    "NBCDCL": "NIOBRARA-CODELL-CARLILE",
    "NB-SR": "NIOBRARA-SHARON SPRINGS",
    "FTHYS": "FORT HAYS",
    "NB-TM": "NIOBRARA-TIMPAS",
    "N-T-C": "NIOBRARA-TIMPAS-CODELL",
}

# Annual reports plus the rolling file that carries the current year and
# late revisions. 2009-2011 are read so a well already producing then is not
# labeled as a 2012 start. The earliest file month is left-censored.
PRODUCTION_FILES = tuple(
    [(f"{year}_prod_reports.zip", f"{year}_prod_reports.zip") for year in range(2009, 2026)]
    + [("monthly_prod.csv", "monthly_prod.csv")]
)
LEFT_CENSOR_YM = "200901"


def formation_bench(code):
    """Niobrara, Codell, or the commingled package. Unknown codes return None."""
    if code not in ACCEPT_FORMATIONS:
        return None
    if code in {"CODL", "CD-FH", "CD-CRL", "CLCDFH"}:
        return "codell"
    if code in {"NBRR", "NB-FH", "NB-SR", "FTHYS"}:
        return "niobrara"
    return "niobrara_codell"


def _download(url, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=180) as response:
        expected = int(response.headers.get("Content-Length") or 0)
        if dest.exists() and expected and dest.stat().st_size == expected:
            print(f"already downloaded {dest.name} ({expected} bytes)", flush=True)
            return
        print(f"downloading {dest.name} ({expected} bytes)", flush=True)
        with dest.open("wb") as handle:
            while True:
                chunk = response.read(8 * 1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
        if expected and dest.stat().st_size != expected:
            raise RuntimeError(f"{dest.name} is {dest.stat().st_size} bytes, expected {expected}")


def _accepted_key(row):
    text = (row.get("AcceptedDate") or "").strip()
    stamp = 0
    if text:
        for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y"):
            try:
                stamp = int(datetime.strptime(text, fmt).strftime("%Y%m%d%H%M%S"))
                break
            except ValueError:
                continue
    digits = "".join(ch for ch in str(row.get("DocNum") or "") if ch.isdigit())
    return (stamp, int(digits) if digits else 0)


def _float_or_zero(value):
    text = str(value or "").strip().replace(",", "")
    if text == "":
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _days_or_none(value):
    text = str(value or "").strip()
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _api10(row):
    county = str(row.get("ApiCountyCode") or "").strip().zfill(3)[-3:]
    seq = str(row.get("ApiSequenceNumber") or "").strip().zfill(5)[-5:]
    side = str(row.get("ApiSidetrack") or "").strip().zfill(2)[-2:]
    if not county.isdigit() or not seq.isdigit() or not side.isdigit():
        return None
    return county + seq + side


def _iter_production(path: Path):
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as archive:
            name = archive.namelist()[0]
            with archive.open(name) as raw:
                yield from csv.DictReader(io.TextIOWrapper(raw, encoding="latin1", newline=""))
        return
    with path.open(newline="", encoding="latin1") as handle:
        yield from csv.DictReader(handle)


def _shapefile_records(path: Path):
    import shapefile

    reader = shapefile.Reader(str(path))
    fields = [field[0] for field in reader.fields[1:]]
    for record in reader.iterRecords():
        yield dict(zip(fields, record))


def load_horizontal_oil(wells_zip: Path, bhl_zip: Path, work: Path):
    """API10 (county+sequence+sidetrack) for actual horizontal oil wells in the DJ counties."""
    work.mkdir(parents=True, exist_ok=True)
    wells_dir = work / "wells"
    bhl_dir = work / "bhl"
    # Always extract. A newer ZIP must not keep the previous shapefile.
    wells_dir.mkdir(parents=True, exist_ok=True)
    bhl_dir.mkdir(parents=True, exist_ok=True)
    zipfile.ZipFile(wells_zip).extractall(wells_dir)
    zipfile.ZipFile(bhl_zip).extractall(bhl_dir)
    wells_shp = next(wells_dir.glob("*.shp"))
    bhl_shp = next(bhl_dir.glob("*.shp"))
    headers = {}
    for record in _shapefile_records(wells_shp):
        api8 = str(record.get("API") or "").strip().zfill(8)[-8:]
        headers[api8] = {
            "well_class": str(record.get("Well_Class") or "").strip().upper(),
            "operator_name": str(record.get("Operator") or "").strip().upper(),
            "well_name": " ".join(
                part for part in (str(record.get("Well_Name") or "").strip(), str(record.get("Well_Num") or "").strip()) if part
            ).upper(),
            "field_name": str(record.get("Field_Name") or "").strip().upper(),
            "max_md": record.get("Max_MD"),
            "max_tvd": record.get("Max_TVD"),
        }
    selected = {}
    for record in _shapefile_records(bhl_shp):
        if str(record.get("Deviation") or "").strip().upper() != "HORIZONTAL":
            continue
        if str(record.get("BH_Status") or "").strip().upper() != "ACTUAL":
            continue
        api10 = str(record.get("API") or "").strip().zfill(10)[-10:]
        if len(api10) != 10 or not api10.isdigit():
            continue
        if api10[:3] not in DJ_COUNTIES:
            continue
        header = headers.get(api10[:8])
        if header is None or header["well_class"] != "OW":
            continue
        selected[api10] = {
            **header,
            "county_code": api10[:3],
            "county_name": DJ_COUNTIES[api10[:3]],
        }
    return selected


def read_production(paths, selected):
    """Latest accepted row per API, month, and formation, then one oil total per month.

    A later AcceptedDate replaces an earlier filing of the same formation.
    Two Niobrara/Codell formations in one month are added. Days on production
    are not added. A positive oil volume outside the formation set drops the well.
    """
    best = {}
    kept_apis = set(selected)
    for path in paths:
        print(f"  reading {path.name}", flush=True)
        rows = 0
        for row in _iter_production(path):
            rows += 1
            api10 = _api10(row)
            if api10 not in kept_apis:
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
            key = (api10, ym, code)
            stamp = _accepted_key(row)
            previous = best.get(key)
            if previous is not None and previous[0] >= stamp:
                continue
            best[key] = (stamp, _float_or_zero(row.get("OilProduced")), _days_or_none(row.get("DaysProduced")))
        print(f"    rows {rows}, keyed {len(best)}", flush=True)
    tainted = set()
    months = defaultdict(dict)
    for (api10, ym, code), (_stamp, oil, days) in best.items():
        if oil > 0 and code not in ACCEPT_FORMATIONS:
            tainted.add(api10)
            continue
        if code not in ACCEPT_FORMATIONS:
            continue
        slot = months[api10].get(ym)
        if slot is None:
            slot = {"oil_bbl": 0.0, "days": None, "codes": Counter()}
            months[api10][ym] = slot
        slot["oil_bbl"] += oil
        if oil > 0:
            slot["codes"][code] += oil
        if days is not None and (slot["days"] is None or days > slot["days"]):
            slot["days"] = days
    for api10 in tainted:
        months.pop(api10, None)
    print(f"  wells with only Niobrara/Codell oil {len(months)}, mixed-formation drops {len(tainted)}", flush=True)
    return months, tainted


def build_dj_wells(months, headers):
    wells = []
    drops = Counter()
    drops["mixed_formation"] = 0
    for api10, by_ym_raw in months.items():
        if api10[:3] not in DJ_COUNTIES:
            drops["outside_dj"] += 1
            continue
        by_ym = {ym: slot["oil_bbl"] for ym, slot in by_ym_raw.items()}
        days = {ym: slot["days"] for ym, slot in by_ym_raw.items()}
        record, reason = qualify_history(by_ym, days, min_months=NEW_PLAY_MIN_MONTHS)
        if reason is not None:
            drops[reason] += 1
            continue
        if record["first_ym"] == LEFT_CENSOR_YM:
            drops["left_censored"] += 1
            continue
        codes = Counter()
        for slot in by_ym_raw.values():
            codes.update(slot["codes"])
        if not codes:
            drops["no_formation"] += 1
            continue
        primary = codes.most_common(1)[0][0]
        bench = formation_bench(primary)
        if bench is None:
            drops["formation"] += 1
            continue
        header = headers[api10]
        wells.append({
            "api10_state": "05" + api10[:8],
            "api12": "05" + api10,
            "api8": api10,
            "play": PLAY,
            "formation": bench,
            "formation_code": primary,
            "county_code": header["county_code"],
            "county_name": header["county_name"],
            "operator_name": header["operator_name"],
            "field_name": header["field_name"],
            "well_name": header["well_name"],
            "first_ym": record["first_ym"],
            "first_year": record["first_year"],
            "n_months": record["n_months"],
            "produced_fraction": record["produced_fraction"],
            "tail_was_floored": record["tail_was_floored"],
            "months": record["months"],
        })
    print(f"  drop reasons: {dict(drops)}", flush=True)
    return wells, drops


def write_dj_cache(wells, source, data_dir: Path):
    data_dir.mkdir(parents=True, exist_ok=True)
    well_rows = []
    prod_rows = []
    for well in sorted(wells, key=lambda item: item["api12"]):
        well_rows.append({
            "well_id": well["api12"],
            "api10": well["api10_state"],
            "api12": well["api12"],
            "play": well["play"],
            "formation": well["formation"],
            "formation_code": well["formation_code"],
            "county_code": well["county_code"],
            "county_name": well["county_name"],
            "operator_name": well["operator_name"],
            "field_name": well["field_name"],
            "well_name": well["well_name"],
            "first_ym": well["first_ym"],
            "n_months": well["n_months"],
            "eur_ref_produced_fraction": round(well["produced_fraction"], 4),
            "allocation": "well_api",
            "horizontal_source": "ecmc_directional_bottomhole_actual_horizontal",
        })
        for row in well["months"]:
            prod_rows.append({
                "well_id": well["api12"],
                "play": well["play"],
                "ym": row["ym"],
                "oil_bbl": row["oil_bbl"],
                "days_in_month": row["days_in_month"],
                "days_produced": "" if row["days_produced"] is None else row["days_produced"],
            })
    wells_path = data_dir / "dj_wells.csv"
    prod_path = data_dir / "dj_production.csv"
    pd.DataFrame(well_rows).to_csv(wells_path, index=False)
    frame = pd.DataFrame(prod_rows)
    for column in ("oil_bbl", "days_produced"):
        numeric = pd.to_numeric(frame[column], errors="coerce")
        if numeric.notna().all() and (numeric % 1 == 0).all():
            frame[column] = numeric.astype("int64")
    frame.to_csv(prod_path, index=False)
    source["wells_csv"] = "backtest/data/dj_wells.csv"
    source["production_csv"] = "backtest/data/dj_production.csv"
    source["n_wells"] = len(well_rows)
    source["n_production_rows"] = len(frame)
    source_path = data_dir / "source.json"
    existing = json.loads(source_path.read_text()) if source_path.exists() else {}
    existing["dj"] = source
    source_path.write_text(json.dumps(existing, indent=2) + "\n")
    print(f"wrote {wells_path} ({len(well_rows)} wells) and {prod_path} ({len(frame)} rows)", flush=True)


def rebuild_dj_cache(raw_dir: Path, data_dir: Path):
    raw_dir.mkdir(parents=True, exist_ok=True)
    wells_path = raw_dir / "WELLS_SHP.ZIP"
    bhl_path = raw_dir / "DIRECTIONAL_BOTTOMHOLE_LOCATIONS_SHP.ZIP"
    _download(WELLS_URL, wells_path)
    _download(BHL_URL, bhl_path)
    production_paths = []
    production_meta = []
    for filename, _saved in PRODUCTION_FILES:
        dest = raw_dir / filename
        _download(PRODUCTION_URL.format(name=filename), dest)
        production_paths.append(dest)
        production_meta.append({
            "file": filename,
            "url": PRODUCTION_URL.format(name=filename),
            "bytes": dest.stat().st_size,
            "sha256": sha256(dest),
        })
    print("indexing horizontal oil wells", flush=True)
    headers = load_horizontal_oil(wells_path, bhl_path, raw_dir / "shp")
    print(f"  actual horizontal oil wells in the DJ counties {len(headers)}", flush=True)
    months, tainted = read_production(production_paths, headers)
    wells, drops = build_dj_wells(months, headers)
    drops["mixed_formation"] = len(tainted)
    pool = [
        well for well in wells
        if well["n_months"] >= NEW_PLAY_MIN_MONTHS
        and NEW_PLAY_YEAR_MIN <= well["first_year"] <= NEW_PLAY_YEAR_MAX
    ]
    # _pick_play orders on api8. The 10-digit county+sequence+sidetrack is unique and stable.
    for well in pool:
        well["api8"] = well["api12"]
    print(f"  qualified {len(wells)}, vintage pool {len(pool)}", flush=True)
    sample = _pick_play(
        pool,
        NEW_PLAY_PER_YEAR,
        NEW_PLAY_YEAR_MIN,
        NEW_PLAY_YEAR_MAX,
        target=NEW_PLAY_TARGET,
    )
    by_formation = Counter(well["formation"] for well in sample)
    by_county = Counter(well["county_name"] for well in sample)
    by_year = Counter(str(well["first_year"]) for well in sample)
    by_code = Counter(well["formation_code"] for well in sample)
    pool_years = Counter(str(well["first_year"]) for well in pool)
    floored = sum(1 for well in sample if well["tail_was_floored"])
    print(f"  sample {len(sample)} formation {dict(by_formation)} year {dict(by_year)}", flush=True)
    source = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "page_url": PAGE_URL,
        "wells_url": WELLS_URL,
        "wells_bytes": wells_path.stat().st_size,
        "wells_sha256": sha256(wells_path),
        "bottomhole_url": BHL_URL,
        "bottomhole_bytes": bhl_path.stat().st_size,
        "bottomhole_sha256": sha256(bhl_path),
        "formation_list_url": FORMATION_LIST_URL,
        "production_files": production_meta,
        "counties": [DJ_COUNTIES[code] for code in sorted(DJ_COUNTIES)],
        "county_codes": sorted(DJ_COUNTIES),
        "formations": ACCEPT_FORMATIONS,
        "allocation": (
            "No allocation. Each row is one API and sidetrack. Two Niobrara/Codell "
            "formation codes in the same month are added. Days on production are not added. "
            "A later AcceptedDate replaces an earlier filing of the same formation."
        ),
        "horizontal": "Directional bottom-hole locations whose Deviation is Horizontal and BH_Status is Actual.",
        "oil_class": "Well spots Well_Class OW, joined on the 8-digit county and sequence.",
        "rates": "Monthly oil divided by DaysProduced when that count is from 1 through the calendar length. Otherwise the calendar length.",
        "left_censor": f"First oil in {LEFT_CENSOR_YM} is dropped. That is the first month of the 2009 production report, the earliest file read.",
        "sample_rule": {
            "min_months": NEW_PLAY_MIN_MONTHS,
            "per_year": NEW_PLAY_PER_YEAR,
            "first_year_min": NEW_PLAY_YEAR_MIN,
            "first_year_max": NEW_PLAY_YEAR_MAX,
            "target": NEW_PLAY_TARGET,
            "pool": len(pool),
            "pool_by_year": dict(sorted(pool_years.items())),
            "sampled": len(sample),
            "by_formation": dict(sorted(by_formation.items())),
            "by_county": dict(sorted(by_county.items())),
            "by_year": dict(sorted(by_year.items())),
            "by_formation_code": dict(sorted(by_code.items())),
        },
        "counts_by_play": {PLAY: len(sample)},
        "drop_reasons": dict(drops),
        "qualified_before_vintage": len(wells),
        "tail_floor_wells": floored,
        "filters": {
            "min_months": NEW_PLAY_MIN_MONTHS,
            "min_first_6_months_oil_bbl": 8000.0,
            "max_single_month_oil_bbl": 450000.0,
        },
    }
    write_dj_cache(sample, source, data_dir)
    return sample
