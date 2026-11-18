"""Pilot interval tests on synthetic wards only. No real population is read here.

Three of these tests know the true coverage in advance:

- with exchangeable scores, split-conformal covers a new score with probability exactly
  k / (n + 1), where k = ceil((n + 1) x level);
- with a model that predicts the true median, the scores are the noise itself, so the true
  coverage of a width q is P(|noise| <= q), known in closed form for normal noise;
- with one district shifted away from the rest, its coverage must collapse, which shows the
  per-district figures can catch a district unlike the others.
"""

import json
import math
from pathlib import Path

import numpy as np
import pandera.errors
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines, conformal, gbm

SIZES = (116, 90, 70, 60, 45, 25)  # 406 wards in 6 districts, a spread like the pilot's
SIGMA = 0.3  # standard deviation of the log noise
PEOPLE_PER_BUILDING = 3.0


def _wards(
    sizes: tuple[int, ...] = SIZES, seed: int = 0, shift: dict[int, float] | None = None
) -> pl.DataFrame:
    """Synthetic wards. The median population is 3 x building count; log noise is N(0, SIGMA).

    `shift` adds a fixed log offset to every ward of a district, which no feature explains.
    """
    rng = np.random.default_rng(seed)
    n = sum(sizes)
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    count = rng.uniform(100.0, 20000.0, n)
    data["ward_area_km2"] = rng.uniform(1.0, 500.0, n)
    data["building_count"] = count
    fold = np.repeat(np.arange(len(sizes)), sizes)
    offset = np.array([(shift or {}).get(int(f), 0.0) for f in fold])
    data["population"] = PEOPLE_PER_BUILDING * count * np.exp(rng.normal(0, SIGMA, n) + offset)
    data["ward_id"] = [f"1{i:07d}" for i in range(n)]
    data["pilot_wc"] = fold
    data["muni_code"] = [f"M{f}{i % 3}" for i, f in enumerate(fold)]
    return pl.DataFrame(data).with_columns(pl.col("pilot_wc").cast(pl.Int8))


def _oracle(train: pl.DataFrame) -> conformal.Predictor:
    """A model that already knows the true median and ignores its training rows."""

    def predict(rows: pl.DataFrame) -> list[float]:
        return [PEOPLE_PER_BUILDING * c for c in rows["building_count"].to_list()]

    return predict


def _districts(table: pl.DataFrame) -> pl.DataFrame:
    return table.select(
        "ward_id", ("D" + pl.col("pilot_wc").cast(pl.String)).alias("district_code")
    )


# The rank rule ----------------------------------------------------------------------------


def test_rank_by_hand() -> None:
    assert conformal.conformal_rank(19) == 18  # 20 x 0.9 = 18
    assert conformal.conformal_rank(24) == 23  # 25 x 0.9 = 22.5, rounded up
    assert conformal.conformal_rank(29) == 27  # 30 x 0.9 = 27
    assert conformal.conformal_rank(10) == 10  # 11 x 0.9 = 9.9
    assert conformal.conformal_rank(9) == 9  # the fewest scores that give a finite 90% width
    assert conformal.conformal_rank(4, level=0.8) == 4
    # 100 x 0.55 is 55.00000000000001 in floating point; the slack keeps the rank at 55.
    assert conformal.conformal_rank(99, level=0.55) == 55


def test_too_few_scores_for_a_finite_width_are_refused() -> None:
    with pytest.raises(conformal.ConformalError, match="too few"):
        conformal.conformal_rank(8)
    with pytest.raises(conformal.ConformalError, match="level"):
        conformal.conformal_rank(100, level=1.0)


def test_quantile_by_hand() -> None:
    scores = [float(v) for v in (7, 3, 19, 1, 12, 5, 16, 9, 2, 14, 18, 4, 11, 6, 15, 8, 13, 10, 17)]
    assert conformal.conformal_quantile(scores) == 18.0
    with pytest.raises(conformal.ConformalError, match="finite"):
        conformal.conformal_quantile([*scores, math.inf])
    with pytest.raises(conformal.ConformalError, match="finite"):
        conformal.conformal_quantile([*scores, -1.0])


@pytest.mark.parametrize(("n", "expected"), [(19, 18 / 20), (24, 23 / 25)])
def test_exchangeable_scores_are_covered_exactly_k_over_n_plus_1(n: int, expected: float) -> None:
    # Known truth: for exchangeable continuous scores, P(new score <= width) = k / (n + 1).
    # n = 24 separates the rule from the version without the + 1, which gives 22 / 25 = 0.88.
    rng = np.random.default_rng(1)
    reps = 20000
    draws = rng.exponential(size=(reps, n + 1))
    hits = sum(
        draws[i, n] <= conformal.conformal_quantile(draws[i, :n].tolist()) for i in range(reps)
    )
    standard_error = math.sqrt(expected * (1 - expected) / reps)
    assert abs(hits / reps - expected) < 4 * standard_error


