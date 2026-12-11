"""National municipal intervals (task T4.3, decisions M23, M28, M29), on synthetic wards only.
No real population is read.

Checked here:

- the rank rule and the municipal widths give the values worked out by hand;
- no inner model saw the covered fold, the fold it predicts or a covered district, and no
  model ever receives a census total or a model estimate (a spy records every training set);
- neither the covered fold's own populations nor the outer estimates move its width;
- a municipality split across folds is refused;
- the run writes its private files, which pass their schemas, puts only overall counts into
  results.md, and under 30 municipalities writes a withheld section with no count (M25, W17);
- the method is pinned by its hash.
"""

import json
import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandera.errors
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import errors
from wardpop.models import baselines, conformal, constrain, municipal, quantile, tuning
from wardpop.models import municipal_national as mn
from wardpop.models.baselines import TARGET

# 12 districts in 3 synthetic provinces, as in the T4.1 tests.
SIZES = (24, 20, 22, 26, 20, 24, 22, 20, 26, 22, 24, 20)
PROVINCE_OF_DISTRICT = (1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3)
SIGMA = 0.3
PEOPLE_PER_BUILDING = 3.0
TINY = (
    tuning.Setting(0, 2, 4, 10, 0.1, 20, 0.9, 0.8, 1.0),
    tuning.Setting(1, 3, 8, 10, 0.1, 30, 0.7, 1.0, 0.0),
)
SCHEMES = mn.SCHEMES


def _wards(seed: int = 0, munis_per_district: int = 3) -> pl.DataFrame:
    """Synthetic wards; the median population is 3 x building count, log noise N(0, SIGMA).
    Three municipalities per district give 36, two give 24 (under M25's 30)."""
    rng = np.random.default_rng(seed)
    n = sum(SIZES)
    district = np.repeat(np.arange(len(SIZES)), SIZES)
    province = np.array([PROVINCE_OF_DISTRICT[d] for d in district])
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    count = rng.uniform(100.0, 20000.0, n)
    data["ward_area_km2"] = rng.uniform(1.0, 500.0, n)
    data["building_count"] = count
    data[TARGET] = PEOPLE_PER_BUILDING * count * np.exp(rng.normal(0.0, SIGMA, n))
    data["ward_id"] = [f"{p}{i:07d}" for i, p in enumerate(province)]
    data["boundary_year"] = [2020] * n
    data["district_code"] = [f"D{d}" for d in district]
    data["province_code"] = [str(p) for p in province]
    data["muni_code"] = [f"M{'ABC'[i % munis_per_district]}{d}" for i, d in enumerate(district)]
    data["district_5fold"] = district % 5
    data["province_lopo"] = province - 1
    return pl.DataFrame(data).with_columns(
        pl.col("boundary_year").cast(pl.Int16),
        pl.col("district_5fold").cast(pl.Int8),
        pl.col("province_lopo").cast(pl.Int8),
    )


@pytest.fixture(scope="module")
def table() -> pl.DataFrame:
    return _wards()


def _ward_table(table: pl.DataFrame) -> pl.DataFrame:
    return table.select("ward_id", "boundary_year", "muni_code", "district_code")


def _oracle(train: pl.DataFrame) -> conformal.Predictor:
    """A point model that already knows the median and ignores its rows."""

    def predict(rows: pl.DataFrame) -> list[float]:
        return [PEOPLE_PER_BUILDING * c for c in rows["building_count"].to_list()]

    return predict


# The rank rule and the widths, by hand --------------------------------------------------------


