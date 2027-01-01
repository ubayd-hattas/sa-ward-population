"""Write the public files of the 2026-ward product (docs/notes/new-wards-files.md)."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandera.polars as pa
import polars as pl

from wardpop import schemas

VERSION = "0.1.0"
WARDS_CSV = "new_wards_2022.csv"
SOURCES_CSV = "new_wards_sources.csv"
WARD_ID = pa.Check.str_matches(schemas.WARD_ID_PATTERN)


def _count(nullable: bool = False) -> pa.Column:
    return pa.Column(pl.Int64, pa.Check.ge(0), nullable=nullable)


WARDS_SCHEMA = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, WARD_ID, unique=True),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([2026])),
        "ward_number": pa.Column(pl.Int64, pa.Check.in_range(1, 999)),
        "municipality_code": pa.Column(pl.String),
        "municipality_name": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "province_code": pa.Column(pl.String, pa.Check.isin(list(schemas.PROVINCES))),
        "carried_2022": _count(),
        "carried_low": _count(nullable=True),
        "carried_high": _count(nullable=True),
        "basis": pa.Column(pl.String, pa.Check.isin(["unchanged", "moved_whole", "split"])),
        "very_uncertain": pa.Column(pl.Boolean),
        "model_estimate": _count(nullable=True),
        "model_low": _count(nullable=True),
        "model_high": _count(nullable=True),
        "model_note": pa.Column(
            pl.String, pa.Check.isin(["not_run", "spans_folds", "withheld"]), nullable=True
        ),
    },
    strict=True,
    ordered=True,
    name="new_wards_2022",
)
SOURCES_SCHEMA = pa.DataFrameSchema(
    {
        "ward_id_2026": pa.Column(pl.String, WARD_ID),
        "ward_id_2020": pa.Column(pl.String, WARD_ID),
        "share_of_old_ward": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "people": _count(),
    },
    strict=True,
    ordered=True,
    unique=["ward_id_2026", "ward_id_2020"],
    name="new_wards_sources",
)


class ReleaseError(ValueError):
    """The files would break the contract."""


MODEL_COLUMNS = ("model_estimate", "model_low", "model_high", "model_note")


def ward_file(
    figures: pl.DataFrame, model: pl.DataFrame | None = None, note: str = "not_run"
) -> pl.DataFrame:
    """The public ward table. Ranges are rounded outward, so they are never narrower.

    `model` holds ward_id and the four model columns for every ward; without it they are empty,
    with `note` as the reason.
    """
    integer = pl.Int64
    empty = pl.lit(None, dtype=integer)
    if model is None:
        model = figures.select(
            "ward_id",
            *(empty.alias(c) for c in MODEL_COLUMNS[:3]),
            pl.lit(note).alias("model_note"),
        )
    if set(model["ward_id"]) != set(figures["ward_id"]) or model.height != figures.height:
        raise ReleaseError("the model table does not hold every ward once")
    shown = pl.col("carried").round() > 0  # a figure of 0 has no range
    table = (
        figures.join(model, on="ward_id", validate="1:1")
        .select(
            "ward_id",
            "boundary_year",
            pl.col("ward_id").str.slice(5).cast(integer).alias("ward_number"),
            pl.col("muni_code").alias("municipality_code"),
            "municipality_name",
            pl.col("province").alias("province_code"),
            pl.col("carried").round().cast(integer).alias("carried_2022"),
            pl.when(shown).then(pl.col("carried_low").floor()).cast(integer).alias("carried_low"),
            pl.when(shown).then(pl.col("carried_high").ceil()).cast(integer).alias("carried_high"),
            "basis",
            "very_uncertain",
            *MODEL_COLUMNS,
        )
        .sort("ward_id")
    )
    checked: pl.DataFrame = WARDS_SCHEMA.validate(table)
    ranged = pl.col("carried_low").is_not_null()
    wrong = checked.filter(
        (ranged != pl.col("carried_high").is_not_null())
        | (ranged & (pl.col("basis") != "split"))
        | (~ranged & (pl.col("basis") == "split") & (pl.col("carried_2022") > 0))
        | (ranged & (pl.col("carried_2022") == 0))
        | (ranged & (pl.col("carried_low") > pl.col("carried_2022")))
        | (ranged & (pl.col("carried_high") < pl.col("carried_2022")))
    )
    if wrong.height:
        raise ReleaseError(
            f"{wrong.height} wards break the range rules, e.g. {wrong['ward_id'][0]}"
        )
    given = [pl.col(c).is_not_null() for c in MODEL_COLUMNS[:3]]
    broken = checked.filter(
        (pl.any_horizontal(given) != pl.all_horizontal(given))
        | (pl.col("model_note").is_null() != given[0])
        | (pl.col("model_low") > pl.col("model_estimate"))
        | (pl.col("model_high") < pl.col("model_estimate"))
    )
    if broken.height:
        raise ReleaseError(
            f"{broken.height} wards break the model rules, e.g. {broken['ward_id'][0]}"
        )
    return checked


def sources_file(weights: pl.DataFrame, population: pl.DataFrame) -> pl.DataFrame:
    table = (
        weights.join(
            population.select(pl.col("ward_id").alias("ward_id_2020"), "population"),
            on="ward_id_2020",
        )
        .select(
            "ward_id_2026",
            "ward_id_2020",
            pl.col("weight").round(4).alias("share_of_old_ward"),
            (pl.col("weight") * pl.col("population")).round().cast(pl.Int64).alias("people"),
        )
        .filter(pl.col("people") > 0)
        .sort("ward_id_2026", "ward_id_2020")
    )
    checked: pl.DataFrame = SOURCES_SCHEMA.validate(table)
    return checked


def remove_release(release_dir: Path) -> None:
    folder = release_dir / f"new-wards-v{VERSION}"
    for name in (WARDS_CSV, SOURCES_CSV, "manifest.json"):
        (folder / name).unlink(missing_ok=True)


def write_release(
    figures: pl.DataFrame,
    weights: pl.DataFrame,
    population: pl.DataFrame,
    weak_provinces: dict[str, float],
    release_dir: Path,
    model: pl.DataFrame | None = None,
    note: str = "not_run",
) -> Path:
    folder = release_dir / f"new-wards-v{VERSION}"
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    tables = {
        WARDS_CSV: ward_file(figures, model, note),
        SOURCES_CSV: sources_file(weights, population),
    }
    for name, table in tables.items():
        data = table.write_csv().encode()
        (folder / name).write_bytes(data)
        files[name] = {"rows": table.height, "sha256": hashlib.sha256(data).hexdigest()}
    manifest = {
        "version": VERSION,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "rows": tables[WARDS_CSV].height,
        "files": files,
        "weak_provinces": sorted(weak_provinces),
        "weak_province_coverage": {p: round(c, 3) for p, c in sorted(weak_provinces.items())},
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return folder