# Grouped calibration --------------------------------------------------------------------


def test_known_model_gives_the_known_coverage_in_every_district() -> None:
    # The oracle's scores are |noise|, so the true coverage of width q is P(|N(0, s)| <= q)
    # = erf(q / (s sqrt 2)), and the ideal 90% width is 1.645 s.
    table = _wards()
    widths, _ = conformal.calibrate(table, "pilot_wc", fit=_oracle)
    true_coverage = [math.erf(q / (SIGMA * math.sqrt(2))) for q in widths["width_log"]]
    for coverage in true_coverage:
        assert 0.84 <= coverage <= 0.96
    weighted = sum(c * s for c, s in zip(true_coverage, SIZES, strict=True)) / sum(SIZES)
    assert 0.87 <= weighted <= 0.93
    for q in widths["width_log"]:
        assert q == pytest.approx(1.6449 * SIGMA, rel=0.12)
    # Each district is calibrated by every ward of the other five.
    assert widths["calibration_wards"].to_list() == [sum(SIZES) - s for s in SIZES]


def test_calibration_never_trains_on_the_covered_or_the_predicted_district() -> None:
    table = _wards()
    fold_of = dict(zip(table["ward_id"], table["pilot_wc"], strict=True))
    calls: list[tuple[set[int], int, bool]] = []

    def spy(train: pl.DataFrame) -> conformal.Predictor:
        seen = {fold_of[w] for w in train["ward_id"]}

        def predict(rows: pl.DataFrame) -> list[float]:
            calls.append((seen, rows.height, "population" in rows.columns))
            return _oracle(train)(rows)

        return predict

    for held_out in range(len(SIZES)):
        calls.clear()
        scores = conformal.calibration_scores(table, "pilot_wc", held_out, fit=spy)
        inner = [f for f in range(len(SIZES)) if f != held_out]
        assert len(calls) == len(inner)
        for (seen, predicted_rows, has_population), fold in zip(calls, inner, strict=True):
            assert seen == set(range(len(SIZES))) - {held_out, fold}
            assert predicted_rows == SIZES[fold]
            assert not has_population
        assert held_out not in scores["fold"].to_list()
        assert set(scores["calibrates_fold"].to_list()) == {held_out}


def test_a_districts_own_population_never_moves_its_width() -> None:
    # With the real pilot model: multiply one district's population by 100. Its width and
    # every score behind it must stay exactly the same; other districts' widths may move.
    table = _wards(sizes=(50, 45, 40, 35, 30, 25))
    held_out = 2
    changed = table.with_columns(
        pl.when(pl.col("pilot_wc") == held_out)
        .then(pl.col("population") * 100)
        .otherwise(pl.col("population"))
    )
    before, before_scores = conformal.calibrate(table, "pilot_wc")
    after, after_scores = conformal.calibrate(changed, "pilot_wc")
    assert before["width_log"][held_out] == after["width_log"][held_out]
    own = pl.col("calibrates_fold") == held_out
    assert before_scores.filter(own).equals(after_scores.filter(own))
    others = [f for f in range(6) if f != held_out]
    assert any(before["width_log"][f] != after["width_log"][f] for f in others)


def test_fewer_than_three_folds_are_refused() -> None:
    table = _wards(sizes=(30, 30))
    with pytest.raises(conformal.ConformalError, match="three folds"):
        conformal.calibrate(table, "pilot_wc", fit=_oracle)


@pytest.fixture(scope="module")
def lightgbm_coverage() -> pl.DataFrame:
    """The pilot model on six exchangeable synthetic districts, scored like the real run."""
    table = _wards(seed=4)
    estimates, _ = gbm.out_of_fold(table, "pilot_wc")
    widths, _ = conformal.calibrate(table, "pilot_wc")
    intervals = conformal.attach_intervals(estimates, widths)
    return conformal.coverage_table(intervals, table, widths, _districts(table))


def test_pilot_model_on_exchangeable_districts_covers_about_90(
    lightgbm_coverage: pl.DataFrame,
) -> None:
    overall = lightgbm_coverage.filter(pl.col("fold").is_null()).row(0, named=True)
    assert overall["wards"] == sum(SIZES)
    assert 0.85 <= overall["coverage"] <= 0.97


