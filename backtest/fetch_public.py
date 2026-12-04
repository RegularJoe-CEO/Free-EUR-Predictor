"""Rebuild the cached well list from public RRC and NDIC files.

Downloads, both free and unauthenticated:

* Production Data Query dump (PDQ_DSV.zip), lease-month oil volumes.
  https://mft.rrc.texas.gov/link/1f5ddb8d-329a-4459-b7f8-177b4f5ee60d
* Horizontal drilling permits (daf318), one fixed-width record per
  horizontal application, with API, validated lease, and validated field.
  https://mft.rrc.texas.gov/link/c725637f-6748-47b9-ad74-e0396879d88b

Production in the PDQ dump is lease-level. This script keeps an oil lease
only when the completion table lists exactly one API and that API is a
horizontal permit validated to the same lease in Wolfcamp, Bone Spring,
or Eagle Ford. Nothing is allocated across wells.

The zip and the permit file are cached under $BACKTEST_RAW (default
/tmp/rrc) and are not committed. The filtered CSVs are written to
backtest/data/.

North Dakota is the free NDIC monthly workbook (one xlsx per month).
``python -m backtest.fetch_public`` rebuilds both caches.
``python -m backtest.fetch_public --only ndic`` rebuilds the Bakken
files and leaves the Texas CSVs in place. Workbooks land in
``$BACKTEST_RAW/ndic``.

``--only midland`` reads the same PDQ dump and horizontal-permit file and
writes ``midland_wells.csv`` and ``midland_production.csv``. It does not
rewrite the Delaware CSVs. ``--only dj`` reads the free Colorado ECMC
production reports, well spots, and directional bottom-hole file under
``$BACKTEST_RAW/ecmc`` and writes ``dj_wells.csv`` and ``dj_production.csv``.
"""

import calendar
import hashlib
import pickle
import io
import json
import os
import re
import urllib.parse
import urllib.request
import http.cookiejar
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.hindcast import late_life_eur, month_index_frame

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "backtest" / "data"
RAW_DIR = Path(os.environ.get("BACKTEST_RAW", "/tmp/rrc"))

PDQ_PAGE = "https://mft.rrc.texas.gov/link/1f5ddb8d-329a-4459-b7f8-177b4f5ee60d"
HORIZONTAL_PAGE = "https://mft.rrc.texas.gov/link/c725637f-6748-47b9-ad74-e0396879d88b"
PDQ_MANUAL = "https://www.rrc.texas.gov/media/50ypu2cg/pdq-dump-user-manual.pdf"
HORIZONTAL_MANUAL = "https://www.rrc.texas.gov/media/yi0p3f3j/horizontaldrillingpermits.pdf"

# RRC internal district numbers: 10 = District 08, 11 = District 8A.
# Eagle Ford oil horizontals in daf318 sit in Districts 1, 2, 3, 4, and 5
# (internal 01, 02, 03, 04, 05). District 04 is a handful of oil permits;
# 01 and 02 are the oil window.
PERMIAN_DISTRICTS = {"10", "11"}
EAGLE_FORD_DISTRICTS = {"01", "02", "03", "04", "05"}
PLAY_DISTRICTS = {
    "wolfcamp": PERMIAN_DISTRICTS,
    "bone_spring": PERMIAN_DISTRICTS,
    "eagle_ford": EAGLE_FORD_DISTRICTS,
}
DISTRICT_NAME = {
    "01": "01",
    "02": "02",
    "03": "03",
    "04": "04",
    "05": "05",
    "10": "08",
    "11": "8A",
}

