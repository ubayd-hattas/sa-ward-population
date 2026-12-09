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

# National model search (task T3.2, decisions M4, M10, M24). Fixed on 25 November 2026 in the
# code-only PR, before any national feature table, baseline or model score existed, and never
# changed after (P3). Chosen from M1, M10, M19 and row counts only. The Western Cape pilot
# scores informed nothing here, and the pilot setting is not added as a candidate. This search
# space was written after the pilot results existed, so docs/notes/leakage-check.md lists it
# (decision M15).
#
# Row counts: 4,468 wards and 44 allowed features. An outer district-fold training set holds
# 3,525 to 3,616 wards; an inner training set (one more district fold held out) about 2,600 to
# 2,760; with a province held out, inner training sets hold about 2,800 to 3,500.
#
# - The objective stays "regression_l1" (M1, M19): it estimates the median of log density. It
#   defines what the estimate is, so it is not searched.
# - Tree size: depth 2 to 5 with 2^depth leaves (4 to 32). Small trees (M10); the pilot's 8
#   leaves at depth 3 is one of the shapes.
# - At least 20, 40 or 80 wards per leaf. At 2,600 inner rows and 60% bagging a tree sees about
#   1,560 rows, so even 80 per leaf leaves room for about 19 leaves.
# - Learning rate 0.02, 0.05 or 0.1, with a step budget (learning rate times rounds) of 10, 20
#   or 40, so rounds run from 100 to 2,000. Trees needed scale with 1 / learning rate; tying
#   rounds to the rate keeps every draw from being plainly under- or over-trained. The pilot's
#   budget is 15 (0.05 x 300).
# - Rounds are part of each setting and are chosen by the inner folds like every other value.
#   No early stopping anywhere: stopping on a held-out score would tune on that fold (M19).
# - Feature fraction 0.5, 0.7 or 0.9, bagging fraction 0.6, 0.8 or 1.0 (1.0 means no
#   bagging), L2 penalty 0, 1 or 10: more regularisation choices (M10).
#
# 4 x 3 x 3 x 3 x 3 x 3 x 3 = 2,916 combinations; 30 distinct ones are drawn (M10, about 30).
# Draw d sets each value from SHA-256 of "<seed>:<d>:<name>" modulo the number of values, in
# the order below, and a draw that repeats an earlier setting is skipped. No library random
# generator is involved, so the same 30 settings come out on any machine (as for the folds,
# M19). The seed was set once and no other seed was tried.
NATIONAL_SEARCH_SEED = 2022
NATIONAL_SEARCH_SETTINGS = 30
NATIONAL_SEARCH_SPACE: Mapping[str, tuple[float, ...]] = MappingProxyType(
    {
        "max_depth": (2, 3, 4, 5),
        "min_data_in_leaf": (20, 40, 80),
        "learning_rate": (0.02, 0.05, 0.1),
        "step_budget": (10, 20, 40),
        "feature_fraction": (0.5, 0.7, 0.9),
        "bagging_fraction": (0.6, 0.8, 1.0),
        "lambda_l2": (0.0, 1.0, 10.0),
    }
)
# Settings every candidate shares. Same determinism as the pilot (architecture.md).
NATIONAL_FIXED_PARAMS: Mapping[str, object] = MappingProxyType(
    {
        "objective": "regression_l1",
        "bagging_freq": 1,
        "seed": FOLD_SEED,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 4,
        "verbosity": -1,
    }
)
# Outer schemes the national model runs on, and the stored column its inner folds come from.
# For every outer scheme the inner folds are `district_5fold` restricted to the outer training
# wards: whole districts, never re-split (M3, M4). With a district fold held out that leaves
# the other four; with a province or a random fold held out, all five, minus the held-out
# wards.
NATIONAL_SCHEMES: tuple[str, ...] = ("district_5fold", "province_lopo", "random_5fold")
NATIONAL_INNER_SCHEME = "district_5fold"
# Selection: the lowest mean absolute log error, |ln(predicted) - ln(actual)| averaged over
# every outer training ward, each predicted once by an inner model that did not train on its
# district fold. That is the loss the L1 objective minimises, counted over every ward (the
# median would ignore half of them). An exact tie goes to fewer leaves, then the lower setting
# number. Each outer fold then refits its winning setting on all of its training wards, with
# that setting's rounds, and predicts its held-out wards once. Folds may pick different settings.
NATIONAL_SELECTION_METRIC = "mean_abs_log_error"
NATIONAL_TIE_BREAK = "fewer_leaves_then_lower_setting_number"
# Everything above that M24 fixes, as `models.tuning.search_sha256` computes it: the 30
# settings, the parameters they share, the inner fold column, the selection metric and the
# tie-break rule. Re-pinned on 25 November 2026, before any national run, when the last three
# were added to the hash (review of PR #55); no setting changed. A test pins it as well, so a
# change to any of them cannot pass unnoticed.
NATIONAL_SEARCH_SHA256 = "d12ba45a556370f676408ba9e434848d67dcd52b5321df19356f527ccf19c086"

