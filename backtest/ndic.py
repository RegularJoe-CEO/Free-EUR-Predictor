"""North Dakota Bakken wells from the free NDIC monthly production workbooks.

NDIC publishes one workbook per month at a public URL:

    https://www.dmr.nd.gov/oilgas/mpr/{YYYY}_{MM}.xlsx

The index that names those files is https://www.dmr.nd.gov/oilgas/mprindex.asp.
The Oil sheet is one row per well (NDIC file number), with monthly oil and
the days the well produced. This module does not use the subscription
well-search or the paid production service.

A well is Middle Bakken or Three Forks from the designator on its name.
The NDIC pool is usually just BAKKEN for both benches, because the spacing
unit was combined. Sanish is a separate pool and is not in this sample.
"""

import calendar
import json
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.hindcast import late_life_eur, month_index_frame

INDEX_URL = "https://www.dmr.nd.gov/oilgas/mprindex.asp"
WORKBOOK_URL = "https://www.dmr.nd.gov/oilgas/mpr/{name}"

# Pools that are the Bakken family on the Oil sheet. SANISH is not one of them.
BAKKEN_POOLS = {"BAKKEN", "BAKKEN/THREE FORKS", "THREE FORKS"}

# Four core Bakken counties, the ones that hold the horizontal development.
CORE_COUNTY_CODES = ("DUN", "MCK", "MTL", "WIL")
EXTRA_COUNTY_CODES = ("BUR", "DIV")

COUNTY_NAMES = {
    "BIL": "BILLINGS",
    "BOT": "BOTTINEAU",
    "BOW": "BOWMAN",
    "BUR": "BURKE",
    "DIV": "DIVIDE",
    "DUN": "DUNN",
    "GV": "GOLDEN VALLEY",
    "MCK": "MCKENZIE",
    "MCL": "MCLEAN",
    "MER": "MERCER",
    "MTL": "MOUNTRAIL",
    "REN": "RENVILLE",
    "SLO": "SLOPE",
    "STK": "STARK",
    "WIL": "WILLIAMS",
    "WRD": "WARD",
}

# Strictest slice that still fills the scoreboard, then a wider one.
# n_operators is the number of largest operators (by eligible wells) kept
# in that bench. per_year is the most wells taken from one operator in one
# county in one first-production year.
SAMPLE_LADDER = (
    {"n_operators": 6, "counties": CORE_COUNTY_CODES, "per_year": 1},
    {"n_operators": 8, "counties": CORE_COUNTY_CODES, "per_year": 1},
    {"n_operators": 10, "counties": CORE_COUNTY_CODES, "per_year": 1},
    {"n_operators": 8, "counties": CORE_COUNTY_CODES + EXTRA_COUNTY_CODES, "per_year": 1},
    {"n_operators": 12, "counties": CORE_COUNTY_CODES + EXTRA_COUNTY_CODES, "per_year": 1},
)
MIN_SAMPLE_WELLS = 100
# Each bench grows toward this count. The published stratum (8 operators,
# four core counties, one well per cell) is kept, then the same cell rule
# is widened until the bench reaches the target or the qualified pool ends.
TARGET_PER_BENCH = 120
MIN_MONTHS = 108
MIN_FIRST6_OIL_BBL = 8000.0
MAX_MONTH_OIL_BBL = 450_000.0

_ENTITY_SUFFIXES = (
    "INCORPORATED",
    "CORPORATION",
    "COMPANY",
    "LIMITED",
    "LLC",
    "LLP",
    "INC",
    "CORP",
    "LP",
)
_REENTRY = re.compile(r"(?:[-\s]R)$")


def county_name(code):
    key = str(code or "").strip().upper()
    return COUNTY_NAMES.get(key, key)


def operator_key(name):
    """Punctuation-insensitive operator id with trailing entity words removed."""
    compact = re.sub(r"[^A-Z0-9]", "", str(name or "").upper())
    changed = True
    while changed and compact:
        changed = False
        for suffix in _ENTITY_SUFFIXES:
            if compact.endswith(suffix) and len(compact) - len(suffix) >= 3:
                compact = compact[: -len(suffix)]
                changed = True
                break
    return compact or "UNKNOWN"


