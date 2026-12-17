"""National model and nested search tests, on synthetic wards only. No real population is read.

The main claim is that the search for an outer fold never sees that fold's districts. It is
proved by watching: a recording model logs the wards of every training set it is given and of
every set it predicts, and a spy logs the wards behind every selection score. An audit then
checks the log. Three planted faults (a leaky outer split, selection on the held-out fold, and
inner folds that ignore districts) each make the audit report a violation, so the test can fail.
"""

import hashlib
import json
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandera.errors
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines, gbm, tuning
from wardpop.models.baselines import TARGET

# 10 districts in 3 synthetic provinces. Province 1 stands for the Western Cape (code "1").
SIZES = (30, 25, 20, 35, 30, 25, 20, 30, 25, 20)
PROVINCE_OF_DISTRICT = (1, 1, 1, 2, 2, 2, 2, 3, 3, 3)

TINY = (
    tuning.Setting(0, 2, 4, 10, 0.1, 30, 0.9, 0.8, 1.0),
    tuning.Setting(1, 3, 8, 20, 0.1, 60, 0.7, 1.0, 0.0),
)
STUBS = tuple(tuning.Setting(i, 2, 4, 10, 0.1, 10, 0.9, 1.0, 0.0) for i in range(3))


def _wards(seed: int = 0) -> pl.DataFrame:
    """Synthetic wards with every allow-listed feature, the fold columns and a population."""
    rng = np.random.default_rng(seed)
    n = sum(SIZES)
    district = np.repeat(np.arange(len(SIZES)), SIZES)
    province = np.array([PROVINCE_OF_DISTRICT[d] for d in district])
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    area = rng.uniform(1.0, 500.0, n)
    count = rng.uniform(100.0, 20000.0, n)
    data["ward_area_km2"] = area
    data["building_count"] = count
    data[TARGET] = 3.0 * count * rng.lognormal(0.0, 0.2, n)
    data["ward_id"] = [f"{p}{i:07d}" for i, p in enumerate(province)]
    data["boundary_year"] = [2020] * n
    data["district_code"] = [f"D{d}" for d in district]
    data["province_code"] = [str(p) for p in province]
    data["muni_code"] = [f"M{d}{i % 2}" for i, d in enumerate(district)]
    data["district_5fold"] = district % 5
    data["province_lopo"] = province - 1
    data["random_5fold"] = [i % 5 for i in range(n)]
    return pl.DataFrame(data).with_columns(
        pl.col("boundary_year").cast(pl.Int16),
        *(pl.col(c).cast(pl.Int8) for c in ("district_5fold", "province_lopo", "random_5fold")),
    )


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return _wards()


# Watching which rows each fit and each score receive -----------------------------------------


@dataclass(frozen=True)
class Event:
    kind: str  # "outer", "fit", "predict" or "score"
    wards: frozenset[str]
    fit: int = -1  # the fit a "fit" or "predict" event belongs to
    candidate: int = -1  # the setting a fit used
    fold: int = -1  # the outer fold an "outer" event opens


