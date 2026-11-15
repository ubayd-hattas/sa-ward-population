"""The crosswalk test, exactly as fixed in docs/notes/crosswalk-test.md before counting.

Census 2011 persons on the 2011 wards are carried to the 2016 wards with the 2011 to 2016 weights
and compared with Stats SA's own Census 2011 persons on the 2016 wards. Errors are relative to
Stats SA's figure. Pass marks come from docs/method.md section 3b.
"""

from dataclasses import dataclass, field
from typing import Any

import polars as pl

from wardpop.crosswalk.weights import carry

TOTAL_TOLERANCE = 0.001  # national and every municipal total
MEDIAN_ERROR_MAX = 0.05  # strictly under
WITHIN = 0.15
WITHIN_SHARE_MIN = 0.90


@dataclass
class TestResult:
    checks: dict[str, bool] = field(default_factory=dict)
    figures: dict[str, Any] = field(default_factory=dict)
    worst: pl.DataFrame = field(default_factory=pl.DataFrame)

    @property
    def persons_pass(self) -> bool:
        return all(self.checks[k] for k in ("national", "municipal", "median", "within_15"))

    @property
    def households_pass(self) -> bool:
        return self.checks["households_median"] and self.checks["households_within_15"]


def _number(value: object) -> float:
    """A polars aggregate as a float; an empty column counts as 0."""
    if value is None:
        return 0.0
    if not isinstance(value, int | float):
        raise TypeError(f"expected a number, got {value!r}")
    return float(value)


def _error_checks(errors: pl.Series, prefix: str, result: TestResult) -> None:
    absolute = errors.abs()
    median = _number(absolute.median())
    within = _number((absolute <= WITHIN).mean())
    result.figures[f"{prefix}median_abs_error"] = median
    result.figures[f"{prefix}share_within_15"] = within
    result.checks[f"{prefix}median" if prefix else "median"] = median < MEDIAN_ERROR_MAX
    result.checks[f"{prefix}within_15" if prefix else "within_15"] = within >= WITHIN_SHARE_MIN


