"""The national release files, version 0.9.0 (task T4.4, step G7).

`wardpop export --release` writes the public files to `data/release/v0.9.0/` (the contract is
in `docs/architecture.md`, "Release files", and decision P22):

- `ward_estimates_2022.csv` and `ward_estimates_2022.parquet`: one row per 2020 ward, with its
  estimate, 90% interval and Stats SA's figure (W13). "2022" is in the file names (W15).
- `municipality_estimates_2022.csv` and `.parquet`: one row per municipality, with the M29
  estimate, its 90% interval and Stats SA's municipal figure (W13, W16). While the municipal
  run records a publication stop, or no stop list, these two files are left out, the ward
  files are still written, and the manifest says `municipal_published` is false (W17).
- `api-static/v1/wards/<ward_id>.json`: the same row for each ward, as a static file, with the
  note on what the interval covers and the path of the method page.
- `schema.json`: every column with its type, unit and meaning, the source of
  `reference_population`, a JSON Schema for the per-ward files and the manifest, and what is
  withheld and why.
- `manifest.json`: version, date, git commit, SHA-256 of every input and output, the folds,
  features and population hashes the runs recorded, the model and interval runs, and a metrics
  summary of overall figures. The overall interval coverage (T4.1) goes in only when its run
  recorded no publication stop (M28); a run that records none at all counts as stopped.
- `LICENSE-DATA.md`: a copy of the repository file.

Both tables are sorted by code. No rank and no sorted-by-difference field (W3).

What stays out of the public folder, written to `data/release-private/v0.9.0/` instead, a
sibling folder that is never published or deployed:

- `ward_estimates_constrained_2022.csv`: `estimate_constrained` (M16). Kept private by Ubayd's
  answer to O3 (W14): not in the release and not on the site.
- `wards_simplified.geojson`, only with `--with-private-geometry`: ward outlines. The
  release files hold no geometry (L10). The site's map has its own files (`ingest/outlines.py`).

The pilot export (`pilot.py`, `--pilot`) is a separate path and is not changed (P16). This
module reuses its rounding rule and its JSON Schema checker as they are.

Every input is checked against the others before anything is written: the interval and
municipal runs must wrap the stored national estimates, every run must come from the same
folds, features and population files, and the fixed methods (M24, M28, M29) must be the ones
recorded. The files are built and checked in memory, written, then read back from disk and
checked again against the `schema.json` just written.
"""

import datetime
import hashlib
import io
import json
import math
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandera.polars as pa
import polars as pl

from wardpop import config, schemas
from wardpop.export.pilot import ExportError, round_interval, schema_errors

RELEASE_VERSION = "0.9.0"  # the data release; the package version (config.VERSION) is separate
SCHEME = "district_5fold"  # the published estimates (M3) and the primary intervals (M28)
LEVEL = 0.9  # the published interval level (M11)
ESTIMATE_YEAR = 2022
BOUNDARY_YEAR = 2020
KIND = "model_estimate"
TITLE = "Independent model estimates of 2022 population for South African wards"
DISCLAIMER = "Independent model estimate, not an official statistic. Not affiliated with Stats SA."
REFERENCE_SOURCE = (
    "Statistics South Africa, Ward Level Small Area Population Estimates 2022 (2020 wards), "
    "rounded to whole people. Shown for comparison, not a model output. Stays under Stats SA's "
    "terms of use (LICENSE-DATA.md, decisions L1 and L7)."
)
INTERVAL_NOTE = (
    "The interval covers model error only. It does not cover uncertainty in Stats SA's ward "
    "figures or in the census itself."
)
# The site's method page, as a path on the site. There is no domain yet, so no full URL.
METHOD_LINK = "/method"
PRIVATE_NOTICE = (
    "PRIVATE: not for publication, sharing or deployment. Withheld under the decisions named "
    "in this file."
)

# Table names in schema.json; the file names carry the year (W7, W15).
TABLE = "ward_estimates"
CSV_FILE = f"{TABLE}_{ESTIMATE_YEAR}.csv"
PARQUET_FILE = f"{TABLE}_{ESTIMATE_YEAR}.parquet"
MUNICIPAL_TABLE = "municipality_estimates"
MUNICIPAL_CSV_FILE = f"{MUNICIPAL_TABLE}_{ESTIMATE_YEAR}.csv"
MUNICIPAL_PARQUET_FILE = f"{MUNICIPAL_TABLE}_{ESTIMATE_YEAR}.parquet"
LICENSE_FILE = "LICENSE-DATA.md"
WARD_JSON_DIR = "api-static/v1/wards"
WARD_JSON_PATTERN = f"{WARD_JSON_DIR}/{{ward_id}}.json"
MUNICIPAL_FILES = (MUNICIPAL_CSV_FILE, MUNICIPAL_PARQUET_FILE)
PUBLIC_FILES = (
    CSV_FILE,
    PARQUET_FILE,
    *MUNICIPAL_FILES,
    "schema.json",
    "manifest.json",
    LICENSE_FILE,
)


def public_files(municipal_published: bool) -> tuple[str, ...]:
    """The public files of a release. The municipal files are left out only while the
    municipal run records a publication stop (M29, W17)."""
    if municipal_published:
        return PUBLIC_FILES
    return tuple(name for name in PUBLIC_FILES if name not in MUNICIPAL_FILES)


# The census-scaled variant (M16) stays private (W14). No public column may carry it, or any
# figure derived from it, under any name that holds this mark.
PRIVATE_COLUMN_MARK = "constrained"

# The T4.3 file names. Written out rather than imported: only the CLI and the pipeline may
# import `models/municipal_national.py`, the module that holds the census-scaled variant (rule
# 6, guarded in tests/models/test_constrain.py). A test checks these equal its constants.
MUNICIPAL_STEM = "municipal_national"
CONSTRAINED_STEM = "constrained_national"
MUNICIPAL_FILE = "municipal_population_2022.parquet"

CONSTRAINED_PRIVATE_FILE = f"ward_estimates_constrained_{ESTIMATE_YEAR}.csv"
GEOMETRY_PRIVATE_FILE = "wards_simplified.geojson"
DATA_HASH_KEYS = (
    "folds_file_sha256",
    "folds_content_sha256",
    "features_sha256",
    "population_sha256",
)


def release_name() -> str:
    return f"v{RELEASE_VERSION}"


def release_dir() -> Path:
    return config.DATA_DIR / "release" / release_name()


def private_dir() -> Path:
    """A sibling of `data/release/`, so no copy of the release folder can carry it along."""
    return config.DATA_DIR / "release-private" / release_name()


# The columns (the contract less M8's columns and less estimate_constrained) ---------------


@dataclass(frozen=True)
class Column:
    name: str
    type: str  # JSON Schema type: string, integer or number
    unit: str
    description: str
    nullable: bool = False
    extra: tuple[tuple[str, Any], ...] = ()

    def entry(self) -> dict[str, Any]:
        """The column as `schema.json` lists it."""
        return {
            "name": self.name,
            "type": self.type,
            "nullable": self.nullable,
            "unit": self.unit,
            "description": self.description,
            "constraints": dict(self.extra),
        }


_POLARS_TYPES: dict[str, type[pl.DataType]] = {
    "string": pl.String,
    "integer": pl.Int64,
    "number": pl.Float64,
}

