"""National interval tests (task T4.1, decision M28), on synthetic wards only. No real
population is read.

Four claims are checked:

- the rank rule, the score and the interval rule give the values worked out by hand;
- with a band that knows the true quantiles, the adjustment is about 0 and the true coverage
  of every fold is the nominal level, which is known in closed form for normal noise;
- no calibration score comes from a model that saw the covered fold, the scored ward or its
  district, shown by recording every training set, and a planted leaky split is refused;
- the run reproduces the stored national estimates first, writes an interval for every ward
  and level that contains its estimate, and its files pass their schemas.
"""

import json
import math
from collections.abc import Mapping
from pathlib import Path
from statistics import NormalDist

import lightgbm as lgb
import numpy as np
import pandera.errors
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import errors, typology
from wardpop.models import baselines, conformal, gbm, quantile, tuning
from wardpop.models.baselines import TARGET

# 12 districts in 3 synthetic provinces. Province 1 stands for the Western Cape (code "1").
SIZES = (24, 20, 22, 26, 20, 24, 22, 20, 26, 22, 24, 20)
PROVINCE_OF_DISTRICT = (1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3)
PROVINCE_NAMES = {"1": "Western Cape", "2": "Eastern Cape", "3": "Northern Cape"}
SIGMA = 0.3  # standard deviation of the log noise
PEOPLE_PER_BUILDING = 3.0
TINY = (
    tuning.Setting(0, 2, 4, 10, 0.1, 20, 0.9, 0.8, 1.0),
    tuning.Setting(1, 3, 8, 10, 0.1, 30, 0.7, 1.0, 0.0),
)
LEVELS = config.NATIONAL_INTERVAL_LEVELS
# Building inputs that give four settlement types (M25 rules), one per ward in turn, so every
# type has more than 30 wards and the per-type table can be published.
TYPE_INPUTS = (
    # building_count_per_km2, height_mean_m, v3_share_lt20, v3_share_20_60, dense_distance_km
    (2000.0, 20.0, 0.1, 0.1, 0.5),  # high-rise or apartment
    (2000.0, 5.0, 0.1, 0.1, 0.5),  # suburban
    (50.0, 3.0, 0.4, 0.4, 5.0),  # rural village
    (5.0, 3.0, 0.1, 0.1, 5.0),  # farmland
)


def _wards(seed: int = 0, shift: dict[int, float] | None = None, repeat: int = 1) -> pl.DataFrame:
    """Synthetic wards. The median population is 3 x building count; log noise is N(0, SIGMA).

    `shift` adds a fixed log offset to every ward of a district, which no feature explains.
    `repeat` multiplies every district's size, for checks that fit no model.
    """
    rng = np.random.default_rng(seed)
    sizes = [size * repeat for size in SIZES]
    n = sum(sizes)
    district = np.repeat(np.arange(len(sizes)), sizes)
    province = np.array([PROVINCE_OF_DISTRICT[d] for d in district])
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    for column, values in zip(typology.INPUTS, zip(*TYPE_INPUTS, strict=True), strict=True):
        data[column] = [values[i % len(TYPE_INPUTS)] for i in range(n)]
    count = rng.uniform(100.0, 20000.0, n)
    data["ward_area_km2"] = rng.uniform(1.0, 500.0, n)
    data["building_count"] = count
    offset = np.array([(shift or {}).get(int(d), 0.0) for d in district])
    noise = rng.normal(0.0, SIGMA, n)
    data[TARGET] = PEOPLE_PER_BUILDING * count * np.exp(noise + offset)
    data["ward_id"] = [f"{p}{i:07d}" for i, p in enumerate(province)]
    data["boundary_year"] = [2020] * n
    data["district_code"] = [f"D{d}" for d in district]
    data["province_code"] = [str(p) for p in province]
    data["muni_code"] = [f"M{d}{i % 2}" for i, d in enumerate(district)]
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


def _oracle(train: pl.DataFrame) -> quantile.BandPredictor:
    """A band that already knows the true quantiles of log density and ignores its rows."""
    z = {a: NormalDist().inv_cdf(a) for a in quantile.alphas()}

    def predict(rows: pl.DataFrame) -> dict[float, list[float]]:
        median = [
            math.log(PEOPLE_PER_BUILDING * c / a)
            for c, a in zip(rows["building_count"], rows["ward_area_km2"], strict=True)
        ]
        return {a: [m + SIGMA * z[a] for m in median] for a in z}

    return predict


