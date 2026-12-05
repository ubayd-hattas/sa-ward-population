"""Feature contributions (task T3.3), on synthetic wards only.

Three claims are checked. Base value plus contributions equals the model's raw output. A
ward's contributions come only from the fold model that held it out, which is shown by
recording the wards each model trained on, and a planted leaky split is refused. And the
refitted fold models are the stored T3.2 model: they reproduce its predictions.
"""

import dataclasses
import json
import math
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from national_setup import SCHEME, TINY, stored_predictions
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import contributions
from wardpop.evaluate.ablation import FEATURE_GROUPS
from wardpop.evaluate.contributions import ContributionsError
from wardpop.models import gbm, tuning
from wardpop.models.baselines import TARGET


@pytest.fixture(scope="module")
def chosen(nested: tuning.Nested) -> dict[int, tuning.Setting]:
    search = nested.search.with_columns(pl.lit(SCHEME).alias("scheme"))
    return contributions.chosen_settings(search)


@pytest.fixture(scope="module")
def explained(wards: pl.DataFrame, chosen: dict[int, tuning.Setting]) -> contributions.Explained:
    return contributions.explain_out_of_fold(wards, chosen)


def test_chosen_settings_are_the_search_winners(
    nested: tuning.Nested, chosen: dict[int, tuning.Setting]
) -> None:
    winners = nested.search.filter(pl.col("selected")).sort("outer_fold")
    assert sorted(chosen) == [0, 1, 2, 3, 4]
    by_number = {s.candidate: s for s in TINY}
    for fold, candidate in winners.select("outer_fold", "candidate").iter_rows():
        assert chosen[fold] == by_number[candidate]


def test_contributions_plus_base_equal_the_raw_prediction(
    wards: pl.DataFrame, chosen: dict[int, tuning.Setting], explained: contributions.Explained
) -> None:
    summed = explained.contributions.group_by("ward_id").agg(pl.col("contribution").sum())
    joined = explained.wards.join(summed, on="ward_id", validate="1:1")
    gap = (joined["base_value"] + joined["contribution"] - joined["raw_prediction"]).abs()
    assert float(gap.max()) <= 1e-9  # type: ignore[arg-type]
    # The raw output, from a model refitted here by hand for one fold.
    fold = 2
    train = wards.filter(pl.col(SCHEME) != fold)
    held = wards.filter(pl.col(SCHEME) == fold).sort("ward_id")
    setting = chosen[fold]
    booster = gbm.fit_fold(
        train.select("ward_id", TARGET, *MODEL_FEATURES), setting.params(), setting.rounds
    )
    raw = booster.predict(gbm._matrix(held), raw_score=True)
    mine = explained.wards.filter(pl.col("fold") == fold).sort("ward_id")
    assert np.allclose(mine["raw_prediction"].to_numpy(), raw, rtol=0, atol=1e-12)
    people = [math.exp(r) * a for r, a in zip(raw, held["ward_area_km2"].to_list(), strict=True)]
    assert mine["predicted"].to_list() == pytest.approx(people, rel=1e-12)


def test_every_ward_is_explained_by_the_model_that_held_it_out(
    wards: pl.DataFrame, explained: contributions.Explained
) -> None:
    fold_of = dict(zip(wards["ward_id"].to_list(), wards[SCHEME].to_list(), strict=True))
    district = dict(zip(wards["ward_id"].to_list(), wards["district_code"].to_list(), strict=True))
    rows = explained.contributions.select("ward_id", "fold").unique()
    assert rows.height == wards.height  # one fold per ward
    for ward, fold in rows.iter_rows():
        assert fold_of[ward] == fold
        trained = explained.trained_on[fold]
        assert ward not in trained
        assert district[ward] not in {district[w] for w in trained}
    assert explained.contributions.height == wards.height * len(MODEL_FEATURES)


def test_a_held_out_folds_population_never_reaches_its_contributions(
    wards: pl.DataFrame, chosen: dict[int, tuning.Setting], explained: contributions.Explained
) -> None:
    # Observed, not self-reported: fold 2's population times 100. Fold 2's model never
    # trained on it, so its contributions and base value must not move by one bit. Every
    # other fold's model trained on it, so theirs must move.
    changed = wards.with_columns(
        pl.when(pl.col(SCHEME) == 2).then(pl.col(TARGET) * 100).otherwise(pl.col(TARGET))
    )
    again = contributions.explain_out_of_fold(changed, chosen)
    for fold in range(5):
        before = explained.contributions.filter(pl.col("fold") == fold)["contribution"]
        after = again.contributions.filter(pl.col("fold") == fold)["contribution"]
        base_before = explained.wards.filter(pl.col("fold") == fold)["base_value"]
        base_after = again.wards.filter(pl.col("fold") == fold)["base_value"]
        same = before.to_list() == after.to_list() and base_before.to_list() == base_after.to_list()
        assert same == (fold == 2), fold


def test_a_leaky_split_is_refused(
    wards: pl.DataFrame, chosen: dict[int, tuning.Setting], monkeypatch: pytest.MonkeyPatch
) -> None:
    def leaky(rows: pl.DataFrame, scheme: str, fold: int) -> tuple[pl.DataFrame, pl.DataFrame]:
        return rows, rows.filter(pl.col(scheme) == fold)  # trains on the held-out wards too

    monkeypatch.setattr(contributions, "_split", leaky)
    with pytest.raises(ContributionsError, match="trained on"):
        contributions.explain_out_of_fold(wards, chosen)


