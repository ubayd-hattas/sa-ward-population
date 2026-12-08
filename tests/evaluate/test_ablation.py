"""Ablations (task T3.3, decision M26), on synthetic wards only.

The main claim is that an ablation row never sees the columns it removes. It is checked two
ways. A recorder logs the columns of every frame that reaches LightGBM and the feature names
of every booster. And a planted fault replaces the removed columns with a copy of the target:
the row's predictions must not move by a single bit, while the full model's do, so the test
would fail if the columns got through.
"""

import json
import math
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import pandera.errors
import polars as pl
import pytest
from national_setup import SCHEME, TINY
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import ablation, errors
from wardpop.evaluate.ablation import (
    AREA,
    FEATURE_GROUPS,
    FULL,
    INTENSIVE_ONLY,
    WARD_TOTALS,
    AblationError,
)
from wardpop.models import gbm, tuning
from wardpop.models.baselines import TARGET

ROOT = Path(__file__).resolve().parents[2]

# The fixed rules ---------------------------------------------------------------------------


def test_the_groups_split_the_allow_list_exactly() -> None:
    ablation.check_groups()
    listed = [f for members in FEATURE_GROUPS.values() for f in members]
    assert sorted(listed) == sorted(MODEL_FEATURES)
    assert len(listed) == len(set(listed)) == 44


def test_the_groups_are_method_md_section_3() -> None:
    assert list(FEATURE_GROUPS) == [
        "buildings_level",
        "buildings_sizes",
        "buildings_growth",
        "night_lights",
        "land_cover",
        "ghsl_built_up",
        "terrain",
        "shape_and_context",
    ]
    # Per-km2 rates are buildings-level measures, so removing the buildings level leaves no
    # 2022 building measure behind.
    assert "building_count_per_km2" in FEATURE_GROUPS["buildings_level"]
    assert set(FEATURE_GROUPS["shape_and_context"]) == {
        "ward_area_km2",
        "built_share",
        "dense_distance_km",
    }


@pytest.mark.parametrize(
    "groups",
    [
        {**FEATURE_GROUPS, "terrain": ("elevation_mean_m",)},  # slope missing
        {**FEATURE_GROUPS, "terrain": (*FEATURE_GROUPS["terrain"], "lights_sum")},  # twice
        {**FEATURE_GROUPS, "extra": ("population",)},  # not an allowed feature
        {**FEATURE_GROUPS, "empty": ()},
    ],
)
def test_check_groups_refuses_a_map_that_does_not_split_the_list(
    groups: dict[str, tuple[str, ...]],
) -> None:
    with pytest.raises(AblationError):
        ablation.check_groups(groups)


def test_every_allowed_feature_is_a_total_or_intensive_exactly_once() -> None:
    intensive = [f for f in MODEL_FEATURES if f not in WARD_TOTALS]
    assert set(WARD_TOTALS) | set(intensive) == set(MODEL_FEATURES)
    assert not set(WARD_TOTALS) & set(intensive)
    assert len(WARD_TOTALS) == len(set(WARD_TOTALS))
    assert AREA in WARD_TOTALS
    # Shares, ratios, means, medians, rates and distances are intensive (F8).
    for name in intensive:
        assert any(
            part in name
            for part in ("share", "ratio", "mean", "median", "per_", "p90", "distance", "slope")
        ), name


def test_check_groups_refuses_totals_without_ward_area() -> None:
    with pytest.raises(AblationError, match="ward area"):
        ablation.check_groups(totals=tuple(t for t in WARD_TOTALS if t != AREA))


def test_one_row_per_group_then_the_intensive_row() -> None:
    rows = ablation.ablations()
    assert [r.name for r in rows] == [*(f"without_{k}" for k in FEATURE_GROUPS), INTENSIVE_ONLY]
    for row in rows:
        assert row.features == tuple(f for f in MODEL_FEATURES if f not in row.removed)
        assert set(row.features) | set(row.removed) == set(MODEL_FEATURES)
    intensive = rows[-1]
    assert intensive.removed == WARD_TOTALS
    assert AREA not in intensive.features
    assert intensive.removed_groups == ()


def test_the_procedure_hash_is_pinned() -> None:
    assert ablation.procedure_sha256() == ablation.PROCEDURE_SHA256


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.setattr(ablation, "WARD_TOTALS", WARD_TOTALS[:-1]),
        lambda m: m.setattr(
            ablation,
            "FEATURE_GROUPS",
            {**FEATURE_GROUPS, "terrain": FEATURE_GROUPS["terrain"][::-1]},
        ),
        lambda m: m.setattr(ablation, "SCHEME", "province_lopo"),
        lambda m: m.setattr(ablation, "COMPARED_METRICS", ("median_abs_pct_error",)),
    ],
)
def test_the_hash_covers_every_fixed_rule(monkeypatch: pytest.MonkeyPatch, change: object) -> None:
    change(monkeypatch)  # type: ignore[operator]
    assert ablation.procedure_sha256() != ablation.PROCEDURE_SHA256


