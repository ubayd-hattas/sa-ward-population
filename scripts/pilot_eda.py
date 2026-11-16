"""Pilot exploration (T1.7, automated version): population against building volume, Western Cape.

Descriptive only. Nothing here feeds a model, a fold, a threshold or a feature choice
(decisions M14, M15). The trend line is fitted on all 406 wards because it only describes the
scatter; it is not a baseline and its numbers must not be quoted as a result.

Run: uv run python scripts/pilot_eda.py
Reads data/processed/features.parquet and data/interim/ward_population_2022.parquet.
Writes PNG figures to docs/notes/figures/ and prints the tables used in docs/notes/pilot-eda.md.
"""

import math
import sys
from dataclasses import dataclass
from pathlib import Path

import polars as pl

REPO = Path(__file__).resolve().parents[1]
FEATURES = REPO / "data" / "processed" / "features.parquet"
POPULATION = REPO / "data" / "interim" / "ward_population_2022.parquet"
FIGURES = REPO / "docs" / "notes" / "figures"

VOLUME_COLUMNS = ("building_volume_m3", "building_volume_built_m3")
CHECK_WARD = "10502004"
TOP_N = 10

FEATURE_COLUMNS = (
    "ward_id",
    "boundary_year",
    "building_count",
    "built_area_m2",
    *VOLUME_COLUMNS,
    "height_mean_m",
    "height_p90_m",
    "ward_area_km2",
    "building_count_per_km2",
    "ghsl_built_surface_m2",
    "ghsl_built_volume_m3",
    "v3_count",
    "slope_mean_deg",
)


@dataclass(frozen=True)
class Trend:
    """Least-squares line log10(population) = intercept + slope * log10(x)."""

    slope: float
    intercept: float
    residual_sd: float


def join_population(features: pl.DataFrame, population: pl.DataFrame) -> pl.DataFrame:
    """Features with the Stats SA 2022 ward figure, joined on ward and boundary year."""
    pop = population.select("ward_id", "boundary_year", "population")
    out = features.join(pop, on=["ward_id", "boundary_year"], how="left", validate="1:1")
    missing = out.filter(pl.col("population").is_null()).height
    if missing:
        raise ValueError(f"{missing} feature wards have no 2022 population figure")
    return out


def fit_trend(x: list[float], y: list[float]) -> Trend:
    """Ordinary least squares on log10 of both sides. Every value must be above 0."""
    if len(x) != len(y) or len(x) < 3:
        raise ValueError("need at least three paired values")
    if min(x) <= 0 or min(y) <= 0:
        raise ValueError("log scale needs values above 0")
    lx = [math.log10(v) for v in x]
    ly = [math.log10(v) for v in y]
    mx = sum(lx) / len(lx)
    my = sum(ly) / len(ly)
    sxx = sum((a - mx) ** 2 for a in lx)
    sxy = sum((a - mx) * (b - my) for a, b in zip(lx, ly, strict=True))
    slope = sxy / sxx
    intercept = my - slope * mx
    resid = [b - (intercept + slope * a) for a, b in zip(lx, ly, strict=True)]
    sd = math.sqrt(sum(r * r for r in resid) / (len(resid) - 2))
    return Trend(slope=slope, intercept=intercept, residual_sd=sd)


def with_residuals(table: pl.DataFrame, column: str, trend: Trend) -> pl.DataFrame:
    """Adds `log10_residual` (population above the line, in log10 units) and `factor`."""
    resid = pl.col("population").log10() - (trend.intercept + trend.slope * pl.col(column).log10())
    return table.with_columns(resid.alias("log10_residual")).with_columns(
        (10 ** pl.col("log10_residual")).alias("factor")
    )


def furthest(table: pl.DataFrame, n: int = TOP_N) -> pl.DataFrame:
    """The n wards with the largest absolute residual, largest first."""
    return table.sort(pl.col("log10_residual").abs(), descending=True).head(n)


def min_top_decile_mean(mean: float, p90: float) -> float:
    """Lowest possible mean of the top 10% of pixels, given the overall mean and the p90.

    The bottom 90% are at most p90 each, so their mean is at most p90. Then
    mean = 0.9 * bottom + 0.1 * top gives top >= (mean - 0.9 * p90) / 0.1.
    """
    return (mean - 0.9 * p90) / 0.1