COLUMNS: tuple[Column, ...] = (
    Column(
        "ward_id",
        "string",
        "code",
        "2020 ward code, 8 digits, a string. Digits 1 to 5 name the municipality.",
        extra=(("pattern", schemas.WARD_ID_PATTERN),),
    ),
    Column(
        "boundary_year",
        "integer",
        "year",
        "Ward boundary vintage. Codes are never joined across vintages.",
        extra=(("const", BOUNDARY_YEAR),),
    ),
    Column(
        "ward_number",
        "string",
        "code",
        "Ward number inside its municipality, as a string.",
        extra=(("pattern", r"^[1-9]\d{0,2}$"),),
    ),
    Column(
        "municipality_code",
        "string",
        "code",
        "Municipality code, for example CPT.",
        extra=(("pattern", r"^[A-Z]+\d*$"),),
    ),
    Column("municipality_name", "string", "name", "Municipality name.", extra=(("minLength", 1),)),
    Column(
        "district_code",
        "string",
        "code",
        "District or metropolitan municipality code.",
        extra=(("pattern", r"^[A-Z]+\d*$"),),
    ),
    Column(
        "province_code",
        "string",
        "code",
        "Province code, for example WC.",
        extra=(("enum", list(schemas.PROVINCES)),),
    ),
    Column(
        "estimate_year",
        "integer",
        "year",
        "Year the estimate describes.",
        extra=(("const", ESTIMATE_YEAR),),
    ),
    Column(
        "estimate",
        "integer",
        "people",
        "Model estimate of the 2022 population, whole people. Out-of-fold, from the "
        "buildings-only model on district-grouped folds. Read it with its interval.",
        extra=(("minimum", 0),),
    ),
    Column(
        "interval_low",
        "integer",
        "people",
        "Low end of the 90% prediction interval for estimate, rounded down. "
        + INTERVAL_NOTE
        + " At least 1: a ward's interval never reaches 0 people. Ward "
        "interval ends do not add up to a municipal interval: summed over a municipality's "
        "wards they give a far wider range.",
        extra=(("minimum", 1),),
    ),
    Column(
        "interval_high",
        "integer",
        "people",
        "High end of the 90% prediction interval for estimate, rounded up. "
        + INTERVAL_NOTE
        + " Ward interval ends do not add up to a municipal interval: summed over a "
        "municipality's wards they give a far wider range.",
        extra=(("minimum", 0),),
    ),
    Column(
        "reference_population",
        "integer",
        "people",
        "Stats SA's ward-level 2022 estimate, rounded half up to whole people. Not a model "
        "output. Source: see reference_population_source.",
        extra=(("minimum", 0),),
    ),
    Column(
        "difference_pct",
        "number",
        "fraction",
        "(estimate - reference_population) / reference_population, from the two rounded "
        "figures, as a fraction to 4 decimals: 0.12 means 12%. Shows where two independent "
        "estimates differ, not which is closer. Empty when reference_population is 0. "
        "Derived from Stats SA's figure, so it stays under Stats SA's terms of use, as "
        "reference_population does (LICENSE-DATA.md, decisions L1 and L7).",
        nullable=True,
    ),
    Column(
        "settlement_type",
        "string",
        "category",
        "Coarse label from building shapes and density (method.md section 8, decision M25).",
        extra=(("enum", list(schemas.SETTLEMENT_TYPE_NAMES)),),
    ),
    Column(
        "model_version",
        "string",
        "version",
        "Release version of the model and files.",
        extra=(("const", RELEASE_VERSION),),
    ),
    Column(
        "kind",
        "string",
        "label",
        "Always model_estimate: keeps these figures apart from official ones.",
        extra=(("const", KIND),),
    ),
)
COLUMN_NAMES = tuple(c.name for c in COLUMNS)

