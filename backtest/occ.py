"""SCOOP/STACK Woodford and Meramec horizontals from free Oklahoma files.

Well identity is the Oklahoma Corporation Commission completion master
(``completions-wells-formations-base.xlsx``). Monthly oil and gas are the
Oklahoma Tax Commission public PUN Filing History report. Production is
reported by PUN, which is a lease, not a well. A PUN is kept only when that
completion file lists exactly one API on it. There is no allocation.

The curve is the default modified-Duong prior (m = 1.35, a shrunk toward 4
with strength 8). Oil late-life EUR is the 36-month forecast times the play
ratio in ``src/play_priors.json``. This score does not search a new curve.
Gas stays on the curve integral.
"""

import calendar
import re
from collections import defaultdict

PLAY = "scoop_stack"

# API county codes on the OCC completion county field (``051-GRADY``).
COUNTY_CODE = {
    "BLAINE": "011",
    "CANADIAN": "017",
    "CARTER": "019",
    "CUSTER": "039",
    "DEWEY": "043",
    "GARVIN": "049",
    "GRADY": "051",
    "KINGFISHER": "073",
    "MCCLAIN": "087",
    "STEPHENS": "137",
}

COMPLETIONS_URL = (
    "https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/"
    "completions-wells-formations-base.xlsx"
)
COMPLETIONS_DICT_URL = (
    "https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/"
    "completions-wells-formations-data-dictionary.xlsx"
)
WELLS_URL = "https://oklahoma.gov/content/dam/ok/en/occ/documents/og/ogdatafiles/rbdms-wells.csv"
OCC_PAGE_URL = "https://oklahoma.gov/occ/divisions/oil-gas/oil-gas-data.html"
OTC_PAGE_URL = "https://oklahoma.gov/tax/businesses/gross-production.html"
OTC_PUN_URL = "https://oktap.tax.ok.gov/OkTAP/web?link=PUBLICPUNLKP"
OTC_HISTORY_REPORT = "PUN Filing History"

# A 9-digit completion PUN is county plus the 6-digit sequence. The completed
# rows in the same file use the suffix 0-0000, and that suffix is what OkTAP
# files the lease under.
PUN_SUFFIX = "00000"


def county_name(value):
    text = str(value or "").upper().strip()
    if "-" in text:
        text = text.split("-", 1)[1].strip()
    return text


def _woodford(text):
    return "WOODFORD" in text or "WDFD" in text


def _meramec(text):
    return "MERAMEC" in text or "MRMC" in text or "MSMR" in text


def formation_bench(formations, codes=()):
    """Woodford, Meramec, or both. Any other named formation returns None.

    OCC files most STACK laterals as Mississippian, not Meramec. A bare
    Mississippian name is not this play. Sycamore, Springer, and Hunton are
    not this play either, including when they are commingled with Woodford.
    """
    names = [str(item or "").upper().strip() for item in formations]
    names = [item for item in names if item]
    for name in names:
        if _woodford(name) or _meramec(name):
            continue
        return None
    blob = " ".join(names + [str(item or "").upper() for item in codes])
    wood = _woodford(blob)
    mera = _meramec(blob)
    if wood and mera:
        return "woodford_meramec"
    if wood:
        return "woodford"
    if mera:
        return "meramec"
    return None


def normalize_pun(raw, county_code):
    """Return ``CCC-SSSSSS-P-XXXX`` or None when the digits are ambiguous.

    Accepted shapes, and only when the first three digits are ``county_code``:

    * 14 digits, already the OTC PUN.
    * 13 digits with a dropped leading zero (``1120417800000`` is Blaine
      ``011-204178-0-0000``).
    * 9 digits, county plus sequence. The suffix is ``0-0000``.
    """
    digits = re.sub(r"\D", "", str(raw or ""))
    code = str(county_code or "")
    if len(digits) == 13 and not digits.startswith("0"):
        digits = "0" + digits
    if len(digits) == 9 and digits.startswith(code):
        digits = digits + PUN_SUFFIX
    if len(digits) != 14 or not digits.startswith(code):
        return None
    return f"{digits[0:3]}-{digits[3:9]}-{digits[9]}-{digits[10:]}"