def _designator(well_name):
    """Last token of the well name, with one trailing re-entry ``-R`` removed."""
    name = re.sub(r"\s+", " ", str(well_name or "").upper()).strip()
    name = _REENTRY.sub("", name).strip()
    if not name:
        return ""
    token = name.split()[-1]
    return re.sub(r"[^A-Z0-9]", "", token)


def _play_from_designator(compact, pool):
    """Map one designator to a bench. ``compact`` has no punctuation."""
    if not compact or not re.search(r"\d", compact):
        return None
    # Three Forks markers before a bare H, so TFH is not read as Bakken.
    if re.search(r"(?:TFH|HTF|TF)$", compact) or re.search(r"\dT\d*$", compact):
        return "three_forks"
    if re.search(r"(?:MBH|MB)$", compact) or re.search(r"\dB\d*$", compact):
        return "middle_bakken"
    if re.search(r"(?:HS|H\d*)$", compact):
        if pool == "THREE FORKS":
            return "three_forks"
        return "middle_bakken"
    return None


def classify_bakken_well(pool, well_name):
    """``middle_bakken``, ``three_forks``, or None when the row is not in this study.

    The pool has to be BAKKEN, BAKKEN/THREE FORKS, or THREE FORKS. The bench
    comes from the last token of the well name:

    * Three Forks: ``TFH``, ``HTF``, ``TF``, or a Hess-style ``T`` / ``T2``
      (``43-35T``, ``11T2``).
    * Middle Bakken: ``MBH``, ``MB``, a Hess-style ``B`` / ``B2``, or a
      horizontal ``H`` / ``H2`` / ``HS``.
    * A trailing ``-R`` or ``R`` is a re-entry marker and is ignored once
      (``1H-R``, ``7TFH-R``).
    * A generic ``H`` in the THREE FORKS pool is Three Forks. A name with no
      horizontal designator (a bare ``1``) is not kept. Sanish is not kept.
    """
    pool_key = re.sub(r"\s+", " ", str(pool or "").upper()).strip()
    if pool_key not in BAKKEN_POOLS:
        return None
    compact = _designator(well_name)
    play = _play_from_designator(compact, pool_key)
    if play is None and len(compact) > 2 and compact.endswith("R"):
        play = _play_from_designator(compact[:-1], pool_key)
    return play