class Recorder:
    """A stand-in model that logs its rows, and spies that log the outer splits and scores."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.fits = 0

    def fitter(self, train: pl.DataFrame, setting: tuning.Setting) -> tuning.Predictor:
        assert TARGET in train.columns
        number = self.fits
        self.fits += 1
        self.events.append(
            Event("fit", frozenset(train["ward_id"].to_list()), number, setting.candidate)
        )
        ratio = float((train[TARGET] / train["building_count"]).median())

        def predict(rows: pl.DataFrame) -> list[float]:
            assert TARGET not in rows.columns
            self.events.append(Event("predict", frozenset(rows["ward_id"].to_list()), number))
            scale = ratio * (1 + 0.05 * setting.candidate)
            return [scale * c for c in rows["building_count"].to_list()]

        return predict

    def watch(
        self,
        monkeypatch: pytest.MonkeyPatch,
        outer_split: Callable[[pl.DataFrame, str, int], tuple[pl.DataFrame, pl.DataFrame]]
        | None = None,
    ) -> None:
        split_rows = tuning._outer_split if outer_split is None else outer_split
        real_score = tuning.selection_score

        def split(rows: pl.DataFrame, scheme: str, fold: int) -> tuple[pl.DataFrame, pl.DataFrame]:
            # The true held-out wards, worked out here, whatever the split function returns.
            held = frozenset(rows.filter(pl.col(scheme) == fold)["ward_id"].to_list())
            self.events.append(Event("outer", held, fold=fold))
            return split_rows(rows, scheme, fold)

        def score(scored: pl.DataFrame) -> float:
            self.events.append(Event("score", frozenset(scored["ward_id"].to_list())))
            return real_score(scored)

        monkeypatch.setattr(tuning, "_outer_split", split)
        monkeypatch.setattr(tuning, "selection_score", score)

    def segments(self) -> list[tuple[Event, list[Event]]]:
        out: list[tuple[Event, list[Event]]] = []
        for event in self.events:
            if event.kind == "outer":
                out.append((event, []))
            else:
                out[-1][1].append(event)
        return out


def _violations(recorder: Recorder, district_of: dict[str, str], grouped: bool) -> list[str]:
    """Every way the logged rows break the nested rules. Empty means no leak was seen."""
    problems: list[str] = []
    trained: dict[int, frozenset[str]] = {}
    for opened, events in recorder.segments():
        fold, held = opened.fold, opened.wards
        held_districts = {district_of[w] for w in held}
        fits = [e.fit for e in events if e.kind == "fit"]
        final = fits[-1] if fits else None
        for e in events:
            districts = {district_of[w] for w in e.wards}
            if e.kind == "fit":
                trained[e.fit] = e.wards
                if e.wards & held:
                    problems.append(f"fold {fold}: fit {e.fit} trained on held-out wards")
                if grouped and districts & held_districts:
                    problems.append(f"fold {fold}: fit {e.fit} trained on a held-out district")
            elif e.kind == "score":
                if e.wards & held:
                    problems.append(f"fold {fold}: a selection score used held-out wards")
                if grouped and districts & held_districts:
                    problems.append(f"fold {fold}: a selection score used a held-out district")
            elif e.kind == "predict":
                own = {district_of[w] for w in trained[e.fit]}
                if e.fit == final:
                    if e.wards != held:
                        problems.append(f"fold {fold}: the refit predicted other wards")
                    if grouped and districts & own:
                        problems.append(f"fold {fold}: the refit predicted a district it saw")
                else:
                    if e.wards & held or (grouped and districts & held_districts):
                        problems.append(f"fold {fold}: an inner model predicted held-out wards")
                    if districts & own:
                        problems.append(
                            f"fold {fold}: inner fit {e.fit} predicted its own district"
                        )
    return problems


def _district_of(table: pl.DataFrame) -> dict[str, str]:
    return dict(zip(table["ward_id"].to_list(), table["district_code"].to_list(), strict=True))


@pytest.mark.parametrize(
    ("scheme", "folds", "inner"),
    [("district_5fold", 5, 4), ("province_lopo", 3, 5), ("random_5fold", 5, 5)],
)
def test_the_search_never_sees_the_held_out_districts(
    table: pl.DataFrame, monkeypatch: pytest.MonkeyPatch, scheme: str, folds: int, inner: int
) -> None:
    recorder = Recorder()
    recorder.watch(monkeypatch)
    nested = tuning.nested_out_of_fold(table, scheme, STUBS, recorder.fitter)
    grouped = scheme in tuning.GROUPED_SCHEMES
    assert _violations(recorder, _district_of(table), grouped) == []
    # The log is not empty by accident: every fit, prediction and score was seen.
    segments = recorder.segments()
    assert len(segments) == folds
    for opened, events in segments:
        kinds = [e.kind for e in events]
        assert kinds.count("fit") == len(STUBS) * inner + 1
        assert kinds.count("predict") == len(STUBS) * inner + 1
        assert kinds.count("score") == len(STUBS)
        held = opened.wards
        # Each selection score covered every outer training ward once.
        training = frozenset(table["ward_id"].to_list()) - held
        assert all(e.wards == training for e in events if e.kind == "score")
        # The refit trained on all outer training wards, with the winning setting.
        refit = [e for e in events if e.kind == "fit"][-1]
        assert refit.wards == training
        winner = nested.search.filter((pl.col("outer_fold") == opened.fold) & pl.col("selected"))[
            "candidate"
        ].item()
        assert refit.candidate == winner


def _leaky_split(rows: pl.DataFrame, scheme: str, fold: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Fault 1: the outer training set keeps the held-out wards."""
    return rows, rows.filter(pl.col(scheme) == fold).sort("ward_id")