def test_the_hash_covers_the_search() -> None:
    assert ablation.procedure_sha256("0" * 64) != ablation.PROCEDURE_SHA256


@pytest.mark.parametrize(
    "features", [(), ("building_count", "building_count"), ("building_count", "population")]
)
def test_gbm_refuses_a_feature_list_outside_the_allow_list(features: tuple[str, ...]) -> None:
    with pytest.raises(gbm.ModelError):
        gbm.check_features(features)


def test_gbm_refuses_a_feature_list_outside_the_allow_list_when_predicting(
    wards: pl.DataFrame,
) -> None:
    booster = gbm.fit_fold(wards.select("ward_id", TARGET, *MODEL_FEATURES), rounds=2)
    with pytest.raises(gbm.ModelError, match="allow-list"):
        gbm.predict_fold(booster, wards.select(*MODEL_FEATURES), (*MODEL_FEATURES, "population"))


# Every row's columns -----------------------------------------------------------------------


@dataclass
class Seen:
    fit_columns: list[tuple[str, ...]] = field(default_factory=list)
    booster_features: list[tuple[str, ...]] = field(default_factory=list)
    predict_columns: list[tuple[str, ...]] = field(default_factory=list)


@pytest.fixture(scope="module")
def recorded(wards: pl.DataFrame) -> Iterator[tuple[ablation.AblationFits, dict[str, Seen]]]:
    """Every ablation row on the synthetic wards, with the frames LightGBM received."""
    real_fit, real_predict = gbm.fit_fold, gbm.predict_fold
    seen = {row.name: Seen() for row in ablation.ablations()}
    current: list[str] = []

    def fit(
        train: pl.DataFrame,
        params: object = config.PILOT_LGBM_PARAMS,
        rounds: int = config.PILOT_LGBM_ROUNDS,
        features: tuple[str, ...] = MODEL_FEATURES,
    ) -> lgb.Booster:
        booster = real_fit(train, params, rounds, features)  # type: ignore[arg-type]
        seen[current[-1]].fit_columns.append(tuple(train.columns))
        seen[current[-1]].booster_features.append(tuple(booster.feature_name()))
        return booster

    def predict(
        booster: lgb.Booster, rows: pl.DataFrame, features: tuple[str, ...] = MODEL_FEATURES
    ) -> list[float]:
        seen[current[-1]].predict_columns.append(tuple(rows.columns))
        return real_predict(booster, rows, features)

    def fitter_for(features: tuple[str, ...]) -> tuning.Fitter:
        current.append(next(r.name for r in ablation.ablations() if r.features == features))
        return ablation.gbm_fitter_for(features)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(gbm, "fit_fold", fit)
        m.setattr(gbm, "predict_fold", predict)
        fits = ablation.ablation_out_of_fold(wards, TINY, ablation.ablations(), fitter_for)
    yield fits, seen


def test_each_row_never_sees_its_removed_columns(
    recorded: tuple[ablation.AblationFits, dict[str, Seen]],
) -> None:
    _, seen = recorded
    for row in ablation.ablations():
        log = seen[row.name]
        assert len(log.fit_columns) == 5 * (len(TINY) * 4 + 1)
        assert set(log.booster_features) == {row.features}
        for columns in (*log.fit_columns, *log.predict_columns):
            leaked = set(columns) & set(row.removed)
            # Ward area may travel with the rows only to turn density into people; the
            # booster's feature names above show the trees never saw it.
            assert leaked <= {AREA}, (row.name, leaked)
        for columns in log.predict_columns:
            assert TARGET not in columns


def test_every_row_predicts_every_ward_once_from_its_own_fold(
    wards: pl.DataFrame, recorded: tuple[ablation.AblationFits, dict[str, Seen]]
) -> None:
    fits, _ = recorded
    fold_of = dict(zip(wards["ward_id"].to_list(), wards[SCHEME].to_list(), strict=True))
    for row in ablation.ablations():
        part = fits.predictions.filter(pl.col("ablation") == row.name)
        assert sorted(part["ward_id"].to_list()) == sorted(fold_of)
        assert all(fold_of[w] == f for w, f in part.select("ward_id", "fold").iter_rows())
    checked = fits.search.with_columns(pl.lit(SCHEME).alias("scheme"))
    schemas.ABLATION_SEARCH.validate(checked.select(*schemas.ABLATION_SEARCH.columns))


