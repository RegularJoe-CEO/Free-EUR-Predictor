"""Turn an RRC export or a plain production table into days and rates.

The decline model is not involved. Monthly volumes are divided by the days in
the month, the same split the hindcast uses when a row has no days-on count.
When a days-on count is present and shorter than the month, the rate uses
that count, matching the hindcast. Each month is placed at its calendar
midpoint, counted from the first month with oil. Daily volumes are treated
as that day's rate.
"""

from __future__ import annotations

import calendar
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd

_MONTHS = {
    name: index
    for index, name in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}

_DAYS_EXACT = {"days", "day", "t", "time days", "days since", "days since ip"}
# Producing-day counts. These are not the fit clock. A header such as
# ``Days Produced`` used to match ``days `` and become the time axis.
_DAYS_ON_EXACT = {
    "days produced",
    "days on",
    "days on prod",
    "days on production",
    "producing days",
    "prod days",
    "days producing",
}
_DATE_EXACT = {
    "date",
    "prod date",
    "production date",
    "production month",
    "month",
    "report date",
    "cycle date",
    "date produced",
    "prod month",
    "calendar month",
}
_YEAR_EXACT = {"year", "yr", "cycle year", "prod year", "production year"}
_MONTH_EXACT = {
    "month",
    "cycle month",
    "prod month",
    "production month",
    "report month",
    "calendar month",
}
_YEAR_MONTH_EXACT = {
    "cycle year month",
    "year month",
    "yyyymm",
    "ym",
    "prod year month",
    "production year month",
}
_API_EXACT = {
    "api",
    "api no",
    "api number",
    "api num",
    "api14",
    "api 14",
    "api10",
    "api 10",
    "api8",
    "api 8",
    "well api",
    "api well",
    "api wellno",
    "api well no",
}
_LEASE_EXACT = {
    "lease",
    "lease no",
    "lease number",
    "lease num",
    "lease id",
    "rrc lease",
    "rrc lease no",
}
_DISTRICT_EXACT = {
    "district",
    "district no",
    "district number",
    "district num",
    "dist",
    "rrc district",
    "district name",
}
_SCHEDULE_EXACT = {"oil gas code", "og code"}
_WELL_EXACT = {"well no", "well number", "well num", "gas well no"}
_LEASE_NAME_EXACT = {"lease name"}
# Allowables, dispositions, and injection are not produced volume.
_VOLUME_SKIP = {
    "allow",
    "allowable",
    "disp",
    "disposition",
    "limit",
    "bal",
    "balance",
    "inject",
    "injection",
    "inj",
    "lift",
    "sales",
    "sold",
    "flare",
    "flared",
    "ending",
    "fuel",
}
_OIL_RATE_EXACT = {"bopd", "stbopd", "qo", "rate bblpd", "oil rate", "oil bpd", "oil bblpd"}
_GAS_RATE_EXACT = {"rate mscfd", "mcfd", "mscfd", "gas rate"}
_WATER_RATE_EXACT = {"bwpd", "rate bwpd", "water rate"}


class ProductionError(ValueError):
    """The file could not be read as one well's production."""


@dataclass(frozen=True)
class WellChoice:
    """One lease or well inside a production file."""

    key: str
    label: str


@dataclass
class ParseResult:
    frame: pd.DataFrame
    cadence: str
    n_months: int
    last_day: float
    oil_basis: str
    notes: list[str] = field(default_factory=list)
    # Preserve latest reporting status without changing the early-life fit frame.
    latest_reported_rates: dict[str, float] = field(default_factory=dict)

    @property
    def n_rows(self) -> int:
        return int(len(self.frame))


def load_production(source: bytes | str, well: str | None = None) -> ParseResult:
    """Read one lease or well.

    ``well`` is a :class:`WellChoice` key from :func:`list_wells`. A file with
    one series ignores it. A file with several leases or API numbers requires it.
    """
    text = _decode(source)
    if not text.strip():
        raise ProductionError("The file is empty.")
    if _is_rrc_report(text):
        return _parse_rrc(text)
    frame = _read_table(text)
    frame = _filter_well(frame, well)
    return _parse_table(frame)


def list_wells(source: bytes | str) -> list[WellChoice]:
    """Leases or wells in a table, when the file has more than one.

    A single series, a days-only file, and the formatted RRC lease report
    return an empty list. The caller then reads the file with no well key.
    """
    text = _decode(source)
    if not text.strip() or _is_rrc_report(text):
        return []
    frame = _read_table(text)
    return _well_choices(frame)


