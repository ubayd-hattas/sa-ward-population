"""Build the canonical interim tables from the raw files, and check them.

Four population tables come from the Stats SA files; three ward geometry tables come from the
MDB boundary files (see `geometry.py`).

Every raw file is found through the manifest and its SHA-256 is checked before anything is
parsed. Tables are validated against their pandera schemas, then a list of checks is run:

- each file reproduces the row count and totals recorded in the manifest,
- each file's own Total row and Total column agree with the ward rows,
- the spreadsheets and the SuperWEB exports agree ward by ward,
- the 2022 wards add up to the 2022 municipal totals, municipality by municipality,
- each boundary file has the same ward codes as the population table of its vintage.

Nothing is written unless every check passes. Tables of different ward vintages (2020, 2016,
2011) are never joined by ward code; only files of the same vintage are combined here.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import pandera.errors
import pandera.polars as pa
import polars as pl

from wardpop import schemas
from wardpop.ingest import geometry
from wardpop.ingest.raw import IngestError, ManifestEntry, RawFile, load_manifest, read_raw
from wardpop.ingest.report import IngestResult
from wardpop.ingest.report import gap as _gap
from wardpop.ingest.report import people as _people
from wardpop.ingest.spreadsheets import (
    MunicipalSheet,
    open_member,
    read_municipal_sheet,
    read_ward_sheet,
)
from wardpop.ingest.superweb import SINGLE_VALUE_COLUMN, SuperwebTable, read_superweb

WARD_FILES = geometry.WARD_FILES

TOLERANCE = 0.001  # people: the largest gap any internal consistency check accepts
MANIFEST_TOLERANCE = 0.005  # the manifest records totals to 2 decimals

SPREADSHEETS = "statssa_ward_product_spreadsheets"
SEX_WORKBOOK, SEX_WARD_SHEET, SEX_MUNI_SHEET = "PP_Sex_*.xlsx", "Wards_Sex", "Munic_Total_Sex"
AGE_WORKBOOK, AGE_WARD_SHEET = "PP_Age Group_*.xlsx", "Age_group"

WARD_POPULATION_2022 = "ward_population_2022"
MUNICIPAL_POPULATION_2022 = "municipal_population_2022"
CENSUS2011_ON_2016WARDS = "census2011_on_2016wards"
CENSUS_1996_2011_ON_2011WARDS = "census_1996_2011_on_2011wards"


@dataclass(frozen=True)
class SuperwebSpec:
    """What one SuperWEB export must contain, and the column names it gets here."""

    logical_name: str
    label: str
    title: str
    counting: str
    label_format: str  # each vintage's exports use their own ward label format
    boundary_year: int
    rename: dict[str, str]  # source column -> output column, in output order


AGE_RENAME = {
    label: column
    for label, column in zip(schemas.AGE_BAND_LABELS, schemas.AGE_COLUMNS, strict=True)
}

SUPERWEB_SPECS: tuple[SuperwebSpec, ...] = (
    SuperwebSpec(
        "statssa_ward_estimates_2022_population_sex",
        "2022 by sex (SuperWEB)",
        "Ward by Sex Estimates",
        "Counting: Population estimates",
        "code",
        2020,
        {"Male": "male", "Female": "female"},
    ),
    SuperwebSpec(
        "statssa_ward_estimates_2022_population_agegroup",
        "2022 by age (SuperWEB)",
        "Ward by Age Group Estimates",
        "Counting: Population estimates",
        "code",
        2020,
        AGE_RENAME,
    ),
    SuperwebSpec(
        "statssa_census2011_on_2016wards_population",
        "Census 2011 persons, 2016 wards",
        "Descriptive",
        "Counting: Person adjusted",
        "code : Ward n",
        2016,
        {SINGLE_VALUE_COLUMN: "persons_2011"},
    ),
    SuperwebSpec(
        "statssa_census2011_on_2016wards_households",
        "Census 2011 household heads, 2016 wards",
        "Household Head",
        "Counting: household adjusted",
        "code : Ward n",
        2016,
        {SINGLE_VALUE_COLUMN: "household_heads_2011"},
    ),
    SuperwebSpec(
        "statssa_census_timeseries_1996_2011_on_2011wards_population",
        "Census 1996-2011 persons, 2011 wards",
        "Descriptive - Census 1996-2011",
        "Counting: Person weighted",
        "code: Ward n",
        2011,
        {"1996": "persons_1996", "2001": "persons_2001", "2011": "persons_2011"},
    ),
    SuperwebSpec(
        "statssa_census_timeseries_1996_2011_on_2011wards_households",
        "Census 1996-2011 dwellings, 2011 wards",
        "Dwellings - Census 1996-2011",
        "Counting: Household weighted",
        "code: Ward n",
        2011,
        {"1996": "dwellings_1996", "2001": "dwellings_2001", "2011": "dwellings_2011"},
    ),
)


def _max_gap(a: pl.Series, b: pl.Series) -> float:
    gap = (a - b).abs().max()
    if not isinstance(gap, int | float):
        raise IngestError(f"cannot compare {a.name} and {b.name}: empty columns")
    return float(gap)


def _sum(series: pl.Series) -> float:
    return float(series.sum())


def _normalise(label: str) -> str:
    """'0 - 4' (SuperWEB) and '0-4' (spreadsheet) are the same band."""
    return label.replace(" ", "")


def _validate(schema: pa.DataFrameSchema, frame: pl.DataFrame) -> pl.DataFrame:
    try:
        validated: pl.DataFrame = schema.validate(frame)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise IngestError(f"{schema.name} failed its schema: {err}") from err
    return validated


def _same_ids(a: pl.DataFrame, b: pl.DataFrame, what: str) -> None:
    """Two tables of the same vintage must cover the same wards before they are joined."""
    left, right = set(a["ward_id"]), set(b["ward_id"])
    if left != right:
        raise IngestError(
            f"{what}: ward codes differ ({len(left - right)} only in the first, "
            f"{len(right - left)} only in the second)"
        )


def _require(entry: ManifestEntry, keys: tuple[str, ...], year: int) -> None:
    """The manifest must hold every expectation a check needs, so no check is quietly skipped."""
    missing = [k for k in keys if k not in entry.fields]
    if missing:
        raise IngestError(f"Manifest entry {entry.logical_name!r} lacks {missing}")
    if entry.fields["boundary_year"] != year:
        raise IngestError(
            f"Manifest gives {entry.logical_name!r} boundary year "
            f"{entry.fields['boundary_year']}, but the ingest stage reads it as {year}"
        )


def _read_superweb(
    raw: RawFile, spec: SuperwebSpec, result: IngestResult
) -> tuple[SuperwebTable, pl.DataFrame]:
    """Parse, confirm it is the expected table, rename columns, and run the manifest checks."""
    totals_key = "totals" if "totals" in raw.entry.fields else "total"
    _require(raw.entry, ("rows", totals_key, "boundary_year"), spec.boundary_year)
    table = read_superweb(raw.data, raw.entry.file)
    found = (table.title, table.counting, table.label_format)
    wanted_header = (spec.title, spec.counting, spec.label_format)
    if found != wanted_header:
        raise IngestError(
            f"{raw.entry.file}: title, counting and label format are {found}, "
            f"expected {wanted_header}"
        )
    source = {_normalise(c): c for c in table.columns}
    wanted = [_normalise(c) for c in spec.rename]
    if list(source) != wanted:
        raise IngestError(f"{raw.entry.file}: columns {list(table.columns)}, expected {wanted}")
    frame = table.frame.rename(
        {source[_normalise(c)]: out for c, out in spec.rename.items()}
    ).select("ward_id", *spec.rename.values())

    _manifest_checks(raw.entry, spec.label, frame, spec.rename, result)

    file_total_gap = max(abs(_sum(table.frame[c]) - table.total_row[c]) for c in table.columns)
    result.check(
        f"{spec.label}: ward rows add up to the file's Total row",
        file_total_gap <= TOLERANCE,
        f"largest gap {_gap(file_total_gap)}",
    )
    if table.total_column_max_gap is not None:
        result.check(
            f"{spec.label}: Total column equals the sum of the other columns",
            table.total_column_max_gap <= TOLERANCE,
            f"largest gap {_gap(table.total_column_max_gap)}",
        )
    return table, frame


def _manifest_checks(
    entry: ManifestEntry,
    label: str,
    frame: pl.DataFrame,
    rename: dict[str, str],
    result: IngestResult,
) -> None:
    fields = entry.fields
    result.check(
        f"{label}: row count",
        frame.height == fields["rows"],
        f"{frame.height:,} (manifest {fields['rows']:,})",
    )
    if "total" in fields:
        total = sum(_sum(frame[c]) for c in rename.values())
        result.check(
            f"{label}: total",
            abs(total - fields["total"]) <= MANIFEST_TOLERANCE,
            f"{_people(total)} (manifest {_people(fields['total'])})",
        )
    for year, expected in fields.get("totals", {}).items():
        total = _sum(frame[rename[year]])
        result.check(
            f"{label}: {year} total",
            abs(total - expected) <= MANIFEST_TOLERANCE,
            f"{_people(total)} (manifest {_people(expected)})",
        )


def _ward_population_2022(
    archive: RawFile,
    superweb_sex: pl.DataFrame,
    superweb_age: pl.DataFrame,
    result: IngestResult,
) -> pl.DataFrame:
    name = archive.entry.file
    sex = read_ward_sheet(
        open_member(archive.data, SEX_WORKBOOK, name), SEX_WARD_SHEET, f"{name} sex"
    )
    age = read_ward_sheet(
        open_member(archive.data, AGE_WORKBOOK, name), AGE_WARD_SHEET, f"{name} age"
    )
    if sex.columns != ("Male", "Female", "Total"):
        raise IngestError(f"{name} {SEX_WARD_SHEET}: columns {sex.columns}")
    if tuple(_normalise(c) for c in age.columns) != (*schemas.AGE_BAND_LABELS, "Total"):
        raise IngestError(f"{name} {AGE_WARD_SHEET}: columns {age.columns}")
    _same_ids(sex.frame, age.frame, f"{name}: sex and age sheets")

    for sheet, label in ((sex, "sex"), (age, "age")):
        gap = max(abs(_sum(sheet.frame[c]) - sheet.total_row[c]) for c in sheet.columns)
        result.check(
            f"2022 spreadsheet ({label}): ward rows add up to the sheet's Total row",
            gap <= TOLERANCE,
            f"largest gap {_gap(gap)}",
        )

    age_frame = age.frame.rename(
        {c: AGE_RENAME[_normalise(c)] for c in age.columns if c != "Total"}
    ).rename({"Total": "age_sheet_total"})
    joined = sex.frame.rename({"Male": "male", "Female": "female", "Total": "population"}).join(
        age_frame, on="ward_id", how="inner", validate="1:1"
    )
    age_sum = joined.select(pl.sum_horizontal(schemas.AGE_COLUMNS)).to_series()
    checks = (
        ("male + female equals the total", joined["male"] + joined["female"]),
        ("the 18 age bands add up to the total", age_sum),
        ("age sheet total equals sex sheet total", joined["age_sheet_total"]),
    )
    for what, series in checks:
        gap = _max_gap(series, joined["population"])
        result.check(
            f"2022 spreadsheet: {what}, per ward", gap <= TOLERANCE, f"largest {_gap(gap)}"
        )

    entry = archive.entry.fields
    result.check(
        "2022 spreadsheet: row count",
        joined.height == entry["rows"],
        f"{joined.height:,} (manifest {entry['rows']:,})",
    )
    total = _sum(joined["population"])
    result.check(
        "2022 spreadsheet: total",
        abs(total - entry["total"]) <= MANIFEST_TOLERANCE,
        f"{_people(total)} (manifest {_people(entry['total'])})",
    )

    # Cross-check: the SuperWEB exports carry the same estimates at lower precision.
    for other, label in ((superweb_sex, "sex"), (superweb_age, "age")):
        _same_ids(joined, other, f"2022 spreadsheet and SuperWEB {label}")
        both = joined.join(other, on="ward_id", how="inner", validate="1:1", suffix="_sw")
        columns = [c for c in other.columns if c != "ward_id"]
        gap = max(_max_gap(both[c], both[f"{c}_sw"]) for c in columns)
        result.check(
            f"2022 spreadsheet and SuperWEB {label} export agree, per ward and column",
            gap <= TOLERANCE,
            f"largest gap {_gap(gap)}",
        )

    table = joined.select(
        "ward_id",
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        "population",
        "male",
        "female",
        *schemas.AGE_COLUMNS,
    )
    return _validate(schemas.WARD_POPULATION_2022, table)


def _hierarchy_checks(
    sheet: MunicipalSheet, result: IngestResult, expected: dict[str, int]
) -> None:
    counts: dict[str, int] = defaultdict(int)
    for row in sheet.rows:
        counts[row.level] += 1
    levels = ("province", "district", "metro", "local")
    result.check(
        "2022 municipal sheet: rows per level",
        all(counts[level] == expected.get(level) for level in levels),
        ", ".join(f"{level} {counts[level]} (manifest {expected.get(level)})" for level in levels),
    )

    # Locals add up to their district, districts and metros to their province, provinces to
    # the national Total row.
    children: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    parents: dict[tuple[str, str], dict[str, float]] = {}
    for row in sheet.rows:
        if row.level == "province":
            parents[("province", row.code)] = row.values
            children[("total", "")].append(row.values)
        elif row.level == "district":
            parents[("district", row.code)] = row.values
            children[("province", row.province_code)].append(row.values)
        elif row.level == "metro":
            children[("province", row.province_code)].append(row.values)
        elif row.district_code is not None:
            children[("district", row.district_code)].append(row.values)
    parents[("total", "")] = sheet.total_row
    gap = 0.0
    for key, parent in parents.items():
        for column in sheet.columns:
            gap = max(gap, abs(sum(c[column] for c in children[key]) - parent[column]))
    result.check(
        "2022 municipal sheet: municipalities add up to districts, provinces and the Total row",
        gap <= TOLERANCE,
        f"largest gap {_gap(gap)}",
    )


def _municipal_population_2022(
    archive: RawFile, wards: pl.DataFrame, result: IngestResult
) -> pl.DataFrame:
    name = archive.entry.file
    sheet = read_municipal_sheet(
        open_member(archive.data, SEX_WORKBOOK, name), SEX_MUNI_SHEET, f"{name} sex"
    )
    if sheet.columns != ("Male", "Female", "Total"):
        raise IngestError(f"{name} {SEX_MUNI_SHEET}: columns {sheet.columns}")
    _hierarchy_checks(sheet, result, archive.entry.fields["municipal_rows"])

    munis = [r for r in sheet.rows if r.level in ("metro", "local")]
    table = pl.DataFrame(
        {
            "muni_code": [r.code for r in munis],
            "muni_name": [r.name for r in munis],
            "muni_category": [r.level for r in munis],
            "district_code": [r.district_code for r in munis],
            "province_code": [r.province_code for r in munis],
            "ward_prefix": [r.ward_prefix for r in munis],
            "boundary_year": pl.Series([2020] * len(munis), dtype=pl.Int16),
            "population": pl.Series([r.values["Total"] for r in munis], dtype=pl.Float64),
            "male": pl.Series([r.values["Male"] for r in munis], dtype=pl.Float64),
            "female": pl.Series([r.values["Female"] for r in munis], dtype=pl.Float64),
        },
        schema_overrides={c: pl.String for c in ("district_code", "ward_prefix")},
    )
    table = _validate(schemas.MUNICIPAL_POPULATION_2022, table)

    # Ward to municipality: digits 1 to 5 of a ward code identify its municipality.
    by_prefix = wards.group_by(pl.col("ward_id").str.slice(0, 5).alias("ward_prefix")).agg(
        pl.col("population", "male", "female").sum()
    )
    ward_prefixes, muni_prefixes = set(by_prefix["ward_prefix"]), set(table["ward_prefix"])
    only_wards = sorted(ward_prefixes - muni_prefixes)
    only_munis = sorted(muni_prefixes - ward_prefixes)
    result.check(
        "2022 ward prefixes and municipalities match one to one",
        not only_wards and not only_munis,
        f"{len(muni_prefixes)} municipalities; only in wards {only_wards[:5]}, "
        f"only in municipal sheet {only_munis[:5]}",
    )
    if not only_wards and not only_munis:
        both = table.join(by_prefix, on="ward_prefix", how="inner", validate="1:1", suffix="_w")
        gap = max(_max_gap(both[c], both[f"{c}_w"]) for c in ("population", "male", "female"))
        result.check(
            "2022 wards add up to their municipal totals (total, male, female)",
            gap <= TOLERANCE,
            f"largest gap {_gap(gap)} people over {both.height} municipalities",
        )
    return table


def _join_same_vintage(frames: list[pl.DataFrame], what: str) -> pl.DataFrame:
    out = frames[0]
    for other in frames[1:]:
        _same_ids(out, other, what)
        out = out.join(other, on="ward_id", how="inner", validate="1:1")
    return out


def run_ingest(raw_dir: Path, manifest_path: Path) -> IngestResult:
    """Read and check everything. Writes nothing; see `write_tables`."""
    manifest = load_manifest(manifest_path)
    result = IngestResult()
    # Read and hash every file first, so a changed file stops the run before any parsing.
    archive = read_raw(manifest, raw_dir, SPREADSHEETS)
    _require(archive.entry, ("rows", "total", "municipal_rows", "boundary_year"), 2020)
    exports = {s.logical_name: read_raw(manifest, raw_dir, s.logical_name) for s in SUPERWEB_SPECS}
    boundaries = {s.boundary_year: read_raw(manifest, raw_dir, s.logical_name) for s in WARD_FILES}
    for spec in WARD_FILES:
        entry = boundaries[spec.boundary_year].entry
        _require(entry, ("records", "unique_ward_ids", "boundary_year"), spec.boundary_year)
    result.files = [archive, *exports.values(), *boundaries.values()]

    frames = {
        spec.logical_name: _read_superweb(exports[spec.logical_name], spec, result)[1]
        for spec in SUPERWEB_SPECS
    }
    sex, age, p16, h16, p11, d11 = (frames[s.logical_name] for s in SUPERWEB_SPECS)

    wards = _ward_population_2022(archive, sex, age, result)
    result.tables[WARD_POPULATION_2022] = wards
    result.tables[MUNICIPAL_POPULATION_2022] = _municipal_population_2022(archive, wards, result)

    census16 = _join_same_vintage([p16, h16], "Census 2011 on 2016 wards")
    result.tables[CENSUS2011_ON_2016WARDS] = _validate(
        schemas.CENSUS2011_ON_2016WARDS,
        census16.select(
            "ward_id",
            pl.lit(2016, dtype=pl.Int16).alias("boundary_year"),
            "persons_2011",
            "household_heads_2011",
        ),
    )
    census11 = _join_same_vintage([p11, d11], "Census 1996-2011 on 2011 wards")
    result.tables[CENSUS_1996_2011_ON_2011WARDS] = _validate(
        schemas.CENSUS_1996_2011_ON_2011WARDS,
        census11.select(
            "ward_id",
            pl.lit(2011, dtype=pl.Int16).alias("boundary_year"),
            *(f"persons_{y}" for y in (1996, 2001, 2011)),
            *(f"dwellings_{y}" for y in (1996, 2001, 2011)),
        ),
    )

    # National totals only: the two vintages are compared as sums, never joined by code.
    on16, on11 = _sum(census16["persons_2011"]), _sum(census11["persons_2011"])
    result.check(
        "Census 2011 national persons agree on 2016 and 2011 wards",
        abs(on16 - on11) <= MANIFEST_TOLERANCE,
        f"{_people(on16)} and {_people(on11)}",
    )

    read: dict[int, geometry.WardBoundaries] = {}
    for spec in WARD_FILES:
        read[spec.boundary_year] = geometry.read_ward_boundaries(
            boundaries[spec.boundary_year], spec, result
        )
        geometry.validate_wards(read[spec.boundary_year].table, spec)
        result.geo_tables[spec.table] = read[spec.boundary_year].table
    geometry.cross_checks(
        read,
        {
            2020: result.tables[WARD_POPULATION_2022],
            2016: result.tables[CENSUS2011_ON_2016WARDS],
            2011: result.tables[CENSUS_1996_2011_ON_2011WARDS],
        },
        result.tables[MUNICIPAL_POPULATION_2022],
        result,
    )
    return result


def write_tables(result: IngestResult, out_dir: Path) -> list[Path]:
    if not result.ok:
        raise IngestError("Refusing to write tables: at least one check failed")
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, frame in result.tables.items():
        path = out_dir / f"{name}.parquet"
        frame.write_parquet(path)
        paths.append(path)
    for name, gdf in result.geo_tables.items():
        path = out_dir / f"{name}.parquet"
        gdf.to_parquet(path, index=False)  # GeoParquet: geometry as WKB, CRS in the metadata
        paths.append(path)
    return paths


def format_report(result: IngestResult, written: list[Path], root: Path | None = None) -> str:
    def show(path: Path) -> str:
        if root is not None and path.is_relative_to(root):
            return path.relative_to(root).as_posix()
        return str(path)

    lines = ["Raw files (SHA-256 matches data/raw-manifest.json)"]
    lines += [f"  ok    {f.entry.logical_name}  ({f.entry.file})" for f in result.files]
    lines.append("Checks")
    lines += [f"  {'ok  ' if c.ok else 'FAIL'}  {c.name}: {c.detail}" for c in result.checks]
    if result.notes:
        lines.append("Notes")
        lines += [f"  {note}" for note in result.notes]
    passed = sum(c.ok for c in result.checks)
    lines.append(f"{passed} of {len(result.checks)} checks passed")
    if written:
        lines.append("Tables written")
        for path in written:
            if path.stem in result.tables:
                rows, cols = result.tables[path.stem].shape
            else:
                rows, cols = result.geo_tables[path.stem].shape
            lines.append(f"  {show(path)}  {rows:,} rows x {cols} columns")
    else:
        lines.append("No tables written")
    return "\n".join(lines)