def test_rank_rule_by_hand() -> None:
    """`conformal_quantile`, which `calibration_widths` calls for every fold's width."""
    # n = 9: k = ceil(10 x 0.9) = 9, the largest.
    nine = [0.9, 0.1, 0.5, 0.3, 0.7, 0.2, 0.8, 0.4, 0.6]
    assert conformal.conformal_quantile(nine, mn.LEVEL) == 0.9
    # n = 19: k = ceil(20 x 0.9) = 18, the second largest.
    nineteen = [i / 100 for i in range(19)]
    assert conformal.conformal_quantile(nineteen, mn.LEVEL) == 0.17
    # n = 30: k = ceil(31 x 0.9) = ceil(27.9) = 28.
    thirty = [float(i) for i in range(30)]
    assert conformal.conformal_quantile(thirty, mn.LEVEL) == 27.0
    # n = 4: k = 5 > 4, no finite 90% width.
    with pytest.raises(conformal.ConformalError):
        conformal.conformal_quantile([0.1, 0.2, 0.3, 0.4], mn.LEVEL)
    with pytest.raises(conformal.ConformalError):
        conformal.conformal_quantile([0.1, math.inf] * 10, mn.LEVEL)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_widths_from_the_oracle_match_a_hand_computation(table: pl.DataFrame, scheme: str) -> None:
    calibration = mn.calibrate(table, scheme, _oracle)
    widths, scores = municipal.calibration_widths(
        calibration, _ward_table(table), table.select("ward_id", TARGET)
    )
    by_muni = table.group_by("muni_code").agg(
        pl.col(scheme).first(),
        (PEOPLE_PER_BUILDING * pl.col("building_count")).sum().alias("pred"),
        pl.col(TARGET).sum().alias("actual"),
    )
    for fold in sorted(table[scheme].unique().to_list()):
        outside = by_muni.filter(pl.col(scheme) != fold)
        hand = sorted(
            abs(math.log(a) - math.log(p))
            for a, p in zip(outside["actual"], outside["pred"], strict=True)
        )
        k = math.ceil((len(hand) + 1) * 0.9)
        row = widths.filter(pl.col("fold") == fold).row(0, named=True)
        assert row["calibration_municipalities"] == outside.height
        assert row["width_log"] == pytest.approx(hand[k - 1], rel=1e-12)
        assert set(scores.filter(pl.col("calibrates_fold") == fold)["muni_code"]) == set(
            outside["muni_code"]
        )


def test_interval_rule_by_hand(table: pl.DataFrame) -> None:
    estimates = table.select(
        "ward_id",
        pl.col("district_5fold").alias("fold"),
        (PEOPLE_PER_BUILDING * pl.col("building_count")).alias("predicted"),
    )
    widths = pl.DataFrame(
        {"fold": [0, 1, 2, 3, 4], "calibration_municipalities": [30] * 5, "width_log": [0.5] * 5},
        schema={"fold": pl.Int8, "calibration_municipalities": pl.Int64, "width_log": pl.Float64},
    )
    out = mn.national_intervals(
        estimates, _ward_table(table), table.select("ward_id", TARGET), widths, "district_5fold"
    )
    first = out.row(0, named=True)
    est = first["predicted"]
    assert first["interval_low"] == math.floor(est * math.exp(-0.5))
    assert first["estimate"] == math.floor(est + 0.5)
    assert first["interval_high"] == math.ceil(est * math.exp(0.5))
    wards = table.filter(pl.col("muni_code") == first["muni_code"])
    assert est == pytest.approx(float((PEOPLE_PER_BUILDING * wards["building_count"]).sum()))
    assert first["statssa_total"] == pytest.approx(float(wards[TARGET].sum()))


# Leakage --------------------------------------------------------------------------------------


Call = tuple[frozenset[str], tuple[str, ...]]


def _recorder(calls: list[Call]) -> conformal.Fitter:
    def fit(train: pl.DataFrame) -> conformal.Predictor:
        calls.append((frozenset(train["ward_id"].to_list()), tuple(train.columns)))
        return _oracle(train)

    return fit


@pytest.mark.parametrize("scheme", SCHEMES)
def test_no_inner_model_saw_the_covered_fold_or_the_fold_it_predicts(
    table: pl.DataFrame, scheme: str
) -> None:
    folds = sorted(table[scheme].unique().to_list())
    wards_of = {f: set(table.filter(pl.col(scheme) == f)["ward_id"]) for f in folds}
    district_of = dict(zip(table["ward_id"], table["district_code"], strict=True))
    for covered in folds:
        calls: list[Call] = []
        rows = mn.inner_predictions(table, scheme, covered, _recorder(calls))
        assert len(calls) == len(folds) - 1
        inners = [f for f in folds if f != covered]
        for (trained, columns), inner in zip(calls, inners, strict=True):
            # Only the ward code, the ward's own population and the allow-listed features: no
            # census total, no model estimate, no fold or region identifier.
            assert columns == ("ward_id", TARGET, *MODEL_FEATURES)
            assert not trained & wards_of[covered]
            assert not trained & wards_of[inner]
            covered_districts = {district_of[w] for w in wards_of[covered]}
            assert not {district_of[w] for w in trained} & covered_districts
        assert set(rows["ward_id"]) == set().union(*(wards_of[f] for f in inners))
        assert (rows["fold"] != rows["calibrates_fold"]).all()