def normalize_header(name: object) -> str:
    text = str(name).replace("\ufeff", "").lower().strip()
    text = text.replace("_", " ").replace("-", " ").replace("/", " ").replace(".", " ")
    text = re.sub(r"[()\[\]{}:#]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def classify_header(name: object) -> str | None:
    """Map one column title to a role, or None when the column is unused."""
    norm = normalize_header(name)
    if not norm:
        return None
    if "cut" in norm or "ratio" in norm or "percent" in norm:
        return None
    if norm in _DAYS_ON_EXACT:
        return "days_on"
    if norm in _DAYS_EXACT or norm.startswith("days "):
        return "days"
    if norm in _YEAR_MONTH_EXACT:
        return "date"
    if norm in _YEAR_EXACT:
        return "year"
    if norm in _MONTH_EXACT:
        return "month"
    if _is_api_header(norm):
        return "api"
    if norm in _LEASE_EXACT:
        return "lease"
    if norm in _DISTRICT_EXACT:
        return "district"
    if norm in _SCHEDULE_EXACT:
        return "schedule"
    if norm in _WELL_EXACT:
        return "well_no"
    if norm in _LEASE_NAME_EXACT:
        return "lease_name"
    if norm in {"county", "county name"}:
        return "county"
    if norm in _DATE_EXACT or norm.endswith(" date"):
        return "date"
    if norm in _OIL_RATE_EXACT:
        return "oil_rate"
    if norm in _GAS_RATE_EXACT:
        return "gas_rate"
    if norm in _WATER_RATE_EXACT:
        return "water_rate"
    if _tokens(norm) & _VOLUME_SKIP:
        return None
    oil = _mentions_oil(norm)
    gas = _mentions_gas(norm)
    water = _mentions_water(norm)
    if oil + gas + water != 1:
        return None
    rate = _is_rate_name(norm)
    if oil:
        return "oil_rate" if rate else "oil_volume"
    if gas:
        return "gas_rate" if rate else "gas_volume"
    return "water_rate" if rate else "water_volume"


def _tokens(norm: str) -> set[str]:
    return set(norm.split())


def _is_api_header(norm: str) -> bool:
    if norm in _API_EXACT:
        return True
    if not norm.startswith("api"):
        return False
    # State, county, and unique number are pieces of an API, not the well id.
    # API_STATE_CODE is 42 for every Texas well, so it cannot separate wells.
    return not (_tokens(norm) & {"county", "unique", "state"})


def _mentions_oil(norm: str) -> bool:
    tokens = _tokens(norm)
    if tokens & {"oil", "crude", "condensate", "cond", "bopd", "stbopd"}:
        return True
    return "bopd" in norm or "stbopd" in norm


def _mentions_gas(norm: str) -> bool:
    tokens = _tokens(norm)
    if tokens & {"gas", "csgd", "casinghead", "mscf", "mcf", "mcfd", "mscfd"}:
        return True
    if "casing head" in norm or "casinghead" in norm:
        return True
    return "mscf" in norm or "mcf" in norm


def _mentions_water(norm: str) -> bool:
    return "water" in norm or "bwpd" in norm


def _is_rate_name(norm: str) -> bool:
    if any(token in norm for token in ("rate", "per day", "bblpd", "bopd", "bpd", "mscfd", "mcfd", "bwpd", "daily")):
        return True
    return any(token in norm for token in ("bbl d", "stb d", "mcf d", "mscf d"))


def _decode(source: bytes | str) -> str:
    if isinstance(source, str):
        return source.lstrip("\ufeff")
    try:
        return source.decode("utf-8-sig")
    except UnicodeDecodeError:
        return source.decode("latin-1")


def _is_rrc_report(text: str) -> bool:
    head = text[:3000].lower()
    if "lease production and disposition" in head or "search criteria" in head:
        return True
    return "(mcf)" in head and "(bbl)" in head and "production" in head and "disposition" in head


def _parse_rrc(text: str) -> ParseResult:
    rows = list(csv.reader(io.StringIO(text)))
    group_idx = None
    header_idx = None
    for index, row in enumerate(rows):
        joined = ",".join(row)
        first = row[0].strip().strip('"').strip() if row else ""
        if group_idx is None and (("(MCF)" in joined) or ("(BBL)" in joined)) and first.lower() != "date":
            group_idx = index
        if first.lower() == "date":
            header_idx = index
            break
    if header_idx is None:
        raise ProductionError(
            "This looks like a Texas RRC lease report, but there is no row that starts with Date."
        )

    gas_col, oil_col, water_col = None, None, None
    if group_idx is not None:
        for index, label in enumerate(rows[group_idx]):
            folded = label.strip().lower()
            if not folded:
                continue
            if "gas" in folded and gas_col is None:
                gas_col = index
            if ("oil" in folded or "condensate" in folded) and oil_col is None:
                oil_col = index
            if "water" in folded and water_col is None:
                water_col = index
    else:
        gas_col, oil_col, water_col = 1, 3, 5

    if oil_col is None:
        raise ProductionError(
            "This RRC report has no oil column. The group header should contain Oil or Condensate (BBL)."
        )

    records = []
    for row in rows[header_idx + 1 :]:
        if not row or all(cell.strip() == "" for cell in row):
            continue
        first = row[0].strip().strip('"').strip()
        if first.lower().startswith("total"):
            break
        produced = _parse_month_start(first)
        if produced is None:
            continue
        records.append(
            (
                produced,
                _cell_number(row, gas_col),
                _cell_number(row, oil_col),
                _cell_number(row, water_col),
            )
        )
    if not records:
        raise ProductionError("No monthly production rows were found under the Date header.")
    oil_known = any(np.isfinite(oil) for _, _, oil, _ in records)
    gas_known = any(np.isfinite(gas) and gas > 0 for _, gas, _, _ in records)
    if not oil_known and not gas_known:
        raise ProductionError("The oil column has no numbers.")

    records.sort(key=lambda item: item[0])
    first_month = records[0][0]
    built = []
    for produced, gas, oil, water in records:
        days_in_month = calendar.monthrange(produced.year, produced.month)[1]
        day = (produced - first_month).days + days_in_month / 2.0
        built.append(
            {
                "date": produced.strftime("%Y-%m-%d"),
                "days": day,
                "rate_bblpd": (oil / days_in_month) if np.isfinite(oil) else np.nan,
                "rate_mscfd": (gas / days_in_month) if np.isfinite(gas) else np.nan,
                "rate_bwpd": (water / days_in_month) if np.isfinite(water) else np.nan,
                "oil_bbl_month": oil,
                "gas_mcf_month": gas,
                "water_bbl_month": water,
            }
        )
    frame = pd.DataFrame(built)
    notes = [
        "Read as a Texas RRC lease production table. Monthly oil was divided by the days in each month. "
        "Each month is placed at its midpoint."
    ]
    return _finish(frame, "monthly", "monthly volume", notes, clock_from_dates=True)


def _cell_number(row: list[str], index: int | None) -> float:
    if index is None or index >= len(row):
        return np.nan
    return parse_number(row[index])


def _parse_month_start(value: object) -> datetime | None:
    parsed = parse_date(value)
    if parsed is None:
        return None
    return datetime(parsed.year, parsed.month, 1)


def _read_table(text: str) -> pd.DataFrame:
    lines = text.splitlines()
    candidates = []
    for index, line in enumerate(lines[:60]):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if any(mark in line for mark in ",\t;}") and any(char.isalpha() for char in line):
            candidates.append(index)
    if not candidates:
        raise ProductionError(
            "No header row found. Use a CSV with a date or days column and an oil column."
        )
    recognized = None
    fallback = None
    fallback_score = None
    for index in candidates[:8]:
        block = "\n".join(lines[index:])
        try:
            frame = _read_csv_block(block)
        except pd.errors.ParserError:
            continue
        if frame.shape[1] < 2:
            continue
        score = _header_score(frame)
        if fallback is None or score > fallback_score:
            fallback = frame
            fallback_score = score
        if _table_is_recognized(frame):
            recognized = frame
            break
    if recognized is not None:
        return recognized
    if fallback is not None:
        return fallback
    raise ProductionError(
        "Could not read this file as a CSV. Check that it is comma, tab, semicolon, or } separated."
    )


def _read_csv_block(block: str) -> pd.DataFrame:
    first = next((line for line in block.splitlines() if line.strip()), "")
    counts = {separator: first.count(separator) for separator in ("\t", ";", "}", ",")}
    separator = max(counts, key=counts.get)
    if counts[separator] == 0:
        separator = ","
    return pd.read_csv(io.StringIO(block), sep=separator, dtype=str, engine="python")


def _header_score(frame: pd.DataFrame) -> tuple[int, int]:
    """Prefer a row whose titles are columns, over a data row used as a header."""
    known = sum(classify_header(column) is not None for column in frame.columns)
    letters = sum(any(char.isalpha() for char in normalize_header(column)) for column in frame.columns)
    return (known, letters)


def _table_is_recognized(frame: pd.DataFrame) -> bool:
    roles = {classify_header(column) for column in frame.columns}
    has_oil = bool(roles & {"oil_rate", "oil_volume"})
    has_time = bool(roles & {"days", "date", "year", "month"})
    return has_oil and has_time


def _parse_table(frame: pd.DataFrame) -> ParseResult:
    if frame.empty:
        raise ProductionError("The table has a header and no data rows.")
    columns = [(column, normalize_header(column), classify_header(column)) for column in frame.columns]
    oil = _pick(frame, columns, "oil_rate", "oil_volume")
    if oil is None:
        raise ProductionError(
            "Missing an oil column. Expected Oil, Oil (BBL), Condensate, BOPD, or LEASE_OIL_PROD_VOL. "
            f"Columns in the file: {_column_list(frame)}."
        )
    gas = _pick(frame, columns, "gas_rate", "gas_volume")
    water = _pick(frame, columns, "water_rate", "water_volume")
    days_col = next((column for column, _, role in columns if role == "days"), None)
    days_on_col = next((column for column, _, role in columns if role == "days_on"), None)
    date_col = next((column for column, _, role in columns if role == "date"), None)
    year_col = next((column for column, _, role in columns if role == "year"), None)
    month_named = next((column for column, _, role in columns if role == "month"), None)
    month_number = _month_number_column(frame, columns)

    dates = _resolve_dates(frame, date_col, year_col, month_number, month_named)
    day_numbers = None if days_col is None else frame[days_col].map(parse_number)

    oil_values = frame[oil[0]].map(parse_number)
    if not np.isfinite(oil_values.to_numpy(dtype=float)).any() and not _stream_is_positive(frame, gas):
        raise ProductionError(f"The oil column ({oil[0]}) has no numbers.")

    has_days = day_numbers is not None and np.isfinite(day_numbers.to_numpy(dtype=float)).any()
    has_dates = dates is not None and dates.notna().any()
    if not has_days and not has_dates:
        if year_col is not None and month_number is None and date_col is None and month_named is None:
            raise ProductionError(
                f"Missing a month column to go with {year_col}. Expected CYCLE_MONTH or Month. "
                f"Columns in the file: {_column_list(frame)}."
            )
        if date_col is not None or year_col is not None or month_named is not None:
            raise ProductionError(
                "The date column could not be read. Use YYYY-MM-DD, YYYY-MM, YYYYMM, or Jan 2016."
            )
        raise ProductionError(
            "Missing a date column. Expected Date, CYCLE_YEAR and CYCLE_MONTH, CYCLE_YEAR_MONTH, or days. "
            f"Columns in the file: {_column_list(frame)}."
        )
    daily_clock = has_days and _day_numbers_are_daily(day_numbers)
    if has_dates and not has_days:
        use_dates = True
    elif has_days and not has_dates:
        use_dates = False
    elif daily_clock:
        # The file already numbers each day. One dated row keeps that clock
        # instead of being divided by the length of its month.
        use_dates = False
    else:
        # Both are present and the day numbers are monthly. A volume needs the
        # calendar length. A rate keeps the day numbers.
        use_dates = oil[1] == "oil_volume"

    notes: list[str] = []
    left_out = _left_out_oil(frame, columns, oil)
    if left_out:
        notes.append(left_out)
    if use_dates:
        cadence, day_values, divisor = _days_from_dates(dates)
        oil_array = oil_values.to_numpy(dtype=float)
        if oil[1] == "oil_volume" and cadence == "monthly":
            rates = oil_array / divisor
            notes.append("Monthly oil was divided by the days in each month to get BOPD.")
            oil_basis = "monthly volume"
        elif oil[1] == "oil_volume":
            rates = oil_array
            notes.append("Daily oil volume was used as BOPD.")
            oil_basis = "daily volume"
        else:
            rates = oil_array
            oil_basis = "rate"
            if cadence == "monthly":
                notes.append("Oil was read as a rate. It was not divided by the days in the month.")
        date_strings = dates.dt.strftime("%Y-%m-%d").astype(object)
        date_strings = date_strings.where(dates.notna(), other=None).to_numpy()
        gas_rates, gas_month = _secondary_rates(frame, gas, "gas", cadence, divisor)
        water_rates, water_month = _secondary_rates(frame, water, "water", cadence, divisor)
        built = pd.DataFrame(
            {
                "date": date_strings,
                "days": day_values,
                "rate_bblpd": rates,
                "oil_bbl_month": oil_array if oil_basis == "monthly volume" else np.nan,
            }
        )
    else:
        cadence, day_values, shift_note = _clean_day_numbers(day_numbers)
        if shift_note:
            notes.append(shift_note)
        divisor = _day_gaps(day_values) if cadence == "monthly" else None
        oil_array = oil_values.to_numpy(dtype=float)
        if oil[1] == "oil_volume" and cadence == "monthly":
            rates = oil_array / divisor
            notes.append(
                "Monthly oil was divided by the spacing between the day numbers. "
                "A date column gives a more exact days-in-month split."
            )
            oil_basis = "monthly volume"
        elif oil[1] == "oil_volume":
            rates = oil_array
            oil_basis = "daily volume"
        else:
            rates = oil_array
            oil_basis = "rate"
        gas_rates, gas_month = _secondary_rates(frame, gas, "gas", cadence, divisor)
        water_rates, water_month = _secondary_rates(frame, water, "water", cadence, divisor)
        built = pd.DataFrame({"days": day_values, "rate_bblpd": rates})
        # A rate file can carry its own day numbers and still name the months.
        # The day numbers stay the fit clock. The dates stay so a vintage
        # correction can read the first production year.
        if has_dates:
            date_strings = dates.dt.strftime("%Y-%m-%d").astype(object)
            built["date"] = date_strings.where(dates.notna(), other=None).to_numpy()

    if gas_rates is not None:
        built["rate_mscfd"] = gas_rates
    if water_rates is not None:
        built["rate_bwpd"] = water_rates
    if oil_basis == "monthly volume" and "oil_bbl_month" not in built.columns:
        built["oil_bbl_month"] = oil_values.to_numpy()
    if gas_month is not None:
        built["gas_mcf_month"] = gas_month
    if water_month is not None:
        built["water_bbl_month"] = water_month
    if cadence == "monthly" and days_on_col is not None:
        built = _apply_days_on(
            built,
            frame[days_on_col].map(parse_number).to_numpy(dtype=float),
            oil_basis,
            notes,
        )
    county_col = next((column for column, _, role in columns if role == "county"), None)
    if county_col is not None:
        names = frame[county_col].map(lambda value: "" if value is None else str(value).strip())
        names = names[(names != "") & (names.str.lower() != "nan")]
        if len(names):
            built["county"] = str(names.iloc[0])
    return _finish(built, cadence, oil_basis, notes, clock_from_dates=use_dates)


def _pick(frame, columns, rate_role: str, volume_role: str) -> tuple[object, str] | None:
    """Prefer a rate column that has oil, otherwise the volume column that has oil.

    An oil lease reports LEASE_OIL_PROD_VOL and a gas lease reports condensate.
    Casinghead gas and gas-well gas are the same kind of choice. The column
    with production wins. A rate still wins over a volume when both are positive,
    which is what a file that carries BOPD and monthly barrels means.
    """
    rates = [item for item in columns if item[2] == rate_role]
    volumes = [item for item in columns if item[2] == volume_role]

    def rank(item):
        # The header decides production versus cumulative. The total only
        # breaks a tie, and only among columns that actually have oil.
        return (_column_score(item), _positive_total(frame, item[0]))

    positive_rates = [item for item in rates if _positive_total(frame, item[0]) > 0]
    if positive_rates:
        chosen = max(positive_rates, key=rank)
        return chosen[0], chosen[2]
    positive_volumes = [item for item in volumes if _positive_total(frame, item[0]) > 0]
    if positive_volumes:
        chosen = max(positive_volumes, key=rank)
        return chosen[0], chosen[2]
    numbered = [item for item in rates + volumes if _has_number(frame, item[0])]
    pool = numbered or rates or volumes
    if not pool:
        return None
    chosen = max(pool, key=rank)
    return chosen[0], chosen[2]


def _has_number(frame, column) -> bool:
    values = frame[column].map(parse_number).to_numpy(dtype=float)
    return bool(np.isfinite(values).any())


def _positive_total(frame, column) -> float:
    values = frame[column].map(parse_number).to_numpy(dtype=float)
    if not np.isfinite(values).any():
        return 0.0
    return float(np.nansum(np.clip(values, 0, None)))


def _left_out_oil(frame, columns, chosen) -> str | None:
    if chosen is None or chosen[1] != "oil_volume":
        return None
    column = chosen[0]
    for other, _norm, role in columns:
        if other == column or role != "oil_volume":
            continue
        if _positive_total(frame, other) <= 0:
            continue
        return f"Oil was read from {column}. {other} also has oil and was not added."
    return None


def _column_score(item: tuple[object, str, str | None]) -> float:
    _, norm, role = item
    score = 10.0
    if role and role.endswith("rate"):
        score += 5
    if "prod" in norm:
        score += 8
    if "lease" in norm:
        score += 4
    tokens = _tokens(norm)
    if "oil" in tokens and "cond" not in tokens and "condensate" not in tokens:
        score += 3
    if tokens & {"cum", "cumulative"} or "cumul" in norm:
        score -= 25
    if any(word in norm for word in ("disposition", "sales", "sold", "flare")):
        score -= 25
    return score


def _column_list(frame: pd.DataFrame) -> str:
    names = [str(column) for column in list(frame.columns)[:12]]
    if len(frame.columns) > 12:
        names.append(f"{len(frame.columns) - 12} more")
    return ", ".join(names)


def _month_number_column(frame, columns) -> object | None:
    """A month column of 1-12, when a year column will carry the year."""
    for column, _norm, role in columns:
        if role != "month":
            continue
        numbers = frame[column].map(parse_number)
        finite = numbers[np.isfinite(numbers.to_numpy(dtype=float))]
        if len(finite) and finite.between(1, 12).all():
            return column
    return None


def _resolve_dates(frame, date_col, year_col, month_col, month_named=None) -> pd.Series | None:
    if year_col is not None and month_col is not None:
        dates = []
        for year_value, month_value in zip(frame[year_col], frame[month_col], strict=True):
            year = parse_number(year_value)
            month = parse_number(month_value)
            if not np.isfinite(year) or not np.isfinite(month):
                dates.append(pd.NaT)
                continue
            try:
                dates.append(pd.Timestamp(int(year), int(month), 1))
            except (ValueError, OverflowError):
                dates.append(pd.NaT)
        series = pd.Series(dates)
        if series.notna().any():
            return series
    source = date_col if date_col is not None else month_named
    if source is None:
        return None
    parsed = frame[source].map(parse_date)
    series = pd.to_datetime(parsed, errors="coerce")
    if series.notna().any():
        return series
    return None


def _days_from_dates(dates: pd.Series) -> tuple[str, np.ndarray, np.ndarray]:
    valid = dates.dropna()
    if valid.empty:
        raise ProductionError(
            "The date column could not be read. Use YYYY-MM-DD, YYYY-MM, YYYYMM, or Jan 2016."
        )
    ordered = dates.copy()
    # Duplicate cycles would pull the median toward zero. A lone month-start
    # date (Jan 2019, YYYY-MM, or CYCLE_YEAR_MONTH) is one month. A lone
    # mid-month date is one day.
    unique = valid.drop_duplicates().sort_values()
    deltas = unique.diff().dt.days.dropna()
    if len(deltas) == 0:
        only = pd.Timestamp(unique.iloc[0])
        median_step = 30.0 if int(only.day) == 1 else 1.0
    else:
        median_step = float(deltas.median())
    cadence = "monthly" if median_step >= 20 else "daily"
    first = valid.min()
    day_values = []
    divisors = []
    for stamp in ordered:
        if pd.isna(stamp):
            day_values.append(np.nan)
            divisors.append(np.nan)
            continue
        stamp = pd.Timestamp(stamp)
        if cadence == "monthly":
            month_start = pd.Timestamp(year=stamp.year, month=stamp.month, day=1)
            first_start = pd.Timestamp(year=first.year, month=first.month, day=1)
            length = calendar.monthrange(stamp.year, stamp.month)[1]
            day_values.append((month_start - first_start).days + length / 2.0)
            divisors.append(float(length))
        else:
            day_values.append(float((stamp.normalize() - first.normalize()).days) + 1.0)
            divisors.append(1.0)
    return cadence, np.asarray(day_values, dtype=float), np.asarray(divisors, dtype=float)


def _day_numbers_are_daily(day_numbers: pd.Series) -> bool:
    """True when the numbered clock is a day count, including a single small day."""
    values = day_numbers.to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    if len(finite) == 0:
        return False
    if len(finite) == 1:
        return float(finite[0]) <= 40.0
    step = float(np.median(np.diff(np.sort(finite))))
    return step <= 20.0


def _clean_day_numbers(day_numbers: pd.Series) -> tuple[str, np.ndarray, str | None]:
    values = day_numbers.to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    if len(finite) >= 2:
        step = float(np.median(np.diff(np.sort(finite))))
        cadence = "monthly" if step > 20 else "daily"
    else:
        only = float(finite[0]) if len(finite) else 0.0
        cadence = "monthly" if only > 40 else "daily"
    note = None
    if np.nanmin(values) == 0:
        values = values + 1.0
        note = "Day numbers started at 0 and were shifted by 1 so the first day is day 1."
    if np.nanmin(values) < 0:
        raise ProductionError("The days column has negative values.")
    return cadence, values, note


def _day_gaps(day_values: np.ndarray) -> np.ndarray:
    finite = day_values[np.isfinite(day_values)]
    if len(finite) < 2:
        gap = 30.4375
        return np.full(day_values.shape, gap)
    ordered = np.sort(finite)
    gaps = np.diff(ordered)
    typical = float(np.median(gaps[gaps > 0])) if np.any(gaps > 0) else 30.4375
    assigned = []
    # Map each day coordinate to the gap that follows it, and the last point to the typical gap.
    lookup = {float(day): float(gap) for day, gap in zip(ordered[:-1], gaps)}
    for value in day_values:
        if not np.isfinite(value):
            assigned.append(np.nan)
        else:
            assigned.append(lookup.get(float(value), typical))
    return np.asarray(assigned, dtype=float)


def _rate_day_count(days_produced, days_in_month):
    """Days to divide a monthly volume by. Same rule as the hindcast."""
    calendar_days = float(days_in_month)
    if not np.isfinite(calendar_days) or calendar_days <= 0:
        return calendar_days
    if days_produced is None or not np.isfinite(days_produced):
        return calendar_days
    produced = float(days_produced)
    if produced <= 0 or produced > calendar_days:
        return calendar_days
    return produced


def _apply_days_on(built, days_on, oil_basis, notes):
    """Replace calendar-day rates with producing-day rates when the count is usable.

    The hindcast divides DJ and Bakken monthly volumes by days on production.
    A live upload of the same file has to use that same rate, and it has to
    keep the count so the forecast can scale a partial first month.
    """
    if "date" not in built.columns:
        return built
    dates = pd.to_datetime(built["date"], errors="coerce")
    calendar_days = []
    for stamp in dates:
        if pd.isna(stamp):
            calendar_days.append(np.nan)
        else:
            stamp = pd.Timestamp(stamp)
            calendar_days.append(float(calendar.monthrange(stamp.year, stamp.month)[1]))
    calendar_days = np.asarray(calendar_days, dtype=float)
    produced = np.asarray(days_on, dtype=float)
    if len(produced) != len(built):
        return built
    rate_days = np.array(
        [_rate_day_count(p, c) for p, c in zip(produced, calendar_days)],
        dtype=float,
    )
    built = built.copy()
    built["days_produced"] = produced
    built["days_in_month"] = calendar_days
    volume_for = {
        "rate_bblpd": "oil_bbl_month",
        "rate_mscfd": "gas_mcf_month",
        "rate_bwpd": "water_bbl_month",
    }
    changed = False
    for rate_col, volume_col in volume_for.items():
        if rate_col not in built.columns or volume_col not in built.columns:
            continue
        if rate_col == "rate_bblpd" and oil_basis != "monthly volume":
            continue
        volume = pd.to_numeric(built[volume_col], errors="coerce").to_numpy(dtype=float)
        rate = np.where(
            np.isfinite(volume) & np.isfinite(rate_days) & (rate_days > 0),
            volume / rate_days,
            np.nan,
        )
        built[rate_col] = rate
        changed = True
    if changed and not any("days on production" in note for note in notes):
        notes.append(
            "Monthly volumes were divided by days on production when that count "
            "was shorter than the month."
        )
    return built


def _secondary_rates(frame, picked, kind: str, cadence: str, divisor):
    if picked is None:
        return None, None
    column, role = picked
    values = frame[column].map(parse_number).to_numpy(dtype=float)
    month_values = None
    if role.endswith("volume") and cadence == "monthly":
        month_values = values.copy()
        rates = values / np.asarray(divisor, dtype=float)
    elif role.endswith("volume"):
        rates = values
    else:
        rates = values
    return rates, month_values


def _classified(frame: pd.DataFrame):
    return [(column, normalize_header(column), classify_header(column)) for column in frame.columns]


def _role_column(columns, role: str, prefer: tuple[str, ...] = ()):
    matches = [(column, norm) for column, norm, found in columns if found == role]
    if not matches:
        return None
    for needle in prefer:
        for column, norm in matches:
            if needle in norm:
                return column
    return matches[0][0]


def _clean_id(value: object) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "null", "nat"}:
        return ""
    return text