# The core ladder is the historical Permian rule: the strictest step that
# puts at least MIN_WELLS_PER_PLAY wells in both Wolfcamp and Bone Spring.
# Those wells are kept. Expansion then adds leases with at least 36 months
# from the same quality gates until each play reaches the target or the
# pool runs out. Eagle Ford uses that same core step, then the same expansion.
MIN_WELLS_PER_PLAY = 40
# 30-day fits were estimated on 120 wells per play. The same gates fill
# toward 240. A play whose 36-month pool is smaller stops at that pool.
TARGET_WELLS_PER_PLAY = 240
SAMPLE_LADDER = (
    # min history months, max wells per first-production year, first year, last year
    (120, 12, 2012, 2016),
    (108, 12, 2012, 2017),
    (96, 12, 2012, 2018),
    (84, 15, 2012, 2019),
)
EXPANSION_MIN_MONTHS = 36
EXPANSION_PER_YEAR = 20
EXPANSION_YEAR_MIN = 2008
EXPANSION_YEAR_MAX = 2023
CORE_PLAYS = ("wolfcamp", "bone_spring")
SAMPLE_PLAYS = ("wolfcamp", "bone_spring", "eagle_ford")
MIN_FIRST6_OIL_BBL = 8000.0
MAX_MONTH_OIL_BBL = 450_000.0
DAF318_WIDTH = 354