def test_a_folds_own_population_never_moves_its_width(table: pl.DataFrame) -> None:
    scheme, covered = "district_5fold", 0
    changed = table.with_columns(
        pl.when(pl.col(scheme) == covered)
        .then(pl.col(TARGET) * 7.0)
        .otherwise(pl.col(TARGET))
        .alias(TARGET)
    )

    def width(rows: pl.DataFrame) -> float:
        calibration = mn.calibrate(rows, scheme, conformal.gbm_fitter)
        widths, _ = municipal.calibration_widths(
            calibration, _ward_table(rows), rows.select("ward_id", TARGET)
        )
        return float(widths.filter(pl.col("fold") == covered)["width_log"][0])

    assert width(changed) == width(table)


def test_the_outer_estimates_never_move_a_width(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> None:
    """The whole run twice: the second time the stored out-of-fold estimates are ten times
    larger. The widths must not move; only the intervals around the estimates do."""
    _install(monkeypatch, tmp_path, table)
    scheme = "district_5fold"

    def widths() -> list[tuple[int, float]]:
        run = mn.run_national_municipal(scheme)
        rows = run.summary.filter(pl.col("fold").is_not_null()).sort("fold")
        return list(zip(rows["fold"].to_list(), rows["width_log"].to_list(), strict=True))

    first = widths()
    path = errors.predictions_path(scheme)
    stored = pl.read_parquet(path)
    stored.with_columns(pl.col("predicted") * 10).write_parquet(path)
    # The ward intervals are made around the stored estimates, so their meta follows them.
    meta_path = quantile.output_paths(scheme)[3]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["national_predictions_sha256"] = baselines._sha256(path)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    second = widths()
    assert second == first
    intervals = pl.read_parquet(mn.output_paths(scheme)[0])
    sums = (
        stored.join(_ward_table(table), on="ward_id")
        .group_by("muni_code")
        .agg(pl.col("predicted").sum())
    )
    expected = dict(sums.iter_rows())
    for muni, predicted in zip(intervals["muni_code"], intervals["predicted"], strict=True):
        assert predicted == pytest.approx(10 * expected[muni], rel=1e-12)


def _summary_case(totals: list[float]) -> pl.DataFrame:
    """Six municipalities in fold 0, each with the interval 100 to 200 around 150."""
    n = len(totals)
    return pl.DataFrame(
        {
            "muni_code": [f"M{i}" for i in range(n)],
            "fold": pl.Series([0] * n, dtype=pl.Int8),
            "predicted": [150.0] * n,
            "interval_low": [100] * n,
            "interval_high": [200] * n,
            "statssa_total": totals,
        }
    )


SUMMARY_WIDTHS = pl.DataFrame(
    {"fold": [0], "calibration_municipalities": [40], "width_log": [0.4]},
    schema={"fold": pl.Int8, "calibration_municipalities": pl.Int64, "width_log": pl.Float64},
)


def test_coverage_counts_by_hand() -> None:
    # Two below, one above, and three inside: on the low end, on the high end and between.
    # An end counts as inside, so a strict comparison turned into <= or >= fails here, and so
    # does a swap of below and above (2 against 1).
    intervals = _summary_case([99.0, 50.0, 201.0, 100.0, 200.0, 150.0])
    summary = mn.summary_table(intervals, SUMMARY_WIDTHS)
    for row in summary.iter_rows(named=True):  # the fold row and the overall row agree
        assert (row["municipalities"], row["below"], row["above"], row["inside"]) == (6, 2, 1, 3)
        assert row["coverage"] == pytest.approx(0.5)
        assert row["median_width_pct"] == pytest.approx(100 / 150)
    assert summary.filter(pl.col("fold") == 0)["width_log"][0] == 0.4
    assert summary.filter(pl.col("fold").is_null())["width_log"][0] is None


def test_an_outcome_all_on_one_side_stops_publication() -> None:
    many = 30
    below = mn.summary_table(_summary_case([99.0] * many), SUMMARY_WIDTHS)
    assert mn.publication_stops(below) == [
        f"every one of the {many} municipal totals falls below its interval"
    ]
    above = mn.summary_table(_summary_case([201.0] * many), SUMMARY_WIDTHS)
    assert mn.publication_stops(above) == [
        f"every one of the {many} municipal totals falls above its interval"
    ]
    # Every total inside stays publishable (the intervals are not published, so "inside" gives
    # no direction); so does a mix.
    inside = mn.summary_table(_summary_case([150.0] * many), SUMMARY_WIDTHS)
    assert mn.publication_stops(inside) == []
    mixed = mn.summary_table(_summary_case([99.0] * (many - 1) + [201.0]), SUMMARY_WIDTHS)
    assert mn.publication_stops(mixed) == []
    small = mn.summary_table(_summary_case([99.0] * 5), SUMMARY_WIDTHS)
    assert mn.publication_stops(small) == [
        "5 municipalities, fewer than 30",
        "every one of the 5 municipal totals falls below its interval",
    ]


def test_a_municipality_split_across_folds_is_refused(table: pl.DataFrame) -> None:
    # One ward of D1 (fold 1) is given to a municipality of D0 (fold 0).
    moved = table.filter(pl.col("district_code") == "D1")["ward_id"][0]
    split = table.with_columns(
        pl.when(pl.col("ward_id") == moved)
        .then(pl.lit("MA0"))
        .otherwise(pl.col("muni_code"))
        .alias("muni_code")
    )
    calibration = mn.calibrate(split, "district_5fold", _oracle)
    with pytest.raises(municipal.MunicipalError, match="more than one fold"):
        municipal.calibration_widths(
            calibration, _ward_table(split), split.select("ward_id", TARGET)
        )
    estimates = split.select(
        "ward_id",
        pl.col("district_5fold").alias("fold"),
        (PEOPLE_PER_BUILDING * pl.col("building_count")).alias("predicted"),
    )
    widths = pl.DataFrame(
        {"fold": [0, 1, 2, 3, 4], "calibration_municipalities": [30] * 5, "width_log": [0.5] * 5},
        schema={"fold": pl.Int8, "calibration_municipalities": pl.Int64, "width_log": pl.Float64},
    )
    with pytest.raises(mn.MunicipalNationalError, match="more than one fold"):
        mn.national_intervals(
            estimates,
            _ward_table(split),
            split.select("ward_id", TARGET),
            widths,
            "district_5fold",
        )


def test_a_district_on_both_sides_of_a_split_is_refused(table: pl.DataFrame) -> None:
    # A ward of D0 (fold 0) is moved to fold 1, so D0 sits in two folds.
    moved = table.filter(pl.col("district_code") == "D0")["ward_id"][0]
    leaky = table.with_columns(
        pl.when(pl.col("ward_id") == moved)
        .then(pl.lit(1, dtype=pl.Int8))
        .otherwise(pl.col("district_5fold"))
        .alias("district_5fold")
    )
    with pytest.raises(mn.MunicipalNationalError, match="districts it must not see"):
        mn.inner_predictions(leaky, "district_5fold", 0, _oracle)


# Schemas --------------------------------------------------------------------------------------


def test_schemas_refuse_bad_rows(table: pl.DataFrame) -> None:
    calibration = mn.calibrate(table, "district_5fold", _oracle).with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        pl.lit("district_5fold").alias("scheme"),
    )
    good = calibration.select(*schemas.NATIONAL_MUNICIPAL_CALIBRATION.columns)
    schemas.NATIONAL_MUNICIPAL_CALIBRATION.validate(good)
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_MUNICIPAL_CALIBRATION.validate(
            good.with_columns(pl.col("fold").alias("calibrates_fold"))
        )
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_MUNICIPAL_CALIBRATION.validate(
            good.with_columns(pl.col("ward_id").cast(pl.Int64))
        )

    widths, _ = municipal.calibration_widths(
        calibration, _ward_table(table), table.select("ward_id", TARGET)
    )
    estimates = table.select(
        "ward_id",
        pl.col("district_5fold").alias("fold"),
        (PEOPLE_PER_BUILDING * pl.col("building_count")).alias("predicted"),
    )
    intervals = mn.national_intervals(
        estimates, _ward_table(table), table.select("ward_id", TARGET), widths, "district_5fold"
    )
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_MUNICIPAL_INTERVALS.validate(
            intervals.with_columns((pl.col("estimate") + 10**9).alias("interval_low"))
        )
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_MUNICIPAL_INTERVALS.validate(
            intervals.with_columns(pl.lit("random_5fold").alias("scheme"))
        )
    summary = mn.summary_table(intervals, widths)
    assert summary["fold"].null_count() == 1
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_MUNICIPAL_SUMMARY.validate(
            summary.with_columns((pl.col("inside") + 1).alias("inside"))
        )

    with_munis = estimates.join(_ward_table(table).select("ward_id", "muni_code"), on="ward_id")
    census = table.group_by("muni_code").agg(pl.col(TARGET).sum().alias("census_total"))
    scaled = constrain.constrain(with_munis, census).with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        pl.lit("district_5fold").alias("scheme"),
    )
    good_constrained = scaled.select(*schemas.NATIONAL_CONSTRAINED.columns)
    schemas.NATIONAL_CONSTRAINED.validate(good_constrained)
    for bad in (
        good_constrained.with_columns(pl.lit("province_lopo").alias("scheme")),
        good_constrained.with_columns(pl.lit(-1, dtype=pl.Int64).alias("estimate_constrained")),
        good_constrained.with_columns(pl.lit(2016, dtype=pl.Int16).alias("boundary_year")),
    ):
        with pytest.raises(pandera.errors.SchemaError):
            schemas.NATIONAL_CONSTRAINED.validate(bad)


