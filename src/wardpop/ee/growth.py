"""Building growth 2016 to 2022 per ward, from two runs of the building extract.

Only count and volume are used: T1.3 showed both are stable across reduction scales, while built
area is not. The two runs must share every setting except the year (same method version,
threshold and scale), or the difference would measure a method change, not growth.
"""

import json
from pathlib import Path

import polars as pl

from wardpop.ee.groups import Feature

FEATURES = (
    Feature(
        "count_2016", "buildings", "Building count from the 2016 temporal layer (extract method)"
    ),
    Feature(
        "volume_2016_m3", "m3", "Building volume from the 2016 temporal layer (extract method)"
    ),
    Feature("count_change", "buildings", "Building count 2022 minus 2016"),
    Feature("volume_change_m3", "m3", "Building volume 2022 minus 2016"),
    Feature(
        "count_ratio",
        "ratio",
        "Building count 2022 over 2016; empty where the 2016 count is 0",
        nullable=True,
    ),
    Feature(
        "volume_ratio",
        "ratio",
        "Building volume 2022 over 2016; empty where the 2016 volume is 0",
        nullable=True,
    ),
)


class GrowthError(ValueError):
    """The two extract runs are not comparable."""


def _settings(meta_path: Path) -> dict[str, object]:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    params = dict(meta["params"])
    params.pop("year")
    return {
        "params": params,
        "method_version": meta.get("method_version"),
        "source": meta["source"],
    }


def growth(
    later: pl.DataFrame, earlier: pl.DataFrame, later_meta: Path, earlier_meta: Path
) -> pl.DataFrame:
    a, b = _settings(later_meta), _settings(earlier_meta)
    if a != b or a["method_version"] is None:
        raise GrowthError(f"extract settings differ or lack a method version: {a} against {b}")
    if set(later["ward_id"]) != set(earlier["ward_id"]):
        raise GrowthError("the two extracts cover different wards")
    both = later.select("ward_id", "building_count", "building_volume_m3").join(
        earlier.select(
            "ward_id",
            pl.col("building_count").alias("count_2016"),
            pl.col("building_volume_m3").alias("volume_2016_m3"),
        ),
        on="ward_id",
        how="inner",
        validate="1:1",
    )
    return both.select(
        "ward_id",
        "count_2016",
        "volume_2016_m3",
        (pl.col("building_count") - pl.col("count_2016")).alias("count_change"),
        (pl.col("building_volume_m3") - pl.col("volume_2016_m3")).alias("volume_change_m3"),
        pl.when(pl.col("count_2016") > 0)
        .then(pl.col("building_count") / pl.col("count_2016"))
        .otherwise(None)
        .alias("count_ratio"),
        pl.when(pl.col("volume_2016_m3") > 0)
        .then(pl.col("building_volume_m3") / pl.col("volume_2016_m3"))
        .otherwise(None)
        .alias("volume_ratio"),
    ).sort("ward_id")
