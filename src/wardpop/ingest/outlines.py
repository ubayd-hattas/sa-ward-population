"""Simplified ward outlines for the map, one static file per province (task G9, decisions W12, L2).

MDB ward geometry is not public (decision L2), so these files are written to a git-ignored
folder named `private-map` and read only by the private map build (`docs/private-map.md`). The
folder holds:

- `outlines/<PROVINCE>.geojson`: one file per province, one simplified polygon per ward.
- `outlines/index.json`: for each province its ward count, its bounding box and the size of its
  file (raw and gzipped), checked against a schema and a size budget.
- `ward_residuals.json`: the out-of-fold log error of every ward, with no geometry (M25, P18).

The wards come from the stored 2020 ward table (`data/interim/wards_2020.parquet`), which
`wardpop ingest` made from the MDB 2020 ward shapefile. Nothing under `data/raw` is read or
changed. GeoPandas is allowed here because this is part of the ingest package (hard rule 4).

Each outline is simplified on its own in the equal-area projection, so the tolerance is in
metres everywhere. Neighbours are therefore not simplified together, and a thin gap or overlap
can appear along a shared edge. The source wards fail GEOS's coverage check in every province,
so a shared-edge simplifier cannot be used. The files are for finding a ward, not for
measuring one.

Run it with `uv run python -m wardpop.ingest.outlines --help`.
"""

import argparse
import gzip
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import numpy.typing as npt
import pandera.errors
import pandera.polars as pa
import polars as pl
import shapely

from wardpop import config, schemas, wards
from wardpop.ingest.private_map import (
    RESIDUAL_DEFINITION,
    RESIDUAL_SCHEME,
    RESIDUALS_FILE,
    RESIDUALS_NOTICE,
    read_residuals,
)

FOLDER_NAME = "private-map"  # the output folder must have this name, so it is never public
OUTLINES_DIR = "outlines"
INDEX_FILE = "index.json"
SIZES_FILE = "outline-sizes.md"
BOUNDARY_YEAR = 2020
TOLERANCE_M = (
    250.0  # metres, in the equal-area projection. Chosen from the table in data-sources.md
)
PRECISION_DEG = 1e-4  # about 11 m: coordinates are rounded to this, which keeps the files small
SIZE_BUDGET_BYTES = 750_000  # no province file may be larger than this, before compression
SOUTH_AFRICA_BOUNDS = (16.0, -35.5, 33.5, -22.0)  # lon/lat box around the country
PRIVATE_NOTICE = (
    "PRIVATE: contains MDB ward geometry. Do not publish, share, deploy or post (decision L2)."
)


class OutlineError(ValueError):
    """The outline files cannot be written safely."""


SIZE_TABLE = pa.DataFrameSchema(
    {
        "province": pa.Column(pl.String, pa.Check.isin(list(schemas.PROVINCES))),
        "wards": pa.Column(pl.Int64, pa.Check.gt(0)),
        "raw_bytes": pa.Column(pl.Int64, pa.Check.in_range(1, SIZE_BUDGET_BYTES)),
        "gzip_bytes": pa.Column(pl.Int64, pa.Check.gt(0)),
        "median_area_change_pct": pa.Column(pl.Float64, pa.Check.ge(0)),
        "p95_area_change_pct": pa.Column(pl.Float64, pa.Check.ge(0)),
        "west": pa.Column(pl.Float64),
        "south": pa.Column(pl.Float64),
        "east": pa.Column(pl.Float64),
        "north": pa.Column(pl.Float64),
    },
    strict=True,
    ordered=True,
    unique=["province"],
    name="outline_sizes",
)


@dataclass(frozen=True)
class ProvinceOutlines:
    """One province's file text and its measurements."""

    province: str
    ward_ids: list[str]
    text: str
    area_change: npt.NDArray[np.float64]  # |area after - area before| / area before, per ward
    bounds: tuple[float, float, float, float]