def _norm_api(value: object) -> str:
    digits = re.sub(r"\D", "", _clean_id(value))
    if len(digits) < 5 or set(digits) <= {"0"}:
        return ""
    return digits


def _norm_lease_id(value: object) -> str:
    text = _clean_id(value)
    digits = re.sub(r"\D", "", text)
    if digits and not set(digits) <= {"0"}:
        return digits.zfill(6)[-6:]
    return text.upper()


def _norm_district_id(value: object) -> str:
    text = _clean_id(value)
    if not text:
        return ""
    if re.fullmatch(r"\d+", text):
        return text.zfill(2)[-2:]
    return text.upper()


def _entity_keys(frame: pd.DataFrame, columns) -> pd.Series | None:
    """A key per row when the file has more than one lease or well, else None."""
    api_col = _role_column(columns, "api")
    lease_col = _role_column(columns, "lease", ("no", "number", "num"))
    if api_col is not None:
        apis = frame[api_col].map(_norm_api)
        if len({value for value in apis if value}) > 1:
            return apis.map(lambda value: f"api:{value}" if value else "")
    if lease_col is None:
        name_col = _role_column(columns, "lease_name")
        if name_col is None:
            return None
        names = frame[name_col].map(lambda value: _clean_id(value).upper())
        if len({value for value in names if value}) <= 1:
            return None
        return names.map(lambda value: f"name:{value}" if value else "")

    district_col = _role_column(columns, "district", ("no", "number", "num"))
    schedule_col = _role_column(columns, "schedule")
    well_col = _role_column(columns, "well_no")
    leases = frame[lease_col].map(_norm_lease_id)
    districts = frame[district_col].map(_norm_district_id) if district_col is not None else None
    schedules = (
        frame[schedule_col].map(lambda value: _clean_id(value).upper()) if schedule_col is not None else None
    )
    wells = frame[well_col].map(_clean_id) if well_col is not None else None
    use_well = wells is not None and len({value for value in wells if value}) > 1
    keys = []
    for position in range(len(frame)):
        lease = leases.iloc[position]
        if not lease:
            keys.append("")
            continue
        parts = ["lease", lease]
        if districts is not None and districts.iloc[position]:
            parts.append(str(districts.iloc[position]))
        if schedules is not None and schedules.iloc[position]:
            parts.append(str(schedules.iloc[position]))
        if use_well and wells.iloc[position]:
            parts.extend(("well", str(wells.iloc[position])))
        keys.append("|".join(parts))
    series = pd.Series(keys, index=frame.index)
    if len({value for value in series if value}) <= 1:
        return None
    return series