def test_a_district_unlike_the_others_shows_up_in_its_own_coverage() -> None:
    # Positive control: district 1 holds three times the people its buildings suggest
    # (log offset 1.1), which no feature can explain. Its coverage must collapse.
    table = _wards(seed=4, shift={1: 1.1})
    estimates, _ = gbm.out_of_fold(table, "pilot_wc")
    widths, _ = conformal.calibrate(table, "pilot_wc")
    intervals = conformal.attach_intervals(estimates, widths)
    coverage = conformal.coverage_table(intervals, table, widths, _districts(table))
    shifted = coverage.filter(pl.col("fold") == 1).row(0, named=True)
    assert shifted["coverage"] < 0.5
    assert shifted["above"] > shifted["below"]


# Intervals and coverage -----------------------------------------------------------------


def test_intervals_by_hand() -> None:
    estimates = pl.DataFrame(
        {"ward_id": ["10000001", "10000002"], "fold": [0, 1], "predicted": [100.0, 50.0]}
    ).with_columns(pl.col("fold").cast(pl.Int8))
    widths = pl.DataFrame(
        {"fold": [0, 1], "calibration_wards": [9, 9], "width_log": [math.log(2), 0.0]}
    ).with_columns(pl.col("fold").cast(pl.Int8))
    out = conformal.attach_intervals(estimates, widths)
    assert out["interval_low"].to_list() == pytest.approx([50.0, 50.0])
    assert out["interval_high"].to_list() == pytest.approx([200.0, 50.0])
    with pytest.raises(conformal.ConformalError, match="no width"):
        conformal.attach_intervals(estimates, widths.head(1))


def test_coverage_by_hand_with_both_boundaries_included() -> None:
    ids = ["10000001", "10000002", "10000003", "10000004", "10000005"]
    estimates = pl.DataFrame(
        {"ward_id": ids, "fold": [0, 0, 0, 1, 1], "predicted": [100.0] * 5}
    ).with_columns(pl.col("fold").cast(pl.Int8))
    widths = pl.DataFrame(
        {"fold": [0, 1], "calibration_wards": [2, 2], "width_log": [math.log(2), math.log(2)]}
    ).with_columns(pl.col("fold").cast(pl.Int8))
    intervals = conformal.attach_intervals(estimates, widths)
    low = dict(zip(intervals["ward_id"], intervals["interval_low"], strict=True))
    high = dict(zip(intervals["ward_id"], intervals["interval_high"], strict=True))
    # Inside, below, exactly at low (covered), above, exactly at high (covered).
    figure = {ids[0]: 120.0, ids[1]: 40.0, ids[2]: low[ids[2]], ids[3]: 300.0}
    figure[ids[4]] = high[ids[4]]
    actual = pl.DataFrame({"ward_id": ids, "population": [figure[w] for w in ids]})
    districts = pl.DataFrame({"ward_id": ids, "district_code": ["DC1"] * 3 + ["DC2"] * 2})
    table = conformal.coverage_table(intervals, actual, widths, districts)
    assert table["district_code"].to_list() == ["DC1", "DC2", "All"]
    assert table["coverage"].to_list() == pytest.approx([2 / 3, 1 / 2, 3 / 5])
    assert table["below"].to_list() == [1, 0, 1]
    assert table["above"].to_list() == [0, 1, 1]
    assert table["median_width_pct"].to_list() == pytest.approx([1.5, 1.5, 1.5])  # 2 - 1/2
    assert table["calibration_wards"].to_list() == [2, 2, None]


def test_coverage_text_carries_the_required_sentences(lightgbm_coverage: pl.DataFrame) -> None:
    text = conformal.coverage_markdown(lightgbm_coverage)
    assert "measured in held-out districts" in text
    assert "rough" in text
    assert "model error only" in text
    assert "Stats SA's ward figures" in text
    assert "guarantee" not in text.lower()  # review checklist C6
    assert text.count("\n| ") == len(SIZES) + 1  # six districts and the overall row


def test_schemas_refuse_bad_intervals_and_own_fold_calibration() -> None:
    row = {
        "ward_id": ["10000001"],
        "boundary_year": [2020],
        "scheme": ["pilot_wc"],
        "fold": [0],
        "model": ["LightGBM"],
        "level": [0.9],
        "predicted": [100.0],
        "width_log": [0.5],
        "interval_low": [120.0],  # above the estimate
        "interval_high": [160.0],
    }
    bad = pl.DataFrame(row).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("fold").cast(pl.Int8)
    )
    with pytest.raises(pandera.errors.SchemaError, match="low is at most"):
        schemas.MODEL_INTERVALS.validate(bad)
    scores = pl.DataFrame(
        {
            "ward_id": ["10000001"],
            "boundary_year": [2020],
            "scheme": ["pilot_wc"],
            "fold": [3],
            "calibrates_fold": [3],
            "predicted": [100.0],
            "score": [0.2],
        }
    ).with_columns(
        pl.col("boundary_year").cast(pl.Int16),
        pl.col("fold").cast(pl.Int8),
        pl.col("calibrates_fold").cast(pl.Int8),
    )
    with pytest.raises(pandera.errors.SchemaError, match="own fold"):
        schemas.CALIBRATION_SCORES.validate(scores)


