import math

import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop.cli import app
from wardpop.models.baselines import (
    BASELINES,
    BaselineError,
    fit,
    out_of_fold,
    predict,
    replace_section,
    results_markdown,
    score,
)


def _table(n: int = 30) -> pl.DataFrame:
    """Synthetic wards in 3 folds. Population follows volume loosely; no real data."""
    rows = []
    for i in range(n):
        volume = 1e5 * (1 + i)
        rows.append(
            {
                "ward_id": f"1{i:07d}",
                "fold": i % 3,
                "muni_code": f"M{i % 5}",
                "population": 1000.0 + 37.0 * i + (i % 4) * 150.0,
                "ward_area_km2": 2.0 + (i % 7),
                "building_count": 300.0 + 11.0 * i,
                "building_volume_m3": volume,
                "building_volume_built_m3": 0.6 * volume,
            }
        )
    return pl.DataFrame(rows).with_columns(pl.col("fold").cast(pl.Int8))


TRAIN = pl.DataFrame(
    {
        "population": [100.0, 300.0, 600.0],
        "ward_area_km2": [1.0, 2.0, 7.0],
        "building_count": [50.0, 100.0, 150.0],
        "building_volume_m3": [9.0, 99.0, 999.0],
        "building_volume_built_m3": [9.0, 99.0, 999.0],
    }
)


def test_fit_by_hand() -> None:
    # B0: 1,000 people over 10 km². B0b: median of 100, 300, 600. B1: 1,000 over 300 buildings.
    assert fit("B0", TRAIN) == {"density_per_km2": 100.0}
    assert fit("B0b", TRAIN) == {"population": 300.0}
    assert fit("B1", TRAIN)["people_per_building"] == pytest.approx(10 / 3)


def test_b2_recovers_an_exact_power_law() -> None:
    # population = 5 * (volume + 1) ** 0.5 exactly, so the line is found exactly.
    volumes = [9.0, 99.0, 999.0, 9999.0]
    train = pl.DataFrame(
        {
            "population": [5 * (v + 1) ** 0.5 for v in volumes],
            "building_volume_m3": volumes,
        }
    )
    params = fit("B2_volume", train)
    assert params["slope"] == pytest.approx(0.5)
    assert params["intercept"] == pytest.approx(math.log(5))
    rows = pl.DataFrame({"building_volume_m3": [399.0]})
    assert predict("B2_volume", params, rows) == pytest.approx([100.0])


def test_predict_by_hand() -> None:
    rows = TRAIN.drop("population").head(2)
    assert predict("B0", {"density_per_km2": 100.0}, rows) == [100.0, 200.0]
    assert predict("B0b", {"population": 300.0}, rows) == [300.0, 300.0]
    assert predict("B1", {"people_per_building": 2.0}, rows) == [100.0, 200.0]


def test_predict_refuses_rows_that_carry_the_population() -> None:
    with pytest.raises(BaselineError, match="must not carry"):
        predict("B0b", {"population": 1.0}, TRAIN)


def test_unknown_baseline_is_refused() -> None:
    with pytest.raises(BaselineError, match="unknown"):
        fit("B9", TRAIN)


def test_out_of_fold_gives_every_ward_one_prediction_per_baseline() -> None:
    table = _table()
    out = out_of_fold(table, "fold")
    assert out.height == table.height * len(BASELINES)
    assert out.group_by("baseline").len()["len"].to_list() == [table.height] * len(BASELINES)
    folds = out.join(table.select("ward_id", pl.col("fold").alias("true_fold")), on="ward_id")
    assert (folds["fold"] == folds["true_fold"]).all()


@pytest.mark.parametrize("held_out", [0, 1, 2])
def test_no_baseline_learns_from_its_own_held_out_fold(held_out: int) -> None:
    # Multiply the population of one fold by 100. If any number were fitted on held-out rows,
    # that fold's own predictions would move. They must not; the other folds' must.
    table = _table()
    changed = table.with_columns(
        pl.when(pl.col("fold") == held_out)
        .then(pl.col("population") * 100)
        .otherwise(pl.col("population"))
    )
    before = out_of_fold(table, "fold")
    after = out_of_fold(changed, "fold")
    joined = before.join(after, on=["ward_id", "baseline"], suffix="_after")
    own = joined.filter(pl.col("fold") == held_out)
    other = joined.filter(pl.col("fold") != held_out)
    assert own["predicted"].to_list() == own["predicted_after"].to_list()
    assert (other["predicted"] != other["predicted_after"]).all()


def test_rows_without_a_fold_take_no_part() -> None:
    table = _table().with_columns(
        pl.when(pl.col("ward_id") == "10000000").then(None).otherwise(pl.col("fold")).alias("fold")
    )
    out = out_of_fold(table, "fold")
    assert "10000000" not in out["ward_id"].to_list()
    # And its population did not reach any fit: changing it changes nothing.
    changed = table.with_columns(
        pl.when(pl.col("ward_id") == "10000000")
        .then(1e9)
        .otherwise(pl.col("population"))
        .alias("population")
    )
    assert out.equals(out_of_fold(changed, "fold"))


def test_one_fold_is_refused() -> None:
    with pytest.raises(BaselineError, match="two folds"):
        out_of_fold(_table().with_columns(pl.lit(0, dtype=pl.Int8).alias("fold")), "fold")


def test_score_has_one_row_per_baseline_with_municipal_error() -> None:
    table = _table()
    results = score(table, out_of_fold(table, "fold"))
    assert results["baseline"].to_list() == list(BASELINES)
    assert results["municipalities"].to_list() == [5.0] * len(BASELINES)
    assert results["median_abs_municipal_error"].min() >= 0  # type: ignore[operator]
    assert "| B0b | 30 |" in results_markdown(results)


def test_replace_section() -> None:
    doc = "a\n<!-- k:start -->\nold\n<!-- k:end -->\nb"
    assert replace_section(doc, "k", "new") == "a\n<!-- k:start -->\nnew\n<!-- k:end -->\nb"
    with pytest.raises(BaselineError, match="markers"):
        replace_section("no markers", "k", "new")


def test_train_refuses_a_model_that_does_not_exist_yet() -> None:
    result = CliRunner().invoke(app, ["train", "--model", "xgboost"])
    assert result.exit_code == 2
    assert "not built yet" in result.output