WARD_FRAME = pa.DataFrameSchema(
    {c.name: pa.Column(_POLARS_TYPES[c.type], nullable=c.nullable) for c in COLUMNS},
    checks=[
        pa.Check(
            lambda data: data.lazyframe.select(
                (pl.col("interval_low") <= pl.col("estimate"))
                & (pl.col("estimate") <= pl.col("interval_high"))
            ),
            error="low <= estimate <= high",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["ward_id"],
    name="release_ward_estimates",
)

_MUNICIPAL_INTERVAL_NOTE = (
    "Scored on whole municipalities in held-out districts (decision M29), so it is narrower "
    "than the sum of the ward interval ends. Covers model error only, not uncertainty in Stats "
    "SA's figures or in the census."
)

# The municipal table (W13). Only the columns W13 names and the ones a rule needs (boundary_year
# by rule 5, estimate_year by W7, model_version and kind by responsible-ai.md), plus the name so
# a reader of the CSV can tell the rows apart. No difference and no rank (W3).
MUNICIPAL_COLUMNS: tuple[Column, ...] = (
    Column(
        "municipality_code",
        "string",
        "code",
        "Municipality code, for example CPT. Rows are sorted by this code.",
        extra=(("pattern", r"^[A-Z]+\d*$"),),
    ),
    Column(
        "boundary_year",
        "integer",
        "year",
        "Ward boundary vintage the municipality's wards are drawn on.",
        extra=(("const", BOUNDARY_YEAR),),
    ),
    Column("municipality_name", "string", "name", "Municipality name.", extra=(("minLength", 1),)),
    Column(
        "estimate_year",
        "integer",
        "year",
        "Year the estimate describes.",
        extra=(("const", ESTIMATE_YEAR),),
    ),
    Column(
        "estimate",
        "integer",
        "people",
        "Model estimate of the municipality's 2022 population, whole people: the sum of its "
        "wards' unrounded out-of-fold estimates, rounded half up. Summing the rounded "
        f"estimates in {CSV_FILE} can differ from it by a few people. Read it with its "
        "interval.",
        extra=(("minimum", 0),),
    ),
    Column(
        "interval_low",
        "integer",
        "people",
        "Low end of the 90% prediction interval for estimate, rounded down. "
        + _MUNICIPAL_INTERVAL_NOTE,
        extra=(("minimum", 1),),
    ),
    Column(
        "interval_high",
        "integer",
        "people",
        "High end of the 90% prediction interval for estimate, rounded up. "
        + _MUNICIPAL_INTERVAL_NOTE,
        extra=(("minimum", 0),),
    ),
    Column(
        "reference_population",
        "integer",
        "people",
        "Stats SA's 2022 figure for the municipality: the sum of its wards' figures in Ward "
        "Level Small Area Population Estimates 2022, which equals the Census 2022 municipal "
        "total, rounded half up to whole people. Not a model output. Stays under Stats SA's "
        "terms of use (LICENSE-DATA.md, decisions L1 and L7).",
        extra=(("minimum", 0),),
    ),
    Column(
        "model_version",
        "string",
        "version",
        "Release version of the model and files.",
        extra=(("const", RELEASE_VERSION),),
    ),
    Column(
        "kind",
        "string",
        "label",
        "Always model_estimate: keeps these figures apart from official ones.",
        extra=(("const", KIND),),
    ),
)

MUNICIPAL_FRAME = pa.DataFrameSchema(
    {c.name: pa.Column(_POLARS_TYPES[c.type], nullable=c.nullable) for c in MUNICIPAL_COLUMNS},
    checks=[
        pa.Check(
            lambda data: data.lazyframe.select(
                (pl.col("interval_low") <= pl.col("estimate"))
                & (pl.col("estimate") <= pl.col("interval_high"))
            ),
            error="low <= estimate <= high",
        ),
        pa.Check(
            lambda data: data.lazyframe.select(pl.col("interval_low") >= 1),
            error="interval_low is at least 1",
        ),
    ],
    strict=True,
    ordered=True,
    unique=["municipality_code"],
    name="release_municipality_estimates",
)

# Withheld from the public folder, with the decision behind each. Words only: no file of these
# is in data/release/.
WITHHELD: tuple[dict[str, str], ...] = (
    {
        "item": "estimate_constrained",
        "decisions": "W14, W2, M16",
        "reason": "Kept private by decision W14: the estimate scaled to Census 2022 municipal "
        "totals is not published in the release or on the site. It has no interval of its own, "
        "and every published estimate is shown with its interval.",
    },
    {
        "item": "ward geometry (outlines, tiles)",
        "decisions": "L10, L11",
        "reason": "The release files hold no boundaries. The project site draws a map from "
        "simplified Municipal Demarcation Board outlines, under the Board's own terms and not "
        "under this release's licence.",
    },
    {
        "item": "estimate_informed, informed_low, informed_high, population_2011, "
        "negative_growth_flag",
        "decisions": "M8",
        "reason": "The crosswalk failed its test, so no census-informed figure exists.",
    },
)


# Added to the manifest's withheld list, and the municipal files left out, while the municipal
# run records a publication stop (W17).
MUNICIPAL_STOP_WITHHELD: dict[str, str] = {
    "item": f"{MUNICIPAL_CSV_FILE}, {MUNICIPAL_PARQUET_FILE}",
    "decisions": "M29, W11, W17",
    "reason": "The municipal run recorded a publication stop, or no stop list. The municipal "
    "files are left out until the stop is lifted; the ward files are still released.",
}


# Building the ward table ------------------------------------------------------------------


def half_up(value: float) -> int:
    """Whole people, rounded half up, as `round_interval` rounds an estimate."""
    if not math.isfinite(value) or value < 0:
        raise ExportError(f"a population figure is not a finite count: {value}")
    return math.floor(value + 0.5)


def ward_table(
    estimates: pl.DataFrame,
    intervals: pl.DataFrame,
    population: pl.DataFrame,
    wards: pl.DataFrame,
    municipalities: pl.DataFrame,
    types: pl.DataFrame,
) -> pl.DataFrame:
    """One row per estimated ward, in the order of `COLUMNS`.

    `intervals` holds the 90% rows of the national intervals. Every input is on 2020 boundaries
    and wards are joined on code and boundary year together (hard rule 5).
    """
    for name, frame in (
        ("estimates", estimates),
        ("intervals", intervals),
        ("population", population),
        ("wards", wards),
        ("types", types),
    ):
        years = frame["boundary_year"].unique().to_list()
        if years != [BOUNDARY_YEAR]:
            raise ExportError(f"{name} boundary_year is {years}, expected [{BOUNDARY_YEAR}]")
    keys = ["ward_id", "boundary_year"]
    if intervals.height != estimates.height or set(intervals["ward_id"].to_list()) != set(
        estimates["ward_id"].to_list()
    ):
        raise ExportError("the 90% intervals cover other wards than the stored estimates")
    joined = (
        estimates.select(*keys, "predicted")
        .join(
            intervals.select(
                *keys,
                pl.col("predicted").alias("interval_estimate"),
                "interval_low",
                "interval_high",
            ),
            on=keys,
            how="left",
            validate="1:1",
        )
        .join(population.select(*keys, "population"), on=keys, how="left", validate="1:1")
        .join(
            wards.select(*keys, "ward_no", "muni_code", "district_code", "province"),
            on=keys,
            how="left",
            validate="1:1",
        )
        .join(
            municipalities.select("muni_code", "muni_name"),
            on="muni_code",
            how="left",
            validate="m:1",
        )
        .join(types.select(*keys, "settlement_type"), on=keys, how="left", validate="1:1")
        .sort("ward_id")
    )
    for column in (
        "interval_low",
        "population",
        "ward_no",
        "muni_code",
        "district_code",
        "province",
        "muni_name",
        "settlement_type",
    ):
        missing = joined[column].null_count()
        if missing:
            raise ExportError(f"{missing} wards have no {column}")
    if joined["predicted"].to_list() != joined["interval_estimate"].to_list():
        raise ExportError("the intervals surround other estimates than the stored ones")
    rows = []
    for r in joined.iter_rows(named=True):
        low, estimate, high = round_interval(r["interval_low"], r["predicted"], r["interval_high"])
        reference = half_up(r["population"])
        rows.append(
            {
                "ward_id": r["ward_id"],
                "boundary_year": int(r["boundary_year"]),
                "ward_number": str(r["ward_no"]),
                "municipality_code": r["muni_code"],
                "municipality_name": r["muni_name"],
                "district_code": r["district_code"],
                "province_code": r["province"],
                "estimate_year": ESTIMATE_YEAR,
                "estimate": estimate,
                "interval_low": low,
                "interval_high": high,
                "reference_population": reference,
                "difference_pct": (
                    round((estimate - reference) / reference, 4) if reference else None
                ),
                "settlement_type": r["settlement_type"],
                "model_version": RELEASE_VERSION,
                "kind": KIND,
            }
        )
    frame = pl.DataFrame(
        rows, schema={c.name: _POLARS_TYPES[c.type] for c in COLUMNS}, orient="row"
    )
    validated: pl.DataFrame = WARD_FRAME.validate(frame)
    return validated


_CODE = r"^[A-Z]+\d*$"
_PRIVATE_KIND = {
    "kind": pa.Column(pl.String, pa.Check.isin([KIND])),
    "model_version": pa.Column(pl.String, pa.Check.isin([RELEASE_VERSION])),
}
CONSTRAINED_PRIVATE_FRAME = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN), unique=True),
        "boundary_year": pa.Column(pl.Int64, pa.Check.isin([BOUNDARY_YEAR])),
        "municipality_code": pa.Column(pl.String, pa.Check.str_matches(_CODE)),
        "estimate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "estimate_constrained": pa.Column(pl.Int64, pa.Check.ge(0)),
        **_PRIVATE_KIND,
    },
    strict=True,
    ordered=True,
    name="release_private_constrained",
)


# How far a municipal figure may sit from the sum of its wards' unrounded figures. The estimate
# is that sum rounded half up (M29), so at most half a person; the float slack covers summing
# in another order. Stats SA's municipal figure is the sum of the same ward figures (M29).
_ROUNDING_SLACK = 0.5 + 1e-6
_REFERENCE_SLACK = 0.01


def ward_sums(
    table: pl.DataFrame, estimates: pl.DataFrame, population: pl.DataFrame
) -> pl.DataFrame:
    """Per municipality of the public ward table: its wards, and the sums of their unrounded
    estimates and Stats SA figures."""
    joined = (
        table.select("ward_id", "municipality_code")
        .join(estimates.select("ward_id", "predicted"), on="ward_id", how="left", validate="1:1")
        .join(population.select("ward_id", "population"), on="ward_id", how="left", validate="1:1")
    )
    if joined["predicted"].null_count() or joined["population"].null_count():
        raise ExportError("a ward of the table has no stored estimate or population")
    return (
        joined.group_by("municipality_code")
        .agg(
            pl.len().cast(pl.Int64).alias("ward_count"),
            pl.col("predicted").sum().alias("predicted_sum"),
            pl.col("population").sum().alias("population_sum"),
        )
        .sort("municipality_code")
    )