# The fixed method -----------------------------------------------------------------------------


def test_the_method_is_pinned() -> None:
    assert mn.method_sha256() == config.NATIONAL_MUNICIPAL_SHA256
    document = mn.method_document()
    assert document["level"] == 0.9
    assert document["params"] == dict(config.PILOT_LGBM_PARAMS)
    assert document["rounds"] == config.PILOT_LGBM_ROUNDS
    assert document["min_public_municipalities"] == 30
    assert document["constrained_scheme"] == "district_5fold"


def test_the_rank_rule_and_rounding_code_are_part_of_the_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = mn.method_sha256()
    monkeypatch.setattr(conformal, "_RANK_SLACK", 1e-6)
    assert mn.method_sha256() != before
    monkeypatch.undo()

    def floor_rank(n: int, level: float = 0.9) -> int:
        return math.floor((n + 1) * level)

    monkeypatch.setattr(mn, "conformal_rank", floor_rank)
    assert mn.method_sha256() != before
    monkeypatch.undo()

    def nearest(total: float) -> int:
        return round(total)

    monkeypatch.setattr(constrain, "whole_total", nearest)
    assert mn.method_sha256() != before
    monkeypatch.undo()

    # The code between predictions and counts is in the hash too (review of PR #85).
    def other(*args: object) -> None:
        return None

    for module, name in (
        (mn, "inner_predictions"),
        (mn, "calibrate"),
        (mn, "national_intervals"),
        (mn, "publication_stops"),
        (mn, "summary_table"),
        (municipal, "municipal_totals"),
        (municipal, "calibration_widths"),
        (conformal, "conformal_quantile"),
        (conformal, "log_scores"),
        (mn, "log_errors"),
        (constrain, "constrain"),
    ):
        monkeypatch.setattr(module, name, other)
        assert mn.method_sha256() != before, name
        monkeypatch.undo()
    assert mn.method_sha256() == before