def test_the_refitted_models_reproduce_the_stored_predictions(
    nested: tuning.Nested, explained: contributions.Explained
) -> None:
    stored = nested.predictions.select("ward_id", "fold", pl.col("predicted").alias("stored"))
    assert contributions.check_reproduces(explained.wards, stored) <= 1e-9


def test_another_model_is_refused(
    nested: tuning.Nested, explained: contributions.Explained
) -> None:
    stored = nested.predictions.select("ward_id", "fold", pl.col("predicted").alias("stored"))
    with pytest.raises(ContributionsError, match="not the published model"):
        contributions.check_reproduces(
            explained.wards, stored.with_columns(pl.col("stored") * (1 + 1e-6))
        )
    with pytest.raises(ContributionsError, match="another fold"):
        contributions.check_reproduces(
            explained.wards, stored.with_columns((pl.col("fold") + 1) % 5)
        )


def test_the_summary_by_hand() -> None:
    # Two wards in one fold. Within the buildings level the contributions cancel for ward A,
    # so the group's value is smaller than the sum of its features' values.
    a, b = "10000001", "10000002"
    frame = pl.DataFrame(
        {
            "ward_id": [a, a, a, b, b, b],
            "fold": pl.Series([0] * 6, dtype=pl.Int8),
            "feature": ["building_count", "built_area_m2", "lights_mean"] * 2,
            "group": ["buildings_level", "buildings_level", "night_lights"] * 2,
            "contribution": [0.4, -0.4, 0.1, 0.2, 0.2, -0.3],
        }
    )
    figures = contributions.summary(frame)
    value = {
        (r["level"], r["group"], r["feature"]): r["mean_abs_contribution"]
        for r in figures.iter_rows(named=True)
    }
    assert value[("feature", "buildings_level", "building_count")] == pytest.approx(0.3)
    assert value[("feature", "buildings_level", "built_area_m2")] == pytest.approx(0.3)
    assert value[("group", "buildings_level", None)] == pytest.approx(0.2)  # |0| and |0.4|
    assert value[("group", "night_lights", None)] == pytest.approx(0.2)
    assert value[("group_by_fold", "buildings_level", None)] == pytest.approx(0.2)
    # Feature rows come first, largest first.
    assert figures["level"].to_list()[:3] == ["feature"] * 3
    assert figures.filter(pl.col("level") == "feature")["mean_abs_contribution"].to_list()[0] == (
        pytest.approx(0.3)
    )


def test_the_summary_of_a_real_run_fits_its_schema(explained: contributions.Explained) -> None:
    figures = contributions.summary(explained.contributions)
    assert figures.filter(pl.col("level") == "feature").height == len(MODEL_FEATURES)
    assert figures.filter(pl.col("level") == "group").height == len(FEATURE_GROUPS)
    assert figures.filter(pl.col("level") == "group_by_fold").height == 5 * len(FEATURE_GROUPS)


def test_the_module_does_not_shadow_the_shap_package() -> None:
    import importlib.util

    assert importlib.util.find_spec("wardpop.evaluate.shap") is None


# run_contributions and `wardpop evaluate --step contributions`, on synthetic files ----------


def test_run_contributions_writes_summary_wards_contributions_and_meta(
    national_files: Path, wards: pl.DataFrame
) -> None:
    run = contributions.run_contributions()
    folder = national_files / "contributions"
    schemas.CONTRIBUTION_SUMMARY.validate(pl.read_parquet(run.path))
    per_ward = pl.read_parquet(folder / "contributions_district_5fold_wards.parquet")
    schemas.WARD_CONTRIBUTIONS.validate(per_ward)
    assert per_ward.height == wards.height
    long = pl.read_parquet(folder / "contributions_district_5fold.parquet")
    schemas.FEATURE_CONTRIBUTIONS.validate(long)
    meta = json.loads(run.path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["largest_relative_difference_from_stored"] <= 1e-9
    assert [s["fold"] for s in meta["selected"]] == [0, 1, 2, 3, 4]
    text = contributions.contributions_markdown(run)
    assert "Night lights" in text and "Fold 4" in text


def test_run_contributions_refuses_predictions_from_another_model(
    national_files: Path, nested: tuning.Nested
) -> None:
    path = national_files / "predictions" / "gbm_national_district_5fold.parquet"
    stored_predictions(nested).with_columns(pl.col("predicted") * 1.01).write_parquet(path)
    with pytest.raises(ContributionsError, match="not the published model"):
        contributions.run_contributions()


def test_run_contributions_refuses_a_setting_outside_the_fixed_search(
    national_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = tuple(dataclasses.replace(s, rounds=s.rounds + 1) for s in TINY)
    monkeypatch.setattr(tuning, "search_settings", lambda: changed)
    with pytest.raises(ContributionsError, match="fixed search"):
        contributions.run_contributions()


def test_run_contributions_refuses_changed_feature_groups(
    national_files: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from wardpop.evaluate import ablation

    groups = {**FEATURE_GROUPS, "terrain": FEATURE_GROUPS["terrain"][::-1]}
    monkeypatch.setattr(ablation, "FEATURE_GROUPS", groups)
    with pytest.raises(ContributionsError, match="M26"):
        contributions.run_contributions()


def test_evaluate_contributions_writes_the_results_section(national_files: Path) -> None:
    result = CliRunner().invoke(app, ["evaluate", "--step", "contributions"])
    assert result.exit_code == 0, result.output
    text = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "Tree SHAP values" in text


def test_evaluate_refuses_t33_on_another_scheme() -> None:
    result = CliRunner().invoke(
        app, ["evaluate", "--step", "contributions", "--scheme", "province_lopo"]
    )
    assert result.exit_code == 2
