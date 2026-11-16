import math

import polars as pl
import pytest

from wardpop.validation.metrics import (
    MetricsError,
    log_errors,
    mean_signed_log_error,
    median_abs_municipal_error,
    median_abs_pct_error,
    municipal_errors,
    rmse_log_density,
    share_within,
    summary,
    summary_by,
)

# Worked by hand. Ratios predicted / actual: 1.1, 0.75, 1.0, 2.0.
# Absolute percentage errors: 0.10, 0.25, 0, 1.0; median of [0, 0.10, 0.25, 1.0] = 0.175.
# Log errors: 0.0953102, -0.2876821, 0, 0.6931472; mean 0.1251938.
# Squares: 0.0090840, 0.0827610, 0, 0.4804530; mean 0.1430745; root 0.3782519.
ACTUAL = [100.0, 200.0, 400.0, 1000.0]
PREDICTED = [110.0, 150.0, 400.0, 2000.0]


def test_median_abs_pct_error_by_hand() -> None:
    assert median_abs_pct_error(ACTUAL, PREDICTED) == pytest.approx(0.175)


def test_rmse_log_density_by_hand() -> None:
    assert rmse_log_density(ACTUAL, PREDICTED) == pytest.approx(0.3782519, abs=1e-7)


def test_mean_signed_log_error_by_hand_and_its_sign() -> None:
    assert mean_signed_log_error(ACTUAL, PREDICTED) == pytest.approx(0.1251938, abs=1e-7)
    assert mean_signed_log_error([100.0], [50.0]) < 0  # a low prediction is negative


def test_log_error_is_the_same_as_log_density_error() -> None:
    area = 3.7
    by_density = math.log(110.0 / area) - math.log(100.0 / area)
    assert log_errors([100.0], [110.0])[0] == pytest.approx(by_density)


def test_share_within_includes_the_boundary() -> None:
    # 0.10 is exactly on the 10% boundary and counts.
    assert share_within(ACTUAL, PREDICTED, 0.10) == 0.5
    assert share_within(ACTUAL, PREDICTED, 0.25) == 0.75
    assert share_within(ACTUAL, PREDICTED, 0.50) == 0.75


def test_summary_has_every_metric() -> None:
    out = summary(ACTUAL, PREDICTED)
    assert out == {
        "wards": 4.0,
        "median_abs_pct_error": pytest.approx(0.175),
        "rmse_log_density": pytest.approx(0.3782519, abs=1e-7),
        "mean_signed_log_error": pytest.approx(0.1251938, abs=1e-7),
        "within_10pct": 0.5,
        "within_25pct": 0.75,
        "within_50pct": 0.75,
    }


def test_summary_by_group() -> None:
    table = pl.DataFrame(
        {"province": ["A", "A", "B", "B"], "actual": ACTUAL, "predicted": PREDICTED}
    )
    out = summary_by(table, "province")
    assert out["province"].to_list() == ["A", "B"]
    # A: errors 0.10 and 0.25 -> median 0.175. B: 0 and 1.0 -> median 0.5.
    assert out["median_abs_pct_error"].to_list() == pytest.approx([0.175, 0.5])


def test_municipal_errors_sum_wards_first() -> None:
    table = pl.DataFrame(
        {"muni_code": ["M1", "M1", "M2", "M2"], "actual": ACTUAL, "predicted": PREDICTED}
    )
    out = municipal_errors(table)
    # M1: 260 against 300 -> -0.1333333. M2: 2400 against 1400 -> 0.7142857.
    assert out["actual"].to_list() == [300.0, 1400.0]
    assert out["predicted"].to_list() == [260.0, 2400.0]
    assert out["pct_error"].to_list() == pytest.approx([-0.1333333, 0.7142857], abs=1e-7)
    assert median_abs_municipal_error(table) == pytest.approx(0.4238095, abs=1e-7)


@pytest.mark.parametrize(
    ("actual", "predicted", "message"),
    [
        ([1.0, 2.0], [1.0], "against"),
        ([], [], "no values"),
        ([0.0], [1.0], "above 0"),
        ([1.0], [-1.0], "above 0"),
        ([1.0], [math.nan], "finite"),
    ],
)
def test_bad_inputs_raise(actual: list[float], predicted: list[float], message: str) -> None:
    with pytest.raises(MetricsError, match=message):
        summary(actual, predicted)
