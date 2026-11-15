"""Reader for the Stats SA ward product spreadsheets, read straight from the zip.

`Ward-Product_Locked-spreadsheets.zip` holds three workbooks (sex, age group, population
group). Each has a ward sheet and a municipal sheet. The zip is never extracted into
`data/raw`; members are read into memory.

Ward sheets: a header row (`Ward_Code` or `WARD_CODE`, then value columns), one row per
ward with the code stored as an Excel number, a `Total` row, then empty padding rows.

Municipal sheets mix four levels in one list, in this order within each province:

    1 Western Cape                          province  (code is the province digit)
    CPT City of Cape Town                   metro     (also counts as its own district)
    DC1 West Coast                          district
    WC011 Matzikama Local Municipality      local municipality
    ...
    Total

Only the sex workbook's municipal sheet is fractional. The age and population group
municipal sheets are rounded to whole people, so they are not used for any check here.
"""

import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass
from fnmatch import fnmatch
from typing import Literal

import polars as pl
from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet._read_only import ReadOnlyWorksheet

from wardpop.ingest.raw import IngestError

# Province digit used as the first digit of every ward and municipality code.
PROVINCE_DIGIT: dict[str, str] = {
    "WC": "1",
    "EC": "2",
    "NC": "3",
    "FS": "4",
    "KZN": "5",
    "NW": "6",
    "GT": "7",
    "MP": "8",
    "LIM": "9",
}

# 5-digit ward prefix of each metro. Fixed in advance from the MDB code scheme, not fitted to
# the totals: the ward-to-municipality sum check is what confirms it.
METRO_PREFIX: dict[str, str] = {
    "CPT": "19100",  # City of Cape Town
    "BUF": "29200",  # Buffalo City
    "NMA": "29300",  # Nelson Mandela Bay
    "MAN": "49400",  # Mangaung
    "ETH": "59500",  # eThekwini
    "EKU": "79700",  # Ekurhuleni
    "JHB": "79800",  # City of Johannesburg
    "TSH": "79900",  # City of Tshwane
}

LOCAL_CODE = re.compile(r"^(?P<prov>WC|EC|NC|FS|KZN|NW|GT|MP|LIM)(?P<dd>\d{2})(?P<l>\d)$")
DISTRICT_CODE = re.compile(r"^DC\d{1,2}$")
PROVINCE_CODE = re.compile(r"^[1-9]$")

Level = Literal["province", "district", "metro", "local"]


def local_ward_prefix(code: str) -> str:
    """WC011 -> 10101, LIM476 -> 94706: province digit, district digits, 0, local digit."""
    match = LOCAL_CODE.match(code)
    if match is None:
        raise IngestError(f"{code!r} is not a local municipality code")
    return PROVINCE_DIGIT[match["prov"]] + match["dd"] + "0" + match["l"]


def open_member(archive: bytes, pattern: str, name: str) -> Workbook:
    """Open the one workbook in the zip whose file name matches `pattern`."""
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        members = [m for m in zf.namelist() if fnmatch(m.rsplit("/", 1)[-1], pattern)]
        if len(members) != 1:
            raise IngestError(f"{name}: expected one member matching {pattern!r}, got {members}")
        content = zf.read(members[0])
    return load_workbook(io.BytesIO(content), read_only=True, data_only=True)


def _rows(workbook: Workbook, sheet: str, name: str) -> list[tuple[object, ...]]:
    if sheet not in workbook.sheetnames:
        raise IngestError(f"{name}: no sheet {sheet!r} (has {workbook.sheetnames})")
    ws = workbook[sheet]
    if not isinstance(ws, ReadOnlyWorksheet):
        raise IngestError(f"{name}: sheet {sheet!r} is not a worksheet")
    return [tuple(row) for row in ws.iter_rows(values_only=True)]


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise IngestError(f"{where}: {value!r} is not a number")
    return float(value)


def _trim(row: tuple[object, ...], width: int, where: str) -> tuple[object, ...]:
    if any(v is not None for v in row[width:]):
        raise IngestError(f"{where}: values beyond the header columns")
    return row[:width]


def _split_at_total(
    rows: list[tuple[object, ...]], width: int, name: str
) -> tuple[list[tuple[object, ...]], tuple[object, ...]]:
    """Body rows and the Total row. Rows after Total must be empty padding."""
    for i, row in enumerate(rows):
        if row and row[0] == "Total":
            for later in rows[i + 1 :]:
                if any(v is not None for v in later):
                    raise IngestError(f"{name}: content after the Total row: {later[:4]}")
            return rows[:i], _trim(row, width, f"{name} Total row")
    raise IngestError(f"{name}: no Total row")


@dataclass(frozen=True)
class WardSheet:
    columns: tuple[str, ...]  # value columns as labelled in the sheet, including "Total"
    frame: pl.DataFrame  # ward_id (String) then one Float64 per column
    total_row: dict[str, float]


