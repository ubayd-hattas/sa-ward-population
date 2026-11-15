"""Check the building numbers two ways before trusting them (T1.3).

For five Western Cape wards of different types, the raster count (sum of the temporal layer's
fractional count) is compared with a count of the V3 building polygons, sums are compared
across reduction scales, and raster built area at several presence thresholds is compared with
the V3 footprint area. The wards are picked by fixed rules from the extract, so the choice can
be repeated.

The pure logic here is tested with fakes; the Earth Engine calls live in `wardpop.ee.client`.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import polars as pl

SCALES_M: tuple[float, ...] = (2.0, 4.0, 8.0, 16.0)
LARGE_WARD_KM2 = 100.0  # above this, skip the 2 and 4 m reductions (interactive time limits)
THRESHOLDS: tuple[float, ...] = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)
V3_CONFIDENCE_CUTS: tuple[float, ...] = (0.65, 0.70, 0.75)
SCALE_TOLERANCE = 0.01  # count and volume may move 1% between scales


@dataclass(frozen=True)
class PickedWard:
    ward_id: str
    kind: str
    rule: str


class CheckClient(Protocol):
    def raster_sums(
        self, geometry: dict[str, Any], crs: str, scale_m: float, thresholds: Sequence[float]
    ) -> dict[str, float]:
        """building_count, building_volume_m3, built_area_m2_t<percent> over one ward."""

    def v3_summary(self, geometry: dict[str, Any], cuts: Sequence[float]) -> dict[str, float]:
        """count_c<cut> and area_m2_c<cut>: V3 polygons whose centroid lies in the ward."""


def pick_wards(buildings: pl.DataFrame, wards: pl.DataFrame) -> list[PickedWard]:
    """Five wards of different types, chosen by fixed rules from the extract."""
    d = buildings.join(wards.select("ward_id", "muni_code", "area_km2"), on="ward_id").with_columns(
        (pl.col("building_count") / pl.col("area_km2")).alias("per_km2")
    )
    metro = d.filter(pl.col("muni_code") == "CPT")
    towns = d.filter((pl.col("muni_code") != "CPT") & (pl.col("area_km2") < 5))

    def nearest_median(frame: pl.DataFrame) -> str:
        median = frame["per_km2"].median()
        assert isinstance(median, float)
        return str(frame.sort((pl.col("per_km2") - median).abs()).row(0, named=True)["ward_id"])

    picks = [
        PickedWard(
            str(d.sort("per_km2", descending=True)["ward_id"][0]),
            "densest",
            "highest buildings per km2 in the Western Cape",
        ),
        PickedWard(
            str(d.sort("height_p90_m", descending=True)["ward_id"][0]),
            "tallest",
            "highest 90th-percentile building height",
        ),
        PickedWard(
            nearest_median(metro), "suburban", "Cape Town ward nearest the metro median density"
        ),
        PickedWard(
            nearest_median(towns),
            "small town",
            "non-metro ward under 5 km2 nearest that group's median",
        ),
        PickedWard(str(d.sort("per_km2")["ward_id"][0]), "sparsest", "lowest buildings per km2"),
    ]
    if len({p.ward_id for p in picks}) != len(picks):
        raise ValueError("the rules picked the same ward twice")
    return picks


def relative_spread(values: Mapping[float, float]) -> float:
    """Largest relative gap from the finest scale's value, over all scales given."""
    reference = values[min(values)]
    if reference == 0:
        return 0.0 if all(v == 0 for v in values.values()) else math.inf
    return max(abs(v - reference) / abs(reference) for v in values.values())


def threshold_fit(
    raster_built: Mapping[float, Sequence[float]], footprint: Sequence[float]
) -> dict[float, float]:
    """Median absolute log ratio of raster built area to V3 footprint area, per threshold.

    Zero means the raster built area matches the polygon footprints in the typical ward.
    """
    fit = {}
    for threshold, built in raster_built.items():
        ratios = sorted(
            abs(math.log(b / f)) for b, f in zip(built, footprint, strict=True) if b > 0 and f > 0
        )
        if not ratios:
            fit[threshold] = math.inf
            continue
        mid = len(ratios) // 2
        fit[threshold] = ratios[mid] if len(ratios) % 2 else (ratios[mid - 1] + ratios[mid]) / 2
    return fit


def best_threshold(fit: Mapping[float, float]) -> float:
    return min(fit, key=lambda t: (fit[t], abs(t - 0.5)))


def run_buildings_check(
    client: CheckClient,
    buildings: pl.DataFrame,
    wards: pl.DataFrame,
    crs_for: Any,
) -> dict[str, Any]:
    """Measure the five picked wards. `crs_for(geometry)` gives the UTM zone for a ward."""
    import shapely

    picks = pick_wards(buildings, wards)
    results: list[dict[str, Any]] = []
    for pick in picks:
        row = wards.filter(pl.col("ward_id") == pick.ward_id).row(0, named=True)
        geom = shapely.from_wkb(row["geometry"])
        geojson = shapely.geometry.mapping(geom)
        crs = crs_for(geom)
        scales = [s for s in SCALES_M if row["area_km2"] <= LARGE_WARD_KM2 or s >= 8]
        raster = {s: client.raster_sums(geojson, crs, s, THRESHOLDS) for s in scales}
        results.append(
            {
                "ward_id": pick.ward_id,
                "kind": pick.kind,
                "rule": pick.rule,
                "area_km2": row["area_km2"],
                "crs": crs,
                "raster": {f"{s:g}": v for s, v in raster.items()},
                "v3": client.v3_summary(geojson, V3_CONFIDENCE_CUTS),
                "count_spread": relative_spread(
                    {s: v["building_count"] for s, v in raster.items()}
                ),
                "volume_spread": relative_spread(
                    {s: v["building_volume_m3"] for s, v in raster.items()}
                ),
            }
        )
    footprint = [r["v3"]["area_m2_c0.7"] for r in results]
    built = {
        t: [r["raster"]["8"][f"built_area_m2_t{round(t * 100)}"] for r in results]
        for t in THRESHOLDS
    }
    fit = threshold_fit(built, footprint)
    return {
        "wards": results,
        "threshold_fit_8m": {f"{t:g}": v for t, v in fit.items()},
        "best_threshold_8m": best_threshold(fit),
    }