def run_test(
    persons_2011_on_2011: pl.DataFrame,
    dwellings_2011_on_2011: pl.DataFrame,
    stats_sa_on_2016: pl.DataFrame,
    weights_2011_to_2016: pl.DataFrame,
    wards_2016_munis: pl.DataFrame,
    unchanged_2016: set[str],
) -> TestResult:
    """Inputs: ward_id + persons_2011 (2011 wards); ward_id + dwellings_2011 (2011 wards);
    ward_id + persons_2011 + household_heads_2011 (Stats SA, 2016 wards); the 2011 to 2016
    weights; ward_id + muni_code (2016 wards); 2016 wards that one 2011 ward reproduces."""
    result = TestResult()
    moved = carry(persons_2011_on_2011, weights_2011_to_2016, 2011, 2016, ["persons_2011"])
    moved_hh = carry(dwellings_2011_on_2011, weights_2011_to_2016, 2011, 2016, ["dwellings_2011"])
    # Same vintage (2016 wards) on both sides: joining by code is correct here.
    both = (
        stats_sa_on_2016.select("ward_id", "persons_2011", "household_heads_2011")
        .join(moved.rename({"persons_2011": "moved"}), on="ward_id", how="full", coalesce=True)
        .join(
            moved_hh.rename({"dwellings_2011": "moved_hh"}), on="ward_id", how="full", coalesce=True
        )
        .join(wards_2016_munis.select("ward_id", "muni_code"), on="ward_id", how="left")
        .with_columns(pl.col("moved", "moved_hh").fill_null(0.0))
    )
    result.figures["wards_2016"] = both.height
    result.figures["wards_without_stats_sa_row"] = both["persons_2011"].null_count()

    national_moved = float(both["moved"].sum())
    national_stats = float(both["persons_2011"].sum())
    national_gap = abs(national_moved - national_stats) / national_stats
    result.figures["national_moved"] = national_moved
    result.figures["national_stats_sa"] = national_stats
    result.figures["national_gap"] = national_gap
    result.checks["national"] = national_gap <= TOTAL_TOLERANCE

    munis = both.group_by("muni_code").agg(pl.col("moved", "persons_2011").sum())
    munis = munis.with_columns(
        ((pl.col("moved") - pl.col("persons_2011")).abs() / pl.col("persons_2011")).alias("gap")
    )
    result.figures["municipalities"] = munis.height
    result.figures["municipal_worst_gap"] = _number(munis["gap"].max())
    result.figures["municipalities_over_tolerance"] = munis.filter(
        pl.col("gap") > TOTAL_TOLERANCE
    ).height
    result.checks["municipal"] = result.figures["municipalities_over_tolerance"] == 0

    changed = both.filter(~pl.col("ward_id").is_in(list(unchanged_2016)))
    result.figures["changed_wards"] = changed.height
    zero = changed.filter(pl.col("persons_2011") <= 0)
    result.figures["changed_wards_with_zero_stats_sa"] = zero.height
    rated = changed.filter(pl.col("persons_2011") > 0).with_columns(
        ((pl.col("moved") - pl.col("persons_2011")) / pl.col("persons_2011")).alias("error")
    )
    _error_checks(rated["error"], "", result)

    shares = both.with_columns(
        (pl.col("moved_hh") / pl.col("moved_hh").sum().over("muni_code")).alias("share_moved"),
        (
            pl.col("household_heads_2011") / pl.col("household_heads_2011").sum().over("muni_code")
        ).alias("share_stats_sa"),
    ).filter(~pl.col("ward_id").is_in(list(unchanged_2016)))
    result.figures["households_changed_wards_with_zero_stats_sa"] = shares.filter(
        ~(pl.col("share_stats_sa") > 0)
    ).height
    shares = shares.filter(pl.col("share_stats_sa") > 0)
    hh_errors = (shares["share_moved"] - shares["share_stats_sa"]) / shares["share_stats_sa"]
    _error_checks(hh_errors, "households_", result)

    result.worst = (
        rated.with_columns(pl.col("error").abs().alias("abs_error"))
        .sort("abs_error", descending=True)
        .head(20)
        .select("ward_id", "muni_code", "persons_2011", "moved", "error")
    )
    return result


def format_report(result: TestResult) -> str:
    f = result.figures
    mark = {True: "PASS", False: "FAIL"}
    lines = [
        f"1. National total: carried {f['national_moved']:,.2f}, Stats SA "
        f"{f['national_stats_sa']:,.2f}, gap {f['national_gap']:.4%} -> "
        f"{mark[result.checks['national']]}",
        f"2. Municipal totals: {f['municipalities_over_tolerance']} of {f['municipalities']} "
        f"municipalities over 0.1% (worst {f['municipal_worst_gap']:.3%}) -> "
        f"{mark[result.checks['municipal']]}",
        f"3. Changed 2016 wards: {f['changed_wards']:,} ({f['changed_wards_with_zero_stats_sa']} "
        f"with a Stats SA figure of 0 left out). Median absolute error "
        f"{f['median_abs_error']:.2%} (pass under 5%) -> {mark[result.checks['median']]}; "
        f"within 15%: {f['share_within_15']:.1%} (pass at 90%) -> "
        f"{mark[result.checks['within_15']]}",
        f"   ({f['wards_without_stats_sa_row']} 2016 wards had no Stats SA row.)",
        f"4. Household shares, changed wards ({f['households_changed_wards_with_zero_stats_sa']} "
        f"with a Stats SA share of 0 left out): median absolute error "
        f"{f['households_median_abs_error']:.2%} -> {mark[result.checks['households_median']]}; "
        f"within 15%: {f['households_share_within_15']:.1%} -> "
        f"{mark[result.checks['households_within_15']]}",
        f"Crosswalk (items 1 to 3): {mark[result.persons_pass]}. "
        f"Dwellings (item 4): {mark[result.households_pass]}.",
    ]
    return "\n".join(lines)
