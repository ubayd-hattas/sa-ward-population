"""Paths and constants. One place, so no stage hard-codes a location."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from wardpop import __version__

VERSION: str = __version__

# src/wardpop/config.py -> repository root
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

DATA_DIR: Path = REPO_ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"  # downloaded by hand, never committed
RAW_MANIFEST: Path = DATA_DIR / "raw-manifest.json"  # committed: names, sources, SHA-256
INTERIM_DIR: Path = DATA_DIR / "interim"  # canonical tables, crosswalks, Earth Engine exports
PROCESSED_DIR: Path = DATA_DIR / "processed"  # feature table, folds, predictions
RELEASE_DIR: Path = DATA_DIR / "release" / f"v{VERSION}"

# Ward geometry is stored in longitude and latitude (WGS 84). Areas are measured in an
# Albers equal-area projection centred on South Africa: Albers keeps area exact everywhere,
# the standard parallels only decide where shapes are least distorted.
STORED_CRS = "EPSG:4326"
EQUAL_AREA_CRS = (
    "+proj=aea +lat_0=0 +lon_0=25 +lat_1=-24 +lat_2=-33 +x_0=0 +y_0=0 +datum=WGS84 +units=m"
    " +no_defs"
)

DOTENV: Path = REPO_ROOT / ".env"  # git-ignored; variable names are listed in .env.example
EE_PROJECT_VAR = "EE_PROJECT"


def read_dotenv_value(name: str, path: Path) -> str | None:
    """Return the value of one variable from a dotenv file, or None.

    Only the requested variable is looked at. Nothing else in the file is kept or returned.
    """
    if not path.is_file():
        return None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip("\"'") or None
    return None


def ee_project(env: Mapping[str, str] | None = None, dotenv: Path | None = None) -> str | None:
    """The Earth Engine project ID: the environment variable first, then `.env`."""
    source = os.environ if env is None else env
    return source.get(EE_PROJECT_VAR) or read_dotenv_value(
        EE_PROJECT_VAR, DOTENV if dotenv is None else dotenv
    )


@dataclass(frozen=True)
class EeAsset:
    """An Earth Engine asset the pipeline relies on.

    `candidates` are tried in order and the first one that exists is used, so an ID that
    is uncertain can be listed twice. `years` are years that must contain at least one
    image when the asset is an image collection.
    """

    name: str
    candidates: tuple[str, ...]
    years: tuple[int, ...] = ()


EE_ASSETS: tuple[EeAsset, ...] = (
    EeAsset(
        "Open Buildings 2.5D Temporal",
        ("GOOGLE/Research/open-buildings-temporal/v1",),
        (2016, 2022),
    ),
    EeAsset("Open Buildings V3 polygons", ("GOOGLE/Research/open-buildings/v3/polygons",)),
    EeAsset("VIIRS annual night lights", ("NOAA/VIIRS/DNB/ANNUAL_V22",), (2022,)),
    EeAsset("ESA WorldCover", ("ESA/WorldCover/v200",), (2021,)),
    EeAsset("GHSL built-up surface", ("JRC/GHSL/P2023A/GHS_BUILT_S",), (2020,)),
    EeAsset("GHSL built-up volume", ("JRC/GHSL/P2023A/GHS_BUILT_V",), (2020,)),
    EeAsset("GHS-POP (comparison only)", ("JRC/GHSL/P2023A/GHS_POP",), (2020,)),
    EeAsset(
        "WorldPop Global2 (comparison only)",
        ("WorldPop/GP/100m/R2025A/v1/pop", "WorldPop/GP/100m/R2025A_v1/pop"),
        (2022,),
    ),
    EeAsset("SRTM terrain", ("USGS/SRTMGL1_003",)),
)

BUILDINGS_TEMPORAL_ID: str = EE_ASSETS[0].candidates[0]
BUILDINGS_COUNT_BAND = "building_fractional_count"
BUILDINGS_V3_ID: str = EE_ASSETS[1].candidates[0]
BUILDINGS_HEIGHT_BAND = "building_height"
BUILDINGS_PRESENCE_BAND = "building_presence"
BUILDINGS_NATIVE_SCALE_M = 0.5  # raster pixel size; the catalog gives 4 m effective resolution

# Earth Engine outputs. Asset paths are relative to the project's asset root, so the project
# ID never appears in logs, reports or committed files.
EE_DIR: Path = INTERIM_DIR / "ee"
EE_ASSET_FOLDER = "wardpop"
EE_REQUEST_LIMIT_BYTES = 10_485_760  # Earth Engine refused larger requests (measured)
EE_UPLOAD_CHUNK_BYTES = 3_000_000  # GeoJSON per upload task; 4.9 MB passed, 9 MB did not

# Cross-validation (task T2.2, decision M3). The folds are assigned once from this seed and
# stored in data/processed/folds.parquet; nothing re-splits.
FOLD_SEED = 2022

# Western Cape pilot model settings (decision M13). Written on 16 November 2026 in task T2.2,
# before any baseline or model was scored against population, and never tuned. They are used
# unchanged by T3.0 (the pilot model) and T4.0 (its inner leave-one-district-out).
#
# Chosen from decision M10 (small trees, strong regularisation) and the row counts only:
# 406 wards; an outer training set of about 290 to 390 wards; T4.0's smallest inner training
# set is about 189 wards (Cape Town and DC2 both held out); 44 allowed features. The T1.7
# exploration (docs/notes/pilot-eda.md) had already put population beside the features; none
# of its numbers informed a value here (docs/notes/leakage-check.md).
#
# - objective "regression_l1": the median of log density, which turns back into people
#   without the log bias (decision M1).
# - at most 8 leaves, depth 3, at least 20 wards per leaf: no leaf rests on a handful of
#   wards. At 189 rows with 80% bagging a tree sees about 151 rows, so it can grow at most 7
#   leaves there; that is accepted, not a reason to loosen the leaf size.
# - learning rate 0.05 over a fixed 300 rounds, no early stopping (stopping on a held-out
#   score would be tuning).
# - 80% of rows and 80% of features per tree, L2 penalty 1: more regularisation.
# - deterministic, single seed, 4 threads (architecture.md).
PILOT_LGBM_ROUNDS = 300
PILOT_LGBM_PARAMS: Mapping[str, object] = MappingProxyType(
    {
        "objective": "regression_l1",
        "learning_rate": 0.05,
        "num_leaves": 8,
        "max_depth": 3,
        "min_data_in_leaf": 20,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "feature_fraction": 0.8,
        "lambda_l2": 1.0,
        "seed": FOLD_SEED,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 4,
        "verbosity": -1,
    }
)