def plot(table: pl.DataFrame, column: str, trend: Trend, top: pl.DataFrame, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, grid = "#1f2328", "#59636e", "#d8dee4"
    dot, flag = "#2a6fdb", "#c2410c"
    fig, ax = plt.subplots(figsize=(7.5, 5.5), dpi=150)
    flagged = set(top["ward_id"].to_list())
    rest = table.filter(~pl.col("ward_id").is_in(flagged))
    ax.scatter(rest[column], rest["population"], s=12, color=dot, alpha=0.55, linewidths=0)
    ax.scatter(top[column], top["population"], s=22, color=flag, edgecolors="white", linewidths=0.8)
    # Rank numbers, not ward codes: the Cape Town cluster is too tight for codes to fit.
    for rank, row in enumerate(top.iter_rows(named=True), 1):
        ax.annotate(
            str(rank),
            (row[column], row["population"]),
            xytext=(5 if rank % 2 else -9, 4 if rank % 2 else -10),
            textcoords="offset points",
            fontsize=7,
            color=ink,
        )
    lo, hi = float(table[column].min()), float(table[column].max())  # type: ignore[arg-type]
    xs = [lo, hi]
    ax.plot(
        xs,
        [10 ** (trend.intercept + trend.slope * math.log10(v)) for v in xs],
        color=ink,
        linewidth=1.5,
    )
    ax.set_xscale("log")
    ax.set_yscale("log")
    label = {
        "building_volume_m3": "Building volume, unmasked (m³, log scale)",
        "building_volume_built_m3": "Building volume over built pixels (m³, log scale)",
    }[column]
    ax.set_xlabel(label, color=muted)
    ax.set_ylabel("Stats SA 2022 ward population (log scale)", color=muted)
    ax.set_title(
        f"Western Cape pilot, 406 wards (2020 boundaries): slope {trend.slope:.2f}, "
        f"residual SD {trend.residual_sd:.2f} log10",
        fontsize=9,
        color=ink,
        loc="left",
    )
    ax.grid(True, which="major", color=grid, linewidth=0.6)
    ax.tick_params(colors=muted, labelsize=8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(grid)
    fig.text(
        0.01,
        0.01,
        "Line: least squares on log10, all wards, descriptive only. "
        "Orange, numbered: the 10 wards furthest from it (codes in docs/notes/pilot-eda.md).",
        fontsize=7,
        color=muted,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    plt.close(fig)


def main() -> int:
    for path in (FEATURES, POPULATION):
        if not path.is_file():
            print(f"Missing {path.relative_to(REPO).as_posix()}", file=sys.stderr)
            return 2
    features = pl.read_parquet(FEATURES).select(FEATURE_COLUMNS)
    table = join_population(features, pl.read_parquet(POPULATION))
    table = table.with_columns(
        (pl.col("population") / pl.col("building_count")).alias("people_per_building")
    )
    pl.Config.set_tbl_rows(20)
    pl.Config.set_tbl_cols(20)
    pl.Config.set_tbl_width_chars(200)
    print(f"Wards: {table.height}")
    print(
        table.select(
            pl.col("people_per_building").quantile(q).alias(f"ppb_q{int(q * 100)}")
            for q in (0.1, 0.25, 0.5, 0.75, 0.9)
        )
    )
    for column in VOLUME_COLUMNS:
        trend = fit_trend(table[column].to_list(), table["population"].to_list())
        scored = with_residuals(table, column, trend)
        top = furthest(scored)
        out = FIGURES / f"pilot-population-vs-{column}.png"
        plot(scored, column, trend, top, out)
        print(f"\n{column}: slope {trend.slope:.3f}, intercept {trend.intercept:.3f}, ")
        print(f"residual SD {trend.residual_sd:.3f} log10; figure {out.relative_to(REPO)}")
        print(
            top.select(
                "ward_id",
                pl.col("population").round(0),
                pl.col(column).round(0),
                pl.col("factor").round(3),
                pl.col("people_per_building").round(2),
                pl.col("building_count").round(0),
                pl.col("ward_area_km2").round(1),
                pl.col("height_mean_m").round(2),
            )
        )
    ward = table.filter(pl.col("ward_id") == CHECK_WARD).row(0, named=True)
    mean, p90 = ward["height_mean_m"], ward["height_p90_m"]
    built_pixels = ward["built_area_m2"] / 64.0
    ghsl_height = ward["ghsl_built_volume_m3"] / ward["ghsl_built_surface_m2"]
    print(f"\nWard {CHECK_WARD}")
    for key in ("population", "building_count", "v3_count", "built_area_m2", "ward_area_km2"):
        print(f"  {key}: {ward[key]:.1f}")
    print(f"  slope_mean_deg: {ward['slope_mean_deg']:.1f}")
    print(f"  height_mean_m {mean:.3f}, height_p90_m {p90:.3f}")
    print(f"  built pixels at 8 m: about {built_pixels:.0f}")
    print(f"  top 10% of built pixels must average at least {min_top_decile_mean(mean, p90):.2f} m")
    print(f"  GHSL mean height (volume over surface): {ghsl_height:.2f} m")
    print(
        f"  unmasked volume over built volume: "
        f"{ward['building_volume_m3'] / ward['building_volume_built_m3']:.2f}"
    )
    above = table.filter(pl.col("height_mean_m") > pl.col("height_p90_m")).height
    print(f"  wards with mean height above p90: {above} of {table.height}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