def download_godrive_file(page_url, dest: Path):
    """Download the single file published on a public RRC GoDrive page."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    request = urllib.request.Request(page_url, headers={"User-Agent": "Mozilla/5.0"})
    html = opener.open(request, timeout=120).read().decode("utf-8", "replace")
    view_state = re.search(r'name="javax.faces.ViewState"[^>]*value="([^"]+)"', html).group(1)
    link_id = re.search(r'id="(fileTable:0:[^"]+)"[^>]*href="#" class="ui-commandlink', html).group(1)
    post_url = "https://mft.rrc.texas.gov/webclient/godrive/PublicGoDrive.xhtml"
    payload = urllib.parse.urlencode({
        "fileList": "fileList",
        "fileList_SUBMIT": "1",
        "javax.faces.ViewState": view_state,
        link_id: link_id,
    }).encode()
    posted = urllib.request.Request(
        post_url,
        data=payload,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": page_url,
        },
    )
    response = opener.open(posted, timeout=600)
    expected = int(response.headers.get("Content-Length") or 0)
    if dest.exists() and expected and dest.stat().st_size == expected:
        print(f"already downloaded {dest.name} ({expected} bytes)", flush=True)
        return expected
    print(f"downloading {dest.name} ({expected} bytes)", flush=True)
    got = 0
    with dest.open("wb") as handle:
        while True:
            chunk = response.read(8 * 1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
            got += len(chunk)
            if expected and got // (256 * 1024 * 1024) != (got - len(chunk)) // (256 * 1024 * 1024):
                print(f"  {got / 1e9:.2f} / {expected / 1e9:.2f} GB", flush=True)
    if expected and got != expected:
        raise RuntimeError(f"{dest.name} is {got} bytes, expected {expected}")
    return got


def sha256(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_daf318_record(body):
    """Parse one 354-character horizontal-permit record.

    Positions were read off the RRC DAF318 layout (manual record length 360
    includes a 6-byte filler that this extract omits) and checked against
    the published file: API at 25-32, validated field at 233-264, oil/gas
    flag at 305, validated lease at 306-311 (1-based).
    """
    if len(body) < DAF318_WIDTH:
        body = body.ljust(DAF318_WIDTH)
    else:
        body = body[:DAF318_WIDTH]
    field = body[200:232].strip().upper()
    validated_field = body[232:264].strip().upper()
    return {
        "permit": body[0:7].strip(),
        "sequence": body[7:9].strip(),
        "district": body[9:11].strip(),
        "county": body[11:24].strip().upper(),
        "api8": body[24:32].strip(),
        "issued": body[102:110].strip(),
        "field": field,
        "validated_field": validated_field,
        "oil_gas": body[304:305].strip().upper(),
        "lease_no": body[305:311].strip(),
    }


def classify_play(field_name):
    """One play from an RRC field name. Combined names and Spraberry are dropped."""
    name = (field_name or "").upper()
    if "SPRABERRY" in name:
        return None
    hits = []
    if "WOLFCAMP" in name:
        hits.append("wolfcamp")
    if "BONE SPRING" in name:
        hits.append("bone_spring")
    if "EAGLEFORD" in name.replace(" ", ""):
        hits.append("eagle_ford")
    if len(hits) != 1:
        return None
    return hits[0]


def load_horizontal_index(path: Path):
    """Latest validated oil completion per API, keyed by API8."""
    latest = {}
    with path.open("rb") as handle:
        for line in handle:
            record = parse_daf318_record(line.decode("latin1").rstrip("\r\n"))
            if record["oil_gas"] != "O":
                continue
            lease = _norm_lease(record["lease_no"])
            api = _norm_api8(record["api8"])
            if lease is None or api is None:
                continue
            play = classify_play(record["validated_field"] or record["field"])
            if play is None or record["district"] not in PLAY_DISTRICTS[play]:
                continue
            stamp = (record["issued"], record["sequence"])
            previous = latest.get(api)
            if previous is not None and previous["_stamp"] >= stamp:
                continue
            record["play"] = play
            record["lease_no"] = lease
            record["api8"] = api
            record["field_name"] = record["validated_field"] or record["field"]
            record["_stamp"] = stamp
            latest[api] = record
    return latest


def _norm_lease(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if not digits or set(digits) <= {"0"}:
        return None
    return digits.zfill(6)[-6:]


def _norm_api8(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) < 5 or set(digits) <= {"0"}:
        return None
    return digits.zfill(8)[-8:]


def _norm_district(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if not digits:
        return ""
    return digits.zfill(2)[-2:]


def _member(zf: zipfile.ZipFile, suffix):
    matches = [name for name in zf.namelist() if name.upper().endswith(suffix.upper())]
    if not matches:
        raise FileNotFoundError(suffix + " not in " + str(zf.filename))
    return matches[0]


def _header_map(header_line):
    parts = [part.strip().upper() for part in header_line.rstrip("\r\n").split("}")]
    return {name: index for index, name in enumerate(parts) if name}


def _open_table(zf, suffix):
    raw = zf.open(_member(zf, suffix))
    text = io.TextIOWrapper(raw, encoding="latin1", newline="")
    header = _header_map(text.readline())
    return text, header


def single_well_leases(zf, horizontal):
    """Oil leases whose only completion API is a selected horizontal permit."""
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
        if district not in PERMIAN_DISTRICTS and district not in EAGLE_FORD_DISTRICTS:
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
                "county_name": parts[header["COUNTY_NAME"]].strip().upper(),
                "district_name": parts[header["DISTRICT_NAME"]].strip() or DISTRICT_NAME.get(district, district),
            }
            leases[key] = slot
        if api:
            slot["apis"].add(api)
    print(f"  completion rows {rows}, candidate oil leases {len(leases)}", flush=True)
    selected = {}
    for key, slot in leases.items():
        apis = {api for api in slot["apis"] if api}
        if len(apis) != 1:
            continue
        api = next(iter(apis))
        permit = horizontal.get(api)
        if permit is None:
            continue
        if permit["district"] != key[0] or permit["lease_no"] != key[1]:
            continue
        selected[key] = {
            "api8": api,
            "play": permit["play"],
            "field_name": permit["field_name"],
            "county_name": slot["county_name"] or permit["county"],
            "district_name": slot["district_name"],
            "permit_issued": permit["issued"],
        }
    print(f"  single-well horizontal leases {len(selected)}", flush=True)
    return selected


def _to_float(value):
    text = str(value or "").strip().replace(",", "")
    if text == "":
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def extract_production(zf, selected):
    """Monthly oil for the selected leases. Returns well_id -> list of month dicts."""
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
        ym = f"{year}{month_i:02d}"
        series[info["api8"]].append({
            "ym": ym,
            "oil_bbl": _to_float(parts[header["LEASE_OIL_PROD_VOL"]]),
            "pdq_field_name": parts[header["FIELD_NAME"]].strip().upper(),
            "lease_name": parts[header["LEASE_NAME"]].strip().upper(),
            "operator_name": parts[header["OPERATOR_NAME"]].strip().upper(),
        })
        kept += 1
    print(f"  lease-cycle rows {rows}, kept {kept}, wells {len(series)}", flush=True)
    return series


def _add_month(ym, count):
    year = int(ym[:4])
    month = int(ym[4:])
    month += count
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    return f"{year}{month:02d}"


def _days_in_month(ym):
    return calendar.monthrange(int(ym[:4]), int(ym[4:]))[1]


def build_well_frames(selected, series):
    """Gap-free monthly frames from first oil, one dict per well that passes quality gates."""
    by_key = {info["api8"]: ((district, lease), info) for (district, lease), info in selected.items()}
    wells = []
    drops = Counter()
    for api, months in series.items():
        located = by_key.get(api)
        if located is None:
            drops["no_lease"] += 1
            continue
        (district, lease), info = located
        # One row per month. If the dump repeated a month, keep the max oil.
        by_ym = {}
        meta = []
        for row in months:
            previous = by_ym.get(row["ym"])
            if previous is None or row["oil_bbl"] > previous:
                by_ym[row["ym"]] = row["oil_bbl"]
            meta.append(row)
        if not by_ym:
            drops["no_months"] += 1
            continue
        positive = [ym for ym, oil in by_ym.items() if oil > 0]
        if not positive:
            drops["no_oil"] += 1
            continue
        first_oil = min(positive)
        # Stop at the last month that actually reported oil. The PDQ cycle
        # file carries the still-open reporting month as zero on essentially
        # every lease; those trailing zeros are not measured shut-ins. A zero
        # that sits between two producing months is kept.
        last = max(positive)
        # Walk every calendar month from first oil through that last oil month.
        # A missing month is unknown, not zero, so the well is dropped.
        rows = []
        ym = first_oil
        gap = False
        while ym <= last:
            if ym not in by_ym:
                gap = True
                break
            rows.append((ym, by_ym[ym]))
            ym = _add_month(ym, 1)
        if gap:
            drops["gap"] += 1
            continue
        if len(rows) < 36:
            drops["shorter_than_36"] += 1
            continue
        oils = [oil for _, oil in rows]
        if max(oils) > MAX_MONTH_OIL_BBL:
            drops["month_too_large"] += 1
            continue
        if sum(oils[:6]) < MIN_FIRST6_OIL_BBL:
            drops["weak_start"] += 1
            continue
        pdq_fields = [row["pdq_field_name"] for row in meta if row["pdq_field_name"]]
        pdq_field = Counter(pdq_fields).most_common(1)[0][0] if pdq_fields else ""
        # Production has to be reported in the same play the permit was validated to.
        if pdq_field and classify_play(pdq_field) != info["play"]:
            drops["field_mismatch"] += 1
            continue
        history = pd.DataFrame({
            "ym": [ym for ym, _ in rows],
            "oil_bbl": oils,
            "days_in_month": [_days_in_month(ym) for ym, _ in rows],
        })
        reference = late_life_eur(month_index_frame(history))
        if reference is None:
            drops["no_eur_reference"] += 1
            continue
        named = [row for row in meta if row["lease_name"]]
        lease_name = named[0]["lease_name"] if named else ""
        operator = meta[-1]["operator_name"] if meta else ""
        wells.append({
            "api8": api,
            "api10": "42" + api,
            "play": info["play"],
            "district_no": district,
            "district_name": info["district_name"],
            "lease_no": lease,
            "lease_name": lease_name,
            "operator_name": operator,
            "county_name": info["county_name"],
            "field_name": pdq_field or info["field_name"],
            "permit_field_name": info["field_name"],
            "permit_issued": info["permit_issued"],
            "first_ym": first_oil,
            "first_year": int(first_oil[:4]),
            "n_months": len(rows),
            "produced_fraction": reference["produced_fraction"],
            "months": rows,
        })
    print(f"  drop reasons: {dict(drops)}", flush=True)
    return wells


def _pick_play(pool, per_year, year_min, year_max, target=None):
    """Up to ``per_year`` wells per vintage, then the longest histories fill to the minimum.

    ``target`` overrides the default floor of ``MIN_WELLS_PER_PLAY``. The
    Delaware sample leaves it unset. A well needs an ``api8`` key for the
    deterministic order.
    """
    limit = MIN_WELLS_PER_PLAY if target is None else int(target)
    by_year = defaultdict(list)
    for well in pool:
        by_year[well["first_year"]].append(well)
    picked = []
    for year in range(year_min, year_max + 1):
        group = sorted(by_year[year], key=lambda well: well["api8"])
        picked.extend(group[:per_year])
    have = {well["api8"] for well in picked}
    rest = sorted(
        (well for well in pool if well["api8"] not in have),
        key=lambda well: (-well["n_months"], well["api8"]),
    )
    for well in rest:
        if len(picked) >= limit:
            break
        picked.append(well)
    return picked


def _pool_for(wells, play, min_months, year_min, year_max):
    return [
        well for well in wells
        if well["play"] == play
        and well["n_months"] >= min_months
        and year_min <= well["first_year"] <= year_max
    ]


def _fill_to_target(pool, already, target, per_year, year_min, year_max):
    """Keep ``already``, then add lowest APIs per year, then the longest histories.

    A year that already holds more than ``per_year`` wells is left as it is.
    The fill stops at ``target`` wells. ``pool`` is the eligible set, which
    includes the wells already kept.
    """
    picked = list(already)
    have = {well["api8"] for well in picked}
    if len(picked) >= target:
        return picked
    by_year = defaultdict(list)
    for well in pool:
        by_year[well["first_year"]].append(well)
    for year in range(year_min, year_max + 1):
        have_year = sum(1 for well in picked if well["first_year"] == year)
        room = per_year - have_year
        if room <= 0:
            continue
        group = sorted(by_year[year], key=lambda well: well["api8"])
        for well in group:
            if well["api8"] in have:
                continue
            picked.append(well)
            have.add(well["api8"])
            room -= 1
            if room <= 0 or len(picked) >= target:
                break
        if len(picked) >= target:
            return picked
    rest = sorted(
        (well for well in pool if well["api8"] not in have),
        key=lambda well: (-well["n_months"], well["api8"]),
    )
    for well in rest:
        if len(picked) >= target:
            break
        picked.append(well)
    return picked


def _cached_well_ids(path: Path):
    """Well ids already written to a cache CSV. Missing file means an empty set."""
    if not path.exists():
        return set()
    frame = pd.read_csv(path, dtype={"well_id": str})
    if "well_id" not in frame.columns:
        return set()
    return set(frame["well_id"].astype(str))


def _retain_cached_wells(sample, qualified, previous_ids, id_key):
    """Append previously cached wells that still pass the gates.

    The fill is deterministic, so a higher target already keeps the old
    prefix when the public files have not changed. This is the backstop
    when a newer dump reorders the longest histories. Wells that no longer
    qualify are listed and not invented.
    """
    kept = list(sample)
    have = {str(well[id_key]) for well in kept}
    by_id = {str(well[id_key]): well for well in qualified}
    forced = []
    missing = []
    for well_id in sorted(previous_ids):
        if well_id in have:
            continue
        well = by_id.get(str(well_id))
        if well is None:
            missing.append(str(well_id))
            continue
        kept.append(well)
        have.add(str(well_id))
        forced.append(str(well_id))
    return kept, forced, missing


def choose_sample(wells):
    """Core Permian ladder, kept, then a 36-month expansion on the same gates.

    The core is the strictest ladder step that puts ``MIN_WELLS_PER_PLAY``
    wells in both Wolfcamp and Bone Spring. Eagle Ford is cut with that same
    step. Expansion adds other leases that already passed the 36-month
    quality gates, up to ``TARGET_WELLS_PER_PLAY`` per play. Core wells are
    not dropped.
    """
    chosen_rule = None
    core = []
    for min_months, per_year, year_min, year_max in SAMPLE_LADDER:
        picked = []
        counts = {}
        pools = {}
        for play in SAMPLE_PLAYS:
            pool = _pool_for(wells, play, min_months, year_min, year_max)
            pools[play] = len(pool)
            play_picked = _pick_play(pool, per_year, year_min, year_max)
            counts[play] = len(play_picked)
            picked.extend(play_picked)
        print(
            f"  ladder min_months={min_months} years={year_min}-{year_max} pool={pools} sample={counts}",
            flush=True,
        )
        core = picked
        chosen_rule = {
            "min_months": min_months,
            "per_year": per_year,
            "first_year_min": year_min,
            "first_year_max": year_max,
            "pool": pools,
            "counts": counts,
        }
        if all(counts.get(play, 0) >= MIN_WELLS_PER_PLAY for play in CORE_PLAYS):
            break
    expanded = []
    pools = {}
    counts = {}
    added = {}
    for play in SAMPLE_PLAYS:
        already = [well for well in core if well["play"] == play]
        pool = _pool_for(wells, play, EXPANSION_MIN_MONTHS, EXPANSION_YEAR_MIN, EXPANSION_YEAR_MAX)
        pools[play] = len(pool)
        filled = _fill_to_target(
            pool,
            already,
            TARGET_WELLS_PER_PLAY,
            EXPANSION_PER_YEAR,
            EXPANSION_YEAR_MIN,
            EXPANSION_YEAR_MAX,
        )
        counts[play] = len(filled)
        added[play] = len(filled) - len(already)
        expanded.extend(filled)
    print(
        f"  expansion min_months={EXPANSION_MIN_MONTHS} years={EXPANSION_YEAR_MIN}-{EXPANSION_YEAR_MAX} "
        f"pool={pools} sample={counts} added={added}",
        flush=True,
    )
    rule = {
        "min_months": EXPANSION_MIN_MONTHS,
        "per_year": EXPANSION_PER_YEAR,
        "first_year_min": EXPANSION_YEAR_MIN,
        "first_year_max": EXPANSION_YEAR_MAX,
        "target_per_play": TARGET_WELLS_PER_PLAY,
        "pool": pools,
        "counts": counts,
        "added_beyond_core": added,
        "core": chosen_rule,
    }
    return expanded, rule


def write_cache(wells, source):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    well_rows = []
    prod_rows = []
    for well in sorted(wells, key=lambda item: (item["play"], item["api8"])):
        well_rows.append({
            "well_id": well["api8"],
            "api10": well["api10"],
            "play": well["play"],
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
    wells_path = DATA_DIR / "wells.csv"
    prod_path = DATA_DIR / "production.csv"
    pd.DataFrame(well_rows).to_csv(wells_path, index=False)
    pd.DataFrame(prod_rows).to_csv(prod_path, index=False)
    source["wells_csv"] = str(wells_path.relative_to(ROOT))
    source["production_csv"] = str(prod_path.relative_to(ROOT))
    source["n_wells"] = len(well_rows)
    source["n_production_rows"] = len(prod_rows)
    source_path = DATA_DIR / "source.json"
    if source_path.exists():
        existing = json.loads(source_path.read_text())
        for key in ("ndic", "midland", "dj"):
            if key in existing and key not in source:
                source[key] = existing[key]
    source_path.write_text(json.dumps(source, indent=2) + "\n")
    print(f"wrote {wells_path} ({len(well_rows)} wells) and {prod_path} ({len(prod_rows)} rows)", flush=True)


def rebuild_rrc():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    pdq_path = RAW_DIR / "PDQ_DSV.zip"
    permits_path = RAW_DIR / "daf318"
    download_godrive_file(HORIZONTAL_PAGE, permits_path)
    download_godrive_file(PDQ_PAGE, pdq_path)
    # v1 of this pickle was Permian-only. A newer PDQ file does not mean the
    # pickle includes Eagle Ford, so the name changes with the selection.
    extract_path = RAW_DIR / "extract_v2.pkl"
    if extract_path.exists() and extract_path.stat().st_mtime >= pdq_path.stat().st_mtime:
        print(f"loading {extract_path}", flush=True)
        with extract_path.open("rb") as handle:
            selected, series = pickle.load(handle)
    else:
        print("indexing horizontal permits", flush=True)
        horizontal = load_horizontal_index(permits_path)
        print(f"  validated horizontal oil APIs {len(horizontal)}", flush=True)
        print("reading PDQ completion table", flush=True)
        with zipfile.ZipFile(pdq_path) as zf:
            selected = single_well_leases(zf, horizontal)
            print("reading PDQ lease-cycle production", flush=True)
            series = extract_production(zf, selected)
        with extract_path.open("wb") as handle:
            pickle.dump((selected, series), handle, protocol=pickle.HIGHEST_PROTOCOL)
        print(f"  wrote {extract_path}", flush=True)
    print("building monthly series", flush=True)
    wells = build_well_frames(selected, series)
    print(f"  wells passing continuity and volume gates: {len(wells)}", flush=True)
    previous_ids = _cached_well_ids(DATA_DIR / "wells.csv")
    sample, rule = choose_sample(wells)
    sample, forced, missing = _retain_cached_wells(sample, wells, previous_ids, "api8")
    rule["retained_previous_ids"] = len(previous_ids)
    rule["forced_back"] = forced
    rule["missing_from_qualified_pool"] = missing
    if forced:
        print(f"  kept {len(forced)} previous wells the fill would have dropped", flush=True)
    if missing:
        print(f"  previous wells no longer in the qualified pool: {missing}", flush=True)
    counts = {}
    for well in sample:
        counts[well["play"]] = counts.get(well["play"], 0) + 1
    print(f"  sample {counts}", flush=True)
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
        "allocation": (
            "No allocation. An oil lease is kept only when OG_WELL_COMPLETION lists one API "
            "and the horizontal-permit file validates that same API to the same lease in "
            "Wolfcamp, Bone Spring, or Eagle Ford."
        ),
        "sample_rule": rule,
        "counts_by_play": counts,
        "filters": {
            "districts": (
                "Wolfcamp and Bone Spring: RRC internal 10 (District 08) and 11 (District 8A). "
                "Eagle Ford: internal 01, 02, 03, 04, and 05 (Districts 1, 2, 3, 4, and 5)."
            ),
            "schedule": "oil leases only; gas-well condensate is not included",
            "min_first_6_months_oil_bbl": MIN_FIRST6_OIL_BBL,
            "max_single_month_oil_bbl": MAX_MONTH_OIL_BBL,
            "min_months": 36,
            "excluded_field_names": (
                "SPRABERRY, and any field name that cites more than one of "
                "Wolfcamp, Bone Spring, and Eagle Ford"
            ),
        },
    }
    write_cache(sample, source)


def rebuild_ndic():
    from backtest.ndic import rebuild_ndic_cache

    rebuild_ndic_cache(RAW_DIR / "ndic", DATA_DIR)


def rebuild_midland():
    from backtest.midland import rebuild_midland_cache

    rebuild_midland_cache(RAW_DIR, DATA_DIR)


def rebuild_dj():
    from backtest.ecmc import rebuild_dj_cache

    rebuild_dj_cache(RAW_DIR / "ecmc", DATA_DIR)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="Rebuild the backtest cache from public RRC, NDIC, and ECMC files.")
    parser.add_argument(
        "--only",
        choices=("all", "rrc", "ndic", "midland", "dj"),
        default="all",
        help="all rebuilds every cache; ndic, midland, and dj leave the Delaware CSVs in place",
    )
    args = parser.parse_args(argv)
    if args.only in ("all", "rrc"):
        rebuild_rrc()
    if args.only in ("all", "ndic"):
        rebuild_ndic()
    if args.only in ("all", "midland"):
        rebuild_midland()
    if args.only in ("all", "dj"):
        rebuild_dj()


if __name__ == "__main__":
    main()