# National prediction intervals (task T4.1, decisions M11, M12, M27, M28). Fixed on 8 December
# 2026 in the code-only PR, before any national interval existed, and never tuned after (P3).
# The national point estimates and their errors were already known; no value below was chosen
# from them, and none depends on any ward's population.
#
# - Schemes: the two grouped ones. In `random_5fold` every district is spread over every fold,
#   so no calibration ward could avoid the districts of the wards it covers (M12, checklist C1).
# - Levels 50, 80 and 90%, each with its own pair of quantile models at alpha / 2 and
#   1 - alpha / 2 of log density (method.md section 7).
# - Settings: the pilot settings of M13, values in `PILOT_LGBM_PARAMS` (M19), fixed before any
#   score and dependent on no target, with the objective set to LightGBM's quantile loss. 300
#   rounds, no search, no early stopping. T3.2's per-fold winners are not reused: fold k's
#   winner was chosen on inner predictions of the other folds, which are the wards that
#   calibrate k (decision M28). The cost: these trees are no deeper than any winner (depth 3
#   against 3 to 5) and train on a smaller step budget (15 against 20 to 40), so the bands may
#   be wider and adapt less to each ward; M28 records it.
NATIONAL_INTERVAL_SCHEMES: tuple[str, ...] = ("district_5fold", "province_lopo")
NATIONAL_INTERVAL_LEVELS: tuple[float, ...] = (0.5, 0.8, 0.9)
NATIONAL_INTERVAL_QUANTILES: Mapping[float, tuple[float, float]] = MappingProxyType(
    {0.5: (0.25, 0.75), 0.8: (0.1, 0.9), 0.9: (0.05, 0.95)}
)
NATIONAL_INTERVAL_ROUNDS = PILOT_LGBM_ROUNDS
NATIONAL_INTERVAL_PARAMS: Mapping[str, object] = MappingProxyType(
    {**PILOT_LGBM_PARAMS, "objective": "quantile"}
)
# SHA-256 of `models.quantile.method_document()`: the schemes, levels, quantile pairs,
# settings, rounds, score, rank rule (with the source of `conformal_rank` and the value of its
# `_RANK_SLACK`), grouping, interval rule, reproduction tolerance, coverage target and the
# M25 publication rule. The run refuses any other, and a test pins it.
NATIONAL_INTERVAL_SHA256 = "a67f559a2bc35c9a34bdf97375a76c5ca904eb9ab25c503a420786ba1928500e"

# National municipal intervals and the constrained variant (task T4.3, decisions M16, M23, M28,
# M29). Fixed on 9 December 2026 in the code-only PR, before any national municipal interval
# existed, and never tuned after (P3). The national estimates and the ward intervals' method
# were known; no value below was chosen from them, and none depends on any population.
#
# - Level 90% only, as M23. Schemes: the two grouped ones, as M28.
# - Inner point models: the pilot model with `PILOT_LGBM_PARAMS` and `PILOT_LGBM_ROUNDS`, the
#   settings M28 gives the quantile bands, for the same reason (T3.2's winners were chosen on
#   the targets of the calibration wards).
# - Score, rank rule, municipality rules and interval rule: M23's, unchanged, per outer fold.
# - Constrained variant (M16) on `district_5fold` only: proportional scaling, whole people by
#   largest remainder of the total rounded half up.
# - Publication: overall counts only (W11); under 30 municipalities, or with every total below
#   its interval or every total above it, nothing is published (M25).
# - The code that turns predictions into widths, intervals and counts is in the hash too.
# SHA-256 of `models.municipal_national.method_document()`. The run refuses any other, and a
# test pins it.
NATIONAL_MUNICIPAL_SHA256 = "e531ddf399917224ad3ab48453190ad8d70a5feab08217591710760959d88089"