def _search_on_the_held_out_fold(
    train: pl.DataFrame,
    held_out: pl.DataFrame,
    settings: tuple[tuning.Setting, ...],
    fit: tuning.Fitter,
    grouped: bool = True,
) -> pl.DataFrame:
    """Fault 2: plain (not nested) cross-validation, choosing settings on the held-out fold."""
    rows = []
    for setting in settings:
        predict = fit(train.select("ward_id", TARGET, *MODEL_FEATURES), setting)
        scored = pl.DataFrame(
            {
                "ward_id": held_out["ward_id"],
                "actual": held_out[TARGET],
                "predicted": predict(held_out.select("ward_id", *MODEL_FEATURES)),
            }
        )
        rows.append(
            {
                **setting.as_dict(),
                "inner_folds": 2,
                "inner_wards": scored.height,
                "score": tuning.selection_score(scored),
            }
        )
    return pl.DataFrame(rows)


@pytest.mark.parametrize("fault", ["leaky outer split", "selection on held-out", "random inner"])
def test_the_audit_catches_a_planted_leak(
    table: pl.DataFrame, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    # The run-time guard is switched off here, so only the watching test stands in the way.
    monkeypatch.setattr(tuning, "_check_apart", lambda *args: None)
    recorder = Recorder()
    if fault == "leaky outer split":
        recorder.watch(monkeypatch, outer_split=_leaky_split)
    else:
        recorder.watch(monkeypatch)
    if fault == "selection on held-out":
        monkeypatch.setattr(tuning, "search", _search_on_the_held_out_fold)
    if fault == "random inner":
        monkeypatch.setattr(tuning, "INNER_SCHEME", "random_5fold")
    tuning.nested_out_of_fold(table, "district_5fold", STUBS, recorder.fitter)
    assert _violations(recorder, _district_of(table), grouped=True) != []


@pytest.mark.parametrize(
    ("fault", "message"),
    [("leaky outer split", "outer training set"), ("random inner", "inner folds")],
)
def test_the_guard_stops_a_leaky_split(
    table: pl.DataFrame, monkeypatch: pytest.MonkeyPatch, fault: str, message: str
) -> None:
    if fault == "leaky outer split":
        monkeypatch.setattr(tuning, "_outer_split", _leaky_split)
    else:
        monkeypatch.setattr(tuning, "INNER_SCHEME", "random_5fold")
    with pytest.raises(tuning.TuningError, match=message):
        tuning.nested_out_of_fold(table, "district_5fold", STUBS, Recorder().fitter)


def test_guard_rules() -> None:
    a = pl.DataFrame({"ward_id": ["10000001"], "district_code": ["D1"]})
    same_district = pl.DataFrame({"ward_id": ["10000002"], "district_code": ["D1"]})
    other = pl.DataFrame({"ward_id": ["10000003"], "district_code": ["D2"]})
    with pytest.raises(tuning.TuningError, match="held-out wards"):
        tuning._check_apart(a, a, False, "x")
    with pytest.raises(tuning.TuningError, match="held-out districts"):
        tuning._check_apart(a, same_district, True, "x")
    tuning._check_apart(a, same_district, False, "x")  # the random scheme shares districts
    tuning._check_apart(a, other, True, "x")


# With the real model: held-out rows do not move the search ---------------------------------


def _perturb(table: pl.DataFrame, district_fold: int) -> pl.DataFrame:
    """Population times 100 and every feature replaced, for the wards of one district fold."""
    mask = pl.col("district_5fold") == district_fold
    return table.with_columns(
        pl.when(mask).then(pl.col(TARGET) * 100).otherwise(pl.col(TARGET)).alias(TARGET),
        *(
            pl.when(mask).then(pl.col(name).reverse() + 7.0).otherwise(pl.col(name)).alias(name)
            for name in MODEL_FEATURES
        ),
    )


@pytest.fixture(scope="module")
def real_runs(table: pl.DataFrame) -> dict[str, tuning.Nested]:
    return {
        "as is": tuning.nested_out_of_fold(table, "district_5fold", TINY),
        "fold 2 changed": tuning.nested_out_of_fold(_perturb(table, 2), "district_5fold", TINY),
    }


def test_a_held_out_folds_rows_never_move_its_search(real_runs: dict[str, tuning.Nested]) -> None:
    before = real_runs["as is"].search.filter(pl.col("outer_fold") == 2)
    after = real_runs["fold 2 changed"].search.filter(pl.col("outer_fold") == 2)
    assert before.equals(after)  # same scores to the last bit, same winner


def test_a_training_folds_rows_do_move_the_search(real_runs: dict[str, tuning.Nested]) -> None:
    # Positive control: fold 2 is training data for fold 0, so fold 0's scores must change.
    before = real_runs["as is"].search.filter(pl.col("outer_fold") == 0)["score"]
    after = real_runs["fold 2 changed"].search.filter(pl.col("outer_fold") == 0)["score"]
    assert before.to_list() != after.to_list()


def test_a_held_out_population_never_reaches_its_predictions(table: pl.DataFrame) -> None:
    changed = table.with_columns(
        pl.when(pl.col("district_5fold") == 1)
        .then(pl.col(TARGET) * 100)
        .otherwise(pl.col(TARGET))
        .alias(TARGET)
    )
    a = tuning.nested_out_of_fold(table, "district_5fold", TINY).predictions
    b = tuning.nested_out_of_fold(changed, "district_5fold", TINY).predictions
    assert a.filter(pl.col("fold") == 1).equals(b.filter(pl.col("fold") == 1))
    assert not a.filter(pl.col("fold") != 1).equals(b.filter(pl.col("fold") != 1))


def test_every_ward_gets_one_prediction_from_its_own_fold(
    table: pl.DataFrame, real_runs: dict[str, tuning.Nested]
) -> None:
    out = real_runs["as is"].predictions
    assert out["ward_id"].to_list() == sorted(table["ward_id"].to_list())
    joined = out.join(table.select("ward_id", pl.col("district_5fold").alias("true")), on="ward_id")
    assert (joined["fold"] == joined["true"]).all()
    assert (out["predicted"] > 0).all()


def test_the_search_table_fits_its_schema(real_runs: dict[str, tuning.Nested]) -> None:
    search = (
        real_runs["as is"]
        .search.with_columns(
            pl.lit("district_5fold").alias("scheme"), pl.col("inner_folds").cast(pl.Int8)
        )
        .select(*schemas.NATIONAL_SEARCH.columns)
    )
    schemas.NATIONAL_SEARCH.validate(search)
    assert search.height == 5 * len(TINY)
    assert (search["inner_folds"] == 4).all()


def test_the_schema_refuses_two_winners_or_a_worse_winner(
    real_runs: dict[str, tuning.Nested],
) -> None:
    search = (
        real_runs["as is"]
        .search.with_columns(
            pl.lit("district_5fold").alias("scheme"), pl.col("inner_folds").cast(pl.Int8)
        )
        .select(*schemas.NATIONAL_SEARCH.columns)
    )
    two = search.with_columns(
        pl.when(pl.col("outer_fold") == 0)
        .then(True)
        .otherwise(pl.col("selected"))
        .alias("selected")
    )
    worse = search.with_columns(
        pl.when(pl.col("outer_fold") == 0)
        .then(~pl.col("selected"))
        .otherwise(pl.col("selected"))
        .alias("selected")
    )
    for bad in (two, worse):
        with pytest.raises((pandera.errors.SchemaError, pandera.errors.SchemaErrors)):
            schemas.NATIONAL_SEARCH.validate(bad)


# The fixed search space ---------------------------------------------------------------------

# Pinned here as well as in config.py, so changing both together still fails a test.
FIXED_SEARCH_SHA256 = "d12ba45a556370f676408ba9e434848d67dcd52b5321df19356f527ccf19c086"


def test_the_search_space_is_the_one_fixed_in_m24() -> None:
    settings = tuning.search_settings()
    assert len(settings) == config.NATIONAL_SEARCH_SETTINGS == 30
    assert tuning.search_sha256(settings) == config.NATIONAL_SEARCH_SHA256 == FIXED_SEARCH_SHA256
    assert config.NATIONAL_SEARCH_SEED == 2022
    assert config.NATIONAL_INNER_SCHEME == "district_5fold"
    assert config.NATIONAL_SELECTION_METRIC == tuning.SELECTION_METRIC == "mean_abs_log_error"
    assert config.NATIONAL_TIE_BREAK == tuning.TIE_BREAK


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("NATIONAL_INNER_SCHEME", "random_5fold"),
        ("NATIONAL_SELECTION_METRIC", "median_abs_pct_error"),
        ("NATIONAL_TIE_BREAK", "lower_setting_number"),
        ("NATIONAL_FIXED_PARAMS", {**config.NATIONAL_FIXED_PARAMS, "seed": 1}),
    ],
)
def test_the_hash_covers_every_fixed_rule(
    monkeypatch: pytest.MonkeyPatch, name: str, value: object
) -> None:
    settings = tuning.search_settings()
    monkeypatch.setattr(config, name, value)
    assert tuning.search_sha256(settings) != FIXED_SEARCH_SHA256