def _api_label(digits: str) -> str:
    if len(digits) == 10:
        return f"API {digits[:2]}-{digits[2:5]}-{digits[5:]}"
    if len(digits) == 8:
        return f"API {digits[:3]}-{digits[3:]}"
    return f"API {digits}"


def _label_for_key(frame, columns, keys: pd.Series, key: str) -> str:
    row = frame.loc[keys == key].iloc[0]
    if key.startswith("api:"):
        label = _api_label(key.split(":", 1)[1])
        name_col = _role_column(columns, "lease_name")
        name = _clean_id(row[name_col]) if name_col is not None else ""
        return f"{label}, {name}" if name else label
    if key.startswith("name:"):
        return key.split(":", 1)[1]
    lease_col = _role_column(columns, "lease", ("no", "number", "num"))
    district_col = _role_column(columns, "district", ("no", "number", "num"))
    schedule_col = _role_column(columns, "schedule")
    name_col = _role_column(columns, "lease_name")
    well_col = _role_column(columns, "well_no")
    lease = _clean_id(row[lease_col]) if lease_col is not None else ""
    district = _clean_id(row[district_col]) if district_col is not None else ""
    schedule = _clean_id(row[schedule_col]).upper() if schedule_col is not None else ""
    name = _clean_id(row[name_col]) if name_col is not None else ""
    well = _clean_id(row[well_col]) if well_col is not None else ""
    if schedule == "G":
        kind = "Gas lease"
    elif schedule == "O":
        kind = "Oil lease"
    else:
        kind = "Lease"
    label = f"{kind} {lease}" if lease else kind
    if district:
        label = f"{label}, district {district}"
    if well and "|well|" in f"|{key}|":
        label = f"{label}, well {well}"
    if name:
        label = f"{label}, {name}"
    return label


