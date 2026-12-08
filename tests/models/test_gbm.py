"""Pilot model tests on synthetic wards only. No real population is read here."""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines, gbm
from wardpop.models.tracking import log_run


def _table(n: int = 160, folds: int = 4, seed: int = 0) -> pl.DataFrame:
    """Synthetic wards with every allow-listed feature and a population that depends on them."""
    rng = np.random.default_rng(seed)
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    area = rng.uniform(1.0, 500.0, n)
    data["ward_area_km2"] = area
    count = rng.uniform(100.0, 20000.0, n)
    data["building_count"] = count
    density = 3.0 * count / area * rng.lognormal(0.0, 0.15, n)
    data["population"] = density * area
    data["ward_id"] = [f"1{i:07d}" for i in range(n)]
    data["fold"] = [i % folds for i in range(n)]
    data["muni_code"] = [f"M{i % 6}" for i in range(n)]
    return pl.DataFrame(data).with_columns(pl.col("fold").cast(pl.Int8))


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return _table()


@pytest.fixture(scope="module")
def predictions(table: pl.DataFrame) -> tuple[pl.DataFrame, list[str]]:
    return gbm.out_of_fold(table, "fold")


def test_every_ward_gets_one_out_of_fold_prediction(
    table: pl.DataFrame, predictions: tuple[pl.DataFrame, list[str]]
) -> None:
    out, _ = predictions
    assert out["ward_id"].to_list() == sorted(table["ward_id"].to_list())
    joined = out.join(table.select("ward_id", pl.col("fold").alias("true")), on="ward_id")
    assert (joined["fold"] == joined["true"]).all()
    assert (out["predicted"] > 0).all()


def test_the_boosters_saw_exactly_the_allow_list(
    predictions: tuple[pl.DataFrame, list[str]],
) -> None:
    _, used = predictions
    assert used == list(MODEL_FEATURES)


def test_extra_columns_never_reach_the_model(table: pl.DataFrame) -> None:
    # An ID-like or population-like column in the table must not change any prediction.
    noisy = table.with_columns(
        pl.col("population").alias("population_2011"), pl.lit(9.0).alias("province_code")
    )
    assert gbm.out_of_fold(noisy, "fold")[0].equals(gbm.out_of_fold(table, "fold")[0])


def test_same_input_same_predictions_whatever_the_row_order(table: pl.DataFrame) -> None:
    a, _ = gbm.out_of_fold(table, "fold")
    b, _ = gbm.out_of_fold(table.sample(fraction=1.0, shuffle=True, seed=3), "fold")
    assert a.equals(b)


@pytest.mark.parametrize("held_out", [0, 2])
def test_no_fold_learns_from_its_own_held_out_population(
    table: pl.DataFrame, held_out: int
) -> None:
    changed = table.with_columns(
        pl.when(pl.col("fold") == held_out)
        .then(pl.col("population") * 100)
        .otherwise(pl.col("population"))
    )
    before, _ = gbm.out_of_fold(table, "fold")
    after, _ = gbm.out_of_fold(changed, "fold")
    own_before = before.filter(pl.col("fold") == held_out)["predicted"].to_list()
    own_after = after.filter(pl.col("fold") == held_out)["predicted"].to_list()
    assert own_before == own_after
    other = before.filter(pl.col("fold") != held_out)["predicted"]
    assert other.to_list() != after.filter(pl.col("fold") != held_out)["predicted"].to_list()


def test_predict_refuses_rows_with_population(table: pl.DataFrame) -> None:
    booster = gbm.fit_fold(table.filter(pl.col("fold") != 0))
    with pytest.raises(gbm.ModelError, match="must not carry"):
        gbm.predict_fold(booster, table.filter(pl.col("fold") == 0))


