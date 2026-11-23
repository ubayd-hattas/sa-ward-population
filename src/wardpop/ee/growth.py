"""Building growth 2016 to 2022 per ward, from two runs of the building extract.

Only count and unmasked volume are used: T1.3 showed both are stable across reduction scales,
while built area is not. The two runs must define those two columns the same way (same source,
and a method version that reads them the same way), or the difference would measure a method
change, not growth. Other bands and the presence threshold do not enter growth, so they may
differ (decision F9). Both runs must be on the same ward vintage as the output (2020 wards).

Scale: the two runs are at the same scale, or the 2022 run is at 8 m and the 2016 run at 16 m.
The T2.1a check passed for exactly that pair (decision F19), so the national 2016 run reads
count and volume at 16 m. Any other pair is refused.
"""

import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

import pandera.errors
import polars as pl

from wardpop.ee.groups import BOUNDARY_YEAR, Feature, feature_schema, with_boundary_year

LATER_YEAR, EARLIER_YEAR = 2022, 2016

FEATURES = (
    Feature(
        "count_2016", "buildings", "Building count from the 2016 temporal layer (extract method)"
    ),
    Feature(
        "volume_2016_m3",
        "m3",
        "Unmasked building volume from the 2016 temporal layer (extract method)",
    ),
    Feature("count_change", "buildings", "Building count 2022 minus 2016"),
    Feature("volume_change_m3", "m3", "Unmasked building volume 2022 minus 2016"),
    Feature(
        "count_ratio",
        "ratio",
        "Building count 2022 over 2016; empty where the 2016 count is 0",
        nullable=True,
    ),
    Feature(
        "volume_ratio",
        "ratio",
        "Unmasked building volume 2022 over 2016; empty where the 2016 volume is 0",
        nullable=True,
    ),
)


# How each buildings method version defines `building_count` and `building_volume_m3`. Version 3
# added bands and redefined the mean height but read these two exactly as version 2 did. A
# version missing here is refused, so a future method change has to be entered on purpose.
COUNT_VOLUME_DEFINITION: dict[str, str] = {
    "2": "stored coarser levels, count and height times pixel area, no presence mask",
    "3": "stored coarser levels, count and height times pixel area, no presence mask",
}


# (2022 scale, 2016 scale) pairs in metres whose count and volume may be compared besides equal
# scales. 8 against 16 passed the T2.1a check on the Western Cape (decision F19).
CHECKED_SCALE_PAIRS: frozenset[tuple[float, float]] = frozenset({(8.0, 16.0)})

EXTRACT_2016_AT_16M = "uv run wardpop ee extract --province {p} --year 2016 --scale 16"


class GrowthError(ValueError):
    """The two extract runs are not comparable."""


@dataclass(frozen=True)
class RunSettings:
    """What decides the count and volume columns of one extract run."""

    source: str
    scale_m: float
    count_volume: str


def _settings(meta_path: Path, year: int) -> RunSettings:
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    params = dict(meta["params"])
    if params.pop("year") != year:
        raise GrowthError(f"{meta_path.name} is not the {year} extract")
    version = meta.get("method_version")
    if version not in COUNT_VOLUME_DEFINITION:
        raise GrowthError(
            f"{meta_path.name} has method version {version!r}, which has no known count and "
            "volume definition"
        )
    return RunSettings(
        str(meta["source"]), float(params["scale_m"]), COUNT_VOLUME_DEFINITION[version]
    )


def comparable(later: RunSettings, earlier: RunSettings) -> bool:
    """Same source and definition, at the same scale or at a pair the T2.1a check passed."""
    scales_ok = (
        later.scale_m == earlier.scale_m
        or (later.scale_m, earlier.scale_m) in CHECKED_SCALE_PAIRS
    )
    return (
        later.source == earlier.source and later.count_volume == earlier.count_volume and scales_ok
    )


def earlier_run(ee_dir: Path, province: str) -> tuple[Path, Path]:
    """The 2016 CSV and meta that growth reads: the 8 m run if it exists, else the 16 m run.

    The national 2016 run is at 16 m (decision F19), so the other eight provinces have only the
    16 m file. The Western Cape has both: its 8 m run, which its growth table was built from,
    and the 16 m run made for the T2.1a check. Ubayd decided on 23 Nov that the Western Cape
    growth is not rebuilt at 16 m (decision F20), so the 8 m file wins wherever it exists.
    """
    for name in (f"buildings_2016_{province}", f"buildings_2016_{province}_s16"):
        csv = ee_dir / f"{name}.csv"
        if csv.is_file():
            return csv, ee_dir / f"{name}.meta.json"
    raise GrowthError(
        f"no 2016 building extract for {province} (buildings_2016_{province}_s16.csv or "
        f"buildings_2016_{province}.csv). Run `{EXTRACT_2016_AT_16M.format(p=province)}` first"
    )