def _well_choices(frame: pd.DataFrame) -> list[WellChoice]:
    columns = _classified(frame)
    keys = _entity_keys(frame, columns)
    if keys is None:
        return []
    choices = []
    seen = set()
    for key in keys:
        if not key or key in seen:
            continue
        seen.add(key)
        choices.append(WellChoice(key, _label_for_key(frame, columns, keys, key)))
    choices.sort(key=lambda item: (item.label.lower(), item.key))
    return choices if len(choices) > 1 else []


def _filter_well(frame: pd.DataFrame, well: str | None) -> pd.DataFrame:
    choices = _well_choices(frame)
    if len(choices) <= 1:
        return frame
    if well is None:
        labels = [choice.label for choice in choices[:3]]
        extra = "" if len(choices) <= 3 else f" and {len(choices) - 3} more"
        raise ProductionError(
            f"This file has {len(choices)} leases or wells ({', '.join(labels)}{extra}). Pick one."
        )
    if well not in {choice.key for choice in choices}:
        raise ProductionError(f"No lease or well matches {well}.")
    keys = _entity_keys(frame, _classified(frame))
    return frame.loc[keys == well].copy()


def _anchor_at_first_oil(
    frame: pd.DataFrame, cadence: str, *, clock_from_dates: bool, column: str = "rate_bblpd",
) -> tuple[pd.DataFrame, str | None]:
    """Drop blank or zero months outside the first and last producing month.

    The hindcast starts the day clock at the first month with oil greater
    than zero. A dry-gas file uses gas the same way. A leading zero is not
    first production, and it is not the vintage year. Shut-in months between
    the first and last producing month stay.
    """
    if cadence != "monthly" or frame.empty or column not in frame.columns:
        return frame, None
    oil = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)
    positive = np.flatnonzero(np.isfinite(oil) & (oil > 0))
    if len(positive) == 0:
        return frame, None
    start = int(positive[0])
    stop = int(positive[-1]) + 1
    origin = float(frame["days"].iloc[0])
    trimmed = frame.iloc[start:stop].reset_index(drop=True)
    collapsed = _collapse_same_month(trimmed)
    dropped = start > 0 or stop < len(frame)
    if not dropped and len(collapsed) == len(trimmed):
        return frame, None
    # A days column already numbers the clock. Main only shifts a column that
    # starts at 0, and that shift already happened. Dropping a leading zero
    # leaves those day numbers where the file put them. A clock built from
    # the dates is counted again from the first month with oil.
    if start > 0 and clock_from_dates:
        _reanchor_days(collapsed, origin, from_dates=True)
    collapsed = collapsed.sort_values("days", kind="mergesort").reset_index(drop=True)
    note = None
    if dropped:
        noun = "oil" if column == "rate_bblpd" else "gas"
        note = (
            f"Production starts at the first month with {noun}. "
            f"Blank or zero months before that month, and after the last {noun} month, were left out."
        )
    return collapsed, note