def _assert_withheld(text: str, stops: list[str], scheme: str) -> None:
    """The withheld section names the stop by its decisions and gives no count or side."""
    assert text == mn.withheld_markdown(scheme)
    assert "publication stop (decisions M25, M29)" in text
    assert "summary is withheld" in text
    for stop in stops:
        assert stop not in text
    assert "below" not in text and "above" not in text and "|" not in text
    digits = text
    for allowed in ("M25", "M29", "W17", "2022"):
        digits = digits.replace(allowed, "")
    assert not any(c.isdigit() for c in digits), text
    files = "`municipality_estimates_2022.csv` and `.parquet` are left out"
    assert (files in text) == (scheme == mn.CONSTRAINED_SCHEME)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_markdown_withholds_an_outcome_all_on_one_side(scheme: str) -> None:
    """Decision W17: a stop gives a short withheld section instead of failing, so `wardpop
    all` reaches the export. It replaces the old refusal; the counts still never appear."""
    summary = mn.summary_table(_summary_case([201.0] * 40), SUMMARY_WIDTHS)
    stops = mn.publication_stops(summary)
    assert stops
    run = mn.MunicipalRun(
        summary, {"scheme": scheme, "publication_stops": stops}, Path("unused.parquet")
    )
    _assert_withheld(mn.summary_markdown(run), stops, scheme)


