"""Turn an RRC export or a plain production table into days and rates.

The decline model is not involved. Monthly volumes are divided by the days in
the month. Each month is placed at its calendar midpoint, which is the same
placement the hindcast uses. Daily volumes are treated as that day's rate.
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

_DAYS_EXACT = {"days", "day", "t", "time days", "days on", "days since", "days since ip"}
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
_YEAR_EXACT = {"year", "yr", "cycle year", "prod year"}
_API_EXACT = {"api", "api no", "api number", "api14", "api 14", "well api", "api num"}
_OIL_RATE_EXACT = {"bopd", "stbopd", "qo", "rate bblpd", "oil rate", "oil bpd", "oil bblpd"}
_GAS_RATE_EXACT = {"rate mscfd", "mcfd", "mscfd", "gas rate"}
_WATER_RATE_EXACT = {"bwpd", "rate bwpd", "water rate"}


class ProductionError(ValueError):
    """The file could not be read as one well's production."""


@dataclass
class ParseResult:
    frame: pd.DataFrame
    cadence: str
    n_months: int
    last_day: float
    oil_basis: str
    notes: list[str] = field(default_factory=list)

    @property
    def n_rows(self) -> int:
        return int(len(self.frame))


def load_production(source: bytes | str) -> ParseResult:
    text = _decode(source)
    if not text.strip():
        raise ProductionError("The file is empty.")
    if _is_rrc_report(text):
        return _parse_rrc(text)
    frame = _read_table(text)
    return _parse_table(frame)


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
    if norm in _DAYS_EXACT or norm.startswith("days "):
        return "days"
    if norm in _YEAR_EXACT:
        return "year"
    if norm in _API_EXACT:
        return "api"
    if norm in _DATE_EXACT or norm.endswith(" date"):
        return "date"
    if norm in _OIL_RATE_EXACT:
        return "oil_rate"
    if norm in _GAS_RATE_EXACT:
        return "gas_rate"
    if norm in _WATER_RATE_EXACT:
        return "water_rate"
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


def _mentions_oil(norm: str) -> bool:
    return any(word in norm for word in ("oil", "crude", "condensate", "bopd", "stbopd"))


def _mentions_gas(norm: str) -> bool:
    return any(word in norm for word in ("gas", "mscf", "mcf"))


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
    if not any(np.isfinite(oil) for _, _, oil, _ in records):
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
    return _finish(frame, "monthly", "monthly volume", notes)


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
        if not line.strip():
            continue
        if any(mark in line for mark in ",\t;") and any(char.isalpha() for char in line):
            candidates.append(index)
    if not candidates:
        raise ProductionError(
            "No header row found. Use a CSV with a date or days column and an oil column."
        )
    recognized = None
    fallback = None
    for index in candidates[:8]:
        block = "\n".join(lines[index:])
        try:
            frame = _read_csv_block(block)
        except pd.errors.ParserError:
            continue
        if frame.shape[1] < 2:
            continue
        fallback = frame
        if _table_is_recognized(frame):
            recognized = frame
            break
    if recognized is not None:
        return recognized
    if fallback is not None:
        return fallback
    raise ProductionError("Could not read this file as a CSV. Check that it is comma, tab, or semicolon separated.")


def _read_csv_block(block: str) -> pd.DataFrame:
    first = next((line for line in block.splitlines() if line.strip()), "")
    if first.count("\t") > first.count(",") and first.count("\t") >= first.count(";"):
        separator = "\t"
    elif first.count(";") > first.count(","):
        separator = ";"
    else:
        separator = ","
    return pd.read_csv(io.StringIO(block), sep=separator, dtype=str, engine="python")


def _table_is_recognized(frame: pd.DataFrame) -> bool:
    roles = {classify_header(column) for column in frame.columns}
    has_oil = bool(roles & {"oil_rate", "oil_volume"})
    has_time = bool(roles & {"days", "date", "year"})
    return has_oil and has_time