def simplify_province(
    frame: pl.DataFrame,
    province: str,
    tolerance_m: float = TOLERANCE_M,
    precision_deg: float = PRECISION_DEG,
) -> ProvinceOutlines:
    """Simplified outlines of the wards of `province` in `frame`, as GeoJSON text.

    `frame` needs `ward_id`, `boundary_year`, `province`, `area_km2` and `geometry` (WKB). The
    area change of each ward is measured against its stored `area_km2`, on the outline as it is
    written (after simplifying and rounding).
    """
    if not math.isfinite(tolerance_m) or tolerance_m <= 0:
        raise OutlineError(f"tolerance must be a positive number of metres, not {tolerance_m}")
    if not math.isfinite(precision_deg) or precision_deg <= 0:
        raise OutlineError(f"precision must be a positive number of degrees, not {precision_deg}")
    rows = frame.filter(pl.col("province") == province).sort("ward_id")
    if rows.height == 0:
        raise OutlineError(f"no wards in province {province}")
    original = gpd.GeoSeries(shapely.from_wkb(rows["geometry"].to_list()), crs=config.STORED_CRS)
    simple = original.to_crs(config.EQUAL_AREA_CRS).simplify(tolerance_m, preserve_topology=True)
    back = simple.to_crs(config.STORED_CRS)
    geometries = [shapely.set_precision(g, precision_deg) for g in back.array]
    features: list[dict[str, Any]] = []
    ward_ids = rows["ward_id"].to_list()
    years = rows["boundary_year"].to_list()
    for ward_id, year, geometry in zip(ward_ids, years, geometries, strict=True):
        if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon"):
            raise OutlineError(f"ward {ward_id} has no polygon left after simplifying")
        features.append(
            {
                "type": "Feature",
                "properties": {"ward_id": str(ward_id), "boundary_year": int(year)},
                "geometry": json.loads(shapely.to_geojson(geometry)),
            }
        )
    written_area = (
        gpd.GeoSeries(geometries, crs=config.STORED_CRS).to_crs(config.EQUAL_AREA_CRS).area / 1e6
    )
    before = rows["area_km2"].to_numpy()
    change = np.abs(written_area.to_numpy() - before) / before
    collection = {
        "type": "FeatureCollection",
        "name": f"private_ward_outlines_2020_{province}",
        "private_notice": PRIVATE_NOTICE,
        "province": province,
        "tolerance_m": tolerance_m,
        "features": features,
    }
    west, south, east, north = (float(v) for v in shapely.total_bounds(geometries))
    return ProvinceOutlines(
        province=province,
        ward_ids=[str(i) for i in ward_ids],
        text=json.dumps(collection, separators=(",", ":")) + "\n",
        area_change=change,
        bounds=(round(west, 4), round(south, 4), round(east, 4), round(north, 4)),
    )


def size_table(parts: Sequence[ProvinceOutlines]) -> pl.DataFrame:
    """One row per province: ward count, bounds, file sizes and the area change of its wards."""
    rows = []
    for part in parts:
        data = part.text.encode("utf-8")
        west, south, east, north = part.bounds
        rows.append(
            {
                "province": part.province,
                "wards": len(part.ward_ids),
                "raw_bytes": len(data),
                "gzip_bytes": len(gzip.compress(data, compresslevel=9, mtime=0)),
                "median_area_change_pct": round(float(np.median(part.area_change)) * 100, 2),
                "p95_area_change_pct": round(float(np.percentile(part.area_change, 95)) * 100, 2),
                "west": west,
                "south": south,
                "east": east,
                "north": north,
            }
        )
    table: pl.DataFrame = SIZE_TABLE.validate(pl.DataFrame(rows))
    return table


def markdown_table(table: pl.DataFrame, tolerance_m: float) -> str:
    """The size table as markdown, for `docs/data-sources.md`. 1 KB is 1,000 bytes."""
    lines = [
        f"Simplification tolerance {tolerance_m:g} m, coordinates rounded to "
        f"{PRECISION_DEG:g} degrees.",
        "",
        "| Province | Wards | File (KB) | Gzipped (KB) | Median area change "
        "| 95th percentile area change |",
        "|---|---|---|---|---|---|",
    ]
    for row in table.iter_rows(named=True):
        lines.append(
            f"| {row['province']} | {row['wards']:,} | {row['raw_bytes'] / 1000:,.0f} "
            f"| {row['gzip_bytes'] / 1000:,.0f} | {row['median_area_change_pct']:.1f}% "
            f"| {row['p95_area_change_pct']:.1f}% |"
        )
    total_raw = int(table["raw_bytes"].sum())
    total_gzip = int(table["gzip_bytes"].sum())
    lines.append(
        f"| All nine | {int(table['wards'].sum()):,} | {total_raw / 1000:,.0f} "
        f"| {total_gzip / 1000:,.0f} | | |"
    )
    return "\n".join(lines) + "\n"


def check_wards(parts: Sequence[ProvinceOutlines], expected_ids: Sequence[str]) -> list[str]:
    """Faults between the written outlines and the ward ids they must cover. Empty means fine."""
    errors: list[str] = []
    seen = [ward_id for part in parts for ward_id in part.ward_ids]
    if len(seen) != len(set(seen)):
        errors.append("a ward appears in more than one province file")
    missing = sorted(set(expected_ids) - set(seen))
    extra = sorted(set(seen) - set(expected_ids))
    if missing:
        errors.append(f"{len(missing)} released wards have no outline, for example {missing[0]}")
    if extra:
        errors.append(f"{len(extra)} outlines are not released wards, for example {extra[0]}")
    west, south, east, north = SOUTH_AFRICA_BOUNDS
    for part in parts:
        p_west, p_south, p_east, p_north = part.bounds
        if p_west < west or p_south < south or p_east > east or p_north > north:
            errors.append(f"{part.province}: an outline lies outside the South Africa box")
    return errors