def test_a_rule_name_the_code_does_not_implement_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "NATIONAL_SELECTION_METRIC", "median_abs_pct_error")
    with pytest.raises(tuning.TuningError, match="implements"):
        tuning.run_national("district_5fold", track=False)


def test_the_committed_results_file_has_every_national_section() -> None:
    # The real run writes into these markers; without them it stops after writing its files.
    doc = (Path(__file__).resolve().parents[2] / "docs" / "results.md").read_text(encoding="utf-8")
    for scheme in config.NATIONAL_SCHEMES:
        key = tuning.results_key(scheme)
        start, end = f"<!-- {key}:start -->", f"<!-- {key}:end -->"
        assert doc.count(start) == 1 and doc.count(end) == 1, key
        assert doc.index(start) < doc.index(end), key
        baselines.replace_section(doc, key, "body")  # the CLI's own writer accepts it


def test_every_setting_follows_the_written_rules() -> None:
    settings = tuning.search_settings()
    space = config.NATIONAL_SEARCH_SPACE
    keys = {
        (
            s.max_depth,
            s.min_data_in_leaf,
            s.learning_rate,
            s.rounds,
            s.feature_fraction,
            s.bagging_fraction,
            s.lambda_l2,
        )
        for s in settings
    }
    assert len(keys) == 30
    for number, s in enumerate(settings):
        assert s.candidate == number
        assert s.max_depth in space["max_depth"]
        assert s.num_leaves == 2**s.max_depth
        assert s.min_data_in_leaf in space["min_data_in_leaf"]
        assert s.learning_rate in space["learning_rate"]
        assert any(math.isclose(s.rounds * s.learning_rate, b) for b in space["step_budget"])
        assert s.feature_fraction in space["feature_fraction"]
        assert s.bagging_fraction in space["bagging_fraction"]
        assert s.lambda_l2 in space["lambda_l2"]
        params = s.params()
        assert params["objective"] == "regression_l1"
        assert not any("early_stopping" in k or "n_iter_no_change" in k for k in params)
        assert 100 <= s.rounds <= 2000