def scales_used(later_meta: Path, earlier_meta: Path) -> dict[str, float]:
    """The scale in metres each input was read at, for the growth table's meta file."""
    return {
        str(LATER_YEAR): _settings(later_meta, LATER_YEAR).scale_m,
        str(EARLIER_YEAR): _settings(earlier_meta, EARLIER_YEAR).scale_m,
    }


def input_meta(*meta_paths: Path) -> dict[str, object]:
    """What a locally derived table was built from, for its own meta file."""
    inputs = {}
    for path in meta_paths:
        meta = json.loads(path.read_text(encoding="utf-8"))
        inputs[path.name] = {
            "created_utc": meta.get("created_utc"),
            "method_version": meta.get("method_version"),
        }
    return {"inputs": inputs}


def growth(
    later: pl.DataFrame, earlier: pl.DataFrame, later_meta: Path, earlier_meta: Path
) -> pl.DataFrame:
    a, b = _settings(later_meta, LATER_YEAR), _settings(earlier_meta, EARLIER_YEAR)
    if not comparable(a, b):
        raise GrowthError(f"count and volume settings differ: {a} against {b}")
    for table in (later, earlier):
        if "boundary_year" not in table.columns or set(table["boundary_year"]) != {BOUNDARY_YEAR}:
            raise GrowthError(f"both extracts must be on {BOUNDARY_YEAR} wards")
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
    table = both.select(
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
    try:
        out: pl.DataFrame = feature_schema("growth_2016_2022", FEATURES).validate(
            with_boundary_year(table)
        )
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise GrowthError(f"growth table failed its schema: {err}") from err
    return out


# Decision F9: the national 2016 run may read count and volume at 16 m if, on the Western Cape,
# the 16 m values differ from the stored 8 m values by a median of at most 0.1% and by at most 1%
# in every ward. Differences are absolute and relative to the 8 m value. Fixed at review R1.
SCALE_CHECK_COLUMNS = ("building_count", "building_volume_m3")
SCALE_CHECK_MEDIAN_MAX = 0.001
SCALE_CHECK_WARD_MAX = 0.01


def _relative_diff(ref: float, other: float) -> float:
    """|other - ref| / ref; a ward with 0 at 8 m passes only if it is 0 at the coarse scale too."""
    if ref > 0:
        return abs(other - ref) / ref
    return 0.0 if other == 0 else math.inf


def scale_check(stored: pl.DataFrame, coarse: pl.DataFrame) -> dict[str, object]:
    """Compare a coarser-scale run with the stored 8 m extract against the F9 marks."""
    if set(stored["ward_id"]) != set(coarse["ward_id"]) or stored.height != coarse.height:
        raise GrowthError("the two runs cover different wards")
    both = stored.select("ward_id", *SCALE_CHECK_COLUMNS).join(
        coarse.select("ward_id", *SCALE_CHECK_COLUMNS),
        on="ward_id",
        suffix="_coarse",
        validate="1:1",
    )
    ward_ids = both["ward_id"].to_list()
    result: dict[str, object] = {"wards": both.height}
    passed = True
    for column in SCALE_CHECK_COLUMNS:
        ref = both[column].to_list()
        other = both[f"{column}_coarse"].to_list()
        diffs = [_relative_diff(r, o) for r, o in zip(ref, other, strict=True)]
        worst = max(range(len(diffs)), key=lambda i: diffs[i])
        median = statistics.median(diffs)
        ok = median <= SCALE_CHECK_MEDIAN_MAX and diffs[worst] <= SCALE_CHECK_WARD_MAX
        passed = passed and ok
        total = sum(ref)
        result[column] = {
            "median_abs_diff": median,
            "max_abs_diff": diffs[worst],
            "max_ward": ward_ids[worst],
            "wards_over_1pct": sum(d > SCALE_CHECK_WARD_MAX for d in diffs),
            "total_diff": sum(other) / total - 1 if total > 0 else None,
            "passes": ok,
        }
    result["passes"] = passed
    return result
