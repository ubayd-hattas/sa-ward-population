"""Reader for CSV exports from Stats SA SuperWEB2.

An export looks like this (blank lines kept, `;` ends every line):

    SuperWEB2(tm)

    "Ward by Sex Estimates"                       <- title
    "Ward 2022 by Sex"
    "Counting: Population estimates"              <- counting unit

    Filters:
    "Default Summation";"Population estimates"

    "Sex";"Male";"Female";"Total";                <- column header (blank when one value column)
    "Ward 2022";                                  <- row variable
    "19100001";13064,256842;14691,477969;27755,734811;
    ...
    "Total";30078756,5114195;31948746,1076486;62027502,6190681;


    (c) Copyright Statistics South Africa

Rules the reader enforces, failing loudly on anything else:

- Separator `;`, decimal comma, no thousands separator. A cell that is not a plain number
  raises instead of becoming a null.
- Ward labels come in three formats: `19100001`, `19100001 : Ward 1` and `10101001: Ward 1`.
  One file uses one format. The ward number in the label must equal digits 6 to 8 of the code.
- Ward codes are 8-digit text and stay text.
- The `Total` row is required and is returned separately, not as a ward.
- A `Total` column is checked against the sum of the other columns, then dropped. What it means
  differs by file (the population for sex and age, a meaningless sum of years for the census
  time series), so the caller decides what to keep.
"""

import csv
import re
from collections import Counter
from dataclasses import dataclass

import polars as pl

from wardpop.ingest.raw import IngestError

WARD_LABEL = re.compile(r"^(?P<code>[1-9]\d{7})(?P<sep> ?: Ward (?P<number>\d+))?$")
NUMBER = re.compile(r"^-?\d+(?:,\d+)?$")
COPYRIGHT_PREFIX = "(c) Copyright"
SINGLE_VALUE_COLUMN = "value"


@dataclass(frozen=True)
class SuperwebTable:
    title: str
    counting: str
    label_format: str  # "code", "code : Ward n" or "code: Ward n"
    columns: tuple[str, ...]  # value columns, Total column removed
    frame: pl.DataFrame  # ward_id (String) then one Float64 column per value column
    total_row: dict[str, float]  # the file's own Total row, same columns
    total_column_max_gap: float | None  # largest |parts - Total| over all rows; None if no Total


def parse_number(cell: str, where: str) -> float:
    text = cell.strip()
    if not NUMBER.match(text):
        raise IngestError(f"{where}: {cell!r} is not a number in decimal-comma format")
    return float(text.replace(",", "."))


def _split(line: str) -> list[str]:
    return next(csv.reader([line], delimiter=";", quotechar='"'))


def _without_trailing_empty(fields: list[str], where: str) -> list[str]:
    if not fields or fields[-1] != "":
        raise IngestError(f"{where}: expected the line to end with ';'")
    return fields[:-1]


def _label_format(match: re.Match[str]) -> str:
    sep = match.group("sep")
    if sep is None:
        return "code"
    return "code : Ward n" if sep.startswith(" ") else "code: Ward n"


def read_superweb(data: bytes, name: str) -> SuperwebTable:
    """Parse one SuperWEB CSV export. `name` is used in error messages only."""
    text = data.decode("utf-8-sig")
    lines = text.splitlines()  # handles CRLF and LF alike
    if not lines or not lines[0].startswith("SuperWEB2"):
        raise IngestError(f"{name}: does not start with the SuperWEB2 banner")

    quoted = [
        (i, line.strip().strip('"'))
        for i, line in enumerate(lines[:12])
        if line.startswith('"') and ";" not in line
    ]
    if len(quoted) < 3 or not quoted[2][1].startswith("Counting: "):
        raise IngestError(f"{name}: header block is not title / table / 'Counting:' lines")
    title, counting = quoted[0][1], quoted[2][1]

    first_ward = None
    for i, line in enumerate(lines):
        fields = _split(line) if line.strip() else []
        if fields and WARD_LABEL.match(fields[0].strip()):
            first_ward = i
            break
    if first_ward is None or first_ward < 2:
        raise IngestError(f"{name}: no ward rows found")

    row_variable = _without_trailing_empty(_split(lines[first_ward - 1]), f"{name} row variable")
    if len(row_variable) != 1:
        raise IngestError(f"{name}: expected a single row-variable line above the first ward")

    header_line = lines[first_ward - 2]
    if header_line.strip():
        header = _without_trailing_empty(_split(header_line), f"{name} header")
        columns = [c.strip() for c in header[1:]]
        if not columns:
            raise IngestError(f"{name}: column header has no value columns")
    else:
        columns = [SINGLE_VALUE_COLUMN]
    width = 1 + len(columns)

    ward_ids: list[str] = []
    rows: list[list[float]] = []
    total: list[float] | None = None
    label_format: str | None = None
    end = first_ward
    for end in range(first_ward, len(lines)):
        line_no = end + 1
        where = f"{name} line {line_no}"
        if not lines[end].strip():
            raise IngestError(f"{where}: blank line before the Total row")
        fields = _without_trailing_empty(_split(lines[end]), where)
        if len(fields) != width:
            raise IngestError(f"{where}: {len(fields)} fields, expected {width}")
        label = fields[0].strip()
        values = [parse_number(cell, where) for cell in fields[1:]]
        if label == "Total":
            total = values
            break
        match = WARD_LABEL.match(label)
        if match is None:
            raise IngestError(f"{where}: {label!r} is not a ward label")
        fmt = _label_format(match)
        if label_format is None:
            label_format = fmt
        elif fmt != label_format:
            raise IngestError(f"{where}: label format {fmt!r} differs from {label_format!r}")
        code = match.group("code")
        number = match.group("number")
        if number is not None and int(number) != int(code[5:]):
            raise IngestError(f"{where}: label says Ward {number} but the code ends {code[5:]}")
        ward_ids.append(code)
        rows.append(values)

    if total is None or label_format is None:
        raise IngestError(f"{name}: no Total row after the ward rows")
    for line in lines[end + 1 :]:
        if line.strip() and not line.startswith(COPYRIGHT_PREFIX):
            raise IngestError(f"{name}: unexpected content after the Total row: {line!r}")

    duplicates = sorted(code for code, n in Counter(ward_ids).items() if n > 1)
    if duplicates:
        raise IngestError(f"{name}: duplicate ward codes {duplicates[:5]}")

    gap: float | None = None
    if columns[-1] == "Total" and len(columns) > 1:
        gap = max(abs(sum(r[:-1]) - r[-1]) for r in [*rows, total])
        columns = columns[:-1]
        rows = [r[:-1] for r in rows]
        total = total[:-1]

    frame = pl.DataFrame(
        {
            "ward_id": pl.Series(ward_ids, dtype=pl.String),
            **{
                col: pl.Series([r[j] for r in rows], dtype=pl.Float64)
                for j, col in enumerate(columns)
            },
        }
    )
    return SuperwebTable(
        title=title,
        counting=counting,
        label_format=label_format,
        columns=tuple(columns),
        frame=frame,
        total_row=dict(zip(columns, total, strict=True)),
        total_column_max_gap=gap,
    )
