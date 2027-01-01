"""Pass marks N1 to N6 and N9 of docs/notes/new-wards-method.md, judged once."""

import math
from dataclasses import dataclass, field

import polars as pl

from wardpop.newwards.ranges import WIDE_RATIO, Ranges, coverage, fit, held_out, score

NATIONAL_MAX = 1e-5
MUNICIPAL_MAX = 1e-3
MUNICIPAL_SHARE_MIN = 0.95
COVERAGE_RANGE = (0.85, 0.95)
WEAK_PROVINCE = 0.80
WEAK_PROVINCES_MAX = 2
SMALL_WARD = 5_000  # people; post hoc, from the review of the real figures
GROUP_MIN = 0.85
OUTSIDE_SHARE_MAX = 0.06
WHOLE_WITHIN = 0.02
WHOLE_SHARE_MIN = 0.95


@dataclass
class Marks:
    passed: dict[str, bool] = field(default_factory=dict)
    lines: list[str] = field(default_factory=list)

    def add(self, mark: str, ok: bool, detail: str) -> None:
        self.passed[mark] = ok
        self.lines.append(f"{mark}: {detail} -> {'PASS' if ok else 'FAIL'}")

    @property
    def stop(self) -> bool:
        return not all(ok for mark, ok in self.passed.items() if mark != "N9")


def exchanging(transfers: pl.DataFrame) -> tuple[set[str], set[str]]:
    """Old and new municipalities that take part in a real transfer."""
    real = transfers.filter("real")
    return set(real["muni_old"]), set(real["muni_new"])


def municipal_gaps(
    figures: pl.DataFrame, new_munis: pl.DataFrame, official: pl.DataFrame, left_out: set[str]
) -> pl.DataFrame:
    """Relative gap per new municipality. `official` holds muni_code and population."""
    return (
        figures.join(new_munis, on="ward_id")
        .group_by("muni_code")
        .agg(pl.col("carried").sum())
        .join(official, on="muni_code", how="inner", validate="1:1")
        .filter(~pl.col("muni_code").is_in(sorted(left_out)))
        .with_columns((pl.col("carried") / pl.col("population") - 1).abs().alias("gap"))
        .sort("gap", descending=True)
    )


def calibration_wards(
    figures: pl.DataFrame, official: pl.DataFrame, wards: pl.DataFrame
) -> tuple[pl.DataFrame, int]:
    """Changed wards with a score. `official`: ward_id, population. `wards`: ward_id, province,
    area_km2. Returns the frame and how many wards had an official figure of 0."""
    joined = (
        figures.filter(~pl.col("unchanged"))
        .join(official, on="ward_id", how="inner", validate="1:1")
        .join(wards.select("ward_id", "province", "district", "area_km2"), on="ward_id")
        .with_columns((pl.col("carried") / pl.col("area_km2")).alias("density"))
    )
    usable = joined.filter(pl.col("population") > 0)
    pairs = list(usable.select("carried", "population").iter_rows())
    return (
        usable.with_columns(
            pl.Series("score", [score(c, p) for c, p in pairs], dtype=pl.Float64),
            pl.Series(
                "signed", [math.log(c / p) if c > 0 else -math.inf for c, p in pairs], pl.Float64
            ),
        ),
        joined.height - usable.height,
    )


def small_ward_coverage(tested: pl.DataFrame, weak: list[str]) -> float | None:
    """Held-out coverage of wards with a small carried figure, outside the weak provinces.

    Those provinces have a note of their own. None when small wards are not under 80% either.
    """
    small = tested.filter((pl.col("carried") < SMALL_WARD) & ~pl.col("province").is_in(weak))
    if small.is_empty():
        return None
    share = float(small["covered"].mean())  # type: ignore[arg-type]
    return share if share < WEAK_PROVINCE else None


def judge_whole(marks: Marks, wards: pl.DataFrame) -> bool:
    whole = wards.filter("moved_whole")
    if whole.is_empty():
        marks.add("N9", True, "no changed ward is almost all moved whole")
        return True
    share = float(((whole["carried"] / whole["population"] - 1).abs() <= WHOLE_WITHIN).mean())  # type: ignore[arg-type]
    ok = share >= WHOLE_SHARE_MIN
    marks.add("N9", ok, f"{whole.height} wards almost all moved whole, {share:.1%} within 2%")
    return ok


def judge_ranges(marks: Marks, fitted: pl.DataFrame) -> tuple[Ranges, list[str], pl.DataFrame]:
    """Fit on every ward, test with provinces held out. Returns ranges, weak provinces, tested."""
    thirds = fitted["density"].rank("ordinal")
    size = fitted.height / 3
    fitted = fitted.with_columns(
        pl.Series("density_third", [min(int((r - 1) // size), 2) for r in thirds], pl.Int64)
    )
    tested = held_out(fitted, "province")
    overall = float(tested["covered"].mean())  # type: ignore[arg-type]
    provinces = coverage(tested, "province")
    weak = provinces.filter(pl.col("coverage") < WEAK_PROVINCE)["province"].to_list()
    low, high = COVERAGE_RANGE
    marks.add(
        "N4",
        low <= overall <= high and len(weak) <= WEAK_PROVINCES_MAX,
        f"provinces held out, {tested.height:,} wards: {overall:.1%} inside; under 80%: {weak}",
    )
    groups = pl.concat(
        [
            coverage(tested, by).select(
                pl.format(f"{by} {{}}", pl.col(by)).alias("group"), "coverage"
            )
            for by in ("bin", "density_third")
        ]
    )
    worst = float(groups["coverage"].min())  # type: ignore[arg-type]
    detail = ", ".join(f"{g} {c:.1%}" for g, c in groups.iter_rows())
    marks.add("N5", worst >= GROUP_MIN, detail)
    ranges = fit(fitted["stake"].to_list(), fitted["score"].to_list())
    return ranges, weak, tested


def judge_outside(marks: Marks, new: pl.DataFrame, fitted: pl.DataFrame) -> pl.Series:
    """Which wards with a range lie outside the tested conditions (N6)."""
    weight_low = fitted["max_weight"].quantile(0.01, "linear")
    low, high = (fitted["density"].quantile(q, "linear") for q in (0.01, 0.99))
    outside = new.select(
        (
            pl.col("has_range")
            & (
                (pl.col("max_weight") < weight_low)
                | (pl.col("density") < low)
                | (pl.col("density") > high)
            )
        ).alias("outside")
    ).to_series()
    ranged = int(new["has_range"].sum())
    share = int(outside.sum()) / ranged if ranged else 0.0
    marks.add("N6", share < OUTSIDE_SHARE_MAX, f"{int(outside.sum())} of {ranged:,} ({share:.1%})")
    return outside


def with_ranges(new: pl.DataFrame, ranges: Ranges, weak: list[str]) -> pl.DataFrame:
    """carried_low and carried_high where has_range; `new` already holds `outside`."""
    limits = [
        ranges.limit(s) if has else None for s, has in new.select("stake", "has_range").iter_rows()
    ]
    factor = pl.Series("_f", [None if q is None else math.exp(q) for q in limits], pl.Float64)
    return (
        new.with_columns(factor)
        .with_columns(
            (pl.col("carried") / pl.col("_f")).alias("carried_low"),
            (pl.col("carried") * pl.col("_f")).alias("carried_high"),
            (
                pl.col("has_range") & ((pl.col("_f").pow(2) >= WIDE_RATIO) | pl.col("outside"))
                | ~pl.col("unchanged") & pl.col("province").is_in(weak)
            )
            .fill_null(False)
            .alias("very_uncertain"),
        )
        .drop("_f")
    )