def read_ward_sheet(workbook: Workbook, sheet: str, name: str) -> WardSheet:
    rows = _rows(workbook, sheet, name)
    if not rows:
        raise IngestError(f"{name} {sheet}: empty sheet")
    header = rows[0]
    width = max(i for i, v in enumerate(header) if v is not None) + 1
    labels = [str(v).strip() if v is not None else "" for v in header[:width]]
    if labels[0].lower() != "ward_code" or "" in labels:
        raise IngestError(f"{name} {sheet}: unexpected header {labels}")
    columns = tuple(labels[1:])

    body, total = _split_at_total(rows[1:], width, f"{name} {sheet}")
    ward_ids: list[str] = []
    values: list[list[float]] = []
    for offset, raw in enumerate(body):
        where = f"{name} {sheet} row {offset + 2}"
        row = _trim(raw, width, where)
        code = row[0]
        # Codes are Excel numbers. Anything else (a float, text, a blank) is refused.
        if isinstance(code, bool) or not isinstance(code, int):
            raise IngestError(f"{where}: ward code {code!r} is not a whole number")
        if not 10_000_000 <= code <= 99_999_999:
            raise IngestError(f"{where}: ward code {code} is not 8 digits")
        ward_ids.append(str(code))
        values.append([_number(v, where) for v in row[1:]])

    duplicates = sorted(c for c, n in Counter(ward_ids).items() if n > 1)
    if duplicates:
        raise IngestError(f"{name} {sheet}: duplicate ward codes {duplicates[:5]}")

    frame = pl.DataFrame(
        {
            "ward_id": pl.Series(ward_ids, dtype=pl.String),
            **{
                col: pl.Series([r[j] for r in values], dtype=pl.Float64)
                for j, col in enumerate(columns)
            },
        }
    )
    total_values = [_number(v, f"{name} {sheet} Total row") for v in total[1:]]
    return WardSheet(columns, frame, dict(zip(columns, total_values, strict=True)))


@dataclass(frozen=True)
class MunicipalRow:
    level: Level
    code: str
    name: str
    province_code: str
    district_code: str | None  # for metros and locals
    ward_prefix: str | None  # for metros and locals
    values: dict[str, float]


@dataclass(frozen=True)
class MunicipalSheet:
    columns: tuple[str, ...]
    rows: tuple[MunicipalRow, ...]
    total_row: dict[str, float]


def read_municipal_sheet(workbook: Workbook, sheet: str, name: str) -> MunicipalSheet:
    """Classify every row by its code. Any row that fits no level raises."""
    rows = _rows(workbook, sheet, name)
    if not rows:
        raise IngestError(f"{name} {sheet}: empty sheet")
    header = rows[0]
    width = max(i for i, v in enumerate(header) if v is not None) + 1
    columns = tuple(str(v).strip() for v in header[1:width])

    body, total = _split_at_total(rows[1:], width, f"{name} {sheet}")
    out: list[MunicipalRow] = []
    province: str | None = None
    district: str | None = None
    for offset, raw in enumerate(body):
        where = f"{name} {sheet} row {offset + 2}"
        row = _trim(raw, width, where)
        if not isinstance(row[0], str) or " " not in row[0].strip():
            raise IngestError(f"{where}: {row[0]!r} is not '<code> <name>'")
        code, label = row[0].strip().split(" ", 1)
        values = {c: _number(v, where) for c, v in zip(columns, row[1:], strict=True)}

        level: Level
        prefix: str | None = None
        if PROVINCE_CODE.match(code):
            level, province, district = "province", code, None
        elif province is None:
            raise IngestError(f"{where}: {code} appears before any province row")
        elif DISTRICT_CODE.match(code):
            level, district = "district", code
        elif code in METRO_PREFIX:
            level, district, prefix = "metro", code, METRO_PREFIX[code]
        elif LOCAL_CODE.match(code):
            level, prefix = "local", local_ward_prefix(code)
            if district is None or not DISTRICT_CODE.match(district):
                raise IngestError(f"{where}: local municipality {code} is not under a district")
        else:
            raise IngestError(f"{where}: cannot classify {code!r}")
        if prefix is not None and prefix[0] != province:
            raise IngestError(f"{where}: {code} gives prefix {prefix}, not in province {province}")
        out.append(
            MunicipalRow(
                level=level,
                code=code,
                name=label.strip(),
                province_code=province,
                district_code=district if level in ("metro", "local") else None,
                ward_prefix=prefix,
                values=values,
            )
        )

    total_values = {
        c: _number(v, f"{name} {sheet} Total row") for c, v in zip(columns, total[1:], strict=True)
    }
    return MunicipalSheet(columns, tuple(out), total_values)