# run_intervals and `wardpop train --model intervals`, on synthetic files ------------------

RUN_SIZES = (40, 35, 30, 30, 25, 20)


@pytest.fixture
def pilot_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pl.DataFrame:
    """A synthetic pilot setup: table, fake data files and matching stored estimates."""
    from wardpop.validation import folds as folds_module
    from wardpop.validation.folds import FoldHashes

    table = _wards(sizes=RUN_SIZES, seed=7)
    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    (processed / "predictions").mkdir(parents=True)
    interim.mkdir(parents=True)
    (processed / "features.parquet").write_bytes(b"features")
    (interim / baselines.POPULATION_FILE).write_bytes(b"population")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "results.md").write_text(
        "x\n<!-- intervals:pilot_wc:start -->\n<!-- intervals:pilot_wc:end -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(baselines, "load_table", lambda scheme, columns: table)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)
    monkeypatch.setattr(conformal, "_district_codes", lambda: _districts(table))

    estimates, _ = gbm.out_of_fold(table, "pilot_wc")
    estimates.write_parquet(processed / "predictions" / "gbm_pilot_wc.parquet")
    (processed / "predictions" / "gbm_pilot_wc.meta.json").write_text(
        json.dumps(gbm.data_hashes()), encoding="utf-8"
    )
    return table


def test_run_writes_an_interval_for_every_ward(pilot_files: pl.DataFrame) -> None:
    coverage, meta, path = conformal.run_intervals(track=False)
    intervals = pl.read_parquet(path)
    assert intervals["ward_id"].to_list() == sorted(pilot_files["ward_id"].to_list())
    assert intervals["interval_low"].null_count() == intervals["interval_high"].null_count() == 0
    assert (intervals["interval_low"] <= intervals["predicted"]).all()
    assert (intervals["predicted"] <= intervals["interval_high"]).all()
    stored = pl.read_parquet(config.PROCESSED_DIR / "predictions" / "gbm_pilot_wc.parquet")
    assert intervals["predicted"].to_list() == stored.sort("ward_id")["predicted"].to_list()
    scores = pl.read_parquet(path.with_name("intervals_pilot_wc_calibration.parquet"))
    assert (scores["fold"] != scores["calibrates_fold"]).all()
    assert scores.height == 5 * sum(RUN_SIZES)  # every ward calibrates the five other folds
    assert meta["level"] == 0.9
    assert meta["estimates_sha256"] == baselines._sha256(
        config.PROCESSED_DIR / "predictions" / "gbm_pilot_wc.parquet"
    )
    assert coverage["district_code"].to_list()[-1] == "All"


def test_run_refuses_estimates_from_other_data(pilot_files: pl.DataFrame) -> None:
    meta_path = config.PROCESSED_DIR / "predictions" / "gbm_pilot_wc.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["population_sha256"] = "older"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(conformal.ConformalError, match="population_sha256"):
        conformal.run_intervals(track=False)


def test_run_refuses_estimates_the_code_does_not_reproduce(pilot_files: pl.DataFrame) -> None:
    path = config.PROCESSED_DIR / "predictions" / "gbm_pilot_wc.parquet"
    stored = pl.read_parquet(path)
    stored.with_columns(pl.col("predicted") * 1.01).write_parquet(path)
    with pytest.raises(conformal.ConformalError, match="differ"):
        conformal.run_intervals(track=False)
    assert not (path.parent / "intervals_pilot_wc.parquet").exists()


def test_run_refuses_other_schemes(pilot_files: pl.DataFrame) -> None:
    with pytest.raises(conformal.ConformalError, match="pilot_wc scheme only"):
        conformal.run_intervals("random_5fold", track=False)


def test_train_intervals_writes_the_results_section(pilot_files: pl.DataFrame) -> None:
    result = CliRunner().invoke(app, ["train", "--model", "intervals", "--no-track"])
    assert result.exit_code == 0, result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert f"| All |  | {sum(RUN_SIZES)} |" in doc
    assert "model error only" in doc


def test_train_intervals_outside_the_target_is_recorded_not_hidden(
    pilot_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(conformal, "COVERAGE_TARGET", (0.999, 1.0))
    result = CliRunner().invoke(app, ["train", "--model", "intervals", "--no-track"])
    assert result.exit_code == 0, result.output
    assert "outside the 100 to 100% target" in result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "outside the" in doc