@pytest.fixture
def fast_quantiles(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fewer rounds for tests that only need a real LightGBM band, not the fixed one."""
    monkeypatch.setattr(config, "NATIONAL_INTERVAL_ROUNDS", 40)


# The rank rule, the score and the interval, by hand ----------------------------------------


def test_rank_rule_by_hand_with_negative_scores() -> None:
    scores = [(v - 10) / 10 for v in (7, 3, 19, 1, 12, 5, 16, 9, 2, 14, 18, 4, 11, 6, 15, 8, 13)]
    scores += [1.0, 0.7]  # 19 scores from -0.9 to +1.0 with no 0, nine of them below 0
    ordered = sorted(scores)
    # n = 19: k = ceil(20 x level), so the 18th, 16th and 10th smallest.
    assert quantile.cqr_quantile(scores, 0.9) == ordered[17] == 0.9
    assert quantile.cqr_quantile(scores, 0.8) == ordered[15] == 0.7
    assert quantile.cqr_quantile(scores, 0.5) == ordered[9] == 0.1
    # n = 24 at 90%: 25 x 0.9 = 22.5, rounded up to the 23rd: the second largest.
    more = [*scores, -2.0, -1.5, 3.0, 2.5, 2.0]
    assert quantile.cqr_quantile(more, 0.9) == sorted(more)[22] == 2.5
    # An all-negative calibration set gives a negative adjustment: the band shrinks.
    assert quantile.cqr_quantile([-v / 100 for v in range(1, 20)], 0.9) == -0.02


def test_rank_rule_refuses_too_few_or_infinite_scores() -> None:
    with pytest.raises(quantile.IntervalError, match="too few"):
        quantile.cqr_quantile([0.1] * 8, 0.9)
    with pytest.raises(quantile.IntervalError, match="finite"):
        quantile.cqr_quantile([0.1] * 18 + [math.inf], 0.9)


def test_scores_by_hand() -> None:
    low, high = [1.0] * 4, [2.0] * 4
    assert quantile.cqr_scores(low, high, [1.5, 0.5, 3.0, 1.0]) == [-0.5, 0.5, 1.0, 0.0]


def test_a_crossed_quantile_pair_is_sorted_into_a_band() -> None:
    predicted = {0.05: [2.0, 1.0], 0.95: [1.0, 3.0]}
    assert quantile.sorted_band(predicted, 0.9) == ([1.0, 1.0], [2.0, 3.0])


def test_interval_rule_by_hand() -> None:
    lo, hi = math.log(80), math.log(125)  # area 1, so log density is log people
    # A positive adjustment widens both ends by the same factor.
    low, high, collapsed, widened = quantile.interval_ends(lo, hi, math.log(1.25), 100.0, 1.0)
    assert (low, high) == pytest.approx((64.0, 156.25))
    assert not collapsed and not widened
    # A negative one narrows them.
    low, high, collapsed, widened = quantile.interval_ends(lo, hi, -math.log(1.1), 100.0, 1.0)
    assert (low, high) == pytest.approx((80 * 1.1, 125 / 1.1))
    assert not collapsed and not widened
    # Past half the band it would cross: both ends go to the midpoint, 100, and then out to an
    # estimate of 90.
    low, high, collapsed, widened = quantile.interval_ends(lo, hi, -math.log(2), 90.0, 1.0)
    assert (low, high) == pytest.approx((90.0, 100.0))
    assert collapsed and widened
    # An estimate above the band pulls the high end out to it; the low end stays.
    low, high, collapsed, widened = quantile.interval_ends(lo, hi, 0.0, 200.0, 1.0)
    assert (low, high) == pytest.approx((80.0, 200.0))
    assert not collapsed and widened
    # Ward area turns log density into people.
    low, high, _, _ = quantile.interval_ends(lo, hi, 0.0, 1000.0, 10.0)
    assert (low, high) == pytest.approx((800.0, 1250.0))


def _collapse_case() -> tuple[pl.DataFrame, quantile.Calibrated]:
    """Three wards at 90%. Fold 0's adjustment, -0.6, is below minus half of both its bands
    (widths 1.0 and 0.5), so they cross. Fold 1's, -0.4, only narrows its band."""
    ids = ["10000001", "10000002", "10000003"]
    folds = pl.Series("fold", [0, 0, 1], dtype=pl.Int8)
    bands = pl.DataFrame(
        {
            "ward_id": ids,
            "fold": folds,
            "level": [0.9] * 3,
            "band_low_log_density": [4.0, 3.0, 4.0],
            "band_high_log_density": [5.0, 3.5, 5.0],
        }
    )
    adjustments = pl.DataFrame(
        {
            "fold": pl.Series([0, 1], dtype=pl.Int8),
            "level": [0.9, 0.9],
            "calibration_wards": [100, 100],
            "adjustment_log": [-0.6, -0.4],
        }
    )
    estimates = pl.DataFrame(
        {
            "ward_id": ids,
            "fold": folds,
            "predicted": [2 * math.exp(4.2), math.exp(4.0), 2 * math.exp(4.5)],
            "ward_area_km2": [2.0, 1.0, 2.0],
        }
    )
    return estimates, quantile.Calibrated(bands, pl.DataFrame(), adjustments)


def test_attach_intervals_collapses_a_band_the_adjustment_empties() -> None:
    estimates, calibrated = _collapse_case()
    intervals = quantile.attach_intervals(estimates, calibrated)
    rows = {r["ward_id"]: r for r in intervals.iter_rows(named=True)}
    # Ward 1: 4.0 + 0.6 is above 5.0 - 0.6, so both ends go to the midpoint 4.5, and the low
    # end then moves out to the estimate at 4.2. Area 2.
    one = rows["10000001"]
    assert one["collapsed"] and one["widened"]
    assert (one["interval_low"], one["interval_high"]) == pytest.approx(
        (2 * math.exp(4.2), 2 * math.exp(4.5)), rel=1e-12
    )
    # Ward 2: the midpoint is 3.25, and the high end moves out to the estimate at 4.0.
    two = rows["10000002"]
    assert two["collapsed"] and two["widened"]
    assert (two["interval_low"], two["interval_high"]) == pytest.approx(
        (math.exp(3.25), math.exp(4.0)), rel=1e-12
    )
    # Ward 3: -0.4 is above minus half the band, so it only narrows it to 4.4 to 4.6.
    three = rows["10000003"]
    assert not three["collapsed"] and not three["widened"]
    assert (three["interval_low"], three["interval_high"]) == pytest.approx(
        (2 * math.exp(4.4), 2 * math.exp(4.6)), rel=1e-12
    )
    # The vectorised rule equals the rule one ward at a time.
    for r in rows.values():
        expected = quantile.interval_ends(
            r["band_low_log_density"],
            r["band_high_log_density"],
            r["adjustment_log"],
            r["predicted"],
            r["ward_area_km2"],
        )
        assert (r["interval_low"], r["interval_high"]) == pytest.approx(expected[:2], rel=1e-12)
        assert (r["collapsed"], r["widened"]) == expected[2:]


def test_coverage_before_widening_by_hand() -> None:
    # Ward 1's band is emptied, so before widening it covers nothing; its published interval,
    # 2e^4.2 to 2e^4.5, holds the figure 2e^4.3. Ward 2's figure lies above both. Ward 3's
    # figure lies inside its narrowed band, which nothing moved.
    estimates, calibrated = _collapse_case()
    intervals = quantile.attach_intervals(estimates, calibrated).drop("ward_area_km2")
    wards = pl.DataFrame(
        {
            "ward_id": estimates["ward_id"],
            "actual": [2 * math.exp(4.3), math.exp(5.0), 2 * math.exp(4.5)],
            "ward_area_km2": estimates["ward_area_km2"],
            "province_code": ["1"] * 3,
            "province": ["Western Cape"] * 3,
            "settlement_type": ["suburban"] * 3,
        }
    )
    coverage = quantile.coverage_table(intervals, wards, calibrated.adjustments, "district_5fold")
    rows = {
        (r["grouping"], r["group"]): r
        for r in coverage.select(
            "grouping", "group", "covered", "above", "coverage", "coverage_before_widening"
        ).iter_rows(named=True)
    }
    overall = rows[("all", quantile.ALL_LABEL)]
    assert (overall["covered"], overall["above"]) == (2, 1)
    assert overall["coverage"] == pytest.approx(2 / 3)
    assert overall["coverage_before_widening"] == pytest.approx(1 / 3)
    assert rows[("fold", "0")]["coverage"] == 0.5
    assert rows[("fold", "0")]["coverage_before_widening"] == 0.0
    assert rows[("fold", "1")]["coverage_before_widening"] == 1.0


# Known coverage -----------------------------------------------------------------------------


@pytest.mark.parametrize("scheme", config.NATIONAL_INTERVAL_SCHEMES)
def test_a_band_with_the_true_quantiles_gives_the_nominal_coverage(scheme: str) -> None:
    # The oracle's band at level L is the median plus and minus z x SIGMA, so its score is
    # |noise| - z x SIGMA and the true coverage of adjustment Q is P(|noise| <= z SIGMA + Q).
    # 2,700 wards, so each fold's adjustment rests on about 1,800 to 2,300 scores and the
    # sampling error of its coverage is about 0.01. No model is fitted.
    table = _wards(repeat=10)
    calibrated = quantile.calibrate(table, scheme, fit=_oracle)
    for r in calibrated.adjustments.iter_rows(named=True):
        z = NormalDist().inv_cdf(config.NATIONAL_INTERVAL_QUANTILES[r["level"]][1])
        true = math.erf((z * SIGMA + r["adjustment_log"]) / (SIGMA * math.sqrt(2)))
        assert abs(true - r["level"]) <= 0.04, r
        assert abs(r["adjustment_log"]) <= 0.2 * SIGMA, r
    outside = {
        f: table.filter(pl.col(scheme) != f).height for f in table[scheme].unique().to_list()
    }
    for r in calibrated.adjustments.iter_rows(named=True):
        assert r["calibration_wards"] == outside[r["fold"]]


def test_a_district_unlike_the_others_shows_up_in_its_fold() -> None:
    # Positive control: district 0 (fold 0) holds three times the people its buildings suggest
    # (log offset 1.1), which no feature can explain. The oracle band knows the noise but not
    # the offset, and fold 0's adjustment comes from the other folds only, so the coverage of
    # district 0 must collapse, with its wards above the interval.
    shifted = _wards(seed=3, shift={0: 1.1})
    calibrated = quantile.calibrate(shifted, "district_5fold", fit=_oracle)
    estimates = shifted.select(
        "ward_id",
        pl.col("district_5fold").alias("fold"),
        (PEOPLE_PER_BUILDING * pl.col("building_count")).alias("predicted"),
        "ward_area_km2",
    )
    intervals = quantile.attach_intervals(estimates, calibrated)
    joined = intervals.join(
        shifted.select("ward_id", "district_code", TARGET), on="ward_id", validate="m:1"
    ).filter((pl.col("district_code") == "D0") & (pl.col("level") == 0.9))
    covered = (pl.col(TARGET) >= pl.col("interval_low")) & (
        pl.col(TARGET) <= pl.col("interval_high")
    )
    assert joined.select(covered.mean()).item() < 0.5
    assert (joined[TARGET] > joined["interval_high"]).sum() > (
        joined[TARGET] < joined["interval_low"]
    ).sum()


# No calibration score from a model that saw what it calibrates -----------------------------


Call = tuple[frozenset[str], list[str], bool]  # wards trained on, wards predicted, population?


def _recorder(calls: list[Call]) -> quantile.BandFitter:
    """The oracle band, logging the wards of every training set and every predicted set."""

    def spy(train: pl.DataFrame) -> quantile.BandPredictor:
        seen = frozenset(train["ward_id"].to_list())

        def predict(rows: pl.DataFrame) -> dict[float, list[float]]:
            calls.append((seen, rows["ward_id"].to_list(), TARGET in rows.columns))
            return _oracle(train)(rows)

        return predict

    return spy


@pytest.mark.parametrize("scheme", config.NATIONAL_INTERVAL_SCHEMES)
def test_no_score_comes_from_a_model_that_saw_the_covered_fold_or_the_ward(
    table: pl.DataFrame, scheme: str
) -> None:
    fold_of = dict(zip(table["ward_id"], table[scheme], strict=True))
    district_of = dict(zip(table["ward_id"], table["district_code"], strict=True))
    folds = sorted(set(fold_of.values()))
    for covered in folds:
        calls: list[Call] = []
        scores = quantile.calibration_scores(table, scheme, covered, fit=_recorder(calls))
        covered_wards = {w for w, f in fold_of.items() if f == covered}
        covered_districts = {district_of[w] for w in covered_wards}
        assert len(calls) == len(folds) - 1  # one model set per other fold
        predicted: list[str] = []
        for seen, scored, has_population in calls:
            seen_districts = {district_of[w] for w in seen}
            assert not seen & covered_wards  # never trained on the covered fold
            assert not seen_districts & covered_districts
            for ward in scored:
                assert ward not in seen  # never trained on the ward it scores
                assert district_of[ward] not in seen_districts  # nor on its district
                assert district_of[ward] not in covered_districts  # no shared district
            assert not has_population
            predicted += scored
        # Every ward outside the covered fold is scored exactly once, per level.
        assert sorted(predicted) == sorted(set(fold_of) - covered_wards)
        for level in LEVELS:
            at_level = scores.filter(pl.col("level") == level)
            assert at_level["ward_id"].n_unique() == at_level.height == len(predicted)
        assert set(scores["calibrates_fold"].to_list()) == {covered}
        assert covered not in scores["fold"].to_list()


@pytest.mark.parametrize("scheme", config.NATIONAL_INTERVAL_SCHEMES)
def test_no_outer_band_comes_from_a_model_that_saw_the_held_out_fold(
    table: pl.DataFrame, scheme: str
) -> None:
    # The spy checks the training sets itself, so it does not rely on `_check_apart`: with
    # both the fold filter and that check taken out of `outer_bands`, this test fails.
    fold_of = dict(zip(table["ward_id"], table[scheme], strict=True))
    district_of = dict(zip(table["ward_id"], table["district_code"], strict=True))
    calls: list[Call] = []
    bands = quantile.outer_bands(table, scheme, fit=_recorder(calls))
    assert len(calls) == len(set(fold_of.values()))  # one model set per fold
    predicted: list[str] = []
    for seen, scored, has_population in calls:
        (fold,) = {fold_of[w] for w in scored}  # each call predicts one fold
        held_districts = {district_of[w] for w in scored}
        assert not {w for w in seen if fold_of[w] == fold}  # never trained on the fold
        assert not {district_of[w] for w in seen} & held_districts  # nor on its districts
        assert len(seen) == sum(f != fold for f in fold_of.values())  # trained on the rest
        assert not has_population
        predicted += scored
    # Every ward gets its band once, from the model that did not see its fold.
    assert sorted(predicted) == sorted(fold_of)
    assert bands.height == len(LEVELS) * table.height
    assert (bands["fold"] == bands["ward_id"].replace_strict(fold_of)).all()


def test_each_quantile_model_has_its_own_alpha(
    table: pl.DataFrame, fast_quantiles: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Six boosters, one per quantile, each with the fixed settings and its own alpha.
    real = gbm.fit_fold
    fitted: list[tuple[dict[str, object], lgb.Booster]] = []

    def spy(train: pl.DataFrame, params: Mapping[str, object], rounds: int) -> lgb.Booster:
        booster = real(train, params, rounds)
        fitted.append((dict(params), booster))
        return booster

    monkeypatch.setattr(gbm, "fit_fold", spy)
    predict = quantile.lightgbm_band(table.select("ward_id", TARGET, *MODEL_FEATURES))
    assert [params["alpha"] for params, _ in fitted] == list(quantile.alphas())
    for params, booster in fitted:
        assert params == {**config.NATIONAL_INTERVAL_PARAMS, "alpha": params["alpha"]}
        assert booster.params["objective"] == "quantile"
        assert booster.params["alpha"] == params["alpha"]
        assert booster.current_iteration() == config.NATIONAL_INTERVAL_ROUNDS
    # On the training wards the predictions rise with alpha, and so does the share of wards
    # whose log density lies below them.
    predicted = predict(table.select("ward_id", *MODEL_FEATURES))
    y = np.log(table[TARGET].to_numpy() / table["ward_area_km2"].to_numpy())
    means = [float(np.mean(predicted[a])) for a in quantile.alphas()]
    below = [float(np.mean(y < np.asarray(predicted[a]))) for a in quantile.alphas()]
    assert means == sorted(set(means))
    assert below == sorted(set(below))


def test_a_folds_own_population_never_moves_its_adjustment(fast_quantiles: None) -> None:
    # With real quantile LightGBM: multiply fold 2's population by 100. Its adjustments and
    # every score behind them must stay exactly the same; other folds' adjustments may move.
    base = _wards(seed=5)
    changed = base.with_columns(
        pl.when(pl.col("district_5fold") == 2)
        .then(pl.col(TARGET) * 100)
        .otherwise(pl.col(TARGET))
        .alias(TARGET)
    )
    before = quantile.calibrate(base, "district_5fold")
    after = quantile.calibrate(changed, "district_5fold")
    own = pl.col("fold") == 2
    assert before.adjustments.filter(own).equals(after.adjustments.filter(own))
    covered = pl.col("calibrates_fold") == 2
    assert before.scores.filter(covered).equals(after.scores.filter(covered))
    assert not before.adjustments.filter(~own).equals(after.adjustments.filter(~own))


def test_a_district_on_both_sides_of_a_split_is_refused(table: pl.DataFrame) -> None:
    # Plant a leak: one ward of district D1 (fold 1) is moved to fold 0.
    ward = table.filter(pl.col("district_code") == "D1")["ward_id"][0]
    leaky = table.with_columns(
        pl.when(pl.col("ward_id") == ward)
        .then(pl.lit(0, dtype=pl.Int8))
        .otherwise(pl.col("district_5fold"))
        .alias("district_5fold")
    )
    with pytest.raises(quantile.IntervalError, match="districts"):
        quantile.calibration_scores(leaky, "district_5fold", 0, fit=_oracle)
    with pytest.raises(quantile.IntervalError, match="districts"):
        quantile.outer_bands(leaky, "district_5fold", fit=_oracle)


def test_fewer_than_three_folds_are_refused(table: pl.DataFrame) -> None:
    two = table.filter(pl.col("province_lopo") < 2)
    with pytest.raises(quantile.IntervalError, match="three folds"):
        quantile.calibrate(two, "province_lopo", fit=_oracle)


# Schemas ------------------------------------------------------------------------------------


def _interval_row(**changes: object) -> pl.DataFrame:
    row: dict[str, object] = {
        "ward_id": "10000001",
        "boundary_year": 2020,
        "scheme": "district_5fold",
        "fold": 0,
        "model": "LightGBM",
        "level": 0.9,
        "predicted": 100.0,
        "band_low_log_density": 4.0,
        "band_high_log_density": 5.0,
        "adjustment_log": -0.1,
        "interval_low": 60.0,
        "interval_high": 160.0,
        "collapsed": False,
        "widened": False,
        **changes,
    }
    return pl.DataFrame({k: [v] for k, v in row.items()}).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("fold").cast(pl.Int8)
    )


def test_interval_schema_accepts_a_good_row_and_refuses_bad_ones() -> None:
    schemas.NATIONAL_INTERVALS.validate(_interval_row())
    with pytest.raises(pandera.errors.SchemaError, match="low is at most"):
        schemas.NATIONAL_INTERVALS.validate(_interval_row(interval_low=120.0))
    with pytest.raises(pandera.errors.SchemaError, match="at most high"):
        schemas.NATIONAL_INTERVALS.validate(_interval_row(interval_high=90.0))
    with pytest.raises(pandera.errors.SchemaError, match="band is sorted"):
        schemas.NATIONAL_INTERVALS.validate(_interval_row(band_low_log_density=6.0))
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_INTERVALS.validate(_interval_row(level=0.95))
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_INTERVALS.validate(_interval_row(scheme="random_5fold"))
    with pytest.raises(pandera.errors.SchemaError):  # ward_id must be a string
        schemas.NATIONAL_INTERVALS.validate(_interval_row(ward_id=10000001))
    with pytest.raises(pandera.errors.SchemaError):  # every ward table carries boundary_year
        schemas.NATIONAL_INTERVALS.validate(_interval_row().drop("boundary_year"))
    two_widths = pl.concat([_interval_row(), _interval_row(ward_id="10000002", adjustment_log=0.3)])
    with pytest.raises(pandera.errors.SchemaError, match="one adjustment per fold"):
        schemas.NATIONAL_INTERVALS.validate(two_widths)


def test_calibration_and_coverage_schemas_refuse_bad_rows() -> None:
    scores = pl.DataFrame(
        {
            "ward_id": ["10000001"],
            "boundary_year": [2020],
            "scheme": ["district_5fold"],
            "fold": [3],
            "calibrates_fold": [3],
            "level": [0.9],
            "band_low_log_density": [4.0],
            "band_high_log_density": [5.0],
            "actual_log_density": [4.5],
            "score": [-0.5],
        }
    ).with_columns(
        pl.col("boundary_year").cast(pl.Int16),
        pl.col("fold").cast(pl.Int8),
        pl.col("calibrates_fold").cast(pl.Int8),
    )
    with pytest.raises(pandera.errors.SchemaError, match="own fold"):
        schemas.NATIONAL_CALIBRATION.validate(scores)
    schemas.NATIONAL_CALIBRATION.validate(
        scores.with_columns(pl.lit(1, dtype=pl.Int8).alias("calibrates_fold"))
    )  # a negative score is allowed: the ward sits inside its band
    row = {
        "scheme": "district_5fold",
        "grouping": "province",
        "group": "Western Cape",
        "level": 0.9,
        "wards": 10,
        "covered": 8,
        "below": 1,
        "above": 2,  # 8 + 1 + 2 is 11, not 10
        "coverage": 0.8,
        "coverage_before_widening": 0.7,
        "median_width_pct": 1.2,
        "calibration_wards": None,
        "adjustment_log": None,
    }
    bad = pl.DataFrame([row], schema=quantile.COVERAGE_COLUMNS)
    with pytest.raises(pandera.errors.SchemaError, match="add up"):
        schemas.NATIONAL_COVERAGE.validate(bad)
    good = bad.with_columns(pl.lit(1, dtype=pl.Int64).alias("above"))
    schemas.NATIONAL_COVERAGE.validate(good)
    with pytest.raises(pandera.errors.SchemaError, match="never lowers"):
        schemas.NATIONAL_COVERAGE.validate(
            good.with_columns(pl.lit(0.9).alias("coverage_before_widening"))
        )


# Publication of breakdowns ------------------------------------------------------------------


def test_small_settlement_types_are_pooled() -> None:
    types = pl.Series("settlement_type", ["suburban"] * 40 + ["sparse"] * 20 + ["farmland"] * 15)
    pooled = quantile.pooled_types(types)
    assert pooled is not None
    assert pooled.value_counts().sort("settlement_type").rows() == [
        ("pooled", 35),
        ("suburban", 40),
    ]
    assert (
        quantile.pooled_types(pl.Series("settlement_type", ["suburban"] * 40 + ["sparse"] * 29))
        is None
    )
    assert quantile.MIN_PUBLIC_WARDS == errors.MIN_PUBLIC_WARDS == 30


def _group_sizes(**changes: dict[str, int]) -> pl.DataFrame:
    """Coverage rows with ward counts only: 200 wards, 60 of them in the Western Cape."""
    groups = {
        "all": {quantile.ALL_LABEL: 200},
        "outside_western_cape": {quantile.OUTSIDE_LABEL: 140},
        "fold": {"0": 100, "1": 100},
        "province": {"Western Cape": 60, "Eastern Cape": 140},
        "settlement_type_public": {"suburban": 120, errors.POOLED: 80},
        **changes,
    }
    rows = [(g, name, n) for g, members in groups.items() for name, n in members.items()]
    return pl.DataFrame(
        {
            "grouping": [r[0] for r in rows],
            "group": [r[1] for r in rows],
            "wards": [r[2] for r in rows],
        }
    )


def _municipalities(eastern_cape: tuple[str, ...] = ("M3", "M4")) -> pl.DataFrame:
    rows = [("Western Cape", m) for m in ("M1", "M2")] + [("Eastern Cape", m) for m in eastern_cape]
    return pl.DataFrame({"province": [r[0] for r in rows], "muni_code": [r[1] for r in rows]})


def test_each_small_group_stops_publication() -> None:
    # Decision M25, which M28 follows: a group under 30 wards, the pool of small types under 30
    # or a province of one municipality stops every breakdown, not just its own row.
    assert quantile.publication_stops(_group_sizes(), _municipalities()) == []
    cases = {
        "settlement types under 30": _group_sizes(settlement_type_public={}),
        "provinces hold fewer than 30 wards: Western Cape": _group_sizes(
            province={"Western Cape": 29, "Eastern Cape": 171}
        ),
        "folds hold fewer than 30 wards: 1": _group_sizes(fold={"0": 171, "1": 29}),
        # 200 - 180 leaves 20 Western Cape wards, which subtraction would single out.
        "the Western Cape or the wards outside it": _group_sizes(
            outside_western_cape={quantile.OUTSIDE_LABEL: 180}
        ),
    }
    for reason, coverage in cases.items():
        stops = quantile.publication_stops(coverage, _municipalities())
        assert len(stops) == 1 and reason in stops[0], (reason, stops)
    single = quantile.publication_stops(_group_sizes(), _municipalities(("M3",)))
    assert single == ["1 provinces hold a single municipality: Eastern Cape"]


# The width tail (G8a) -----------------------------------------------------------------------


def _width_rows(widths_pct: list[float], level: float = 0.9) -> pl.DataFrame:
    """One ward per width, all with estimate 100, low 100 and high 100 + width."""
    rows = [
        _interval_row(
            ward_id=f"{10000001 + i}", level=level, interval_low=100.0, interval_high=100.0 + w
        )
        for i, w in enumerate(widths_pct)
    ]
    return pl.concat(rows)


def test_width_tail_by_hand() -> None:
    # Widths 1% to 99% of the estimate, plus one at 3500%: the tail is the last ward.
    rows = _width_rows([float(w) for w in range(1, 100)] + [3500.0])
    figures = quantile.width_tail(rows)
    assert figures["median_pct"] == pytest.approx(50.5)
    assert figures["p90_pct"] == pytest.approx(90.1)
    # Position 0.99 * 99 = 98.01 in the sorted list: 99 + 0.01 * (3500 - 99).
    assert figures["p99_pct"] == pytest.approx(99.0 + 0.01 * (3500.0 - 99.0))
    assert figures["max_pct"] == pytest.approx(3500.0)


def test_width_tail_uses_only_the_headline_level() -> None:
    rows = pl.concat([_width_rows([10.0, 20.0, 30.0]), _width_rows([5000.0], level=0.5)])
    assert quantile.width_tail(rows)["max_pct"] == pytest.approx(30.0)


def test_width_tail_refuses_missing_level_and_bad_figures() -> None:
    with pytest.raises(quantile.IntervalError, match="no rows"):
        quantile.width_tail(_width_rows([10.0], level=0.5))
    bad = pl.DataFrame(
        {
            "wards": [1],
            "median_pct": [50.0],
            "p90_pct": [10.0],
            "p99_pct": [60.0],
            "max_pct": [70.0],
        }
    )
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_WIDTH_TAIL.validate(bad)


def test_the_results_section_states_the_width_tail(district_run: quantile.IntervalRun) -> None:
    text = quantile.width_tail_markdown(district_run)
    figures = quantile.width_tail(pl.read_parquet(district_run.path))
    assert f"median {figures['median_pct']:.0f}%" in text
    assert f"wider than {figures['p90_pct']:.0f}% of the estimate" in text
    assert f"wider than {figures['p99_pct']:.0f}%." in text
    assert (
        f"The widest interval is {figures['max_pct'] / 100:.1f} times as wide as its estimate"
        in text
    )
    assert text in quantile.coverage_markdown(district_run)


# The per-province table for leave one province out (G10a, R2 item 1) ------------------------


def _province_coverage() -> pl.DataFrame:
    """Province rows in code order. Names run against the alphabet and coverage and width are
    in no order, so a sort by either would move the rows."""
    provinces = [
        ("Western Cape", 600, 0.95, 0.80),  # code 1
        ("Northern Cape", 100, 0.70, 2.50),  # code 2
        ("Free State", 300, 0.88, 1.10),  # code 3
        ("Eastern Cape", 400, 0.91, 0.60),  # code 4
    ]
    rows = []
    for name, wards, coverage, width in provinces:
        for level in (0.5, 0.8, 0.9):
            rows.append(
                {
                    "scheme": "province_lopo",
                    "grouping": "province",
                    "group": name,
                    "level": level,
                    "wards": wards,
                    "covered": round(wards * coverage) if level == 0.9 else wards // 2,
                    "below": 0,
                    "above": wards - (round(wards * coverage) if level == 0.9 else wards // 2),
                    "coverage": coverage if level == 0.9 else 0.5,
                    "coverage_before_widening": 0.4,
                    "median_width_pct": width if level == 0.9 else 0.1,
                    "calibration_wards": None,
                    "adjustment_log": None,
                }
            )
    return pl.DataFrame(rows, schema=quantile.COVERAGE_COLUMNS)


def test_the_province_table_keeps_code_order_and_the_90_level() -> None:
    table = quantile.province_table(_province_coverage())
    assert table.columns == ["province", "wards", "coverage", "median_width_pct"]
    assert table["province"].to_list() == [
        "Western Cape",
        "Northern Cape",
        "Free State",
        "Eastern Cape",
    ]  # code order: not alphabetical, not by coverage, not by width (W3)
    assert table["wards"].to_list() == [600, 100, 300, 400]
    assert table["coverage"].to_list() == [0.95, 0.70, 0.88, 0.91]
    assert table["median_width_pct"].to_list() == [0.80, 2.50, 1.10, 0.60]


def test_the_province_table_markdown_has_one_row_per_province_unranked() -> None:
    run = quantile.IntervalRun(_province_coverage(), {}, Path("unused"))
    lines = quantile.province_markdown(run).splitlines()
    assert lines[0].startswith("| Held-out province | Wards |")
    assert lines[2:] == [
        "| Western Cape | 600 | 95.0% | 80% |",
        "| Northern Cape | 100 | 70.0% | 250% |",
        "| Free State | 300 | 88.0% | 110% |",
        "| Eastern Cape | 400 | 91.0% | 60% |",
    ]


def test_the_province_table_refuses_missing_rows_and_bad_figures() -> None:
    with pytest.raises(quantile.IntervalError, match="no province rows"):
        quantile.province_table(_province_coverage().filter(pl.col("grouping") != "province"))
    good = quantile.province_table(_province_coverage())
    schemas.NATIONAL_PROVINCE_TABLE.validate(good)
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_PROVINCE_TABLE.validate(good.with_columns(pl.lit(1.2).alias("coverage")))
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_PROVINCE_TABLE.validate(
            good.with_columns(pl.lit("Free State").alias("province"))
        )
    with pytest.raises(pandera.errors.SchemaError):
        schemas.NATIONAL_PROVINCE_TABLE.validate(good.with_columns(pl.lit(0).alias("wards")))


# The method is pinned -----------------------------------------------------------------------


def test_the_method_is_pinned() -> None:
    assert quantile.method_sha256() == config.NATIONAL_INTERVAL_SHA256
    assert config.NATIONAL_INTERVAL_SHA256 == (
        "a67f559a2bc35c9a34bdf97375a76c5ca904eb9ab25c503a420786ba1928500e"
    )
    assert config.NATIONAL_INTERVAL_SCHEMES == ("district_5fold", "province_lopo")
    assert quantile.alphas() == (0.05, 0.1, 0.25, 0.75, 0.9, 0.95)
    assert config.NATIONAL_INTERVAL_PARAMS["objective"] == "quantile"
    pilot = {k: v for k, v in config.PILOT_LGBM_PARAMS.items() if k != "objective"}
    assert {k: v for k, v in config.NATIONAL_INTERVAL_PARAMS.items() if k != "objective"} == pilot
    assert config.NATIONAL_INTERVAL_ROUNDS == config.PILOT_LGBM_ROUNDS == 300
    assert quantile.method_document()["rank_slack"] == 1e-9


def test_the_rank_rule_is_part_of_the_method_hash(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A change to the slack or to the code of the rank function changes the hash, and the run
    # then refuses to start. It runs in the temp repo, so a refusal that failed to fire could
    # not write into the real data folder.
    fixed = quantile.method_sha256()
    with monkeypatch.context() as slack:
        slack.setattr(conformal, "_RANK_SLACK", 1e-6)
        assert quantile.method_sha256() != fixed
        with pytest.raises(quantile.IntervalError, match="M28"):
            quantile.run_national_intervals("district_5fold", track=False)
    assert quantile.method_sha256() == fixed

    def floor_rank(n: int, level: float = 0.9) -> int:
        return max(1, math.floor((n + 1) * level))

    monkeypatch.setattr(quantile, "conformal_rank", floor_rank)
    assert quantile.method_sha256() != fixed


def test_a_stand_in_fitter_needs_the_test_flag(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(quantile.IntervalError, match="tests only"):
        quantile.run_national_intervals("district_5fold", track=False, fit=_oracle)
    assert not quantile.output_paths("district_5fold")[0].exists()
    monkeypatch.setattr(quantile, "ALLOW_TEST_FITTER", True)
    run = quantile.run_national_intervals("district_5fold", track=False, fit=_oracle)
    assert run.meta["fixed_fitter"] is False


def test_tracked_width_is_in_percent(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    from wardpop.models import tracking

    logged: dict[str, object] = {}

    def log_run(**kwargs: object) -> str:
        logged.update(kwargs)
        return "run-id"

    monkeypatch.setattr(tracking, "log_run", log_run)
    monkeypatch.setattr(quantile, "ALLOW_TEST_FITTER", True)
    run = quantile.run_national_intervals("district_5fold", track=True, fit=_oracle)
    metrics = logged["metrics"]
    assert isinstance(metrics, dict)
    for level in LEVELS:
        tag = round(100 * level)
        row = run.coverage.filter((pl.col("grouping") == "all") & (pl.col("level") == level))
        assert metrics[f"median_width_pct_{tag}"] == pytest.approx(100 * row["median_width_pct"][0])
        assert metrics[f"coverage_before_widening_{tag}"] == row["coverage_before_widening"][0]
    assert run.meta["mlflow_run_id"] == "run-id"


# run_national_intervals and `wardpop train --model national-intervals`, on synthetic files --


def _write_stored_national(
    table: pl.DataFrame, scheme: str, out: Path, meta: dict[str, object]
) -> None:
    """The T3.2 files for one scheme, made by the T3.2 code with the tiny settings."""
    nested = tuning.nested_out_of_fold(table, scheme, TINY)
    schemas.MODEL_PREDICTIONS.validate(
        nested.predictions.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(scheme).alias("scheme"),
            pl.lit("LightGBM").alias("model"),
        ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    ).write_parquet(out / f"gbm_national_{scheme}.parquet")
    schemas.NATIONAL_SEARCH.validate(
        nested.search.with_columns(
            pl.lit(scheme).alias("scheme"), pl.col("inner_folds").cast(pl.Int8)
        ).select(*schemas.NATIONAL_SEARCH.columns)
    ).write_parquet(out / f"gbm_national_{scheme}_search.parquet")
    (out / f"gbm_national_{scheme}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


@pytest.fixture
def national_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, table: pl.DataFrame
) -> pl.DataFrame:
    """A temp repo with fake data files and the stored T3.2 files for both schemes."""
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
        "x\n"
        + "".join(
            f"<!-- national_intervals:{s}:start -->\n<!-- national_intervals:{s}:end -->\n"
            for s in config.NATIONAL_INTERVAL_SCHEMES
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(tuning, "load_national_table", lambda scheme: table)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)
    monkeypatch.setattr(tuning, "search_settings", lambda: TINY)
    search_sha = tuning.search_sha256(TINY)
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", search_sha)
    monkeypatch.setattr(quantile, "_province_names", lambda: PROVINCE_NAMES)
    meta = {
        "folds_file_sha256": fake.file_sha256,
        "folds_content_sha256": fake.content_sha256,
        "features_sha256": baselines._sha256(processed / "features.parquet"),
        "population_sha256": baselines._sha256(interim / baselines.POPULATION_FILE),
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "fixed_search": True,
        "search_sha256": search_sha,
    }
    for scheme in config.NATIONAL_INTERVAL_SCHEMES:
        _write_stored_national(table, scheme, out, meta)
    return table


@pytest.fixture
def district_run(national_files: pl.DataFrame) -> quantile.IntervalRun:
    return quantile.run_national_intervals("district_5fold", track=False)


def test_run_writes_an_interval_for_every_ward_and_level(
    national_files: pl.DataFrame, district_run: quantile.IntervalRun
) -> None:
    paths = quantile.output_paths("district_5fold")
    intervals = schemas.NATIONAL_INTERVALS.validate(pl.read_parquet(paths[0]))
    calibration = schemas.NATIONAL_CALIBRATION.validate(pl.read_parquet(paths[1]))
    coverage = schemas.NATIONAL_COVERAGE.validate(pl.read_parquet(paths[2]))
    n = national_files.height
    assert intervals.height == len(LEVELS) * n
    for level in LEVELS:
        at_level = intervals.filter(pl.col("level") == level)
        assert sorted(at_level["ward_id"].to_list()) == sorted(national_files["ward_id"].to_list())
    # The intervals wrap the stored estimate, unchanged.
    stored = pl.read_parquet(
        config.PROCESSED_DIR / "predictions" / "gbm_national_district_5fold.parquet"
    )
    joined = intervals.join(
        stored.select("ward_id", pl.col("predicted").alias("stored")), on="ward_id"
    )
    assert (joined["predicted"] == joined["stored"]).all()
    assert (
        (intervals["interval_low"] <= intervals["predicted"])
        & (intervals["predicted"] <= intervals["interval_high"])
    ).all()
    # The vectorised rule equals the rule one ward at a time.
    area = dict(zip(national_files["ward_id"], national_files["ward_area_km2"], strict=True))
    for r in intervals.head(60).iter_rows(named=True):
        low, high, collapsed, widened = quantile.interval_ends(
            r["band_low_log_density"],
            r["band_high_log_density"],
            r["adjustment_log"],
            r["predicted"],
            area[r["ward_id"]],
        )
        assert (r["interval_low"], r["interval_high"]) == pytest.approx((low, high), rel=1e-12)
        assert (r["collapsed"], r["widened"]) == (collapsed, widened)
    # Each fold is calibrated by every ward outside it, once per level, never its own.
    assert calibration.height == len(LEVELS) * 4 * n
    assert (calibration["fold"] != calibration["calibrates_fold"]).all()
    meta = json.loads(paths[3].read_text(encoding="utf-8"))
    assert meta["fixed_fitter"] is True
    assert meta["band_fits"] == 5 * 5  # each fold's outer set and four inner sets
    assert meta["quantile_models"] == 6 * 25
    assert meta["largest_relative_difference_from_stored"] <= 1e-9
    assert meta["method_sha256"] == config.NATIONAL_INTERVAL_SHA256
    assert set(coverage["grouping"].to_list()) == set(schemas.INTERVAL_GROUPINGS)
    outside = national_files.filter(pl.col("province_code") != "1").height
    assert (
        coverage.filter(pl.col("grouping") == "outside_western_cape")["wards"].to_list()
        == [outside] * 3
    )
    # Overall coverage recomputed here from the files, at every level, after and before the
    # midpoint and the move to the estimate.
    actual = national_files.select("ward_id", TARGET, "ward_area_km2")
    for level in LEVELS:
        part = intervals.filter(pl.col("level") == level).join(actual, on="ward_id")
        inside = (
            (part[TARGET] >= part["interval_low"]) & (part[TARGET] <= part["interval_high"])
        ).mean()
        area, q = part["ward_area_km2"], part["adjustment_log"]
        before = (
            ~part["collapsed"]
            & (part[TARGET] >= area * (part["band_low_log_density"] - q).exp())
            & (part[TARGET] <= area * (part["band_high_log_density"] + q).exp())
        ).mean()
        stored_row = coverage.filter((pl.col("grouping") == "all") & (pl.col("level") == level))
        assert stored_row["coverage"][0] == pytest.approx(inside)
        assert stored_row["coverage_before_widening"][0] == pytest.approx(before)
    assert (coverage["coverage_before_widening"] <= coverage["coverage"]).all()
    assert district_run.meta["publication_stops"] == []


def test_alike_synthetic_districts_are_covered_about_as_often_as_intended(
    district_run: quantile.IntervalRun,
) -> None:
    overall = district_run.coverage.filter(pl.col("grouping") == "all")
    by_level = dict(zip(overall["level"], overall["coverage"], strict=True))
    for level, coverage in by_level.items():
        assert level - 0.12 <= coverage <= min(1.0, level + 0.12), (level, coverage)
    assert by_level[0.5] < by_level[0.8] < by_level[0.9]


def test_run_refuses_estimates_the_code_does_not_reproduce(national_files: pl.DataFrame) -> None:
    path = config.PROCESSED_DIR / "predictions" / "gbm_national_district_5fold.parquet"
    pl.read_parquet(path).with_columns(pl.col("predicted") * 1.01).write_parquet(path)
    with pytest.raises(quantile.IntervalError, match="does not reproduce"):
        quantile.run_national_intervals("district_5fold", track=False)
    assert not quantile.output_paths("district_5fold")[0].exists()


def test_run_refuses_estimates_from_other_data(national_files: pl.DataFrame) -> None:
    meta_path = config.PROCESSED_DIR / "predictions" / "gbm_national_district_5fold.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["population_sha256"] = "older"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(quantile.IntervalError, match="population_sha256"):
        quantile.run_national_intervals("district_5fold", track=False)


def test_run_refuses_random_folds_and_another_method(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(quantile.IntervalError, match="random folds split every district"):
        quantile.run_national_intervals("random_5fold", track=False)
    monkeypatch.setattr(config, "NATIONAL_INTERVAL_ROUNDS", 301)
    with pytest.raises(quantile.IntervalError, match="M28"):
        quantile.run_national_intervals("district_5fold", track=False)


def test_train_national_intervals_writes_the_results_sections(national_files: pl.DataFrame) -> None:
    for scheme in config.NATIONAL_INTERVAL_SCHEMES:
        result = CliRunner().invoke(
            app, ["train", "--model", "national-intervals", "--scheme", scheme, "--no-track"]
        )
        assert result.exit_code == 0, result.output
        assert quantile.SCHEME_LABELS[scheme] in result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    district = doc.split("national_intervals:district_5fold:start -->")[1].split("<!--")[0]
    province = doc.split("national_intervals:province_lopo:start -->")[1].split("<!--")[0]
    n = national_files.height
    assert f"| All wards | {n} |" in district
    assert "measured in held-out districts" in district
    assert "measured in held-out provinces" in province
    assert "| Western Cape |" in district
    assert "| High-rise or apartment |" in district
    assert "fold rows repeat the province rows" in province
    assert "| Held-out province | Wards |" in province
    assert "| Held-out province | Wards |" not in district
    for name in PROVINCE_NAMES.values():
        assert f"| {name} | " in province
    for text in (district, province):
        assert "model error only" in text
        assert "guarantee" not in text.lower()  # review checklist C6


def test_train_national_intervals_outside_the_target_is_recorded_not_hidden(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(quantile, "overall_coverage", lambda run: 0.5)
    result = CliRunner().invoke(
        app, ["train", "--model", "national-intervals", "--scheme", "district_5fold", "--no-track"]
    )
    assert result.exit_code == 0, result.output
    assert "outside the 88 to 92% target" in result.output
    assert "decision M27" in result.output
    assert "Updated docs/results.md" in result.output


def test_a_small_province_stops_the_run_before_results_md(
    national_files: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    # District D0 (24 wards) becomes a province of its own. Its coverage row could single it
    # out, so the run writes its private files, adds nothing to results.md and stops (M25).
    small = national_files.with_columns(
        pl.when(pl.col("district_code") == "D0")
        .then(pl.lit("4"))
        .otherwise(pl.col("province_code"))
        .alias("province_code")
    )
    monkeypatch.setattr(tuning, "load_national_table", lambda scheme: small)
    monkeypatch.setattr(quantile, "_province_names", lambda: {**PROVINCE_NAMES, "4": "Free State"})
    # Fewer rounds stand in for the fixed 300, with their own method hash.
    monkeypatch.setattr(config, "NATIONAL_INTERVAL_ROUNDS", 20)
    monkeypatch.setattr(config, "NATIONAL_INTERVAL_SHA256", quantile.method_sha256())
    doc = config.REPO_ROOT / "docs" / "results.md"
    before = doc.read_bytes()
    result = CliRunner().invoke(
        app, ["train", "--model", "national-intervals", "--scheme", "district_5fold", "--no-track"]
    )
    assert result.exit_code == 2, result.output
    assert "decision M25" in result.output
    assert "Free State" in result.output
    paths = quantile.output_paths("district_5fold")
    for path in paths:
        assert path.is_file(), path
    assert doc.read_bytes() == before
    meta = json.loads(paths[3].read_text(encoding="utf-8"))
    assert meta["publication_stops"] == ["1 provinces hold fewer than 30 wards: Free State"]


def test_train_national_intervals_refuses_the_random_scheme(national_files: pl.DataFrame) -> None:
    result = CliRunner().invoke(
        app, ["train", "--model", "national-intervals", "--scheme", "random_5fold", "--no-track"]
    )
    assert result.exit_code == 2
    assert "M28" in result.output