def test_shuffle_moves_population_between_wards_and_keeps_the_set(table: pl.DataFrame) -> None:
    shuffled = gbm.shuffle_population(table)
    assert sorted(shuffled["population"].to_list()) == sorted(table["population"].to_list())
    original = dict(zip(table["ward_id"], table["population"], strict=True))
    moved = sum(
        original[w] != p for w, p in zip(shuffled["ward_id"], shuffled["population"], strict=True)
    )
    assert moved > 0.9 * table.height
    assert shuffled.equals(gbm.shuffle_population(table.reverse()))


def test_shuffled_check_passes_when_features_carry_no_shuffled_target(
    table: pl.DataFrame,
) -> None:
    check = gbm.shuffled_target_check(table, "fold")
    assert check["passes"] is True


def test_shuffled_check_fails_when_a_feature_leaks_the_target(table: pl.DataFrame) -> None:
    # Positive control: plant the shuffled population itself in a feature column.
    shuffled = gbm.shuffle_population(table)
    leak = dict(zip(shuffled["ward_id"], shuffled["population"], strict=True))
    leaky = table.with_columns(
        (
            pl.col("ward_id").replace_strict(leak, return_dtype=pl.Float64)
            / pl.col("ward_area_km2")
        ).alias("lights_sum")
    )
    check = gbm.shuffled_target_check(leaky, "fold")
    assert check["passes"] is False


def test_predictions_fit_the_schema(predictions: tuple[pl.DataFrame, list[str]]) -> None:
    out, _ = predictions
    framed = out.with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        pl.lit("pilot_wc").alias("scheme"),
        pl.lit("LightGBM").alias("model"),
    ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    schemas.MODEL_PREDICTIONS.validate(framed)


def test_stale_baselines_are_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path)
    out = tmp_path / "predictions"
    out.mkdir()
    pl.DataFrame({"ward_id": ["10101001"]}).write_parquet(out / "baselines_pilot_wc.parquet")
    (out / "baselines_pilot_wc.meta.json").write_text(
        json.dumps({"folds_content_sha256": "old"}), encoding="utf-8"
    )
    with pytest.raises(gbm.ModelError, match="other data"):
        gbm._baseline_predictions("pilot_wc", {"folds_content_sha256": "new"}, national=False)


def test_tracking_logs_a_run(tmp_path: Path) -> None:
    run_id = log_run(
        run_name="test",
        params={"num_leaves": 8},
        tags={"task": "test"},
        metrics={"median_abs_pct_error": 0.5},
        documents={"features_used": {"features": list(MODEL_FEATURES)}},
        directory=tmp_path / "mlruns",
    )
    assert len(run_id) == 32
    assert (tmp_path / "mlruns" / "mlflow.db").is_file()


# Variables that make MLflow switch telemetry off by themselves (mlflow/telemetry/utils.py).
_CI_VARIABLES = (
    "PYTEST_CURRENT_TEST",
    "GITHUB_ACTIONS",
    "CI",
    "CIRCLECI",
    "GITLAB_CI",
    "JENKINS_URL",
    "TRAVIS",
    "TF_BUILD",
    "BITBUCKET_BUILD_NUMBER",
    "CODEBUILD_BUILD_ARN",
    "BUILDKITE",
    "TEAMCITY_VERSION",
    "CLOUD_RUN_EXECUTION",
    "RUNBOT_HOST_URL",
    "RUNBOT_BUILD_NAME",
    "RUNBOT_WORKER_ID",
    "MLFLOW_DISABLE_TELEMETRY",
    "DO_NOT_TRACK",
)


def test_our_switch_keeps_mlflow_telemetry_off_outside_pytest_and_ci() -> None:
    """In a clean process (no pytest or CI variables, which switch telemetry off by
    themselves), importing tracking, calling our switch, then importing mlflow must leave
    MLflow without a telemetry client. If `import mlflow` ever ran before the switch, the
    client would already exist and this fails. There is deliberately no control run with
    telemetry on: importing mlflow that way can contact MLflow's telemetry service."""
    env = {k: v for k, v in os.environ.items() if k not in _CI_VARIABLES}
    code = "; ".join(
        (
            "from wardpop.models import tracking",
            "tracking.disable_telemetry()",
            "import mlflow",
            "from mlflow.telemetry import get_telemetry_client",
            "print(get_telemetry_client() is None)",
        )
    )
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip().splitlines()[-1] == "True"