def _parse_table(frame: pd.DataFrame) -> ParseResult:
    if frame.empty:
        raise ProductionError("The table has a header and no data rows.")
    columns = [(column, normalize_header(column), classify_header(column)) for column in frame.columns]
    _reject_multiple_wells(frame, columns)
    oil = _pick(columns, "oil_rate", "oil_volume")
    if oil is None:
        found = ", ".join(str(column) for column in frame.columns[:8])
        raise ProductionError(
            "No oil column found. Name it Oil, Oil (BBL), BOPD, rate_bblpd, or LEASE_OIL_PROD_VOL. "
            f"Columns seen: {found}."
        )
    gas = _pick(columns, "gas_rate", "gas_volume")
    water = _pick(columns, "water_rate", "water_volume")
    days_col = next((column for column, _, role in columns if role == "days"), None)
    date_col = next((column for column, _, role in columns if role == "date"), None)
    year_col = next((column for column, _, role in columns if role == "year"), None)
    month_number = _month_number_column(frame, columns, date_col)

    dates = _resolve_dates(frame, date_col, year_col, month_number)
    day_numbers = None if days_col is None else frame[days_col].map(parse_number)

    oil_values = frame[oil[0]].map(parse_number)
    if not np.isfinite(oil_values.to_numpy(dtype=float)).any():
        raise ProductionError(f"The oil column ({oil[0]}) has no numbers.")

    has_days = day_numbers is not None and np.isfinite(day_numbers.to_numpy(dtype=float)).any()
    has_dates = dates is not None and dates.notna().any()
    if not has_days and not has_dates:
        if date_col is not None or year_col is not None:
            raise ProductionError(
                "The date column could not be read. Use YYYY-MM-DD, YYYY-MM, or Jan 2016."
            )
        raise ProductionError("No usable date or days column. Expected Date, Month, Year and Month, or days.")
    if has_dates and not has_days:
        use_dates = True
    elif has_days and not has_dates:
        use_dates = False
    else:
        # Both are present. A volume needs the calendar length; a rate can keep the day numbers.
        use_dates = oil[1] == "oil_volume"

    notes: list[str] = []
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
    return _finish(built, cadence, oil_basis, notes)


def _pick(
    columns: list[tuple[object, str, str | None]],
    rate_role: str,
    volume_role: str,
) -> tuple[object, str] | None:
    rates = [(column, norm, role) for column, norm, role in columns if role == rate_role]
    volumes = [(column, norm, role) for column, norm, role in columns if role == volume_role]
    chosen = max(rates, key=_column_score) if rates else None
    if chosen is None and volumes:
        chosen = max(volumes, key=_column_score)
    if chosen is None:
        return None
    return chosen[0], chosen[2]


def _column_score(item: tuple[object, str, str | None]) -> float:
    _, norm, role = item
    score = 10.0
    if role and role.endswith("rate"):
        score += 5
    if "prod" in norm:
        score += 8
    if "lease" in norm:
        score += 4
    if any(word in norm for word in ("disposition", "sales", "sold", "flare")):
        score -= 25
    return score


def _month_number_column(frame, columns, date_col) -> object | None:
    """A Month column of 1-12, when a Year column will carry the year."""
    for column, norm, role in columns:
        if norm != "month" and role != "date":
            continue
        if column == date_col and norm != "month":
            continue
        if norm != "month":
            continue
        numbers = frame[column].map(parse_number)
        finite = numbers[np.isfinite(numbers.to_numpy(dtype=float))]
        if len(finite) and finite.between(1, 12).all():
            return column
    return None


def _resolve_dates(frame, date_col, year_col, month_col) -> pd.Series | None:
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
    if date_col is None:
        return None
    parsed = frame[date_col].map(parse_date)
    series = pd.to_datetime(parsed, errors="coerce")
    if series.notna().any():
        return series
    return None


def _days_from_dates(dates: pd.Series) -> tuple[str, np.ndarray, np.ndarray]:
    valid = dates.dropna()
    if valid.empty:
        raise ProductionError("The date column could not be read. Use YYYY-MM-DD, YYYY-MM, or Jan 2016.")
    ordered = dates.copy()
    deltas = valid.sort_values().diff().dt.days.dropna()
    median_step = float(deltas.median()) if len(deltas) else 1.0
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


def _reject_multiple_wells(frame: pd.DataFrame, columns) -> None:
    api_columns = [column for column, _, role in columns if role == "api"]
    if not api_columns:
        return
    values = (
        frame[api_columns[0]]
        .map(lambda value: "" if value is None else str(value).strip())
        .replace({"nan": "", "None": "", "NaN": ""})
    )
    distinct = sorted({value for value in values if value})
    if len(distinct) <= 1:
        return
    shown = ", ".join(distinct[:3])
    extra = "" if len(distinct) <= 3 else f" and {len(distinct) - 3} more"
    raise ProductionError(
        f"This file has {len(distinct)} API values ({shown}{extra}). Upload one well at a time."
    )


def _finish(frame: pd.DataFrame, cadence: str, oil_basis: str, notes: list[str]) -> ParseResult:
    keep = frame[np.isfinite(frame["days"].to_numpy(dtype=float))].copy()
    keep = keep.sort_values("days", kind="mergesort")
    for column in ("rate_mscfd", "rate_bwpd", "oil_bbl_month", "gas_mcf_month", "water_bbl_month"):
        if column not in keep.columns:
            continue
        numeric = pd.to_numeric(keep[column], errors="coerce")
        if not np.isfinite(numeric.to_numpy(dtype=float)).any():
            keep = keep.drop(columns=[column])
    if keep.empty:
        raise ProductionError("No rows with a day number and an oil value were found.")
    if not np.isfinite(keep["rate_bblpd"].to_numpy(dtype=float)).any():
        raise ProductionError("The oil column has no numbers.")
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
