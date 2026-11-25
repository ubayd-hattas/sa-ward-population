"""Building-level features per ward from the Open Buildings 2.5D Temporal layer.

One export task per district (or metro) of a province, each a single `reduceRegions` pass, then
one CSV per province in `data/interim/ee/`. No polygons or rasters leave Earth Engine: each
exported row carries only its ward's centroid point, because table exports to an asset refuse
features with no geometry, and the local CSV keeps no geometry at all.

How the numbers are made (the image itself is built in `wardpop.ee.client`):

- The tiles of the year are mosaicked in one UTM projection, the zone of the batch's centre.
- The image is evaluated at `scale_m`, so Earth Engine reads the layer's stored coarser levels
  (averages of the 0.5 m pixels). Count, volume and presence area are averages times pixel area
  and should not depend on the scale; built area and built volume threshold the averaged
  presence, so they are 8 m quantities. See `building_image`.
- Version 3 (decision F4) added `building_volume_built_m3` and `presence_area_m2` and redefined
  `height_mean_m` as built volume over built area (F5). The band list is frozen from version 3:
  a band added after the national run would cost a second national run.
- Reading every 0.5 m pixel instead cost 13.6 EECU-hours for Cape Town alone (measured on the
  first run), about 720 EECU-hours for the Western Cape: far beyond the monthly budget.

Every reduction states `crs` and `scale`. The presence threshold 0.5 was chosen in T1.3 (F1).
"""

import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Protocol

import pandera.errors
import polars as pl
import shapely

from wardpop import config, schemas
from wardpop.ee.budget import check_budget
from wardpop.ee.tasks import ExportOutcome, TaskClient, run_export, short_hash
from wardpop.ee.upload import WardChunk

COVERAGE_TOLERANCE = 0.02  # valid-pixel area may differ from ward area by 2% (edge pixels)
OUTPUT_FOLDER = f"{config.EE_ASSET_FOLDER}/buildings"
# The Western Cape run measured 0.14 to 0.18 EECU-seconds per km2 at 8 m (docs/ee-setup.md).
EECU_PER_KM2_GUESS = 0.2
# Bump whenever `building_image`, the reducer or the exported properties change, so a
# rerun cannot pick up a result made by older code.
# 2: coarser stored levels, threshold-free volume. 3: adds built volume and presence area.
METHOD_VERSION = "3"
SUM_COLUMNS = (
    "building_count",
    "built_area_m2",
    "building_volume_m3",
    "building_volume_built_m3",
    "presence_area_m2",
    "valid_area_m2",
)
# Built volume sums the same heights as unmasked volume over a subset of the pixels, so it can
# exceed it only by rounding in the sum.
SUBSET_SLACK = 1e-9
ROW_COLUMNS = ("ward_id", *SUM_COLUMNS, "height_p90_m")


class ExtractError(Exception):
    """An extract result is incomplete or inconsistent."""


@dataclass(frozen=True)
class BuildingParams:
    year: int = 2022
    presence_threshold: float = 0.5  # decided in T1.3 (F1)
    scale_m: float = 8.0  # 0.31 EECU-s per km2 measured; 4 m cost 0.90 (see docs/ee-setup.md)

    def key(self) -> str:
        return f"{self.year}_t{self.presence_threshold:g}_s{self.scale_m:g}"


@dataclass(frozen=True)
class Batch:
    province: str
    district: str
    ward_ids: tuple[str, ...]
    crs: str
    params: BuildingParams
    source_assets: tuple[str, ...]

    @property
    def digest(self) -> str:
        return short_hash(
            METHOD_VERSION,
            config.BUILDINGS_TEMPORAL_ID,
            self.params.key(),
            self.crs,
            *self.ward_ids,
            *self.source_assets,
        )

    @property
    def output(self) -> str:
        return f"{OUTPUT_FOLDER}/{self.params.year}_{self.province}_{self.district}_{self.digest}"

    @property
    def description(self) -> str:
        return f"wardpop_buildings_{self.params.year}_{self.province}_{self.district}_{self.digest}"


class BuildingsClient(TaskClient, Protocol):
    def ensure_folder(self, relative: str) -> None: ...

    def start_building_export(self, batch: Batch) -> str:
        """Start the reduction export for one batch. Returns the task ID."""

    def read_table(self, relative: str) -> list[dict[str, object]]:
        """Every feature's properties of a geometry-free table asset."""


def utm_crs(lon: float, lat: float) -> str:
    """The WGS 84 UTM zone holding a point, as an EPSG code."""
    zone = math.floor((lon + 180) / 6) + 1
    return f"EPSG:{32700 + zone if lat < 0 else 32600 + zone}"


