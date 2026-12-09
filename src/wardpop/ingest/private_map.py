"""Simplified ward outlines for the private map (task T5.4m, decisions L2, L4, P11).

MDB ward geometry is not ours to redistribute (decision L2). This file is the only place where
geometry leaves the stored ward table, and what it writes is for one person's laptop:
`data/release/pilot-<version>/private/wards_wc_simplified.geojson`. It is written only when
`wardpop export --pilot --with-private-map` is run, never by a plain export, and the public
release files and the manifest do not mention it.

GeoPandas is allowed here because this is part of the ingest package (hard rule 4).

Each outline is simplified in the Albers equal-area projection, so the tolerance is in metres
everywhere, and then returned to longitude and latitude. Neighbouring wards are simplified one
by one, so a thin gap or overlap can appear along a shared edge. That is fine for looking at a
map and is why the file is never a boundary product.
"""

import json
import math
from collections.abc import Collection
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandera.polars as pa
import polars as pl
import shapely

from wardpop import config, schemas

FILE_NAME = "wards_wc_simplified.geojson"
BOUNDARY_YEAR = 2020
TOLERANCE_M = 100.0  # metres, in the equal-area projection
PRECISION_DEG = 1e-5  # about one metre; keeps the file small
PRIVATE_NOTICE = (
    "PRIVATE: contains MDB ward geometry. Do not publish, share, deploy or post (decision L2)."
)
WESTERN_CAPE_BOUNDS = (17.5, -35.0, 25.0, -30.0)  # lon/lat box around the province


class PrivateMapError(ValueError):
    """The private map file cannot be written safely."""


WARD_GEOMETRY_FRAME = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([BOUNDARY_YEAR])),
        "area_km2": pa.Column(pl.Float64, pa.Check.gt(0)),
        "geometry": pa.Column(pl.Binary),
    },
    strict=True,
    unique=["ward_id"],
    name="private_map_wards",
)


def read_ward_geometry(wards_path: Path, ward_ids: Collection[str]) -> pl.DataFrame:
    """The 2020 ward rows for `ward_ids`, with geometry as WKB. Raises if any ward is missing."""
    wanted = sorted(set(ward_ids))
    frame = (
        pl.scan_parquet(wards_path)
        .filter(pl.col("ward_id").is_in(wanted) & (pl.col("boundary_year") == BOUNDARY_YEAR))
        .select("ward_id", "boundary_year", "area_km2", "geometry")
        .sort("ward_id")
        .collect()
    )
    validated: pl.DataFrame = WARD_GEOMETRY_FRAME.validate(frame)
    missing = sorted(set(wanted) - set(validated["ward_id"].to_list()))
    if missing:
        raise PrivateMapError(
            f"{len(missing)} pilot wards have no 2020 geometry, for example {missing[0]}"
        )
    return validated


def simplified_collection(wards: pl.DataFrame, tolerance_m: float = TOLERANCE_M) -> dict[str, Any]:
    """A GeoJSON FeatureCollection with one simplified polygon per ward.

    Properties are `ward_id` (a string), `boundary_year` (2020) and `area_km2` (measured on the
    full outline in the equal-area projection, not on the simplified one).
    """
    if not math.isfinite(tolerance_m) or tolerance_m <= 0:
        raise PrivateMapError(f"tolerance must be a positive number of metres, not {tolerance_m}")
    validated: pl.DataFrame = WARD_GEOMETRY_FRAME.validate(wards)
    series = gpd.GeoSeries(shapely.from_wkb(validated["geometry"].to_list()), crs=config.STORED_CRS)
    projected = series.to_crs(config.EQUAL_AREA_CRS)
    simple = projected.simplify(tolerance_m, preserve_topology=True)
    back = simple.to_crs(config.STORED_CRS)
    features: list[dict[str, Any]] = []
    for (ward_id, year, area), geometry in zip(
        validated.select("ward_id", "boundary_year", "area_km2").iter_rows(),
        back.array,
        strict=True,
    ):
        rounded = shapely.set_precision(geometry, PRECISION_DEG)
        if rounded.is_empty or rounded.geom_type not in ("Polygon", "MultiPolygon"):
            raise PrivateMapError(f"ward {ward_id} has no polygon left after simplifying")
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "ward_id": str(ward_id),
                    "boundary_year": int(year),
                    "area_km2": round(float(area), 4),
                },
                "geometry": json.loads(shapely.to_geojson(rounded)),
            }
        )
    return {
        "type": "FeatureCollection",
        "name": "private_ward_outlines_2020",
        "private_notice": PRIVATE_NOTICE,
        "tolerance_m": tolerance_m,
        "features": features,
    }


def _coordinates(value: Any) -> list[tuple[float, float]]:
    if isinstance(value, list) and value and isinstance(value[0], (int, float)):
        return [(float(value[0]), float(value[1]))]
    pairs: list[tuple[float, float]] = []
    for item in value:
        pairs.extend(_coordinates(item))
    return pairs


def check_collection(collection: dict[str, Any], ward_ids: Collection[str]) -> list[str]:
    """Faults in a collection from `simplified_collection`. An empty list means it is fine."""
    errors: list[str] = []
    features = collection.get("features", [])
    ids = [f["properties"]["ward_id"] for f in features]
    if sorted(ids) != sorted(set(ward_ids)):
        errors.append("the features are not exactly the pilot wards")
    west, south, east, north = WESTERN_CAPE_BOUNDS
    for feature in features:
        ward_id = feature["properties"]["ward_id"]
        if not isinstance(ward_id, str) or feature["properties"]["boundary_year"] != BOUNDARY_YEAR:
            errors.append(f"{ward_id}: ward_id is not a string or boundary_year is not 2020")
        for lon, lat in _coordinates(feature["geometry"]["coordinates"]):
            if not (west <= lon <= east and south <= lat <= north):
                errors.append(f"{ward_id}: a point lies outside the Western Cape box")
                break
    return errors