def test_the_draw_follows_the_sha256_rule_by_hand() -> None:
    space = config.NATIONAL_SEARCH_SPACE
    first = {
        name: values[int(hashlib.sha256(f"2022:0:{name}".encode()).hexdigest(), 16) % len(values)]
        for name, values in space.items()
    }
    s = tuning.search_settings()[0]
    assert (s.max_depth, s.min_data_in_leaf, s.learning_rate) == (
        first["max_depth"],
        first["min_data_in_leaf"],
        first["learning_rate"],
    )
    assert s.rounds == round(first["step_budget"] / first["learning_rate"])
    assert tuning.search_settings() == tuning.search_settings()


def test_the_pilot_settings_are_unchanged() -> None:
    # M19: the pilot settings stay as written in T2.2; the national search does not touch them.
    assert config.PILOT_LGBM_ROUNDS == 300
    assert dict(config.PILOT_LGBM_PARAMS) == {
        "objective": "regression_l1",
        "learning_rate": 0.05,
        "num_leaves": 8,
        "max_depth": 3,
        "min_data_in_leaf": 20,
        "bagging_fraction": 0.8,
        "bagging_freq": 1,
        "feature_fraction": 0.8,
        "lambda_l2": 1.0,
        "seed": 2022,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 4,
        "verbosity": -1,
    }