def test_a_stand_in_inner_model_needs_the_test_flag() -> None:
    with pytest.raises(mn.MunicipalNationalError, match="tests only"):
        mn.run_national_municipal("district_5fold", fit=_oracle)


# The run and `wardpop train --model national-municipal`, on synthetic files -------------------


def _write_stored(table: pl.DataFrame, scheme: str, out: Path, meta: dict[str, object]) -> None:
    """The T3.2 files for one scheme, made by the T3.2 code with the tiny settings, and the
    meta file of a T4.1 run around them."""
    nested = tuning.nested_out_of_fold(table, scheme, TINY)
    path = out / f"gbm_national_{scheme}.parquet"
    schemas.MODEL_PREDICTIONS.validate(
        nested.predictions.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(scheme).alias("scheme"),
            pl.lit("LightGBM").alias("model"),
        ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    ).write_parquet(path)
    path.with_suffix(".meta.json").write_text(json.dumps(meta), encoding="utf-8")
    interval_meta = {
        "national_predictions_sha256": baselines._sha256(path),
        "method_sha256": config.NATIONAL_INTERVAL_SHA256,
    }
    quantile.output_paths(scheme)[3].write_text(json.dumps(interval_meta), encoding="utf-8")


def _install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> Callable[[str], str]:
    """A temp repo with fake data files, the ward and municipal tables, and stored T3.2 and
    T4.1 files for both schemes. Returns a reader for a results.md section."""
    from wardpop.validation import folds as folds_module
    from wardpop.validation.folds import FoldHashes

    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    out = processed / "predictions"
    out.mkdir(parents=True)
    interim.mkdir(parents=True)
    (processed / "features.parquet").write_bytes(b"features")
    (interim / baselines.POPULATION_FILE).write_bytes(b"population")
    _ward_table(table).write_parquet(interim / "wards_2020.parquet")
    table.group_by("muni_code").agg(pl.col(TARGET).sum().alias("population")).with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year")
    ).select("muni_code", "boundary_year", "population").write_parquet(interim / mn.MUNICIPAL_FILE)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "results.md").write_text(
        "x\n"
        + "".join(
            f"<!-- national_municipal:{s}:start -->\n<!-- national_municipal:{s}:end -->\n"
            for s in SCHEMES
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(tuning, "load_national_table", lambda scheme: table)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)
    search_sha = tuning.search_sha256(TINY)
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", search_sha)
    meta = {
        "folds_file_sha256": fake.file_sha256,
        "folds_content_sha256": fake.content_sha256,
        "features_sha256": baselines._sha256(processed / "features.parquet"),
        "population_sha256": baselines._sha256(interim / baselines.POPULATION_FILE),
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "fixed_search": True,
        "search_sha256": search_sha,
    }
    for scheme in SCHEMES:
        _write_stored(table, scheme, out, meta)

    def section(key: str) -> str:
        text = (tmp_path / "docs" / "results.md").read_text(encoding="utf-8")
        return text.split(f"<!-- {key}:start -->")[1].split(f"<!-- {key}:end -->")[0]

    return section


def test_train_national_municipal_writes_private_files_and_overall_counts_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> None:
    section = _install(monkeypatch, tmp_path, table)
    for scheme in SCHEMES:
        result = CliRunner().invoke(
            app, ["train", "--model", "national-municipal", "--scheme", scheme, "--no-track"]
        )
        assert result.exit_code == 0, result.output
        assert mn.SCHEME_LABELS[scheme] in result.output
        paths = mn.output_paths(scheme)
        intervals = schemas.NATIONAL_MUNICIPAL_INTERVALS.validate(pl.read_parquet(paths[0]))
        calibration = schemas.NATIONAL_MUNICIPAL_CALIBRATION.validate(pl.read_parquet(paths[1]))
        schemas.NATIONAL_MUNICIPAL_SCORES.validate(pl.read_parquet(paths[2]))
        meta = json.loads(paths[3].read_text(encoding="utf-8"))
        n_folds = table[scheme].n_unique()
        assert intervals.height == table["muni_code"].n_unique() == 36
        assert calibration.height == (n_folds - 1) * table.height
        assert meta["inner_fits"] == n_folds * (n_folds - 1)
        assert meta["method_sha256"] == config.NATIONAL_MUNICIPAL_SHA256
        assert meta["fixed_fitter"] is True
        assert meta["publication_stops"] == []
        # The estimate is the sum of the stored unrounded ward estimates.
        stored = pl.read_parquet(errors.predictions_path(scheme)).join(
            _ward_table(table).select("ward_id", "muni_code"), on="ward_id"
        )
        sums = dict(stored.group_by("muni_code").agg(pl.col("predicted").sum()).iter_rows())
        for muni, predicted in zip(intervals["muni_code"], intervals["predicted"], strict=True):
            assert predicted == pytest.approx(sums[muni], rel=1e-12)

        text = section(mn.results_key(scheme))
        assert "| 36 |" in text
        assert f"measured in held-out {mn.HELD_OUT[scheme]}" in text
        assert "model error only" in text
        assert "guarantee" not in text.replace("not guaranteed", "")
        for muni in intervals["muni_code"].to_list():
            assert muni not in text  # no municipality is named (W11)
        assert "D0" not in text

    # The constrained variant: published scheme only, exact sums, estimates unchanged.
    constrained = schemas.NATIONAL_CONSTRAINED.validate(pl.read_parquet(mn.constrained_path()))
    assert constrain.check_sums(constrained) == 36
    stored = pl.read_parquet(errors.predictions_path("district_5fold")).sort("ward_id")
    assert constrained["predicted"].to_list() == stored["predicted"].to_list()
    assert "36 municipalities" in section(mn.results_key("district_5fold"))
    assert "constrained" not in section(mn.results_key("province_lopo"))


def test_under_30_municipalities_the_run_writes_the_withheld_section_and_succeeds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Decision W17: the command exits 0 so `wardpop all` reaches the export, and results.md
    gets the withheld section with no count (this replaced a failing exit)."""
    small = _wards(munis_per_district=2)  # 24 municipalities
    section = _install(monkeypatch, tmp_path, small)
    result = CliRunner().invoke(
        app, ["train", "--model", "national-municipal", "--scheme", "district_5fold", "--no-track"]
    )
    assert result.exit_code == 0, result.output
    for path in (*mn.output_paths("district_5fold"), mn.constrained_path()):
        assert path.is_file(), path
    meta = json.loads(mn.output_paths("district_5fold")[3].read_text(encoding="utf-8"))
    stops = ["24 municipalities, fewer than 30"]
    assert meta["publication_stops"] == stops
    _assert_withheld(section(mn.results_key("district_5fold")).strip(), stops, "district_5fold")
    assert "24" not in result.output


def test_the_run_refuses_ward_intervals_around_other_estimates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> None:
    _install(monkeypatch, tmp_path, table)
    meta_path = quantile.output_paths("district_5fold")[3]
    meta_path.write_text(
        json.dumps({"national_predictions_sha256": "0" * 64, "method_sha256": "x"}),
        encoding="utf-8",
    )
    with pytest.raises(mn.MunicipalNationalError, match="other national estimates"):
        mn.run_national_municipal("district_5fold")
    meta_path.unlink()
    with pytest.raises(mn.MunicipalNationalError, match="national-intervals"):
        mn.run_national_municipal("district_5fold")


def test_the_run_refuses_a_stored_fold_that_is_not_the_folds_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> None:
    _install(monkeypatch, tmp_path, table)
    scheme = "district_5fold"
    path = errors.predictions_path(scheme)
    stored = pl.read_parquet(path)
    moved = stored["ward_id"][0]
    old_fold = int(stored["fold"][0])
    stored.with_columns(
        pl.when(pl.col("ward_id") == moved)
        .then(pl.lit((old_fold + 1) % 5, dtype=pl.Int8))
        .otherwise(pl.col("fold"))
        .alias("fold")
    ).write_parquet(path)
    # The ward intervals follow the edited file, so the run reaches the fold check.
    meta_path = quantile.output_paths(scheme)[3]
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["national_predictions_sha256"] = baselines._sha256(path)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(mn.MunicipalNationalError, match="not its fold in the folds file"):
        mn.run_national_municipal(scheme)


def test_fold_diagnostics_match_a_hand_computation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> None:
    """One fold's diagnostic from the written files: the median |ln(total) - ln(estimate)| of
    its municipalities, and its width from the calibration scores by the rank rule."""
    _install(monkeypatch, tmp_path, table)
    scheme, fold = "district_5fold", 2
    mn.run_national_municipal(scheme)
    meta = json.loads(mn.output_paths(scheme)[3].read_text(encoding="utf-8"))
    (diagnostic,) = [d for d in meta["fold_diagnostics"] if d["fold"] == fold]

    stored = pl.read_parquet(errors.predictions_path(scheme))
    munis = (
        stored.filter(pl.col("fold") == fold)
        .join(table.select("ward_id", "muni_code", TARGET), on="ward_id")
        .group_by("muni_code")
        .agg(pl.col("predicted").sum(), pl.col(TARGET).sum().alias("actual"))
    )
    hand_errors = sorted(
        abs(math.log(a) - math.log(p))
        for a, p in zip(munis["actual"], munis["predicted"], strict=True)
    )
    n = len(hand_errors)
    assert n == 6  # districts 2 and 7, three municipalities each
    hand_median = (hand_errors[n // 2 - 1] + hand_errors[n // 2]) / 2
    assert diagnostic["median_abs_log_error"] == pytest.approx(hand_median, rel=1e-12)

    calibration = pl.read_parquet(mn.output_paths(scheme)[1]).filter(
        pl.col("calibrates_fold") == fold
    )
    outside = (
        calibration.join(table.select("ward_id", "muni_code", TARGET), on="ward_id")
        .group_by("muni_code")
        .agg(pl.col("predicted").sum(), pl.col(TARGET).sum().alias("actual"))
    )
    scores = sorted(
        abs(math.log(a) - math.log(p))
        for a, p in zip(outside["actual"], outside["predicted"], strict=True)
    )
    assert len(scores) == 30
    k = math.ceil((len(scores) + 1) * 0.9)
    assert diagnostic["width_log"] == pytest.approx(scores[k - 1], rel=1e-12)


def test_the_run_refuses_census_totals_that_are_not_the_ward_sums(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> None:
    _install(monkeypatch, tmp_path, table)
    path = config.INTERIM_DIR / mn.MUNICIPAL_FILE
    census = pl.read_parquet(path)
    census.with_columns(
        pl.when(pl.col("muni_code") == "MA0")
        .then(pl.col("population") + 1.0)
        .otherwise(pl.col("population"))
        .alias("population")
    ).write_parquet(path)
    with pytest.raises(mn.MunicipalNationalError, match="census municipal totals"):
        mn.run_national_municipal("district_5fold")


def test_the_run_refuses_random_folds_and_another_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(mn.MunicipalNationalError, match="random"):
        mn.run_national_municipal("random_5fold")
    monkeypatch.setattr(config, "PILOT_LGBM_ROUNDS", 301)
    with pytest.raises(mn.MunicipalNationalError, match="M29"):
        mn.run_national_municipal("district_5fold")


def test_train_refuses_the_random_scheme() -> None:
    result = CliRunner().invoke(
        app, ["train", "--model", "national-municipal", "--scheme", "random_5fold", "--no-track"]
    )
    assert result.exit_code == 2
    assert "M29" in result.output
