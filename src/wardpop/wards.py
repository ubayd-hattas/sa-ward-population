"""Read a stored ward geometry table for any later stage, without GeoPandas.

The files are GeoParquet: geometry is WKB in EPSG:4326 and the CRS is in the file metadata.
Polars recognises that metadata and reads the geometry as a `geoarrow.wkb` extension type;
this reader returns the plain WKB bytes so every stage sees the same, schema-checked shape.
Turn WKB into shapes with `shapely.from_wkb` where a stage needs them.
"""

import json
from pathlib import Path

import pandera.polars as pa
import polars as pl

from wardpop import config, schemas

GEOMETRY_COLUMNS = ("ward_id", "boundary_year", "geometry")


def ward_table_path(year: int, interim_dir: Path | None = None) -> Path:
    return (config.INTERIM_DIR if interim_dir is None else interim_dir) / f"wards_{year}.parquet"


def _plain_wkb(frame: pl.DataFrame, path: Path) -> pl.DataFrame:
    """The geometry as plain WKB bytes, after checking it is GeoParquet WKB in EPSG:4326."""
    dtype = frame.schema["geometry"]
    if not isinstance(dtype, pl.Extension) or dtype.ext_name() != "geoarrow.wkb":
        raise ValueError(f"{path}: geometry is {dtype}, expected GeoParquet WKB")
    crs = json.loads(dtype.ext_metadata() or "{}").get("crs", {}).get("id", {})
    if crs != {"authority": "EPSG", "code": 4326}:
        raise ValueError(f"{path}: geometry CRS is {crs or 'missing'}, expected EPSG:4326")
    return frame.with_columns(frame["geometry"].ext.storage().alias("geometry"))


def read_wards(year: int, interim_dir: Path | None = None) -> pl.DataFrame:
    path = ward_table_path(year, interim_dir)
    frame = _plain_wkb(pl.read_parquet(path), path)
    validated: pl.DataFrame = schemas.wards_schema(year).validate(frame)
    return validated


def read_ward_geometry(year: int, interim_dir: Path | None = None) -> pl.DataFrame:
    """Only `ward_id`, `boundary_year` and the WKB geometry, checked as in `read_wards`."""
    path = ward_table_path(year, interim_dir)
    frame = _plain_wkb(pl.read_parquet(path, columns=list(GEOMETRY_COLUMNS)), path)
    full = schemas.wards_schema(year)
    subset = pa.DataFrameSchema(
        {name: full.columns[name] for name in GEOMETRY_COLUMNS},
        strict=True,
        ordered=True,
        name=f"wards_{year}_geometry",
    )
    validated: pl.DataFrame = subset.validate(frame)
    return validated
