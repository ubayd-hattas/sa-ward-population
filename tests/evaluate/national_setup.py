"""Synthetic national wards and stored T3.2 files for the T3.3 tests. No real data is read.

The table is small on purpose (200 wards, two tiny settings) so the nested search runs in
seconds on the laptop.
"""

import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import ablation, errors
from wardpop.models import baselines, tuning
from wardpop.models.baselines import TARGET

# 10 districts in 3 synthetic provinces. Province 1 stands for the Western Cape (code "1").
SIZES = (22, 18, 20, 24, 20, 18, 22, 20, 18, 18)
PROVINCE_OF_DISTRICT = (1, 1, 1, 2, 2, 2, 2, 3, 3, 3)
TINY = (
    tuning.Setting(0, 2, 4, 10, 0.1, 20, 0.9, 0.8, 1.0),
    tuning.Setting(1, 3, 8, 10, 0.1, 30, 0.7, 1.0, 0.0),
)
SCHEME = "district_5fold"


def synthetic_wards(seed: int = 0) -> pl.DataFrame:
    """Every allowed feature, the fold and group columns, and a population that depends on
    building count and, more weakly, on night lights."""
    rng = np.random.default_rng(seed)
    n = sum(SIZES)
    district = np.repeat(np.arange(len(SIZES)), SIZES)
    province = np.array([PROVINCE_OF_DISTRICT[d] for d in district])
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    area = rng.uniform(1.0, 500.0, n)
    count = rng.uniform(100.0, 20000.0, n)
    data["ward_area_km2"] = area
    data["building_count"] = count
    data["building_count_per_km2"] = count / area
    lights = rng.uniform(1.0, 100.0, n)
    data["lights_mean"] = lights
    data[TARGET] = 3.0 * count * rng.lognormal(0.0, 0.2, n) * (1 + lights / 200)
    data["ward_id"] = [f"{p}{i:07d}" for i, p in enumerate(province)]
    data["boundary_year"] = [2020] * n
    data["district_code"] = [f"D{d}" for d in district]
    data["province_code"] = [str(p) for p in province]
    data["muni_code"] = [f"M{d}{i % 2}" for i, d in enumerate(district)]
    data["district_5fold"] = district % 5
    return pl.DataFrame(data).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("district_5fold").cast(pl.Int8)
    )


@pytest.fixture(scope="session")
def wards() -> pl.DataFrame:
    return synthetic_wards()


@pytest.fixture(scope="session")
def nested(wards: pl.DataFrame) -> tuning.Nested:
    """The T3.2 procedure on the synthetic wards with the tiny settings: the full model."""
    return tuning.nested_out_of_fold(wards, SCHEME, TINY)


def stored_predictions(nested: tuning.Nested) -> pl.DataFrame:
    """Out-of-fold predictions in the stored T3.2 format."""
    validated: pl.DataFrame = schemas.MODEL_PREDICTIONS.validate(
        nested.predictions.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(SCHEME).alias("scheme"),
            pl.lit("LightGBM").alias("model"),
        ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    )
    return validated


@pytest.fixture
def national_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, wards: pl.DataFrame, nested: tuning.Nested
) -> Path:
    """A temp repo with fake data files and the stored T3.2 predictions, search and meta.

    The tiny settings stand in for the fixed space, with their own search and procedure
    hashes, as the T3.2 tests do. Returns the processed data folder.
    """
    from wardpop.validation import folds as folds_module
    from wardpop.validation.folds import FoldHashes

    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    out = processed / "predictions"
    out.mkdir(parents=True)
    interim.mkdir(parents=True)
    (processed / "features.parquet").write_bytes(b"features")
    (interim / baselines.POPULATION_FILE).write_bytes(b"population")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "results.md").write_text(
        "x\n<!-- ablation:district_5fold:start -->\n<!-- ablation:district_5fold:end -->\n"
        "<!-- contributions:district_5fold:start -->\n"
        "<!-- contributions:district_5fold:end -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(tuning, "load_national_table", lambda scheme: wards)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)
    monkeypatch.setattr(tuning, "search_settings", lambda: TINY)
    search_sha = tuning.search_sha256(TINY)
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", search_sha)
    monkeypatch.setattr(ablation, "PROCEDURE_SHA256", ablation.procedure_sha256(search_sha))

    stored_predictions(nested).write_parquet(out / "gbm_national_district_5fold.parquet")
    schemas.NATIONAL_SEARCH.validate(
        nested.search.with_columns(
            pl.lit(SCHEME).alias("scheme"), pl.col("inner_folds").cast(pl.Int8)
        ).select(*schemas.NATIONAL_SEARCH.columns)
    ).write_parquet(out / "gbm_national_district_5fold_search.parquet")
    meta = {
        "folds_file_sha256": fake.file_sha256,
        "folds_content_sha256": fake.content_sha256,
        "features_sha256": baselines._sha256(processed / "features.parquet"),
        "population_sha256": baselines._sha256(interim / baselines.POPULATION_FILE),
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "fixed_search": True,
        "search_sha256": search_sha,
    }
    (out / "gbm_national_district_5fold.meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return processed