def _number(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number != number:  # NaN
            return None
        return number
    text = str(value).strip().replace(",", "")
    if text.upper() in {"", "NR", "NA", "SI", "NULL", "NONE"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _whole(value):
    number = _number(value)
    if number is None:
        return None
    if not number.is_integer():
        return None
    return str(int(number))


def normalize_api(value):
    """Return ``(api10, api14)`` for a North Dakota API, or None.

    NDIC writes a 14-digit API: state (33), county (3), well (5), event (4).
    ``api10`` is the first 10 digits.
    """
    if isinstance(value, float) and value.is_integer():
        digits = str(int(value))
    elif isinstance(value, int) and not isinstance(value, bool):
        digits = str(value)
    else:
        digits = re.sub(r"\D", "", str(value or ""))
    if not digits or set(digits) <= {"0"}:
        return None
    if len(digits) <= 10:
        api10 = digits.zfill(10)
        api14 = api10 + "0000"
    elif len(digits) < 14:
        api14 = digits.zfill(14)
        api10 = api14[:10]
    else:
        api14 = digits[:14]
        api10 = api14[:10]
    if not api10.startswith("33"):
        return None
    return api10, api14


def report_ym(value):
    """``YYYYMM`` from an NDIC ReportDate cell, or None."""
    if isinstance(value, datetime):
        return f"{value.year:04d}{value.month:02d}"
    if isinstance(value, date):
        return f"{value.year:04d}{value.month:02d}"
    text = str(value or "").strip()
    match = re.match(r"(\d{4})[-/](\d{1,2})", text)
    if not match:
        return None
    month = int(match.group(2))
    if not 1 <= month <= 12:
        return None
    return f"{int(match.group(1)):04d}{month:02d}"


def parse_oil_table(rows, workbook_ym=None):
    """Parse an Oil-sheet row list (header first) into horizontal Bakken months.

    Rows from other pools, and Bakken rows whose name has no horizontal
    designator, are omitted. ``workbook_ym`` (``YYYYMM``) drops a row whose
    ReportDate is a different month. Returns a list of dicts.
    """
    if not rows:
        return []
    header = [str(cell or "").strip() for cell in rows[0]]
    index = {name: position for position, name in enumerate(header) if name}
    needed = ["ReportDate", "API_WELLNO", "FileNo", "Company", "WellName", "County", "FieldName", "Pool", "Oil", "Days"]
    missing = [name for name in needed if name not in index]
    if missing:
        raise RuntimeError("Oil sheet missing columns " + ", ".join(missing))
    parsed = []
    width = len(header)
    for raw in rows[1:]:
        if raw is None:
            continue
        cells = list(raw) + [None] * max(0, width - len(raw))
        ym = report_ym(cells[index["ReportDate"]])
        if workbook_ym is not None and ym != workbook_ym:
            continue
        if ym is None:
            continue
        pool = re.sub(r"\s+", " ", str(cells[index["Pool"]] or "").upper()).strip()
        if pool not in BAKKEN_POOLS:
            continue
        well_name = str(cells[index["WellName"]] or "").strip()
        play = classify_bakken_well(pool, well_name)
        if play is None:
            continue
        file_no = _whole(cells[index["FileNo"]])
        api = normalize_api(cells[index["API_WELLNO"]])
        oil = _number(cells[index["Oil"]])
        if file_no is None or api is None or oil is None:
            continue
        days = _number(cells[index["Days"]])
        api10, api14 = api
        parsed.append({
            "file_no": file_no,
            "api10": api10,
            "api14": api14,
            "ym": ym,
            "oil_bbl": oil,
            "days_produced": days,
            "operator_name": str(cells[index["Company"]] or "").strip().upper(),
            "well_name": well_name.upper(),
            "county_code": str(cells[index["County"]] or "").strip().upper(),
            "field_name": str(cells[index["FieldName"]] or "").strip().upper(),
            "pool": pool,
            "play": play,
            "name_token": _designator(well_name),
        })
    return parsed


def workbook_names_from_index(html):
    """xlsx filenames in the order the monthly-production index lists them."""
    found = re.findall(r'fileName:\s*"(20\d\d_\d\d\.xlsx)"', html)
    names = []
    seen = set()
    for name in found:
        if name not in seen:
            seen.add(name)
            names.append(name)
    if not names:
        raise RuntimeError("NDIC index page did not list any monthly xlsx workbooks")
    return names


def _ym_from_filename(name):
    match = re.match(r"(20\d\d)_(\d\d)\.xlsx$", name)
    if not match:
        raise ValueError("unexpected workbook name " + name)
    return match.group(1) + match.group(2)


def _add_month(ym, count):
    year = int(ym[:4])
    month = int(ym[4:]) + count
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    return f"{year}{month:02d}"


def _days_in_month(ym):
    return calendar.monthrange(int(ym[:4]), int(ym[4:]))[1]


def _month_span(start, end):
    months = []
    ym = start
    while ym <= end:
        months.append(ym)
        ym = _add_month(ym, 1)
    return months


def collapse_well(file_no, months, catalog_first_ym, min_months=MIN_MONTHS):
    """One NDIC file number to a continuous well, or ``(None, reason)``.

    ``months`` maps ``YYYYMM`` to a parsed row. A repeated month keeps the
    row with more oil. History starts at the first month with oil greater
    than zero and stops at the last such month. A missing month inside that
    span is a gap. A zero between two oil months is a shut-in and stays.
    Oil in ``catalog_first_ym`` is left-censored: that workbook is the first
    xlsx NDIC published, so a well already producing then may have started
    earlier.
    """
    if not months:
        return None, "no_months"
    by_ym = {}
    for ym, row in months.items():
        previous = by_ym.get(ym)
        if previous is None or row["oil_bbl"] > previous["oil_bbl"]:
            by_ym[ym] = row
    if any(row["oil_bbl"] < 0 for row in by_ym.values()):
        return None, "negative_oil"
    plays = {row["play"] for row in by_ym.values() if row["play"]}
    if len(plays) != 1:
        return None, "bench_conflict" if len(plays) > 1 else "unclassified"
    play = next(iter(plays))
    positive = [ym for ym, row in by_ym.items() if row["oil_bbl"] > 0]
    if not positive:
        return None, "no_oil"
    first = min(positive)
    if first == catalog_first_ym:
        return None, "left_censored"
    last = max(positive)
    span = _month_span(first, last)
    if any(ym not in by_ym for ym in span):
        return None, "gap"
    rows = []
    for ym in span:
        row = by_ym[ym]
        rows.append({
            "ym": ym,
            "oil_bbl": row["oil_bbl"],
            "days_produced": row["days_produced"],
            "days_in_month": _days_in_month(ym),
        })
    if len(rows) < min_months:
        return None, "shorter_than_min"
    oils = [row["oil_bbl"] for row in rows]
    if max(oils) > MAX_MONTH_OIL_BBL:
        return None, "month_too_large"
    if sum(oils[:6]) < MIN_FIRST6_OIL_BBL:
        return None, "weak_start"
    anchor = by_ym[first]
    history = pd.DataFrame(rows)
    try:
        reference = late_life_eur(month_index_frame(history))
    except ValueError:
        return None, "no_eur_reference"
    if reference is None:
        return None, "no_eur_reference"
    producing = [row for row in rows if row["oil_bbl"] > 0]
    days_known = [row for row in producing if row["days_produced"] is not None and row["days_produced"] > 0]
    shorter = [
        row for row in days_known
        if row["days_produced"] < row["days_in_month"]
    ]
    well = {
        "file_no": str(file_no),
        "api10": anchor["api10"],
        "api14": anchor["api14"],
        "play": play,
        "well_name": anchor["well_name"],
        "name_token": anchor["name_token"],
        "operator_name": anchor["operator_name"],
        "operator_key": operator_key(anchor["operator_name"]),
        "county_code": anchor["county_code"],
        "county_name": county_name(anchor["county_code"]),
        "field_name": anchor["field_name"],
        "pool": anchor["pool"],
        "first_ym": first,
        "first_year": int(first[:4]),
        "n_months": len(rows),
        "produced_fraction": reference["produced_fraction"],
        "months": rows,
        "n_producing_months": len(producing),
        "n_days_on_shorter_than_calendar": len(shorter),
        "month1_days_produced": rows[0]["days_produced"],
        "month1_days_in_month": rows[0]["days_in_month"],
    }
    return well, None


def index_parsed_months(parsed_rows):
    """file number -> {ym: row}. A repeated month keeps the larger oil volume."""
    index = {}
    for row in parsed_rows:
        slot = index.get(row["file_no"])
        if slot is None:
            slot = {}
            index[row["file_no"]] = slot
        previous = slot.get(row["ym"])
        if previous is None or row["oil_bbl"] > previous["oil_bbl"]:
            slot[row["ym"]] = row
    return index


def qualify_index(index, catalog_first_ym, min_months=MIN_MONTHS):
    """Return ``(wells, drop_counts)`` from :func:`index_parsed_months`."""
    wells = []
    drops = Counter()
    for file_no, months in index.items():
        well, reason = collapse_well(file_no, months, catalog_first_ym, min_months=min_months)
        if well is None:
            drops[reason] += 1
            continue
        wells.append(well)
    return wells, drops


def _canonical_names(wells):
    grouped = defaultdict(list)
    for well in wells:
        grouped[well["operator_key"]].append(well["operator_name"])
    return {key: Counter(names).most_common(1)[0][0] for key, names in grouped.items()}


def choose_bakken_sample(wells, n_operators, counties, per_year):
    """Spread the eligible wells across counties, operators, and vintages.

    Operators are the ``n_operators`` keys with the most eligible wells in
    that bench, inside ``counties``. Ties break by the key. Each operator
    contributes at most ``per_year`` wells per county per first-production
    year, and those are the lowest API10s.
    """
    names = _canonical_names(wells)
    picked = []
    detail = {}
    for play in ("middle_bakken", "three_forks"):
        pool = [well for well in wells if well["play"] == play and well["county_code"] in counties]
        counts = Counter(well["operator_key"] for well in pool)
        operators = sorted(counts, key=lambda key: (-counts[key], key))[:n_operators]
        chosen = []
        for county in counties:
            for key in operators:
                group = [
                    well for well in pool
                    if well["county_code"] == county and well["operator_key"] == key
                ]
                by_year = defaultdict(list)
                for well in group:
                    by_year[well["first_year"]].append(well)
                for year in sorted(by_year):
                    year_wells = sorted(by_year[year], key=lambda well: well["api10"])
                    chosen.extend(year_wells[:per_year])
        picked.extend(chosen)
        detail[play] = {
            "eligible": len(pool),
            "sampled": len(chosen),
            "operators": [
                {"key": key, "name": names.get(key, key), "eligible": counts[key]}
                for key in operators
            ],
        }
    return picked, detail


def _well_key(well):
    return (well["play"], str(well["api10"]), str(well.get("file_no", "")))


def _kept(well, keep_ids):
    if not keep_ids:
        return False
    api = str(well["api10"])
    file_no = str(well.get("file_no", ""))
    return api in keep_ids or f"{api}-{file_no}" in keep_ids or file_no in keep_ids


def select_sample(wells, keep_ids=None, target=TARGET_PER_BENCH):
    """Grow each bench toward ``target`` without dropping the published stratum.

    The stratum on main is 8 operators, the four core counties, and one well
    per operator per county per first-production year (the lowest API10).
    Later steps add operators, then more wells in a cell, then Burke and
    Divide. ``keep_ids`` are API10s or cache well ids that must stay even
    when a newer workbook would have ordered the stratum differently.
    """
    keep_ids = {str(item) for item in (keep_ids or set())}
    core = CORE_COUNTY_CODES
    wide = CORE_COUNTY_CODES + EXTRA_COUNTY_CODES
    steps = []
    for n_operators in (8, 10, 12, 16, 24, 36, 48, 64, 96, 128, 256, 100000):
        steps.append((n_operators, core, 1))
    for per_year in (2, 3, 4, 6, 8, 12, 16, 24, 100000):
        steps.append((100000, core, per_year))
    for per_year in (1, 2, 3, 4, 6, 8, 12, 16, 24, 100000):
        steps.append((100000, wide, per_year))

    picked = []
    seen = set()
    counts = Counter()
    missing = []
    published_counts = None
    last_detail = {}
    last_step = (8, core, 1)

    def _add(well, force=False):
        key = _well_key(well)
        if key in seen:
            return
        if not force and counts[well["play"]] >= target:
            return
        picked.append(well)
        seen.add(key)
        counts[well["play"]] += 1

    for well in wells:
        if _kept(well, keep_ids):
            _add(well, force=True)
    present = set()
    for well in picked:
        present.add(str(well["api10"]))
        present.add(f"{well['api10']}-{well.get('file_no', '')}")
    missing = sorted(api for api in keep_ids if api not in present)

    for n_operators, counties, per_year in steps:
        chosen, detail = choose_bakken_sample(
            wells,
            n_operators=n_operators,
            counties=counties,
            per_year=per_year,
        )
        fresh = [well for well in chosen if _well_key(well) not in seen]
        fresh.sort(key=lambda well: (str(well["api10"]), str(well.get("file_no", ""))))
        for well in fresh:
            _add(well)
        last_detail = detail
        last_step = (n_operators, counties, per_year)
        if published_counts is None:
            published_counts = {
                play: sum(1 for well in chosen if well["play"] == play)
                for play in ("middle_bakken", "three_forks")
            }
        if all(counts[play] >= target for play in ("middle_bakken", "three_forks")):
            break

    n_operators, counties, per_year = last_step
    cell_counts = Counter(
        (well["operator_key"], well["county_code"], well["first_year"])
        for well in picked
    )
    max_cell = max(cell_counts.values()) if cell_counts else 1
    benches = {}
    for play in ("middle_bakken", "three_forks"):
        info = dict((last_detail.get(play) or {}))
        used = []
        seen_ops = set()
        for well in picked:
            if well["play"] != play or well["operator_key"] in seen_ops:
                continue
            seen_ops.add(well["operator_key"])
        catalog = {item["key"]: item for item in info.get("operators") or []}
        for key in sorted(seen_ops, key=lambda item: (-catalog.get(item, {}).get("eligible", 0), item)):
            if key in catalog:
                used.append(catalog[key])
            else:
                names = [well["operator_name"] for well in picked if well["operator_key"] == key]
                used.append({"key": key, "name": Counter(names).most_common(1)[0][0], "eligible": 0})
        info["sampled"] = counts[play]
        info["operators"] = used
        benches[play] = info
    step = {
        "n_operators": len({well["operator_key"] for well in picked}) or n_operators,
        "per_year": max_cell,
        "counties": [county_name(code) for code in counties],
        "county_codes": list(counties),
        "min_months": MIN_MONTHS,
        "min_wells": target,
        "target_per_bench": target,
        "published_n_operators": 8,
        "published_per_year": 1,
        "published_counts": published_counts or {},
        "benches": benches,
        "n_sampled": len(picked),
        "short_of_target": {
            play: max(0, target - counts[play]) for play in ("middle_bakken", "three_forks")
        },
        "missing_previous_ids": missing,
        "growth": (
            "Published stratum kept (8 operators, four core counties, one lowest API10 "
            "per operator per county per first-production year). Then more operators, "
            "then more wells per cell, then Burke and Divide, until each bench has "
            f"{target} wells or the qualified pool ends."
        ),
    }
    return picked, step


def days_on_stats(wells):
    """How often the days-on figure is shorter than the calendar month."""
    producing = 0
    shorter = 0
    month1_days = []
    month1_calendar = []
    for well in wells:
        producing += well["n_producing_months"]
        shorter += well["n_days_on_shorter_than_calendar"]
        if well["month1_days_produced"] is not None:
            month1_days.append(float(well["month1_days_produced"]))
            month1_calendar.append(float(well["month1_days_in_month"]))
    month1_days.sort()
    month1_calendar.sort()

    def _median(values):
        if not values:
            return None
        mid = len(values) // 2
        if len(values) % 2:
            return values[mid]
        return (values[mid - 1] + values[mid]) / 2.0

    return {
        "producing_months": producing,
        "days_on_shorter_than_calendar": shorter,
        "fraction_shorter": (shorter / producing) if producing else None,
        "month1_median_days_produced": _median(month1_days),
        "month1_median_calendar_days": _median(month1_calendar),
        "month1_n": len(month1_days),
    }


def read_oil_rows(path):
    """Return the Oil sheet as a list of rows, using python-calamine."""
    from python_calamine import CalamineWorkbook

    workbook = CalamineWorkbook.from_path(str(path))
    names = {name.lower(): name for name in workbook.sheet_names}
    if "oil" not in names:
        raise RuntimeError(f"{path} has no Oil sheet ({workbook.sheet_names})")
    return workbook.get_sheet_by_name(names["oil"]).to_python()


def fetch_index_html():
    request = urllib.request.Request(INDEX_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read().decode("latin1", "replace")


def download_workbook(url, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        head = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(head, timeout=60) as response:
                expected = int(response.headers.get("Content-Length") or 0)
            if expected and dest.stat().st_size == expected:
                return expected
        except OSError:
            pass
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=180) as response:
        expected = int(response.headers.get("Content-Length") or 0)
        data = response.read()
    if expected and len(data) != expected:
        raise RuntimeError(f"{dest.name} is {len(data)} bytes, expected {expected}")
    temporary = dest.with_suffix(dest.suffix + ".part")
    temporary.write_bytes(data)
    os.replace(temporary, dest)
    return len(data)


def _sha256(path: Path):
    import hashlib

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_index_from_workbooks(paths, names):
    """Parse every workbook into a file-number index. Prints progress."""
    index = {}
    catalog = []
    for number, (name, path) in enumerate(zip(names, paths), start=1):
        ym = _ym_from_filename(name)
        parsed = parse_oil_table(read_oil_rows(path), workbook_ym=ym)
        for row in parsed:
            slot = index.get(row["file_no"])
            if slot is None:
                slot = {}
                index[row["file_no"]] = slot
            previous = slot.get(row["ym"])
            if previous is None or row["oil_bbl"] > previous["oil_bbl"]:
                # Company and well names repeat on every month. Intern them
                # so the long history does not keep a fresh string per row.
                row["operator_name"] = sys.intern(row["operator_name"])
                row["well_name"] = sys.intern(row["well_name"])
                row["field_name"] = sys.intern(row["field_name"])
                row["county_code"] = sys.intern(row["county_code"])
                row["pool"] = sys.intern(row["pool"])
                slot[row["ym"]] = row
        catalog.append(ym)
        if number % 12 == 0 or number == len(paths):
            print(f"  parsed {number}/{len(paths)} {name} bakken-hz rows {len(parsed)}", flush=True)
    return index, catalog


def write_ndic_cache(wells, source, data_dir: Path):
    data_dir.mkdir(parents=True, exist_ok=True)
    well_rows = []
    prod_rows = []
    ordered = sorted(wells, key=lambda well: (well["play"], well["api10"], well["file_no"]))
    seen = set()
    for well in ordered:
        well_id = well["api10"]
        if well_id in seen:
            well_id = well["api10"] + "-" + well["file_no"]
        seen.add(well_id)
        well_rows.append({
            "well_id": well_id,
            "api10": well["api10"],
            "api14": well["api14"],
            "file_no": well["file_no"],
            "play": well["play"],
            "county_code": well["county_code"],
            "county_name": well["county_name"],
            "operator_name": well["operator_name"],
            "field_name": well["field_name"],
            "pool": well["pool"],
            "well_name": well["well_name"],
            "name_token": well["name_token"],
            "first_ym": well["first_ym"],
            "n_months": well["n_months"],
            "eur_ref_produced_fraction": round(well["produced_fraction"], 4),
            "allocation": "ndic_file_number",
            "horizontal_source": "ndic_well_name_designator",
        })
        for row in well["months"]:
            days = row["days_produced"]
            prod_rows.append({
                "well_id": well_id,
                "play": well["play"],
                "ym": row["ym"],
                "oil_bbl": row["oil_bbl"],
                "days_in_month": row["days_in_month"],
                "days_produced": "" if days is None else days,
            })
    wells_path = data_dir / "ndic_wells.csv"
    prod_path = data_dir / "ndic_production.csv"
    pd.DataFrame(well_rows).to_csv(wells_path, index=False)
    frame = pd.DataFrame(prod_rows)
    # Keep barrels and days as integers when the workbook reported integers.
    for column in ("oil_bbl", "days_produced"):
        numeric = pd.to_numeric(frame[column], errors="coerce")
        if numeric.notna().all() and (numeric % 1 == 0).all():
            frame[column] = numeric.astype("int64")
    frame.to_csv(prod_path, index=False)
    source["wells_csv"] = "backtest/data/ndic_wells.csv"
    source["production_csv"] = "backtest/data/ndic_production.csv"
    source["n_wells"] = len(well_rows)
    source["n_production_rows"] = len(prod_rows)
    source_path = data_dir / "source.json"
    existing = json.loads(source_path.read_text()) if source_path.exists() else {}
    existing["ndic"] = source
    source_path.write_text(json.dumps(existing, indent=2) + "\n")
    print(f"wrote {wells_path} ({len(well_rows)} wells) and {prod_path} ({len(prod_rows)} rows)", flush=True)
    return wells_path, prod_path


def rebuild_ndic_cache(raw_dir: Path, data_dir: Path):
    """Download the public workbooks and rewrite the NDIC cache files.

    Texas RRC files in ``data_dir`` are left as they are. ``source.json``
    gains an ``ndic`` object and keeps the RRC fields.
    """
    raw_dir.mkdir(parents=True, exist_ok=True)
    print("reading NDIC monthly production index", flush=True)
    names = workbook_names_from_index(fetch_index_html())
    print(f"  {len(names)} workbooks, {names[0]} through {names[-1]}", flush=True)
    paths = []
    manifest = []
    for name in names:
        url = WORKBOOK_URL.format(name=name)
        dest = raw_dir / name
        size = download_workbook(url, dest)
        paths.append(dest)
        manifest.append({
            "file": name,
            "url": url,
            "ym": _ym_from_filename(name),
            "bytes": dest.stat().st_size or size,
        })
    print("hashing workbooks", flush=True)
    for item, path in zip(manifest, paths):
        item["sha256"] = _sha256(path)
    print("parsing Oil sheets", flush=True)
    index, catalog = build_index_from_workbooks(paths, names)
    catalog_first = min(catalog) if catalog else None
    print(f"  file numbers with a Bakken horizontal month: {len(index)}", flush=True)
    wells, drops = qualify_index(index, catalog_first)
    print(f"  qualified {len(wells)}; drops {dict(drops)}", flush=True)
    keep_ids = set()
    previous_path = data_dir / "ndic_wells.csv"
    if previous_path.exists():
        previous = pd.read_csv(previous_path, dtype=str)
        keep_ids.update(previous["well_id"].astype(str))
        if "api10" in previous.columns:
            keep_ids.update(previous["api10"].astype(str))
    sample, rule = select_sample(wells, keep_ids=keep_ids)
    for play in ("middle_bakken", "three_forks"):
        subset = [well for well in sample if well["play"] == play]
        rule["by_play_year"] = rule.get("by_play_year", {})
        rule["by_play_county"] = rule.get("by_play_county", {})
        rule["by_play_year"][play] = {
            str(year): count
            for year, count in sorted(Counter(well["first_year"] for well in subset).items())
        }
        rule["by_play_county"][play] = dict(sorted(Counter(well["county_name"] for well in subset).items()))
    stats = days_on_stats(sample)
    counts = Counter(well["play"] for well in sample)
    print(f"  sample {dict(counts)} via {rule['n_operators']} operators", flush=True)
    source = {
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "index_url": INDEX_URL,
        "workbook_url_template": WORKBOOK_URL,
        "first_workbook": names[0],
        "last_workbook": names[-1],
        "n_workbooks": len(names),
        "workbook_bytes": sum(item["bytes"] for item in manifest),
        "workbooks": manifest,
        "allocation": "No allocation. Each NDIC file number is one well, and the Oil sheet reports that well's oil and days produced.",
        "pools": sorted(BAKKEN_POOLS),
        "excluded_pools": "SANISH and every pool that is not BAKKEN, BAKKEN/THREE FORKS, or THREE FORKS",
        "rates": "Monthly oil divided by Days when Days is between 1 and the calendar length, inclusive. Otherwise the calendar length.",
        "sample_rule": rule,
        "drop_reasons": dict(drops),
        "qualified": len(wells),
        "days_on": stats,
        "counts_by_play": dict(counts),
        "filters": {
            "min_months": MIN_MONTHS,
            "min_first_6_months_oil_bbl": MIN_FIRST6_OIL_BBL,
            "max_single_month_oil_bbl": MAX_MONTH_OIL_BBL,
            "left_censor": f"first oil in {catalog_first} is dropped because that is the first published xlsx",
        },
    }
    write_ndic_cache(sample, source, data_dir)
    return sample, source
