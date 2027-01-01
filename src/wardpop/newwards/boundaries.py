"""Read the 2026 ward boundaries with the same reader and checks as the other vintages.

They have their own manifest, so `wardpop all` (release v1.0.0) never sees them.
"""

import io
from pathlib import Path

import geopandas as gpd
import polars as pl

from wardpop import config
from wardpop.ingest.geometry import WardFileSpec, read_ward_boundaries, validate_wards
from wardpop.ingest.raw import IngestError, load_manifest, read_raw
from wardpop.ingest.report import IngestResult

NAMES = "municipality_names_2026.parquet"
MANIFEST: Path = config.DATA_DIR / "new-wards-manifest.json"
WARDS_2026 = WardFileSpec(
    "mdb_wards_2026_shapefile",
    "wards_2026",
    2026,
    "WardNo",
    "CAT_B",
    "DISTRICTCO",
    "Province",
    2026,
)


def read_2026(raw_dir: Path, manifest: Path = MANIFEST) -> tuple[IngestResult, gpd.GeoDataFrame]:
    result = IngestResult()
    raw = read_raw(load_manifest(manifest), raw_dir, WARDS_2026.logical_name)
    table = read_ward_boundaries(raw, WARDS_2026, result).table
    validate_wards(table, WARDS_2026)
    return result, table


def municipality_names(raw_dir: Path, manifest: Path = MANIFEST) -> pl.DataFrame:
    """muni_code and municipality_name as the Municipal Demarcation Board writes them."""
    raw = read_raw(load_manifest(manifest), raw_dir, WARDS_2026.logical_name)
    fields = gpd.read_file(
        io.BytesIO(raw.data), columns=["CAT_B", "MUNICNAME"], ignore_geometry=True, engine="pyogrio"
    )
    return unique_names(
        pl.DataFrame(
            {
                "muni_code": fields["CAT_B"].astype(str).tolist(),
                "municipality_name": fields["MUNICNAME"].astype(str).tolist(),
            }
        )
    )


def unique_names(names: pl.DataFrame) -> pl.DataFrame:
    trimmed = names.with_columns(pl.all().str.strip_chars()).unique().sort("muni_code")
    if trimmed["muni_code"].is_duplicated().any():
        raise IngestError("a 2026 municipality code has more than one name")
    if trimmed["municipality_name"].is_in(["", "None", "nan"]).any():
        raise IngestError("a 2026 municipality has no name")
    return trimmed


def write_2026(result: IngestResult, table: gpd.GeoDataFrame, interim: Path) -> Path:
    if not result.ok:
        raise IngestError("Refusing to write the 2026 wards: at least one check failed")
    path = interim / f"{WARDS_2026.table}.parquet"
    table.to_parquet(path, index=False)
    return path