def write_private_map(
    wards_path: Path, ward_ids: Collection[str], out_dir: Path, tolerance_m: float = TOLERANCE_M
) -> Path:
    """Write `<out_dir>/private/wards_wc_simplified.geojson`. Refuses any other folder name."""
    private_dir = out_dir / "private"
    wards = read_ward_geometry(wards_path, ward_ids)
    collection = simplified_collection(wards, tolerance_m)
    errors = check_collection(collection, ward_ids)
    if errors:
        raise PrivateMapError("the private map file is not sound:\n" + "\n".join(errors[:10]))
    private_dir.mkdir(parents=True, exist_ok=True)
    target = private_dir / FILE_NAME
    target.write_text(json.dumps(collection, separators=(",", ":")) + "\n", encoding="utf-8")
    return target


RESIDUALS_NOTICE = (
    "PRIVATE: per-ward model errors for the localhost map. Do not publish, share or deploy."
)
RESIDUALS_FILE = "ward_residuals.json"
ERRORS_DIRNAME = "errors"  # `data/processed/errors/`, written by `wardpop evaluate` (T3.5)
RESIDUAL_SCHEME = "district_5fold"
RESIDUAL_DEFINITION = (
    "ln(model estimate) minus ln(Stats SA figure), national model, out-of-fold on the "
    "district-grouped folds (decision M25). Above 0 means the estimate is above Stats SA's "
    "figure. It does not show which figure is closer."
)


def read_residuals(errors_dir: Path, ward_ids: Collection[str], scheme: str) -> pl.DataFrame:
    """Per-ward log errors for `ward_ids` from `errors_dir/residuals_<scheme>.parquet`.

    Raises if the file is missing or any ward has no log error. No geometry is read.
    """
    path = errors_dir / f"residuals_{scheme}.parquet"
    if not path.is_file():
        raise PrivateMapError(f"missing {path.name}: run `uv run wardpop evaluate` first")
    wanted = sorted(set(ward_ids))
    frame = (
        pl.read_parquet(path, columns=["ward_id", "boundary_year", "log_error"])
        .filter(pl.col("ward_id").is_in(wanted) & (pl.col("boundary_year") == BOUNDARY_YEAR))
        .sort("ward_id")
    )
    missing = sorted(set(wanted) - set(frame["ward_id"].to_list()))
    if missing or frame["ward_id"].n_unique() != frame.height:
        raise PrivateMapError(
            f"{len(missing)} pilot wards have no log error in {path.name}"
            + (f", for example {missing[0]}" if missing else "")
        )
    if not all(math.isfinite(v) for v in frame["log_error"].to_list()):
        raise PrivateMapError(f"{path.name} holds a log error that is not a finite number")
    return frame


def write_private_residuals(
    errors_dir: Path,
    ward_ids: Collection[str],
    out_dir: Path,
    scheme: str = RESIDUAL_SCHEME,
) -> Path:
    """Write `<out_dir>/private/ward_residuals.json`: a log error per pilot ward, no geometry.

    It sits beside the map outlines, outside the manifest, and is written only with the map
    (decisions P11, M25). The map joins it to the outlines on `ward_code`.
    """
    frame = read_residuals(errors_dir, ward_ids, scheme)
    document = {
        "title": "Out-of-fold log errors of the national model, pilot wards (private)",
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
    private_dir = out_dir / "private"
    private_dir.mkdir(parents=True, exist_ok=True)
    target = private_dir / RESIDUALS_FILE
    target.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    return target


# National outlines for the private release folder (task T4.4, decisions L2, W12) -----------

SOUTH_AFRICA_BOUNDS = (16.0, -35.5, 33.5, -22.0)  # lon/lat box around the country


def write_national_outlines(
    wards_path: Path, ward_ids: Collection[str], target: Path, tolerance_m: float = TOLERANCE_M
) -> Path:
    """Write simplified outlines of every ward in `ward_ids` to `target`.

    Only `wardpop export --release --with-private-geometry` calls this, and `target` must be in
    a `release-private` folder, which is never published (L2, W12). The checks are those of the
    pilot file, with a box around South Africa in place of the Western Cape one.
    """
    if "release-private" not in target.parts:
        raise PrivateMapError("national outlines go to data/release-private/ only (decision L2)")
    wards = read_ward_geometry(wards_path, ward_ids)
    collection = simplified_collection(wards, tolerance_m)
    errors: list[str] = []
    if sorted(f["properties"]["ward_id"] for f in collection["features"]) != sorted(set(ward_ids)):
        errors.append("the features are not exactly the released wards")
    west, south, east, north = SOUTH_AFRICA_BOUNDS
    for feature in collection["features"]:
        ward_id = feature["properties"]["ward_id"]
        for lon, lat in _coordinates(feature["geometry"]["coordinates"]):
            if not (west <= lon <= east and south <= lat <= north):
                errors.append(f"{ward_id}: a point lies outside the South Africa box")
                break
    if errors:
        raise PrivateMapError("the outline file is not sound:\n" + "\n".join(errors[:10]))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps(collection, separators=(",", ":")) + "\n").encode("utf-8"))
    return target