def pun_digits(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 13:
        digits = "0" + digits
    return digits if len(digits) == 14 else ""


def single_well_puns(rows):
    """Keep rows whose normalized PUN lists one API. ``rows`` need ``pun`` and ``api``."""
    grouped = defaultdict(set)
    for row in rows:
        grouped[row["pun"]].add(str(row["api"]))
    return [row for row in rows if len(grouped[row["pun"]]) == 1]


def _stream(product):
    text = str(product or "")
    if text.startswith("Crude Oil"):
        return "oil"
    if text.startswith("Natural Gas -"):
        return "gas"
    return None


def net_filing_rows(rows):
    """Monthly oil barrels and gas Mcf from one PUN Filing History export.

    The export repeats each filing: one row with the producer and purchaser
    names blank, and one row with those names filled. The volumes match.
    Each filing is exported twice, once with names and once without. The
    larger of those two counts is kept, so a blank-only filing that shares a
    volume with a different named filing is not dropped, and a named row is
    not added to its blank twin. Different purchaser lines in the same month
    are summed, and so are amendment rows (a negative reversal plus the
    replacement). Product 1 is oil. Product 5 is gas. Reclaimed oil and
    natural-gas liquids are not either stream.
    """
    counts = defaultdict(lambda: [0, 0])
    for row in rows:
        stream = _stream(row.get("product"))
        digits = pun_digits(row.get("pun"))
        period = str(row.get("period") or "")[:10]
        if stream is None or not digits or len(period) < 7 or period[4] != "-":
            continue
        try:
            volume = float(row.get("volume"))
        except (TypeError, ValueError):
            continue
        ym = period[:4] + period[5:7]
        key = (digits, ym, stream, f"{volume:.4f}", str(row.get("producer_no") or ""), str(row.get("purchaser_no") or ""))
        slot = counts[key]
        if str(row.get("producer_name") or "").strip() or str(row.get("purchaser_name") or "").strip():
            slot[0] += 1
        else:
            slot[1] += 1
    totals = defaultdict(lambda: {"oil": 0.0, "gas": 0.0})
    for (digits, ym, stream, vol_key, _producer, _purchaser), (named, blank) in counts.items():
        keep = max(named, blank)
        if keep:
            totals[(digits, ym)][stream] += keep * float(vol_key)
    return totals


def iter_spreadsheet_rows(text):
    """Yield cell lists from an OkTAP SpreadsheetML export."""
    for chunk in re.findall(r"<Row\b[^>]*>.*?</Row>", text, flags=re.S):
        vals = [""] * 10
        for part in chunk.split("<Cell")[1:]:
            attrs, _, rest = part.partition(">")
            match = re.search(r'ss:Index="(\d+)"', attrs)
            if not match:
                continue
            index = int(match.group(1)) - 1
            if index < 0 or index >= 10 or attrs.rstrip().endswith("/"):
                continue
            data = re.search(r"<Data[^>]*>(.*?)</Data>", rest)
            if data:
                vals[index] = data.group(1)
        if vals[0] and vals[0] != "PUN":
            yield {
                "pun": vals[0],
                "period": vals[3],
                "product": vals[4],
                "volume": vals[5],
                "producer_no": vals[6],
                "purchaser_no": vals[7],
                "producer_name": vals[8],
                "purchaser_name": vals[9],
            }


def days_in_month(ym):
    return calendar.monthrange(int(ym[:4]), int(ym[4:]))[1]


def add_month(ym):
    year, month = int(ym[:4]), int(ym[4:])
    month += 1
    if month == 13:
        year, month = year + 1, 1
    return f"{year}{month:02d}"


def oil_series(oil_by_ym, gas_by_ym):
    """Continuous oil months from first positive oil through the last.

    A month reported only as gas is zero oil. A month with neither report is
    left out, and ``qualify_history`` then calls it a gap.
    """
    positive = [ym for ym, oil in oil_by_ym.items() if oil > 0]
    if not positive:
        return {}
    first, last = min(positive), max(positive)
    filled = {}
    ym = first
    while ym <= last:
        if ym in oil_by_ym or ym in gas_by_ym:
            filled[ym] = float(oil_by_ym.get(ym, 0.0))
        ym = add_month(ym)
    return filled