def test_selection_score_by_hand() -> None:
    scored = pl.DataFrame(
        {"ward_id": ["a", "b"], "actual": [100.0, 200.0], "predicted": [110.0, 100.0]}
    )
    expected = (abs(math.log(1.1)) + abs(math.log(0.5))) / 2
    assert math.isclose(tuning.selection_score(scored), expected)


def test_selection_lowest_score_then_fewer_leaves_then_lower_number() -> None:
    settings = (
        tuning.Setting(0, 4, 16, 20, 0.05, 200, 0.7, 0.8, 1.0),
        tuning.Setting(1, 2, 4, 20, 0.05, 200, 0.7, 0.8, 1.0),
        tuning.Setting(2, 2, 4, 20, 0.05, 200, 0.7, 0.8, 1.0),
        tuning.Setting(3, 2, 4, 20, 0.05, 200, 0.7, 0.8, 1.0),
    )
    scores = pl.DataFrame({"candidate": [0, 1, 2, 3], "score": [0.30, 0.30, 0.30, 0.31]})
    assert tuning.select(scores, settings) == 1  # tie at 0.30: fewer leaves, then lower number
    lower = scores.with_columns(pl.Series("score", [0.29, 0.30, 0.30, 0.31]))
    assert tuning.select(lower, settings) == 0  # a lower score beats fewer leaves


def test_inner_scores_match_a_hand_recomputation(table: pl.DataFrame) -> None:
    recorder = Recorder()
    scores = tuning.search(
        table.filter(pl.col("district_5fold") != 0),
        table.filter(pl.col("district_5fold") == 0),
        STUBS[:1],
        recorder.fitter,
    )
    train = table.filter(pl.col("district_5fold") != 0)
    errors = []
    for inner in (1, 2, 3, 4):
        fit_rows = train.filter(pl.col("district_5fold") != inner)
        ratio = float((fit_rows[TARGET] / fit_rows["building_count"]).median())
        for row in train.filter(pl.col("district_5fold") == inner).iter_rows(named=True):
            errors.append(abs(math.log(ratio * row["building_count"]) - math.log(row[TARGET])))
    assert math.isclose(scores["score"].item(), sum(errors) / len(errors))
    assert scores["inner_wards"].item() == train.height


# Shuffled-target check, national -----------------------------------------------------------


def test_national_shuffled_check_passes_without_a_leak(table: pl.DataFrame) -> None:
    check = tuning.shuffled_target_check(table, "district_5fold", TINY)
    assert check["passes"] is True


def test_national_shuffled_check_fails_when_a_feature_leaks_the_target(
    table: pl.DataFrame,
) -> None:
    shuffled = gbm.shuffle_population(table)
    leak = dict(zip(shuffled["ward_id"], shuffled[TARGET], strict=True))
    leaky = table.with_columns(
        (
            pl.col("ward_id").replace_strict(leak, return_dtype=pl.Float64)
            / pl.col("ward_area_km2")
        ).alias("lights_sum")
    )
    check = tuning.shuffled_target_check(leaky, "district_5fold", TINY)
    assert check["passes"] is False


# Inputs ---------------------------------------------------------------------------------------


def _folds(table: pl.DataFrame) -> pl.DataFrame:
    return table.select(
        "ward_id",
        "boundary_year",
        "district_code",
        "province_code",
        "district_5fold",
        "province_lopo",
        "random_5fold",
    )


def test_a_pilot_sized_features_table_is_refused(table: pl.DataFrame) -> None:
    pilot = table.filter(pl.col("province_code") == "1").drop(
        "district_code", "province_code", "province_lopo", "random_5fold"
    )
    with pytest.raises(tuning.TuningError, match="lacks"):
        tuning.with_fold_columns(pilot, _folds(table))


def test_fold_columns_are_added_once(table: pl.DataFrame) -> None:
    bare = table.drop("district_code", "province_code", "province_lopo", "random_5fold")
    out = tuning.with_fold_columns(bare, _folds(table))
    assert out.height == table.height
    assert {"district_code", "province_code", "district_5fold"} <= set(out.columns)


@pytest.mark.parametrize("scheme", ["pilot_wc", "made_up"])
def test_other_schemes_are_refused(scheme: str) -> None:
    with pytest.raises(tuning.TuningError, match="M13"):
        tuning.run_national(scheme, track=False)
    with pytest.raises(tuning.TuningError, match="M13"):
        tuning.load_national_table(scheme)