# run_model and `wardpop train --model gbm`, on synthetic files ----------------------------


@pytest.fixture
def pilot_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pl.DataFrame:
    """A synthetic pilot setup: table, fake data files, matching stored baselines."""
    from wardpop.validation import folds as folds_module
    from wardpop.validation.folds import FoldHashes

    table = _table().rename({"fold": "pilot_wc"})
    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    (processed / "predictions").mkdir(parents=True)
    interim.mkdir(parents=True)
    (processed / "features.parquet").write_bytes(b"features")
    (interim / baselines.POPULATION_FILE).write_bytes(b"population")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "results.md").write_text(
        "x\n<!-- model:pilot_wc:start -->\n<!-- model:pilot_wc:end -->\n", encoding="utf-8"
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(baselines, "load_table", lambda scheme, columns: table)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)

    stored = baselines.out_of_fold(table, "pilot_wc")
    stored.write_parquet(processed / "predictions" / "baselines_pilot_wc.parquet")
    meta = {
        "folds_file_sha256": fake.file_sha256,
        "folds_content_sha256": fake.content_sha256,
        "features_sha256": baselines._sha256(processed / "features.parquet"),
        "population_sha256": baselines._sha256(interim / baselines.POPULATION_FILE),
        "baselines_code_sha256": baselines.code_sha256(),
    }
    (processed / "predictions" / "baselines_pilot_wc.meta.json").write_text(
        json.dumps(meta), encoding="utf-8"
    )
    return table


def test_run_model_writes_predictions_meta_and_scores(pilot_files: pl.DataFrame) -> None:
    results, meta, path = gbm.run_model("pilot_wc", track=False)
    assert path.is_file() and path.with_suffix(".meta.json").is_file()
    assert results["baseline"].to_list() == ["LightGBM", *baselines.BASELINES]
    assert meta["features_used"] == list(MODEL_FEATURES)
    assert meta["shuffled_target_check"]["passes"] is True  # type: ignore[index]
    assert pl.read_parquet(path).height == pilot_files.height


def test_run_model_stops_if_the_booster_saw_other_features(
    pilot_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = gbm.out_of_fold
    monkeypatch.setattr(
        gbm, "out_of_fold", lambda table, scheme: (real(table, scheme)[0], ["ward_id"])
    )
    with pytest.raises(gbm.ModelError, match="allow-list"):
        gbm.run_model("pilot_wc", track=False)
    assert not (config.PROCESSED_DIR / "predictions" / "gbm_pilot_wc.parquet").exists()


def test_run_model_refuses_baselines_from_other_code(pilot_files: pl.DataFrame) -> None:
    meta_path = config.PROCESSED_DIR / "predictions" / "baselines_pilot_wc.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["baselines_code_sha256"] = "older"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(gbm.ModelError, match="baselines_code_sha256"):
        gbm.run_model("pilot_wc", track=False)


def test_train_gbm_writes_the_results_section(pilot_files: pl.DataFrame) -> None:
    result = CliRunner().invoke(app, ["train", "--model", "gbm", "--no-track"])
    assert result.exit_code == 0, result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "| LightGBM | 160 |" in doc
    assert "Shuffled-target check passes" in doc


def test_train_gbm_exits_non_zero_when_the_shuffled_check_fails(
    pilot_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing = {
        "model_median_abs_pct_error": 0.1,
        "b0b_median_abs_pct_error": 0.5,
        "margin": 0.02,
        "passes": False,
    }
    monkeypatch.setattr(gbm, "shuffled_target_check", lambda table, scheme: failing)
    result = CliRunner().invoke(app, ["train", "--model", "gbm", "--no-track"])
    assert result.exit_code == 1
    assert "FAILED" in result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "Shuffled-target check FAILS" in doc