def municipal_table(
    intervals: pl.DataFrame, municipalities: pl.DataFrame, sums: pl.DataFrame
) -> pl.DataFrame:
    """The public municipal file (W13): the M29 estimates and intervals as T4.3 rounded them,
    beside Stats SA's municipal figure, sorted by code (W3).

    Refuses a municipal run that does not match the published ward table: other municipalities,
    other ward counts, or an estimate or Stats SA figure that is not the sum of its wards'. So a
    reader who sums the ward table by municipality gets the published figures, to rounding.
    """
    if intervals["muni_code"].sort().to_list() != sums["municipality_code"].to_list():
        raise ExportError("the municipal run covers other municipalities than the ward table")
    checked = intervals.join(
        sums, left_on="muni_code", right_on="municipality_code", how="left", validate="1:1"
    )
    if (checked["wards"] != checked["ward_count"]).any():
        raise ExportError("the municipal run counts other wards than the ward table holds")
    if ((checked["estimate"] - checked["predicted_sum"]).abs() > _ROUNDING_SLACK).any():
        raise ExportError("the municipal estimates are not the sums of the ward estimates")
    if ((checked["statssa_total"] - checked["population_sum"]).abs() > _REFERENCE_SLACK).any():
        raise ExportError("the municipal Stats SA figures are not the sums of the ward figures")
    frame = (
        intervals.join(
            municipalities.select("muni_code", "muni_name"),
            on="muni_code",
            how="left",
            validate="1:1",
        )
        .select(
            pl.col("muni_code").alias("municipality_code"),
            pl.col("boundary_year").cast(pl.Int64),
            pl.col("muni_name").alias("municipality_name"),
            pl.lit(ESTIMATE_YEAR, dtype=pl.Int64).alias("estimate_year"),
            "estimate",
            "interval_low",
            "interval_high",
            (pl.col("statssa_total") + 0.5).floor().cast(pl.Int64).alias("reference_population"),
            pl.lit(RELEASE_VERSION).alias("model_version"),
            pl.lit(KIND).alias("kind"),
        )
        .sort("municipality_code")
    )
    if frame["municipality_name"].null_count():
        raise ExportError("a municipality has no name")
    validated: pl.DataFrame = MUNICIPAL_FRAME.validate(frame)
    return validated


def constrained_table(constrained: pl.DataFrame, table: pl.DataFrame) -> pl.DataFrame:
    """The private constrained file: each ward's estimate beside its constrained figure."""
    joined = table.select("ward_id", "boundary_year", "estimate").join(
        constrained.select("ward_id", "muni_code", "estimate_constrained"),
        on="ward_id",
        how="left",
        validate="1:1",
    )
    if joined["estimate_constrained"].null_count():
        raise ExportError("a ward has no constrained figure")
    validated: pl.DataFrame = CONSTRAINED_PRIVATE_FRAME.validate(
        joined.select(
            "ward_id",
            "boundary_year",
            pl.col("muni_code").alias("municipality_code"),
            "estimate",
            "estimate_constrained",
            pl.lit(KIND).alias("kind"),
            pl.lit(RELEASE_VERSION).alias("model_version"),
        )
    )
    return validated


