"""Feature groups beyond the building extract (T1.4): one CSV per group per province.

Each group exports raw per-ward sums from Earth Engine, one task per district, all started
together under the monthly EECU guard. A pure `finalise` function turns the raw sums into the
features, which are checked (ward set, coverage, nulls only where a feature allows them, pandera
schema) before anything is written. Every feature has a unit and a one-line definition in the
registry below, and the CSV holds `ward_id`, `boundary_year` and the features only.

The Earth Engine side of each group lives in its own module (`lights`, `landcover`, `ghsl`,
`terrain`, `polygons`, `context`); this module only plans, runs and checks.
"""

import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Protocol

import pandera.errors
import pandera.polars as pa
import polars as pl
import shapely

from wardpop import config, schemas
from wardpop.ee.budget import check_budget
from wardpop.ee.buildings import eecu_projection, utm_crs
from wardpop.ee.tasks import ExportSpec, TaskClient, run_exports, short_hash
from wardpop.ee.upload import WardChunk

OUTPUT_FOLDER = f"{config.EE_ASSET_FOLDER}/groups"
COVERAGE_MIN = 0.98
COVERAGE_MAX = 1.02  # valid area may pass ward area slightly (edge pixels)
BOUNDARY_YEAR = 2020  # the uploaded ward assets are the 2020 wards
SHARE_SLACK = 1e-9  # floating-point room on the 0 to 1 range of shares


class GroupError(Exception):
    """A group's results are incomplete or inconsistent."""


@dataclass(frozen=True)
class Feature:
    name: str
    unit: str
    definition: str
    nullable: bool = False  # True only where the definition says when it is empty


@dataclass(frozen=True)
class Group:
    key: str
    version: str  # bump whenever the Earth Engine side or the raw columns change
    source: str
    year: int
    scale_m: float
    raw_columns: tuple[str, ...]  # what Earth Engine exports per ward, besides ward_id
    nullable_raw: tuple[str, ...]  # raw columns that may come back empty
    features: tuple[Feature, ...]
    finalise: Callable[[pl.DataFrame], pl.DataFrame] = field(compare=False, repr=False)
    eecu_per_km2_guess: float = 0.05  # used only to project cost before the first batch
    coverage_column: str | None = "valid_area_m2"
    # Constants the Earth Engine side depends on (thresholds, bins, bands). Recorded in meta;
    # a test pins them to `version`, so changing one without a version bump fails.
    settings: tuple[tuple[str, object], ...] = ()

    def key_hash(self) -> str:
        return short_hash(self.key, self.version, self.source, str(self.year), f"{self.scale_m:g}")


@dataclass(frozen=True)
class GroupBatch:
    group: Group
    province: str
    district: str
    ward_ids: tuple[str, ...]
    crs: str
    source_assets: tuple[str, ...]
    points: tuple[tuple[float, float], ...]  # a point inside each ward, same order as ward_ids

    @property
    def digest(self) -> str:
        return short_hash(self.group.key_hash(), self.crs, *self.ward_ids, *self.source_assets)

    @property
    def output(self) -> str:
        return f"{OUTPUT_FOLDER}/{self.group.key}_{self.province}_{self.district}_{self.digest}"

    @property
    def description(self) -> str:
        return f"wardpop_{self.group.key}_{self.province}_{self.district}_{self.digest}"


class GroupsClient(TaskClient, Protocol):
    def ensure_folder(self, relative: str) -> None: ...

    def start_group_export(self, batch: GroupBatch) -> str: ...

    def read_table(self, relative: str) -> list[dict[str, object]]: ...


def plan_group(
    group: Group, wards: pl.DataFrame, province: str, chunks: list[WardChunk]
) -> list[GroupBatch]:
    subset = wards.filter(pl.col("province") == province)
    sources = tuple(c.asset for c in chunks)
    batches = []
    for district in sorted(subset["district_code"].unique()):
        rows = subset.filter(pl.col("district_code") == district).sort("ward_id")
        geoms = shapely.from_wkb(rows["geometry"].to_numpy())
        minx, miny, maxx, maxy = shapely.total_bounds(geoms)
        inside = shapely.point_on_surface(geoms)
        points = tuple(
            (float(x), float(y))
            for x, y in zip(shapely.get_x(inside), shapely.get_y(inside), strict=True)
        )
        batches.append(
            GroupBatch(
                group,
                province,
                district,
                tuple(rows["ward_id"]),
                utm_crs((minx + maxx) / 2, (miny + maxy) / 2),
                sources,
                points,
            )
        )
    return batches


def _feature_column(feature: Feature) -> pa.Column:
    checks = [pa.Check(lambda s: s.lazyframe.select(pl.col(s.key).is_finite()))]
    if feature.unit.startswith("share"):
        checks.append(pa.Check.in_range(-SHARE_SLACK, 1.0 + SHARE_SLACK))
    return pa.Column(pl.Float64, checks, nullable=feature.nullable)