def _plant_target(table: pl.DataFrame, columns: tuple[str, ...]) -> pl.DataFrame:
    """The planted fault: the given columns become an exact function of the population."""
    return table.with_columns(
        *((pl.col(TARGET) * (i + 2) / pl.col(AREA)).alias(c) for i, c in enumerate(columns))
    )


@pytest.mark.parametrize("name", ["without_night_lights", INTENSIVE_ONLY])
def test_a_removed_group_filled_with_the_target_changes_nothing(
    wards: pl.DataFrame,
    nested: tuning.Nested,
    recorded: tuple[ablation.AblationFits, dict[str, Seen]],
    name: str,
) -> None:
    fits, _ = recorded
    row = next(r for r in ablation.ablations() if r.name == name)
    planted = _plant_target(wards, tuple(c for c in row.removed if c != AREA))
    again = ablation.ablation_out_of_fold(planted, TINY, [row])
    before = fits.predictions.filter(pl.col("ablation") == name).sort("ward_id")
    after = again.predictions.sort("ward_id")
    assert after["predicted"].to_list() == before["predicted"].to_list()
    # The same planted columns do move the full model, so the test can fail.
    full = tuning.nested_out_of_fold(planted, SCHEME, TINY)
    assert full.predictions["predicted"].to_list() != nested.predictions["predicted"].to_list()


# Scoring -----------------------------------------------------------------------------------


def _hand_predictions(wards: pl.DataFrame) -> tuple[pl.DataFrame, list[ablation.Ablation]]:
    rows = [ablation.ablations()[3]]  # without night lights
    actual = wards[TARGET].to_list()
    ids = wards["ward_id"].to_list()
    predictions = pl.DataFrame(
        {
            "ablation": [FULL] * len(ids) + [rows[0].name] * len(ids),
            "ward_id": ids * 2,
            "predicted": [a * 1.1 for a in actual] + [a * 1.5 for a in actual],
        }
    )
    return predictions, rows


def test_error_change_against_the_full_model_by_hand(wards: pl.DataFrame) -> None:
    predictions, rows = _hand_predictions(wards)
    scored = ablation.score_rows(wards, predictions, rows, "all")
    full, other = scored.row(0, named=True), scored.row(1, named=True)
    assert full["ablation"] == FULL and full["features"] == 44
    assert other["features"] == 42 and other["removed_groups"] == "night_lights"
    assert full["median_abs_pct_error"] == pytest.approx(0.1)
    assert other["median_abs_pct_error"] == pytest.approx(0.5)
    assert other["change_median_abs_pct_error"] == pytest.approx(0.4)
    assert other["change_mean_abs_log_error"] == pytest.approx(math.log(1.5) - math.log(1.1))
    assert full["change_mean_abs_log_error"] == 0.0


def test_scoring_refuses_a_row_with_missing_wards(wards: pl.DataFrame) -> None:
    predictions, rows = _hand_predictions(wards)
    dropped = predictions.filter(
        ~((pl.col("ablation") != FULL) & (pl.col("ward_id") == wards["ward_id"][0]))
    )
    with pytest.raises(AblationError, match="predicted wards"):
        ablation.score_rows(wards, dropped, rows, "all")


def test_results_score_all_wards_and_outside_the_western_cape(wards: pl.DataFrame) -> None:
    predictions, rows = _hand_predictions(wards)
    full = predictions.filter(pl.col("ablation") == FULL)
    fits = ablation.AblationFits(
        predictions=predictions.filter(pl.col("ablation") != FULL), search=pl.DataFrame()
    )
    scored = ablation.results(wards, full, fits, rows)
    outside = wards.filter(pl.col("province_code") != "1").height
    assert scored.filter(pl.col("scope") == "all")["wards"].to_list() == [wards.height] * 2
    assert (
        scored.filter(pl.col("scope") == "outside_western_cape")["wards"].to_list() == [outside] * 2
    )


def test_the_results_schema_refuses_a_full_row_that_moved(wards: pl.DataFrame) -> None:
    predictions, rows = _hand_predictions(wards)
    scored = ablation.score_rows(wards, predictions, rows, "all")
    moved = scored.with_columns(
        pl.when(pl.col("ablation") == FULL)
        .then(0.1)
        .otherwise(pl.col("change_median_abs_pct_error"))
        .alias("change_median_abs_pct_error")
    )
    with pytest.raises(pandera.errors.SchemaError):
        schemas.ABLATION_RESULTS.validate(moved)