def residuals_document(
    errors_dir: Path, ward_ids: Sequence[str], scheme: str = RESIDUAL_SCHEME
) -> dict[str, Any]:
    """The out-of-fold log error of every ward in `ward_ids`. No geometry."""
    frame = read_residuals(errors_dir, ward_ids, scheme)
    return {
        "title": "Out-of-fold log errors of the national model, all wards (private)",
        "private_notice": RESIDUALS_NOTICE,
        "scheme": scheme,
        "definition": RESIDUAL_DEFINITION,
        "wards": [
            {
                "ward_code": str(ward_id),
                "boundary_year": int(year),
                "log_error": round(float(error), 6),
            }
            for ward_id, year, error in frame.iter_rows()
        ],
    }


def index_document(table: pl.DataFrame, tolerance_m: float) -> dict[str, Any]:
    """`outlines/index.json`: what the map needs to know before it fetches a province file."""
    return {
        "title": "Private ward outlines, 2020 wards, one file per province",
        "private_notice": PRIVATE_NOTICE,
        "boundary_year": BOUNDARY_YEAR,
        "tolerance_m": tolerance_m,
        "provinces": [
            {
                "province": row["province"],
                "file": f"{row['province']}.geojson",
                "wards": row["wards"],
                "bytes": row["raw_bytes"],
                "bounds": [row["west"], row["south"], row["east"], row["north"]],
            }
            for row in table.iter_rows(named=True)
        ],
    }


def write_outlines(
    out_dir: Path,
    interim_dir: Path,
    release_dir: Path,
    errors_dir: Path,
    tolerance_m: float = TOLERANCE_M,
    precision_deg: float = PRECISION_DEG,
) -> pl.DataFrame:
    """Write the province files, their index, the size table and the residuals to `out_dir`.

    `out_dir` must be named `private-map`. Returns the size table. Nothing is written unless
    every check passes: the ward ids match the released ward table, every file is within the
    size budget, and the residuals cover every ward.
    """
    if out_dir.name != FOLDER_NAME:
        raise OutlineError(f"the output folder must be named {FOLDER_NAME} (decision L2)")
    release_file = release_dir / "ward_estimates_2022.parquet"
    if not release_file.is_file():
        raise OutlineError(f"missing {release_file}: pass --release-dir")
    expected = pl.read_parquet(release_file, columns=["ward_id"])["ward_id"].to_list()
    frame = wards.read_wards(BOUNDARY_YEAR, interim_dir)
    parts = [
        simplify_province(frame, province, tolerance_m, precision_deg)
        for province in schemas.PROVINCES
    ]
    faults = check_wards(parts, expected)
    if faults:
        raise OutlineError("the outlines are not sound:\n" + "\n".join(faults[:10]))
    table = size_table(parts)  # refuses a file above the size budget
    residuals = residuals_document(errors_dir, expected)

    outlines = out_dir / OUTLINES_DIR
    outlines.mkdir(parents=True, exist_ok=True)
    for stale in outlines.glob("*.geojson"):
        stale.unlink()
    for part in parts:
        (outlines / f"{part.province}.geojson").write_bytes(part.text.encode("utf-8"))
    (outlines / INDEX_FILE).write_text(
        json.dumps(index_document(table, tolerance_m), separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    (out_dir / RESIDUALS_FILE).write_text(
        json.dumps(residuals, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    (out_dir / SIZES_FILE).write_text(markdown_table(table, tolerance_m), encoding="utf-8")
    return table


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m wardpop.ingest.outlines",
        description="Write simplified ward outlines, one file per province, for the private map. "
        "The output is MDB geometry: never commit, publish or deploy it (decision L2).",
    )
    parser.add_argument("--out", type=Path, default=config.DATA_DIR / FOLDER_NAME)
    parser.add_argument("--interim-dir", type=Path, default=config.INTERIM_DIR)
    parser.add_argument("--release-dir", type=Path, default=config.RELEASE_DIR)
    parser.add_argument("--errors-dir", type=Path, default=config.PROCESSED_DIR / "errors")
    parser.add_argument("--tolerance", type=float, default=TOLERANCE_M, help="metres")
    parser.add_argument("--precision", type=float, default=PRECISION_DEG, help="degrees")
    args = parser.parse_args(argv)
    try:
        table = write_outlines(
            args.out,
            args.interim_dir,
            args.release_dir,
            args.errors_dir,
            args.tolerance,
            args.precision,
        )
    except (OutlineError, ValueError, pandera.errors.SchemaError) as err:
        print(f"outlines stopped: {err}".encode("ascii", "replace").decode("ascii"))
        return 2
    print(markdown_table(table, args.tolerance))
    print(f"Wrote {args.out}. MDB geometry: never commit, publish or deploy it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