def _collapse_same_month(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per calendar month. A repeated PDQ cycle keeps the larger oil volume."""
    if "date" not in frame.columns or frame.empty:
        return frame
    periods = pd.to_datetime(frame["date"], errors="coerce").dt.to_period("M")
    if periods.isna().all() or periods.nunique(dropna=True) == int(periods.notna().sum()):
        return frame
    oil = pd.to_numeric(frame["rate_bblpd"], errors="coerce")
    chosen = []
    position = {}
    for index, period in periods.items():
        if pd.isna(period):
            chosen.append(index)
            continue
        previous = position.get(period)
        if previous is None:
            position[period] = index
            chosen.append(index)
            continue
        previous_oil = oil.loc[previous]
        this_oil = oil.loc[index]
        if pd.notna(this_oil) and (pd.isna(previous_oil) or float(this_oil) > float(previous_oil)):
            chosen[chosen.index(previous)] = index
            position[period] = index
    if len(chosen) == len(frame):
        return frame
    return frame.loc[chosen].reset_index(drop=True)


def _reanchor_days(frame: pd.DataFrame, origin_day: float, *, from_dates: bool) -> None:
    # A clock that came from a days column keeps its spacing. Only a clock we
    # built from the calendar is rebuilt from the first month that has oil.
    if from_dates and "date" in frame.columns:
        dates = pd.to_datetime(frame["date"], errors="coerce")
        if dates.notna().any():
            _cadence, days, _divisors = _days_from_dates(dates)
            frame["days"] = days
            return
    days = pd.to_numeric(frame["days"], errors="coerce").to_numpy(dtype=float)
    finite = days[np.isfinite(days)]
    if len(finite) == 0 or not np.isfinite(origin_day):
        return
    frame["days"] = days - (float(finite[0]) - float(origin_day))


def _array_positive(values) -> bool:
    array = np.asarray(values, dtype=float)
    return bool(array.size and np.any(np.isfinite(array) & (array > 0)))


def _stream_is_positive(frame: pd.DataFrame, picked) -> bool:
    if picked is None:
        return False
    return _array_positive(frame[picked[0]].map(parse_number).to_numpy(dtype=float))


def _finish(
    frame: pd.DataFrame,
    cadence: str,
    oil_basis: str,
    notes: list[str],
    *,
    clock_from_dates: bool = False,
) -> ParseResult:
    keep = frame[np.isfinite(frame["days"].to_numpy(dtype=float))].copy()
    keep = keep.sort_values("days", kind="mergesort").reset_index(drop=True)
    latest_reported_rates = {}
    if not keep.empty:
        latest = keep.loc[keep["days"] == keep["days"].max()]
        for column in ("rate_bblpd", "rate_mscfd", "rate_bwpd"):
            if column in latest:
                values = pd.to_numeric(latest[column], errors="coerce")
                latest_reported_rates[column] = float(values.max()) if values.notna().any() else float("nan")
    oil_ok = "rate_bblpd" in keep.columns and _array_positive(keep["rate_bblpd"].to_numpy(dtype=float))
    gas_ok = "rate_mscfd" in keep.columns and _array_positive(keep["rate_mscfd"].to_numpy(dtype=float))
    if oil_ok:
        keep, anchor_note = _anchor_at_first_oil(keep, cadence, clock_from_dates=clock_from_dates)
    elif gas_ok:
        keep = keep.drop(columns=[name for name in ("rate_bblpd", "oil_bbl_month") if name in keep.columns])
        keep, anchor_note = _anchor_at_first_oil(
            keep, cadence, clock_from_dates=clock_from_dates, column="rate_mscfd",
        )
    else:
        anchor_note = None
    if anchor_note:
        notes = [*notes, anchor_note]
    for column in ("rate_mscfd", "rate_bwpd", "oil_bbl_month", "gas_mcf_month", "water_bbl_month"):
        if column not in keep.columns:
            continue
        numeric = pd.to_numeric(keep[column], errors="coerce")
        if not np.isfinite(numeric.to_numpy(dtype=float)).any():
            keep = keep.drop(columns=[column])
    if keep.empty:
        raise ProductionError("No rows with a day number and an oil value were found.")
    if not oil_ok and not gas_ok:
        if "rate_bblpd" not in keep.columns or not np.isfinite(keep["rate_bblpd"].to_numpy(dtype=float)).any():
            raise ProductionError("The oil column has no numbers.")
        raise ProductionError("The oil column has no value greater than zero.")
    days = keep["days"].to_numpy(dtype=float)
    if "date" in keep.columns and keep["date"].notna().any():
        periods = pd.to_datetime(keep["date"], errors="coerce").dt.to_period("M")
        n_months = int(periods.nunique(dropna=True))
    elif cadence == "monthly":
        n_months = int(len(keep))
    else:
        n_months = max(1, int(round(float(np.nanmax(days)) / 30.4375)))
    return ParseResult(
        frame=keep.reset_index(drop=True),
        cadence=cadence,
        n_months=n_months,
        last_day=float(np.nanmax(days)),
        oil_basis=oil_basis,
        notes=notes,
        latest_reported_rates=latest_reported_rates,
    )


def parse_number(value: object) -> float:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return np.nan
    text = str(value).strip().strip('"').strip()
    if text.lower() in {"", "-", "na", "n/a", "null", "none", "nan", "."}:
        return np.nan
    text = text.replace(",", "").replace(" ", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except ValueError:
        return np.nan


def parse_date(value: object) -> pd.Timestamp | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text = str(value).strip().strip('"').strip()
    if not text or text.lower() in {"nan", "none", "nat", "null"}:
        return None
    digits = re.sub(r"\D", "", text)
    if digits == text or re.fullmatch(r"\d{4}[-/]\d{2}([-/]\d{2})?", text):
        if len(digits) == 6:
            year, month = int(digits[:4]), int(digits[4:])
            if 1900 <= year <= 2100 and 1 <= month <= 12:
                return pd.Timestamp(year, month, 1)
            month, year = int(digits[:2]), int(digits[2:])
            if 1900 <= year <= 2100 and 1 <= month <= 12:
                return pd.Timestamp(year, month, 1)
        if len(digits) == 8 and text.isdigit():
            year, month, day = int(digits[:4]), int(digits[4:6]), int(digits[6:])
            try:
                return pd.Timestamp(year, month, day)
            except (ValueError, OverflowError):
                return None
    parts = text.replace(",", " ").split()
    if len(parts) == 2 and parts[0][:3].lower() in _MONTHS:
        try:
            return pd.Timestamp(int(parts[1]), _MONTHS[parts[0][:3].lower()], 1)
        except (ValueError, OverflowError):
            return None
    parsed = pd.to_datetime(text, errors="coerce", dayfirst=False)
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed)