def plan_batches(
    wards: pl.DataFrame, province: str, chunks: list[WardChunk], params: BuildingParams
) -> list[Batch]:
    """One batch per district (metros are their own district) of the province."""
    subset = wards.filter(pl.col("province") == province)
    sources = tuple(c.asset for c in chunks)
    batches = []
    for district in sorted(subset["district_code"].unique()):
        rows = subset.filter(pl.col("district_code") == district).sort("ward_id")
        geoms = shapely.from_wkb(rows["geometry"].to_numpy())
        minx, miny, maxx, maxy = shapely.total_bounds(geoms)
        crs = utm_crs((minx + maxx) / 2, (miny + maxy) / 2)
        batches.append(Batch(province, district, tuple(rows["ward_id"]), crs, params, sources))
    return batches


def assemble(
    rows: list[dict[str, object]],
    wards: pl.DataFrame,
    province: str,
    params: BuildingParams,
    ward_ids: list[str] | None = None,
) -> pl.DataFrame:
    """Turn exported rows into the province table and check it before anything is written.

    `ward_ids` limits the expected wards to a pilot subset of the province.
    """
    if not rows:
        raise ExtractError(f"{province}: no rows came back")
    # An explicit schema: inferring from the first rows could truncate floats to integers.
    frame = pl.DataFrame(
        [{c: row.get(c) for c in ROW_COLUMNS} for row in rows],
        schema={"ward_id": pl.String, **{c: pl.Float64 for c in ROW_COLUMNS[1:]}},
    ).select(
        pl.col("ward_id").cast(pl.String),
        *(pl.col(c).cast(pl.Float64) for c in SUM_COLUMNS),
        pl.col("height_p90_m").cast(pl.Float64),
    )
    expected = wards.filter(pl.col("province") == province)
    if ward_ids is not None:
        expected = expected.filter(pl.col("ward_id").is_in(list(ward_ids)))
    expected = expected.select("ward_id", "area_km2")
    missing = set(expected["ward_id"]) - set(frame["ward_id"])
    extra = set(frame["ward_id"]) - set(expected["ward_id"])
    if missing or extra or frame["ward_id"].n_unique() != frame.height:
        raise ExtractError(
            f"{province}: ward codes differ from the ward table "
            f"(missing {sorted(missing)[:5]}, unexpected {sorted(extra)[:5]}, or duplicated)"
        )
    nulls = [c for c in SUM_COLUMNS if frame[c].null_count()]
    if nulls:
        raise ExtractError(f"{province}: empty values in {nulls}; no data must not become zero")

    over = frame.filter(
        pl.col("building_volume_built_m3")
        > pl.col("building_volume_m3") * (1 + SUBSET_SLACK) + SUBSET_SLACK
    )
    if over.height:
        raise ExtractError(
            f"{province}: built volume exceeds unmasked volume in {over.height} wards, for "
            f"example {over['ward_id'].to_list()[:5]}; the bands are mixed up"
        )

    joined = frame.join(expected, on="ward_id", how="inner", validate="1:1").with_columns(
        (pl.col("valid_area_m2") / (pl.col("area_km2") * 1e6)).alias("coverage")
    )
    off = joined.filter((pl.col("coverage") - 1).abs() > COVERAGE_TOLERANCE)
    if off.height:
        raise ExtractError(
            f"{province}: {off.height} wards where the layer covers less or more than their "
            f"area, for example {off['ward_id'].to_list()[:5]}"
        )

    table = joined.sort("ward_id").select(
        "ward_id",
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        pl.lit(params.year, dtype=pl.Int16).alias("imagery_year"),
        *SUM_COLUMNS,
        pl.when(pl.col("built_area_m2") > 0)
        .then(pl.col("building_volume_built_m3") / pl.col("built_area_m2"))
        .otherwise(None)
        .alias("height_mean_m"),
        pl.when(pl.col("built_area_m2") > 0)
        .then(pl.col("height_p90_m"))
        .otherwise(None)
        .alias("height_p90_m"),
        "coverage",
    )
    try:
        validated: pl.DataFrame = schemas.BUILDINGS.validate(table)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise ExtractError(f"{province}: buildings table failed its schema: {err}") from err
    return validated


class HasWards(Protocol):
    @property
    def ward_ids(self) -> tuple[str, ...]: ...


