"""Error metrics for out-of-fold predictions (method.md section 4).

Every function takes the Stats SA 2022 figure (`actual`) and a prediction (`predicted`), both in
people per ward. Conventions, the same everywhere:

- Logs are natural logs.
- A log error is log(predicted) - log(actual), so a positive value means the prediction is high.
- Log density error equals log population error: density is population over the same ward
  area on both sides, so the area cancels. That is why no function needs the area.
- "Within 10%" means |predicted / actual - 1| <= 0.10, the boundary included.
- Values must be above 0 and finite. A bad value raises; no row is dropped quietly.

There is no R² here on purpose (decision M7b).
"""

import math
import statistics
from collections.abc import Sequence

import polars as pl

WITHIN_LEVELS = (0.10, 0.25, 0.50)
_TOLERANCE_SLACK = 1e-9  # so 110 against 100 counts as within 10% despite float rounding


class MetricsError(ValueError):
    """Inputs a metric cannot be computed on."""


def _pairs(actual: Sequence[float], predicted: Sequence[float]) -> list[tuple[float, float]]:
    if len(actual) != len(predicted):
        raise MetricsError(f"{len(actual)} actual values against {len(predicted)} predictions")
    if not actual:
        raise MetricsError("no values")
    pairs = list(zip(actual, predicted, strict=True))
    for a, p in pairs:
        if not (math.isfinite(a) and math.isfinite(p)) or a <= 0 or p <= 0:
            raise MetricsError(f"values must be finite and above 0, got actual {a}, predicted {p}")
    return pairs


def log_errors(actual: Sequence[float], predicted: Sequence[float]) -> list[float]:
    """log(predicted) - log(actual) per ward."""
    return [math.log(p) - math.log(a) for a, p in _pairs(actual, predicted)]


def median_abs_pct_error(actual: Sequence[float], predicted: Sequence[float]) -> float:
    """Median of |predicted / actual - 1|, as a fraction (0.34 is 34%)."""
    return statistics.median(abs(p / a - 1) for a, p in _pairs(actual, predicted))


def rmse_log_density(actual: Sequence[float], predicted: Sequence[float]) -> float:
    """Root mean squared log error, which is the RMSE of log density (the area cancels)."""
    errors = log_errors(actual, predicted)
    return math.sqrt(sum(e * e for e in errors) / len(errors))


def mean_signed_log_error(actual: Sequence[float], predicted: Sequence[float]) -> float:
    """Mean of log(predicted) - log(actual). Above 0: the predictions run high overall."""
    errors = log_errors(actual, predicted)
    return sum(errors) / len(errors)


def share_within(actual: Sequence[float], predicted: Sequence[float], level: float) -> float:
    """Share of wards with |predicted / actual - 1| <= level."""
    pairs = _pairs(actual, predicted)
    hits = sum(abs(p - a) <= level * a * (1 + _TOLERANCE_SLACK) for a, p in pairs)
    return hits / len(pairs)


def summary(actual: Sequence[float], predicted: Sequence[float]) -> dict[str, float]:
    """Every ward-level metric from method.md section 4, keyed by a column-friendly name."""
    out = {
        "wards": float(len(_pairs(actual, predicted))),
        "median_abs_pct_error": median_abs_pct_error(actual, predicted),
        "rmse_log_density": rmse_log_density(actual, predicted),
        "mean_signed_log_error": mean_signed_log_error(actual, predicted),
    }
    for level in WITHIN_LEVELS:
        out[f"within_{round(level * 100)}pct"] = share_within(actual, predicted, level)
    return out


def summary_by(
    table: pl.DataFrame, group: str, actual: str = "actual", predicted: str = "predicted"
) -> pl.DataFrame:
    """`summary` for each value of `group` (province, settlement type, fold), one row each."""
    rows = []
    for (key,), part in table.group_by(group, maintain_order=False):
        rows.append({group: key, **summary(part[actual].to_list(), part[predicted].to_list())})
    return pl.DataFrame(rows).sort(group)


def municipal_errors(
    table: pl.DataFrame,
    municipality: str = "muni_code",
    actual: str = "actual",
    predicted: str = "predicted",
) -> pl.DataFrame:
    """Ward predictions summed per municipality against the summed ward figures.

    Stats SA's ward figures sum to the Census 2022 municipal totals (checked at ingest), so the
    summed `actual` is the municipal total. `pct_error` is predicted / actual - 1, signed.
    """
    _pairs(table[actual].to_list(), table[predicted].to_list())
    return (
        table.group_by(municipality)
        .agg(
            pl.len().alias("wards"),
            pl.col(actual).sum().alias("actual"),
            pl.col(predicted).sum().alias("predicted"),
        )
        .with_columns((pl.col("predicted") / pl.col("actual") - 1).alias("pct_error"))
        .sort(municipality)
    )


def median_abs_municipal_error(
    table: pl.DataFrame,
    municipality: str = "muni_code",
    actual: str = "actual",
    predicted: str = "predicted",
) -> float:
    """Median over municipalities of |summed prediction / summed figure - 1|."""
    errors: list[float] = municipal_errors(table, municipality, actual, predicted)[
        "pct_error"
    ].to_list()
    return statistics.median(abs(e) for e in errors)