def test_a_changed_search_space_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", "0" * 64)
    with pytest.raises(tuning.TuningError, match="M24"):
        tuning.run_national("district_5fold", track=False)


# run_national and `wardpop train --model national`, on synthetic files -------------------


@pytest.fixture
def national_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pl.DataFrame:
    """A synthetic national setup: table, fake data files, matching stored baselines."""
    from wardpop.validation import folds as folds_module
    from wardpop.validation.folds import FoldHashes

    table = _wards()
    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    (processed / "predictions").mkdir(parents=True)
    interim.mkdir(parents=True)
    (processed / "features.parquet").write_bytes(b"features")
    (interim / baselines.POPULATION_FILE).write_bytes(b"population")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "results.md").write_text(
        "x\n<!-- national:district_5fold:start -->\n<!-- national:district_5fold:end -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(tuning, "load_national_table", lambda scheme: table)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)
    # The CLI runs the fixed space; here a tiny one stands in for it, with its own hash.
    monkeypatch.setattr(tuning, "search_settings", lambda: TINY)
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", tuning.search_sha256(TINY))

    stored = baselines.out_of_fold(table, "district_5fold")
    stored.write_parquet(processed / "predictions" / "baselines_national_district_5fold.parquet")
    meta = {
        "folds_file_sha256": fake.file_sha256,
        "folds_content_sha256": fake.content_sha256,
        "features_sha256": baselines._sha256(processed / "features.parquet"),
        "population_sha256": baselines._sha256(interim / baselines.POPULATION_FILE),
        "baselines_code_sha256": baselines.code_sha256(),
    }
    (processed / "predictions" / "baselines_national_district_5fold.meta.json").write_text(
        json.dumps(meta), encoding="utf-8"
    )
    return table


def test_run_national_writes_predictions_search_and_meta(national_files: pl.DataFrame) -> None:
    run = tuning.run_national("district_5fold", track=False)
    assert run.path.is_file()
    predictions = pl.read_parquet(run.path)
    schemas.MODEL_PREDICTIONS.validate(predictions)
    assert predictions.height == national_files.height
    search = pl.read_parquet(run.path.with_name("gbm_national_district_5fold_search.parquet"))
    schemas.NATIONAL_SEARCH.validate(search)
    assert search.height == 5 * len(TINY)
    assert run.results["baseline"].to_list() == ["LightGBM", *baselines.BASELINES]
    outside = national_files.filter(pl.col("province_code") != "1").height
    assert (run.results_without_western_cape["wards"] == outside).all()
    assert outside < national_files.height
    meta = json.loads(run.path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["features_used"] == list(MODEL_FEATURES)
    assert meta["fixed_search"] is True  # the stand-in space went through the hash check
    assert meta["fits_model"] == 5 * (len(TINY) * 4 + 1)
    assert meta["fits_with_shuffled_check"] == 2 * meta["fits_model"]
    assert meta["shuffled_target_check"]["passes"] is True
    assert [s["fold"] for s in meta["selected"]] == [0, 1, 2, 3, 4]


def test_run_national_logs_to_mlflow(national_files: pl.DataFrame) -> None:
    run = tuning.run_national("district_5fold", track=True)
    assert len(str(run.meta["mlflow_run_id"])) == 32
    assert (config.REPO_ROOT / "mlruns" / "mlflow.db").is_file()


def test_run_national_refuses_stale_baselines(national_files: pl.DataFrame) -> None:
    meta_path = config.PROCESSED_DIR / "predictions" / "baselines_national_district_5fold.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["features_sha256"] = "older"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(gbm.ModelError, match="features_sha256"):
        tuning.run_national("district_5fold", track=False)
    assert not (
        config.PROCESSED_DIR / "predictions" / "gbm_national_district_5fold.parquet"
    ).exists()


def test_run_national_refuses_baselines_for_other_wards(national_files: pl.DataFrame) -> None:
    path = config.PROCESSED_DIR / "predictions" / "baselines_national_district_5fold.parquet"
    pl.read_parquet(path).filter(pl.col("ward_id") != national_files["ward_id"][0]).write_parquet(
        path
    )
    with pytest.raises(tuning.TuningError, match="other wards"):
        tuning.run_national("district_5fold", track=False)


def test_run_national_refuses_baselines_missing_a_row(national_files: pl.DataFrame) -> None:
    path = config.PROCESSED_DIR / "predictions" / "baselines_national_district_5fold.parquet"
    pl.read_parquet(path).filter(pl.col("baseline") != "B0b").write_parquet(path)
    with pytest.raises(tuning.TuningError, match="lack B0b"):
        tuning.run_national("district_5fold", track=False)


def test_train_national_writes_the_results_section(national_files: pl.DataFrame) -> None:
    result = CliRunner().invoke(
        app, ["train", "--model", "national", "--scheme", "district_5fold", "--no-track"]
    )
    assert result.exit_code == 0, result.output
    assert "National model, district-grouped 5-fold (primary)" in result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert f"| LightGBM | {national_files.height} |" in doc
    outside = national_files.filter(pl.col("province_code") != "1").height
    assert f"| LightGBM | {outside} |" in doc
    assert "Without the Western Cape" in doc
    assert "Shuffled-target check passes" in doc


def test_a_failed_shuffled_check_is_reported_even_if_results_cannot_be_written(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing = {
        "model_median_abs_pct_error": 0.1,
        "b0b_median_abs_pct_error": 0.5,
        "margin": 0.02,
        "passes": False,
    }
    monkeypatch.setattr(tuning, "shuffled_target_check", lambda *args: failing)
    (config.REPO_ROOT / "docs" / "results.md").write_text("no markers\n", encoding="utf-8")
    result = CliRunner().invoke(
        app, ["train", "--model", "national", "--scheme", "district_5fold", "--no-track"]
    )
    assert result.exit_code == 1
    assert "shuffled-target check FAILED" in result.output
    assert "results not written" in result.output


@pytest.fixture
def lopo_files(national_files: pl.DataFrame) -> pl.DataFrame:
    """The national setup plus stored baselines and a results block for province_lopo."""
    predictions = config.PROCESSED_DIR / "predictions"
    stored = baselines.out_of_fold(national_files, "province_lopo")
    stored.write_parquet(predictions / "baselines_national_province_lopo.parquet")
    shutil.copy(
        predictions / "baselines_national_district_5fold.meta.json",
        predictions / "baselines_national_province_lopo.meta.json",
    )
    (config.REPO_ROOT / "docs" / "results.md").write_text(
        "x\n<!-- national:district_5fold:start -->\n<!-- national:district_5fold:end -->\n"
        "<!-- national:province_lopo:start -->\n<!-- national:province_lopo:end -->\n",
        encoding="utf-8",
    )
    return national_files


def _province_lopo_block(doc: str) -> str:
    start, end = "<!-- national:province_lopo:start -->", "<!-- national:province_lopo:end -->"
    return doc.split(start, 1)[1].split(end, 1)[0]


def test_train_province_lopo_puts_the_province_table_in_its_own_block(
    lopo_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    from wardpop.evaluate import province_lopo

    marker = "PROVINCE-LOPO-TABLE-MARKER"
    monkeypatch.setattr(province_lopo, "province_lopo_markdown", lambda: marker)
    result = CliRunner().invoke(
        app, ["train", "--model", "national", "--scheme", "province_lopo", "--no-track"]
    )
    assert result.exit_code == 0, result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert marker in _province_lopo_block(doc)
    assert doc.count(marker) == 1
    district_block = doc.split("<!-- national:district_5fold:start -->", 1)[1]
    assert marker not in district_block.split("<!-- national:district_5fold:end -->", 1)[0]


def test_train_province_lopo_stops_with_code_2_when_the_province_table_fails(
    lopo_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    from wardpop.evaluate import province_lopo
    from wardpop.evaluate.errors import ErrorsError

    def fail() -> str:
        raise ErrorsError("province table inputs are missing")

    monkeypatch.setattr(province_lopo, "province_lopo_markdown", fail)
    result = CliRunner().invoke(
        app, ["train", "--model", "national", "--scheme", "province_lopo", "--no-track"]
    )
    assert result.exit_code == 2
    assert "train stopped: province table inputs are missing" in result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert _province_lopo_block(doc).strip() == ""


def test_train_national_refuses_the_pilot_scheme() -> None:
    result = CliRunner().invoke(app, ["train", "--model", "national", "--scheme", "pilot_wc"])
    assert result.exit_code == 2
    assert "M13" in result.output