# run_ablation and `wardpop evaluate --step ablation`, on synthetic files ------------------


@pytest.fixture
def two_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run two rows only, to keep the test fast. The hash check still sees every group."""
    every = ablation.ablations()
    monkeypatch.setattr(ablation, "ablations", lambda: (every[3], every[-1]))


def test_run_ablation_writes_results_predictions_search_and_meta(
    national_files: Path, two_rows: None, wards: pl.DataFrame
) -> None:
    run = ablation.run_ablation(track=False)
    assert run.path.is_file()
    scored = schemas.ABLATION_RESULTS.validate(pl.read_parquet(run.path))
    assert scored["ablation"].to_list() == [FULL, "without_night_lights", INTENSIVE_ONLY] * 2
    folder = national_files / "ablation"
    predictions = pl.read_parquet(folder / "ablation_district_5fold_predictions.parquet")
    schemas.ABLATION_PREDICTIONS.validate(predictions)
    assert predictions.height == 2 * wards.height
    search = pl.read_parquet(folder / "ablation_district_5fold_search.parquet")
    assert search.height == 2 * 5 * len(TINY)
    meta = json.loads(run.path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["fits"] == 2 * 5 * (len(TINY) * 4 + 1)
    assert meta["procedure_sha256"] == ablation.PROCEDURE_SHA256
    assert meta["rows"][1]["features"] == [f for f in MODEL_FEATURES if f not in WARD_TOTALS]
    text = ablation.ablation_markdown(run)
    assert "Without night lights" in text and "Intensive features only" in text
    # M26: the RMSE of log density and its change sit beside the other metrics, in every row.
    header = next(line for line in text.splitlines() if line.startswith("| Model"))
    assert header.count("RMSE log density") == 1
    tables = [line for line in text.splitlines() if line.startswith("|")]
    assert {line.count("|") for line in tables} == {header.count("|")}
    first = scored.row(0, named=True)
    assert f"| {first['rmse_log_density']:.3f} | {first['change_rmse_log_density']:+.3f} |" in text
    assert "(v3 polygons)" in ablation.GROUP_LABELS["buildings_sizes"]
    assert ablation.GROUP_LABELS["ghsl_built_up"] == "Built-up (ghsl)"


def test_run_ablation_records_the_boosters_own_feature_names(
    national_files: Path, two_rows: None
) -> None:
    run = ablation.run_ablation(track=False)
    for row in run.meta["rows"]:  # type: ignore[attr-defined]
        assert row["features_used"] == row["features"]


def test_a_fit_on_the_full_list_stops_the_run(
    national_files: Path, two_rows: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Planted fault: the frame keeps every column and the fit ignores the row's list.
    real_fit = gbm.fit_fold
    monkeypatch.setattr(
        ablation, "fit_columns", lambda features: ("ward_id", TARGET, *MODEL_FEATURES)
    )
    monkeypatch.setattr(
        gbm,
        "fit_fold",
        lambda train, params, rounds, features=MODEL_FEATURES: real_fit(train, params, rounds),
    )
    with pytest.raises(AblationError, match="other features"):
        ablation.run_ablation(track=False)


def test_run_ablation_logs_to_mlflow(national_files: Path, two_rows: None) -> None:
    run = ablation.run_ablation(track=True)
    assert run.meta["mlflow_run_id"]


def test_run_ablation_refuses_a_changed_procedure(
    national_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ablation, "WARD_TOTALS", WARD_TOTALS[:-1])
    with pytest.raises(AblationError, match="M26"):
        ablation.run_ablation(track=False)


def test_run_ablation_refuses_a_changed_search(
    national_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tuning, "search_settings", lambda: TINY[:1])
    with pytest.raises(AblationError, match="M24"):
        ablation.run_ablation(track=False)


def test_run_ablation_refuses_stale_national_predictions(national_files: Path) -> None:
    (national_files / "features.parquet").write_bytes(b"other features")
    with pytest.raises(errors.ErrorsError, match="other data"):
        ablation.run_ablation(track=False)


def test_evaluate_ablation_writes_the_results_section(
    national_files: Path, two_rows: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = ablation.run_ablation
    monkeypatch.setattr(ablation, "run_ablation", lambda: real(track=False))
    result = CliRunner().invoke(app, ["evaluate", "--step", "ablation"])
    assert result.exit_code == 0, result.output
    text = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "Without night lights" in text


def test_the_committed_results_file_has_the_t33_sections() -> None:
    text = (ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    for key in ("ablation:district_5fold", "contributions:district_5fold"):
        assert f"<!-- {key}:start -->" in text and f"<!-- {key}:end -->" in text
