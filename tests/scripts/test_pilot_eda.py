import importlib.util
import math
from pathlib import Path
from types import ModuleType

import polars as pl
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "pilot_eda.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pilot_eda", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


eda = _load()


def test_fit_trend_recovers_an_exact_power_law() -> None:
    x = [10.0, 100.0, 1000.0, 10000.0]
    y = [3 * v**0.5 for v in x]
    trend = eda.fit_trend(x, y)
    assert trend.slope == pytest.approx(0.5)
    assert trend.intercept == pytest.approx(math.log10(3))
    assert trend.residual_sd == pytest.approx(0.0, abs=1e-12)


def test_fit_trend_refuses_zero_or_too_few_values() -> None:
    with pytest.raises(ValueError, match="above 0"):
        eda.fit_trend([0.0, 1.0, 2.0], [1.0, 2.0, 3.0])
    with pytest.raises(ValueError, match="three"):
        eda.fit_trend([1.0, 2.0], [1.0, 2.0])


def test_residuals_and_ranking_put_the_furthest_ward_first() -> None:
    table = pl.DataFrame(
        {
            "ward_id": ["a", "b", "c"],
            "population": [10.0, 1000.0, 50.0],
            "vol": [10.0, 100.0, 1000.0],
        }
    )
    trend = eda.Trend(slope=1.0, intercept=0.0, residual_sd=0.0)
    scored = eda.with_residuals(table, "vol", trend)
    assert scored["log10_residual"].to_list() == pytest.approx([0.0, 1.0, math.log10(0.05)])
    assert scored["factor"].to_list() == pytest.approx([1.0, 10.0, 0.05])
    assert eda.furthest(scored, 2)["ward_id"].to_list() == ["c", "b"]


def test_join_population_matches_on_ward_and_year_and_refuses_gaps() -> None:
    features = pl.DataFrame({"ward_id": ["1", "2"], "boundary_year": [2020, 2020]})
    population = pl.DataFrame(
        {
            "ward_id": ["1", "2", "2"],
            "boundary_year": [2020, 2020, 2016],
            "population": [5.0, 7.0, 9.0],
        }
    )
    assert eda.join_population(features, population)["population"].to_list() == [5.0, 7.0]
    with pytest.raises(ValueError, match="no 2022 population"):
        eda.join_population(features, population.filter(pl.col("ward_id") == "1"))


def test_min_top_decile_mean_bound() -> None:
    # Bottom 90% all at p90 = 6, mean 6.5: the top 10% must average 11.
    assert eda.min_top_decile_mean(6.5, 6.0) == pytest.approx(11.0)
    # A mean at or below p90 needs no tall tail.
    assert eda.min_top_decile_mean(6.0, 6.0) == pytest.approx(6.0)