def feature_schema(name: str, features: Sequence[Feature]) -> pa.DataFrameSchema:
    """`ward_id`, `boundary_year`, then the features: finite, shares within 0 to 1."""
    return pa.DataFrameSchema(
        {
            "ward_id": pa.Column(
                pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN), unique=True
            ),
            "boundary_year": pa.Column(pl.Int16, pa.Check.isin([BOUNDARY_YEAR])),
            **{f.name: _feature_column(f) for f in features},
        },
        strict=True,
        ordered=True,
        name=name,
    )


def with_boundary_year(table: pl.DataFrame) -> pl.DataFrame:
    """Put `boundary_year` right after `ward_id`, so the ward vintage travels with the rows."""
    year = pl.lit(BOUNDARY_YEAR, dtype=pl.Int16).alias("boundary_year")
    return table.select("ward_id", year, pl.exclude("ward_id"))


def assemble_group(
    group: Group,
    rows: list[dict[str, object]],
    wards: pl.DataFrame,
    province: str,
    ward_ids: list[str] | None = None,
) -> pl.DataFrame:
    """Raw rows to the group's feature table, checked."""
    columns = ("ward_id", *group.raw_columns)
    raw = pl.DataFrame(
        [{c: r.get(c) for c in columns} for r in rows],
        schema={"ward_id": pl.String, **{c: pl.Float64 for c in group.raw_columns}},
    )
    expected = wards.filter(pl.col("province") == province)
    if ward_ids is not None:
        expected = expected.filter(pl.col("ward_id").is_in(ward_ids))
    if set(raw["ward_id"]) != set(expected["ward_id"]) or raw["ward_id"].n_unique() != raw.height:
        raise GroupError(f"{group.key} {province}: ward codes differ from the ward table")
    bad_nulls = [
        c for c in group.raw_columns if c not in group.nullable_raw and raw[c].null_count()
    ]
    if bad_nulls:
        raise GroupError(f"{group.key} {province}: empty values in {bad_nulls}")
    if group.coverage_column is not None:
        cover = raw.join(expected.select("ward_id", "area_km2"), on="ward_id").with_columns(
            (pl.col(group.coverage_column) / (pl.col("area_km2") * 1e6)).alias("_cover")
        )
        off = cover.filter(~pl.col("_cover").is_between(COVERAGE_MIN, COVERAGE_MAX))
        if off.height:
            raise GroupError(
                f"{group.key} {province}: {off.height} wards outside {COVERAGE_MIN:.0%} to "
                f"{COVERAGE_MAX:.0%} coverage, e.g. {off['ward_id'].to_list()[:5]}"
            )
    table = with_boundary_year(group.finalise(raw.sort("ward_id")))
    try:
        validated: pl.DataFrame = feature_schema(group.key, group.features).validate(table)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise GroupError(f"{group.key} {province} failed its schema: {err}") from err
    return validated


def extract_group(
    client: GroupsClient,
    group: Group,
    wards: pl.DataFrame,
    province: str,
    chunks: list[WardChunk],
    out_dir: Path,
    log_path: Path,
    districts: list[str] | None = None,
    echo: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> Path | None:
    batches = plan_group(group, wards, province, chunks)
    if districts:
        batches = [b for b in batches if b.district in districts]
        if not batches:
            raise GroupError(f"{group.key} {province}: no districts {districts}")
    ids = [w for b in batches for w in b.ward_ids]
    km2 = float(wards.filter(pl.col("ward_id").is_in(ids))["area_km2"].sum())
    used = check_budget(log_path, km2 * group.eecu_per_km2_guess / 3600)
    echo(f"{group.key}: {len(batches)} batches, {km2:,.0f} km2; month so far {used:.1f} EECU-h")
    client.ensure_folder(config.EE_ASSET_FOLDER)
    client.ensure_folder(OUTPUT_FOLDER)
    specs = [
        ExportSpec(b.description, b.output, partial(client.start_group_export, b)) for b in batches
    ]
    outcomes = run_exports(client, specs, log_path, sleep=sleep, echo=echo)
    for line in eecu_projection(batches, outcomes, wards):
        echo(f"{group.key}: {line}")
    rows = [r for b in batches for r in client.read_table(b.output)]
    table = assemble_group(group, rows, wards, province, ward_ids=ids if districts else None)
    if districts:
        echo(f"{group.key}: pilot rows pass every check ({table.height} wards); no CSV written")
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{group.key}_{province}.csv"
    table.write_csv(path)
    meta = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "group": {k: v for k, v in asdict(group).items() if k != "finalise"},
        "batches": [
            {
                "district": b.district,
                "crs": b.crs,
                "output_asset": b.output,
                "state": o.state,
                "eecu_seconds": o.eecu_seconds,
            }
            for b, o in zip(batches, outcomes, strict=True)
        ],
    }
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return path


def share(part: str, whole: str) -> pl.Expr:
    """part / whole, empty when whole is 0."""
    return pl.when(pl.col(whole) > 0).then(pl.col(part) / pl.col(whole)).otherwise(None)


def finite_or_none(x: float) -> float | None:
    return x if math.isfinite(x) else None