# Stored runs ------------------------------------------------------------------------------


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _read_meta(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ExportError(f"missing {path.name}: run the stage that writes it first")
    meta: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return meta


@dataclass(frozen=True)
class Inputs:
    """Paths of everything the release reads."""

    predictions: Path
    intervals: Path
    municipal: Path
    constrained: Path
    types: Path
    population: Path
    wards: Path
    municipalities: Path

    @classmethod
    def under(cls, processed: Path, interim: Path) -> "Inputs":
        from wardpop.evaluate.typology import OUTPUT_FILE as TYPES_FILE
        from wardpop.models.baselines import POPULATION_FILE
        from wardpop.models.quantile import OUTPUT_STEM as INTERVAL_STEM
        from wardpop.models.tuning import OUTPUT_STEM as MODEL_STEM

        out = processed / "predictions"
        return cls(
            predictions=out / f"{MODEL_STEM}_{SCHEME}.parquet",
            intervals=out / f"{INTERVAL_STEM}_{SCHEME}.parquet",
            municipal=out / f"{MUNICIPAL_STEM}_{SCHEME}.parquet",
            constrained=out / f"{CONSTRAINED_STEM}_{SCHEME}.parquet",
            types=processed / TYPES_FILE,
            population=interim / POPULATION_FILE,
            wards=interim / "wards_2020.parquet",
            municipalities=interim / MUNICIPAL_FILE,
        )

    def data_files(self) -> list[Path]:
        return [
            self.predictions,
            self.intervals,
            self.municipal,
            self.constrained,
            self.types,
            self.population,
            self.wards,
            self.municipalities,
        ]

    def meta_files(self) -> list[Path]:
        return [
            p.with_suffix(".meta.json")
            for p in (self.predictions, self.intervals, self.municipal, self.types)
        ]


@dataclass(frozen=True)
class Runs:
    model: dict[str, Any]
    intervals: dict[str, Any]
    municipal: dict[str, Any]
    types: dict[str, Any]


def check_runs(inputs: Inputs) -> Runs:
    """Refuse inputs that do not belong together or did not come from the fixed methods."""
    from wardpop.evaluate import errors, typology

    for path in (*inputs.data_files(), *inputs.meta_files()):
        if not path.is_file():
            raise ExportError(f"missing {path.name}: run the stage that writes it first")
    model = _read_meta(inputs.predictions.with_suffix(".meta.json"))
    interval = _read_meta(inputs.intervals.with_suffix(".meta.json"))
    municipal = _read_meta(inputs.municipal.with_suffix(".meta.json"))
    types = _read_meta(inputs.types.with_suffix(".meta.json"))

    for name, meta in (("model", model), ("interval", interval), ("municipal", municipal)):
        if meta.get("scheme") != SCHEME:
            raise ExportError(f"the {name} run is for {meta.get('scheme')}, not {SCHEME}")
    if model.get("fixed_search") is not True or (
        model.get("search_sha256") != config.NATIONAL_SEARCH_SHA256
    ):
        raise ExportError("the national estimates did not come from the fixed search (M24)")
    if model.get("tuning_code_sha256") != errors.tuning_code_sha256():
        raise ExportError("the national estimates came from other model code: rerun them")
    if interval.get("fixed_fitter") is not True or (
        interval.get("method_sha256") != config.NATIONAL_INTERVAL_SHA256
    ):
        raise ExportError("the intervals did not come from the method fixed in M28")
    if municipal.get("fixed_fitter") is not True or (
        municipal.get("method_sha256") != config.NATIONAL_MUNICIPAL_SHA256
    ):
        raise ExportError("the municipal run did not come from the method fixed in M29")
    for key in DATA_HASH_KEYS:
        values = {meta.get(key) for meta in (model, interval, municipal)}
        if len(values) != 1 or None in values:
            raise ExportError(f"the stored runs were made from different data ({key})")
    if _sha256(inputs.population) != model["population_sha256"]:
        raise ExportError(f"{inputs.population.name} is not the file the runs were made from")
    predictions_sha = _sha256(inputs.predictions)
    for name, meta in (("intervals", interval), ("municipal run", municipal)):
        if meta.get("national_predictions_sha256") != predictions_sha:
            raise ExportError(f"the {name} were made around other estimates than are stored")
    if municipal.get("census_sha256") != _sha256(inputs.municipalities):
        raise ExportError(f"{inputs.municipalities.name} is not the file the municipal run read")
    if (
        types.get("rules_sha256") != typology.RULES_SHA256
        or types.get("typology_code_sha256") != typology.code_sha256()
        or types.get("features_sha256") != model["features_sha256"]
    ):
        raise ExportError("the settlement types come from other features, rules or code")
    return Runs(model, interval, municipal, types)


def publication_stopped(meta: Mapping[str, Any]) -> bool:
    """True unless the run recorded an empty list of publication stops (M28, M29).

    Fails closed: a missing key, a null or anything but a list counts as a stop, so a run whose
    meta file cannot say it passed its small-group rule publishes nothing.
    """
    stops = meta.get("publication_stops")
    return not isinstance(stops, list) or len(stops) > 0


def _overall_metrics(runs: Runs) -> dict[str, Any]:
    """Overall rows only: no fold, province, settlement-type or municipality row (M25, W11).

    After a publication stop the run's figures stay out, overall ones included, as
    `coverage_markdown` keeps them out of results.md: the stop is Ubayd's to lift.
    """
    model_row = next(
        (r for r in runs.model.get("results", []) if r["baseline"] == "LightGBM"), None
    )
    if model_row is None:
        raise ExportError("the national model run has no LightGBM row")
    metrics: dict[str, Any] = {
        "scheme": SCHEME,
        "model": {key: model_row[key] for key in MODEL_METRIC_KEYS},
    }
    if not publication_stopped(runs.intervals):
        coverage = [
            {key: r[key] for key in COVERAGE_KEYS}
            for r in runs.intervals.get("coverage", [])
            if r["grouping"] == "all"
        ]
        if LEVEL not in {r["level"] for r in coverage}:
            raise ExportError("the interval run has no overall 90% coverage row")
        metrics["interval_coverage"] = sorted(coverage, key=lambda r: r["level"])
    if not publication_stopped(runs.municipal):
        overall = next((r for r in runs.municipal.get("summary", []) if r["fold"] is None), None)
        if overall is None:
            raise ExportError("the municipal run has no overall row")
        metrics["municipal_summary"] = {key: overall[key] for key in MUNICIPAL_SUMMARY_KEYS}
    return metrics


def _runs_block(runs: Runs) -> dict[str, Any]:
    return {
        "model": {
            "task": "T3.2",
            "scheme": SCHEME,
            "mlflow_run_id": runs.model.get("mlflow_run_id"),
            "search_sha256": runs.model["search_sha256"],
        },
        "intervals": {
            "task": "T4.1",
            "scheme": SCHEME,
            "level": LEVEL,
            "mlflow_run_id": runs.intervals.get("mlflow_run_id"),
            "method_sha256": runs.intervals["method_sha256"],
        },
        "municipal": {
            "task": "T4.3",
            "scheme": SCHEME,
            "mlflow_run_id": runs.municipal.get("mlflow_run_id"),
            "method_sha256": runs.municipal["method_sha256"],
        },
    }


# What a release is made from. A change here that is not committed means the recorded commit is
# not the code that made the files. Files the run itself writes (docs/results.md) are not listed.
SOURCE_PATHS = ("src", "pyproject.toml", "uv.lock", LICENSE_FILE)


def git_commit(repo: Path) -> str:
    """The commit the release is made from. Refuses to guess, and refuses uncommitted source."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
        )
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all", "--", *SOURCE_PATHS],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as err:
        raise ExportError(f"cannot read the git commit: {err}") from err
    if dirty.stdout.strip():
        changed = ", ".join(line[3:] for line in dirty.stdout.splitlines()[:5])
        raise ExportError(
            f"uncommitted changes in {', '.join(SOURCE_PATHS)} ({changed}): commit them first, "
            "so the commit in the manifest is the source that made the files"
        )
    return done.stdout.strip()


# The schema -------------------------------------------------------------------------------


def _str(description: str, **extra: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **extra}


def _object(properties: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
        **extra,
    }


def row_schema() -> dict[str, Any]:
    return _table_schema([c.entry() for c in COLUMNS])


def ward_json_schema() -> dict[str, Any]:
    return _object(
        {
            "title": _str("Names the product and says 2022.", pattern=".*2022.*"),
            "disclaimer": _str("Not an official statistic.", const=DISCLAIMER),
            "reference_population_source": _str(
                "Source and product name of reference_population.", const=REFERENCE_SOURCE
            ),
            "interval_note": _str(
                "What interval_low and interval_high cover.", const=INTERVAL_NOTE
            ),
            "method_link": _str(
                "The method page, as a path on the project site (/method). The site has no "
                "domain yet, so the path is site-relative, not a full URL.",
                const=METHOD_LINK,
            ),
            "ward": row_schema(),
        }
    )


_HASH = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
_NULLABLE_ID = {"type": ["string", "null"], "description": "MLflow run ID, empty if untracked."}
_UNTRACKED_ID = {
    "type": ["string", "null"],
    "description": "Null: the municipal run is not tracked in MLflow.",
}


MODEL_METRIC_KEYS = (
    "wards",
    "median_abs_pct_error",
    "rmse_log_density",
    "mean_signed_log_error",
    "within_10pct",
    "within_25pct",
    "within_50pct",
    "municipalities",
    "median_abs_municipal_error",
)
COVERAGE_KEYS = (
    "level",
    "wards",
    "covered",
    "below",
    "above",
    "coverage",
    "coverage_before_widening",
    "median_width_pct",
)
MUNICIPAL_SUMMARY_KEYS = (
    "municipalities",
    "inside",
    "below",
    "above",
    "coverage",
    "median_width_pct",
)


def _numbers(keys: Sequence[str], description: str) -> dict[str, Any]:
    """An object of exactly `keys`, every value a number: no name or code can sit in it."""
    return _object(
        {key: {"type": "number"} for key in keys},
        description=description,
    )


def metrics_schema() -> dict[str, Any]:
    """Overall figures only, every value a number (M25, W11)."""
    schema = _object(
        {
            "scheme": _str("Folds the figures come from.", const=SCHEME),
            "model": _numbers(
                MODEL_METRIC_KEYS,
                "All wards, out-of-fold, compared with Stats SA's ward-level estimates. "
                "Fractions, not percent.",
            ),
            "interval_coverage": {
                "type": "array",
                "minItems": 1,
                "items": _numbers(
                    COVERAGE_KEYS,
                    "All wards, one row per level: the share of Stats SA figures inside "
                    "their interval, measured on held-out districts, not guaranteed. "
                    "Fractions, not percent: level, coverage, coverage_before_widening and "
                    "median_width_pct (0.4 is 40%). wards, covered, below and above are counts. "
                    "The counts use the run's unrounded figures. A recount from the rounded "
                    f"{CSV_FILE} can differ by a ward or so, because rounding moves the "
                    "interval ends outward and rounds Stats SA's figure.",
                ),
                "description": "Only when the interval run recorded no publication stop "
                "(decision M28).",
            },
            "municipal_summary": _numbers(
                MUNICIPAL_SUMMARY_KEYS,
                "Overall counts for the whole country, only when decision M29 allows them. "
                "No municipality is listed. Fractions, not percent: coverage and "
                "median_width_pct (0.4 is 40%). The other values are counts.",
            ),
        },
        description="Overall figures only, from the stored runs.",
    )
    schema["required"] = ["scheme", "model"]
    return schema


def manifest_schema() -> dict[str, Any]:
    hashes = {"type": "object", "additionalProperties": _HASH, "minProperties": 1}
    run = {
        "type": "object",
        "required": ["task", "scheme", "mlflow_run_id"],
        "properties": {"mlflow_run_id": _NULLABLE_ID},
    }
    return _object(
        {
            "title": _str("Names the product and says 2022.", pattern=".*2022.*"),
            "release_version": _str("Release version.", const=RELEASE_VERSION),
            "written": _str("Date written, YYYY-MM-DD.", pattern=r"^\d{4}-\d{2}-\d{2}$"),
            "git_commit": _str("Commit the release was made from.", pattern="^[0-9a-f]{40}$"),
            "disclaimer": _str("Not an official statistic.", const=DISCLAIMER),
            "files": {**hashes, "description": "SHA-256 of each other public file."},
            "municipal_published": {
                "type": "boolean",
                "description": f"True when {MUNICIPAL_CSV_FILE} and {MUNICIPAL_PARQUET_FILE} "
                "are in this folder. False only when the municipal run recorded a publication "
                "stop, or no stop list (decisions M29, W17): the ward files are still released, "
                "the municipal files and metrics.municipal_summary are left out, and withheld "
                "names the stop.",
            },
            "ward_json": _object(
                {
                    "pattern": _str("Path of one ward's file.", const=WARD_JSON_PATTERN),
                    "files": {"type": "integer", "minimum": 1, "description": "Ward files."},
                    "sha256": {
                        **_HASH,
                        "description": "SHA-256 over 'path sha256' lines, one per ward file, "
                        "sorted by path.",
                    },
                }
            ),
            "inputs": {**hashes, "description": "SHA-256 of each stored input read."},
            "run_data": _object(
                {key: _HASH for key in DATA_HASH_KEYS},
                description="SHA-256 of the folds file, its content, the feature table and the "
                "population file, as every run recorded them and the export checked they agree. "
                "The export does not read the folds or feature files itself.",
            ),
            "runs": {
                "type": "object",
                "required": ["model", "intervals", "municipal"],
                "properties": {
                    "model": run,
                    "intervals": run,
                    "municipal": {
                        **run,
                        "properties": {"mlflow_run_id": _UNTRACKED_ID},
                        "description": "The municipal run (T4.3). It is not tracked in MLflow, so "
                        "mlflow_run_id is null.",
                    },
                },
                "description": "The stored runs behind the figures.",
            },
            "metrics": metrics_schema(),
            "withheld": {
                "type": "array",
                "items": _object(
                    {
                        "item": _str("What is left out.", minLength=1),
                        "decisions": _str("Decision IDs in docs/decisions.md.", minLength=1),
                        "reason": _str("Why.", minLength=1),
                    }
                ),
                "description": "Not in this folder, and why.",
            },
        }
    )


def build_schema() -> dict[str, Any]:
    return {
        "title": f"{TITLE}: file schemas",
        "release_version": RELEASE_VERSION,
        "description": (
            f"Columns of {CSV_FILE} and {PARQUET_FILE}, then of {MUNICIPAL_CSV_FILE} and "
            f"{MUNICIPAL_PARQUET_FILE}, in order, with their types, units and meaning, then a "
            "JSON Schema for each JSON file. All figures describe 2022 on 2020 ward boundaries. "
            "Codes are strings. The CSV writes an empty field for a null. Each table is sorted "
            "by its code, and no file ranks places. Cross-field rules (interval_low <= estimate "
            "<= interval_high, a unique code) are checked before writing and again on the "
            "written files."
        ),
        "disclaimer": DISCLAIMER,
        "reference_population_source": REFERENCE_SOURCE,
        "tables": {
            TABLE: {
                "files": [CSV_FILE, PARQUET_FILE],
                "rows": "One per 2020 ward with a model estimate, sorted by ward_id.",
                "primary_key": ["ward_id", "boundary_year"],
                "columns": [c.entry() for c in COLUMNS],
            },
            MUNICIPAL_TABLE: {
                "files": [MUNICIPAL_CSV_FILE, MUNICIPAL_PARQUET_FILE],
                "rows": "One per municipality, sorted by municipality_code. Not written while "
                "the municipal run records a publication stop: manifest.json then says "
                "municipal_published is false (decisions M29, W17).",
                "primary_key": ["municipality_code", "boundary_year"],
                "columns": [c.entry() for c in MUNICIPAL_COLUMNS],
            },
        },
        "files": {
            WARD_JSON_PATTERN: ward_json_schema(),
            "manifest.json": manifest_schema(),
        },
        "withheld": list(WITHHELD),
    }


# Checking a table against schema.json ------------------------------------------------------


def _table_schema(columns: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """A JSON Schema for one row, from the column list in `schema.json`."""
    return _object(
        {
            c["name"]: {
                "type": [c["type"], "null"] if c["nullable"] else c["type"],
                **c["constraints"],
            }
            for c in columns
        }
    )


def read_table(path: Path, columns: Sequence[Mapping[str, Any]]) -> pl.DataFrame:
    """A release table read back with the types `schema.json` gives, so no code loses a digit.

    A CSV column the schema does not name is read as text, so `table_errors` can name it
    instead of the read failing.
    """
    types = {c["name"]: _POLARS_TYPES[c["type"]] for c in columns}
    if path.suffix == ".csv":
        return pl.read_csv(path, schema_overrides=types, infer_schema=False)
    return pl.read_parquet(path)


def table_errors(frame: pl.DataFrame, columns: Sequence[Mapping[str, Any]], name: str) -> list[str]:
    """Why `frame` does not fit the column list, one line per fault (at most 20 rows).

    Beyond the column list: no column may carry the private census-scaled variant (W14), even
    one the list itself names, and every interval must hold its estimate.
    """
    private = [c for c in frame.columns if PRIVATE_COLUMN_MARK in c.lower()]
    if private:
        return [f"{name}: {', '.join(private)} is private (decision W14)"]
    expected = [c["name"] for c in columns]
    if frame.columns != expected:
        return [f"{name}: columns are {frame.columns}, expected {expected}"]
    errors: list[str] = []
    for c in columns:
        want = _POLARS_TYPES[c["type"]]
        if frame[c["name"]].dtype != want:
            errors.append(f"{name}.{c['name']}: type {frame[c['name']].dtype}, expected {want}")
    if errors:
        return errors
    if frame.height == 0:
        return [f"{name}: no rows"]
    row = _table_schema(columns)
    for i, record in enumerate(frame.iter_rows(named=True)):
        errors.extend(f"{name} row {i} {e}" for e in schema_errors(record, row))
        if len(errors) >= 20:
            break
    if {"interval_low", "estimate", "interval_high"} <= set(expected):
        outside = frame.select(
            (
                (pl.col("interval_low") > pl.col("estimate"))
                | (pl.col("estimate") > pl.col("interval_high"))
            ).sum()
        ).item()
        if outside:
            errors.append(
                f"{name}: {outside} rows have an interval that does not hold the estimate"
            )
    return errors


WARD_FILE_NAME = re.compile(rf"{re.escape(WARD_JSON_DIR)}/\d{{8}}\.json")
GEOMETRY_SUFFIXES = (".geojson", ".pmtiles", ".fgb", ".shp", ".gpkg", ".kml", ".topojson")


def stray_files(directory: Path, expected: Sequence[str] = PUBLIC_FILES) -> list[str]:
    """Files in the public folder that the release does not define, geometry named first."""
    faults = []
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        name = path.relative_to(directory).as_posix()
        if name.lower().endswith(GEOMETRY_SUFFIXES):
            faults.append(f"{name}: a geometry file in the public folder (decision L10)")
        elif name not in expected and not WARD_FILE_NAME.fullmatch(name):
            faults.append(f"{name}: not a release file")
    return faults


def _hash_errors(
    directory: Path,
    manifest: Mapping[str, Any],
    found: Sequence[str],
    public: Sequence[str] = PUBLIC_FILES,
) -> list[str]:
    """Re-hash the bytes on disk against the manifest: each listed file and the ward digest."""
    errors: list[str] = []
    files = manifest.get("files")
    expected = set(public) - {"manifest.json"}
    if not isinstance(files, dict) or set(files) != expected:
        listed = sorted(files) if isinstance(files, dict) else files
        errors.append(f"manifest.json: files lists {listed}, expected {sorted(expected)}")
    else:
        for name, digest in sorted(files.items()):
            path = directory / name
            if not path.is_file():
                errors.append(f"{name}: listed in the manifest but missing")
            elif _sha256(path) != digest:
                errors.append(f"{name}: the bytes on disk do not match the manifest hash")
    ward_json = manifest.get("ward_json")
    if not isinstance(ward_json, dict):
        return [*errors, "manifest.json: no ward_json block"]
    if ward_json.get("files") != len(found):
        errors.append(
            f"manifest.json: ward_json.files is {ward_json.get('files')}, "
            f"{len(found)} ward files are on disk"
        )
    on_disk = {
        WARD_JSON_PATTERN.format(ward_id=w): (directory / WARD_JSON_DIR / f"{w}.json").read_bytes()
        for w in found
    }
    lines = "".join(f"{path} {_sha256_bytes(data)}\n" for path, data in sorted(on_disk.items()))
    if ward_json.get("sha256") != _sha256_bytes(lines.encode("utf-8")):
        errors.append(f"{WARD_JSON_DIR}: the ward files on disk do not match the manifest digest")
    return errors


def check_release(directory: Path) -> list[str]:
    """Validate every public file in `directory` against its own `schema.json`, and refuse any
    file the release does not define.

    The municipal files may be absent only when the manifest says `municipal_published` is
    false, which the export writes only after a municipal publication stop (M29, W17), and
    which must agree with the manifest's metrics and with its withheld list: the stop entry is
    there exactly when the flag is false. Anything else, a missing key included, needs both
    municipal files.
    """
    schema = json.loads((directory / "schema.json").read_text(encoding="utf-8"))
    manifest_path = directory / "manifest.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else None
    )
    published = not (isinstance(manifest, dict) and manifest.get("municipal_published") is False)
    public = public_files(published)
    errors: list[str] = stray_files(directory, public)
    frames: dict[str, pl.DataFrame] = {}
    if set(schema["tables"]) != {TABLE, MUNICIPAL_TABLE}:
        errors.append(f"schema.json: tables are {sorted(schema['tables'])}")
    for table_name, table in schema["tables"].items():
        listed = [c["name"] for c in table["columns"] if PRIVATE_COLUMN_MARK in c["name"].lower()]
        if listed:
            errors.append(f"schema.json: {', '.join(listed)} is private (decision W14)")
        if table_name == MUNICIPAL_TABLE and not published:
            continue  # withheld by a stop; a file left behind is a stray, named above
        for name in table["files"]:
            path = directory / name
            if not path.is_file():
                errors.append(f"{name}: missing")
                continue
            frame = read_table(path, table["columns"])
            frames[name] = frame
            errors.extend(table_errors(frame, table["columns"], name))
            key = table["primary_key"]
            if set(key) <= set(frame.columns) and frame.select(key).is_duplicated().any():
                errors.append(f"{name}: {', '.join(key)} is not unique")
        present = [frames[n] for n in table["files"] if n in frames]
        if len(present) > 1 and not all(f.equals(present[0], null_equal=True) for f in present):
            errors.append(f"{', '.join(table['files'])} do not hold the same values")
    wards_frame, munis_frame = frames.get(PARQUET_FILE), frames.get(MUNICIPAL_PARQUET_FILE)
    if (
        wards_frame is not None
        and munis_frame is not None
        and "municipality_code" in wards_frame.columns
        and "municipality_code" in munis_frame.columns
        and sorted(wards_frame["municipality_code"].unique().to_list())
        != sorted(munis_frame["municipality_code"].to_list())
    ):
        errors.append(
            f"{MUNICIPAL_PARQUET_FILE}: the municipalities are not exactly the ward table's"
        )
    ward_schema = schema["files"][WARD_JSON_PATTERN]
    ward_dir = directory / WARD_JSON_DIR
    found = sorted(p.stem for p in ward_dir.glob("*.json")) if ward_dir.is_dir() else []
    table_frame = frames.get(PARQUET_FILE)
    if table_frame is not None and found != sorted(table_frame["ward_id"].to_list()):
        errors.append(f"{WARD_JSON_DIR}: the ward files are not exactly the table's wards")
    rows = (
        {r["ward_id"]: r for r in table_frame.iter_rows(named=True)}
        if table_frame is not None
        else {}
    )
    for ward_id in found:
        document = json.loads((ward_dir / f"{ward_id}.json").read_text(encoding="utf-8"))
        errors.extend(f"{ward_id}.json {e}" for e in schema_errors(document, ward_schema))
        if rows and document.get("ward") != rows.get(ward_id):
            errors.append(f"{ward_id}.json: the record differs from the table row")
        if len(errors) >= 40:
            break
    if manifest is None:
        return [*errors, "manifest.json: missing"]
    errors.extend(
        f"manifest.json {e}" for e in schema_errors(manifest, schema["files"]["manifest.json"])
    )
    if not isinstance(manifest, dict):
        return [*errors, "manifest.json: not an object"]
    metrics = manifest.get("metrics")
    summary = isinstance(metrics, dict) and "municipal_summary" in metrics
    if summary != published:
        errors.append(
            f"manifest.json: municipal_published is {published} but metrics "
            f"{'has' if summary else 'has no'} municipal_summary"
        )
    withheld = manifest.get("withheld")
    items = (
        [w.get("item") for w in withheld if isinstance(w, dict)]
        if isinstance(withheld, list)
        else []
    )
    # Refused by item when published; when withheld, only the exact entry the export writes.
    stop_listed = (
        MUNICIPAL_STOP_WITHHELD["item"] in items
        if published
        else isinstance(withheld, list) and MUNICIPAL_STOP_WITHHELD in withheld
    )
    if stop_listed == published:
        errors.append(
            f"manifest.json: municipal_published is {published} but withheld "
            f"{'names' if stop_listed else 'does not name'} the municipal stop"
        )
    errors.extend(_hash_errors(directory, manifest, found, public))
    return errors


# Writing ----------------------------------------------------------------------------------


def _dump(document: Mapping[str, Any]) -> str:
    try:
        return json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    except ValueError as err:
        raise ExportError(f"a value cannot be written as JSON: {err}") from err


def _parquet_bytes(frame: pl.DataFrame) -> bytes:
    buffer = io.BytesIO()
    frame.write_parquet(buffer)
    return buffer.getvalue()


def _ward_documents(table: pl.DataFrame) -> dict[str, str]:
    return {
        WARD_JSON_PATTERN.format(ward_id=r["ward_id"]): _dump(
            {
                "title": f"{TITLE}: ward {r['ward_id']}",
                "disclaimer": DISCLAIMER,
                "reference_population_source": REFERENCE_SOURCE,
                "interval_note": INTERVAL_NOTE,
                "method_link": METHOD_LINK,
                "ward": r,
            }
        )
        for r in table.iter_rows(named=True)
    }


def _ward_digest(documents: Mapping[str, str]) -> str:
    lines = "".join(
        f"{path} {_sha256_bytes(text.encode('utf-8'))}\n"
        for path, text in sorted(documents.items())
    )
    return _sha256_bytes(lines.encode("utf-8"))


def _remove_strays(root: Path, keep: set[str]) -> None:
    """Delete files a past run left in `root` that this run does not write.

    Only in a folder named for this release, so a wrong `out_dir` (say `data/release`) can never
    sweep away the pilot release beside it.
    """
    if root.name != release_name():
        raise ExportError(f"the release folder must be named {release_name()}, not {root.name}")
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*"), reverse=True):
        relative = path.relative_to(root).as_posix()
        if path.is_file() and relative not in keep:
            path.unlink()
        elif path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def write_release(
    out_dir: Path | None = None,
    private_out: Path | None = None,
    processed_dir: Path | None = None,
    interim_dir: Path | None = None,
    today: datetime.date | None = None,
    commit: str | None = None,
    license_path: Path | None = None,
    with_private_geometry: bool = False,
) -> tuple[Path, Path]:
    """Build the files, check them, write them, check them again. Returns (public, private)."""
    out = release_dir() if out_dir is None else out_dir
    hidden = private_dir() if private_out is None else private_out
    if out.resolve() in (hidden.resolve(), *hidden.resolve().parents) or hidden.resolve() in (
        out.resolve(),
        *out.resolve().parents,
    ):
        raise ExportError("the private folder must not sit inside the public one, or around it")
    for folder in (out, hidden):
        if folder.name != release_name():
            raise ExportError(f"the release folders must be named {release_name()}: {folder}")
    inputs = Inputs.under(
        config.PROCESSED_DIR if processed_dir is None else processed_dir,
        config.INTERIM_DIR if interim_dir is None else interim_dir,
    )
    runs = check_runs(inputs)
    # A municipal stop withholds the municipal files only; the ward files are still released
    # (W17). Fails closed, as publication_stopped does: no stop list counts as a stop.
    municipal_published = not publication_stopped(runs.municipal)
    licence = config.REPO_ROOT / LICENSE_FILE if license_path is None else license_path
    if not licence.is_file():
        raise ExportError(f"missing {LICENSE_FILE}")
    sha = commit if commit is not None else git_commit(config.REPO_ROOT)

    estimates: pl.DataFrame = schemas.MODEL_PREDICTIONS.validate(
        pl.read_parquet(inputs.predictions)
    )
    if set(estimates["scheme"].to_list()) != {SCHEME}:
        raise ExportError(f"the predictions file holds another scheme than {SCHEME}")
    all_levels: pl.DataFrame = schemas.NATIONAL_INTERVALS.validate(
        pl.read_parquet(inputs.intervals)
    )
    intervals = all_levels.filter(pl.col("level") == LEVEL)
    if set(intervals["scheme"].to_list()) != {SCHEME}:
        raise ExportError(f"the intervals file holds another scheme than {SCHEME}")
    municipal: pl.DataFrame = schemas.NATIONAL_MUNICIPAL_INTERVALS.validate(
        pl.read_parquet(inputs.municipal)
    )
    constrained: pl.DataFrame = schemas.NATIONAL_CONSTRAINED.validate(
        pl.read_parquet(inputs.constrained)
    )
    by_ward = estimates.select("ward_id", "predicted").sort("ward_id")
    scaled = constrained.select("ward_id", "predicted").sort("ward_id")
    if not by_ward.equals(scaled):
        raise ExportError("the constrained variant was made from other estimates than are stored")
    types: pl.DataFrame = schemas.SETTLEMENT_TYPES.validate(pl.read_parquet(inputs.types))
    # Geometry never leaves the file: only attribute columns are read.
    wards = pl.read_parquet(
        inputs.wards,
        columns=["ward_id", "boundary_year", "ward_no", "muni_code", "district_code", "province"],
    )
    municipalities = pl.read_parquet(inputs.municipalities, columns=["muni_code", "muni_name"])
    population = pl.read_parquet(
        inputs.population, columns=["ward_id", "boundary_year", "population"]
    )
    table = ward_table(estimates, intervals, population, wards, municipalities, types)
    municipal_frame = (
        municipal_table(municipal, municipalities, ward_sums(table, estimates, population))
        if municipal_published
        else None
    )

    # Public files, in memory, so the manifest can be checked before anything is written.
    public_bytes = {
        CSV_FILE: table.write_csv().encode("utf-8"),
        PARQUET_FILE: _parquet_bytes(table),
        "schema.json": _dump(build_schema()).encode("utf-8"),
        LICENSE_FILE: licence.read_bytes(),
    }
    if municipal_frame is not None:
        public_bytes[MUNICIPAL_CSV_FILE] = municipal_frame.write_csv().encode("utf-8")
        public_bytes[MUNICIPAL_PARQUET_FILE] = _parquet_bytes(municipal_frame)
    ward_documents = _ward_documents(table)
    manifest = {
        "title": f"{TITLE}: manifest",
        "release_version": RELEASE_VERSION,
        "written": (today or datetime.date.today()).isoformat(),
        "git_commit": sha,
        "disclaimer": DISCLAIMER,
        "files": {name: _sha256_bytes(data) for name, data in sorted(public_bytes.items())},
        "municipal_published": municipal_published,
        "ward_json": {
            "pattern": WARD_JSON_PATTERN,
            "files": len(ward_documents),
            "sha256": _ward_digest(ward_documents),
        },
        "inputs": {
            p.name: _sha256(p) for p in sorted([*inputs.data_files(), *inputs.meta_files()])
        },
        "run_data": {key: runs.model[key] for key in DATA_HASH_KEYS},
        "runs": _runs_block(runs),
        "metrics": _overall_metrics(runs),
        "withheld": [*WITHHELD, *(() if municipal_published else (MUNICIPAL_STOP_WITHHELD,))],
    }
    schema = build_schema()
    errors = table_errors(table, schema["tables"][TABLE]["columns"], TABLE)
    if municipal_frame is not None:
        errors += table_errors(
            municipal_frame, schema["tables"][MUNICIPAL_TABLE]["columns"], MUNICIPAL_TABLE
        )
    errors += [
        f"{path} {e}"
        for path, text in list(ward_documents.items())[:50]
        for e in schema_errors(json.loads(text), schema["files"][WARD_JSON_PATTERN])
    ]
    errors += [
        f"manifest.json {e}" for e in schema_errors(manifest, schema["files"]["manifest.json"])
    ]
    if errors:
        raise ExportError("the files break their schema:\n" + "\n".join(errors[:10]))

    # Private files, in memory.
    private_files = {
        CONSTRAINED_PRIVATE_FILE: constrained_table(constrained, table).write_csv().encode(),
    }

    # Write the public folder, then drop anything an earlier run left that is not written now.
    out.mkdir(parents=True, exist_ok=True)
    for name, data in public_bytes.items():
        (out / name).write_bytes(data)
    (out / WARD_JSON_DIR).mkdir(parents=True, exist_ok=True)
    for path, text in ward_documents.items():
        (out / path).write_bytes(text.encode("utf-8"))
    (out / "manifest.json").write_bytes(_dump(manifest).encode("utf-8"))
    _remove_strays(out, {*public_files(municipal_published), *ward_documents})
    written = check_release(out)
    if written:
        raise ExportError("the written files break schema.json:\n" + "\n".join(written[:10]))

    # Write the private folder, with its own manifest.
    hidden.mkdir(parents=True, exist_ok=True)
    for name, data in private_files.items():
        (hidden / name).write_bytes(data)
    keep = {*private_files, "manifest.json"}
    if with_private_geometry:
        from wardpop.ingest.private_map import PrivateMapError, write_national_outlines

        try:
            write_national_outlines(
                inputs.wards, table["ward_id"].to_list(), hidden / GEOMETRY_PRIVATE_FILE
            )
        except PrivateMapError as err:
            raise ExportError(str(err)) from err
        keep.add(GEOMETRY_PRIVATE_FILE)
    private_manifest = {
        "title": f"{TITLE}: private files",
        "release_version": RELEASE_VERSION,
        "private_notice": PRIVATE_NOTICE,
        "git_commit": sha,
        "files": {name: _sha256(hidden / name) for name in sorted(keep - {"manifest.json"})},
        "withheld_under": {
            CONSTRAINED_PRIVATE_FILE: "W14, W2, M16",
            GEOMETRY_PRIVATE_FILE: "L10",
        },
    }
    (hidden / "manifest.json").write_bytes(_dump(private_manifest).encode("utf-8"))
    _remove_strays(hidden, keep)
    return out, hidden