def eecu_projection(
    batches: Sequence[HasWards],
    outcomes: list[ExportOutcome],
    wards: pl.DataFrame,
    what: str = "feature group",
) -> list[str]:
    """EECU of the batches that ran now, per km2, and scaled to every ward in the table.

    Cost follows the area read rather than the number of buildings, so the projection scales
    by ward area. It is a rough guide for the monthly budget, not a quote.
    """
    ran = [(b, o) for b, o in zip(batches, outcomes, strict=True) if o.eecu_seconds is not None]
    if not ran:
        return ["EECU: nothing ran in this call (all outputs already existed)."]
    ids = [w for b, _ in ran for w in b.ward_ids]
    area = float(wards.filter(pl.col("ward_id").is_in(ids))["area_km2"].sum())
    seconds = sum(o.eecu_seconds or 0.0 for _, o in ran)
    national = seconds / area * float(wards["area_km2"].sum())
    return [
        f"EECU: {seconds:,.0f} s ({seconds / 3600:.2f} h) for {area:,.0f} km2 "
        f"({seconds / area:.4f} s per km2)",
        f"Projected for all {wards.height:,} wards at this rate: {national / 3600:.1f} EECU-hours "
        f"for this {what}",
    ]


def eecu_projection_lines(outcomes: list[ExportOutcome], area_km2: float) -> list[str]:
    """EECU of the tasks that ran now, per km2 of `area_km2`, for any batch of exports."""
    ran = [o for o in outcomes if o.eecu_seconds is not None]
    if not ran:
        return ["EECU: nothing ran in this call (all outputs already existed)."]
    seconds = sum(o.eecu_seconds or 0.0 for o in ran)
    return [
        f"EECU: {seconds:,.0f} s ({seconds / 3600:.2f} h) for {area_km2:,.0f} km2 "
        f"({seconds / area_km2:.3f} s per km2) over {len(ran)} task(s)"
    ]


# The scale every stored extract uses. A run at another scale (the F9 16 m check) gets the scale
# in its file name, so it can never overwrite the stored file.
STANDARD_SCALE_M = 8.0


def output_paths(province: str, params: BuildingParams, out_dir: Path) -> tuple[Path, Path]:
    stem = f"buildings_{params.year}_{province}"
    if params.scale_m != STANDARD_SCALE_M:
        stem += f"_s{params.scale_m:g}"
    return out_dir / f"{stem}.csv", out_dir / f"{stem}.meta.json"


def extract_province(
    client: BuildingsClient,
    wards: pl.DataFrame,
    province: str,
    chunks: list[WardChunk],
    params: BuildingParams,
    out_dir: Path,
    log_path: Path,
    districts: list[str] | None = None,
    echo: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> Path | None:
    """Run (or skip) every batch, then write the CSV when the whole province is done."""
    batches = plan_batches(wards, province, chunks, params)
    if districts:
        unknown = set(districts) - {b.district for b in batches}
        if unknown:
            raise ExtractError(f"{province}: no districts {sorted(unknown)}")
        batches = [b for b in batches if b.district in districts]
    ids = [w for b in batches for w in b.ward_ids]
    km2 = float(wards.filter(pl.col("ward_id").is_in(ids))["area_km2"].sum())
    used = check_budget(log_path, km2 * EECU_PER_KM2_GUESS / 3600)
    echo(f"{province}: {km2:,.0f} km2 to extract; month so far {used:.1f} EECU-hours")
    client.ensure_folder(config.EE_ASSET_FOLDER)
    client.ensure_folder(OUTPUT_FOLDER)
    outcomes: list[ExportOutcome] = []
    for batch in batches:
        echo(
            f"{batch.district}: {len(batch.ward_ids)} wards, {batch.crs}, "
            f"scale {params.scale_m:g} m"
        )
        outcomes.append(
            run_export(
                client,
                batch.description,
                batch.output,
                partial(client.start_building_export, batch),
                log_path,
                sleep=sleep,
                echo=echo,
            )
        )
    for line in eecu_projection(batches, outcomes, wards):
        echo(line)
    rows = [row for batch in batches for row in client.read_table(batch.output)]
    if districts:
        selected = [w for b in batches for w in b.ward_ids]
        pilot = assemble(rows, wards, province, params, ward_ids=selected)
        echo(f"Pilot rows pass every check ({pilot.height} wards). No province CSV written.")
        return None
    table = assemble(rows, wards, province, params)
    csv_path, meta_path = output_paths(province, params, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    table.write_csv(csv_path)
    meta = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": config.BUILDINGS_TEMPORAL_ID,
        "method_version": METHOD_VERSION,
        "params": asdict(params),
        "presence_threshold_status": "decided in T1.3 (decision F1)",
        "columns": list(table.columns),
        "batches": [
            {
                "district": b.district,
                "wards": len(b.ward_ids),
                "crs": b.crs,
                "output_asset": b.output,
                "state": o.state,
                "eecu_seconds": o.eecu_seconds,
            }
            for b, o in zip(batches, outcomes, strict=True)
        ],
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return csv_path
