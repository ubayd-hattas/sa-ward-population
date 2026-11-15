"""Read a stored ward geometry table for any later stage, without GeoPandas.

The files are GeoParquet: geometry is WKB in EPSG:4326 and the CRS is in the file metadata.
Polars recognises that metadata and reads the geometry as a `geoarrow.wkb` extension type;
this reader returns the plain WKB bytes so every stage sees the same, schema-checked shape.
Turn WKB into shapes with `shapely.from_wkb` where a stage needs them.
"""

from pathlib import Path

import polars as pl

from wardpop import config, schemas


def ward_table_path(year: int, interim_dir: Path | None = None) -> Path:
    return (config.INTERIM_DIR if interim_dir is None else interim_dir) / f"wards_{year}.parquet"


def read_wards(year: int, interim_dir: Path | None = None) -> pl.DataFrame:
    frame = pl.read_parquet(ward_table_path(year, interim_dir))
    if frame.schema["geometry"].is_extension():
        frame = frame.with_columns(frame["geometry"].ext.storage().alias("geometry"))
    validated: pl.DataFrame = schemas.wards_schema(year).validate(frame)
    return validated
