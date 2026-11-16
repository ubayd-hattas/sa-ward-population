"""Check the building numbers two ways before trusting them (T1.3).

For five Western Cape wards of different types, the raster count (sum of the temporal layer's
fractional count) is compared with a count of the V3 building polygons, sums are compared
across reduction scales, and raster built area at several presence thresholds is compared with
the V3 footprint area. The wards are picked by fixed rules from the extract, so the choice can
be repeated.

T1.9 adds `run_band_scale_check`: every column of the version 3 extract at each scale, on the
five T1.3 wards plus three wards named in review R1, through the extract's own image and
reducer. It does not repeat the V3 polygon or threshold work.

The pure logic here is tested with fakes; the Earth Engine calls live in `wardpop.ee.client`.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import polars as pl

SCALES_M: tuple[float, ...] = (2.0, 4.0, 8.0, 16.0)
LARGE_WARD_KM2 = 100.0  # above this, skip the 2 and 4 m reductions (interactive time limits)
THRESHOLDS: tuple[float, ...] = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)
V3_CONFIDENCE_CUTS: tuple[float, ...] = (0.65, 0.70, 0.75)
SCALE_TOLERANCE = 0.01  # count and volume may move 1% between scales

# Two zoom-18 Esri World Imagery tiles (about 126 m square) counted by eye for T1.3.
HAND_COUNT_BOXES: dict[str, tuple[float, float, float, float]] = {
    "A small-town street (ward 10407005), tile 18/157468/148053": (
        23.319854736328125,
        -34.04924594193162,
        23.32122802734375,
        -34.04810808490983,
    ),
    "B dense informal housing (ward 10204014), tile 18/157351/144793": (
        18.842926025390625,
        -33.91601311340169,
        18.84429931640625,
        -33.914873471479495,
    ),
}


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
        if not isinstance(median, float):
            raise ValueError("no wards in a group used to pick check wards")
        # Ties (an even-sized group has two wards equally near its median) go to the lower code.
        ordered = frame.sort([(pl.col("per_km2") - median).abs(), pl.col("ward_id")])
        return str(ordered["ward_id"][0])

    picks = [
        PickedWard(
            str(d.sort(["per_km2", "ward_id"], descending=[True, False])["ward_id"][0]),
            "densest",
            "highest buildings per km2 in the Western Cape",
        ),
        PickedWard(
            str(
                d.drop_nulls("height_p90_m").sort(
                    ["height_p90_m", "ward_id"], descending=[True, False]
                )["ward_id"][0]
            ),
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
        PickedWard(
            str(d.sort(["per_km2", "ward_id"])["ward_id"][0]),
            "sparsest",
            "lowest buildings per km2",
        ),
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
    crs_for: Callable[[Any], str],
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
                "count_spread": _finite(
                    relative_spread({s: v["building_count"] for s, v in raster.items()})
                ),
                "volume_spread": _finite(
                    relative_spread({s: v["building_volume_m3"] for s, v in raster.items()})
                ),
            }
        )
    footprint = [r["v3"]["area_m2_c0.7"] for r in results]
    built = {
        t: [r["raster"]["8"][f"built_area_m2_t{round(t * 100)}"] for r in results]
        for t in THRESHOLDS
    }
    fit = threshold_fit(built, footprint)
    boxes = {}
    for name, bounds in HAND_COUNT_BOXES.items():
        box = shapely.box(*bounds)
        geojson = shapely.geometry.mapping(box)
        crs = crs_for(box)
        boxes[name] = {
            "raster": {f"{s:g}": client.raster_sums(geojson, crs, s, (0.5,)) for s in (0.5, 8.0)},
            "v3": client.v3_summary(geojson, V3_CONFIDENCE_CUTS),
        }
    return {
        "wards": results,
        "threshold_fit_8m": {f"{t:g}": _finite(v) for t, v in fit.items()},
        "best_threshold_8m": best_threshold(fit),
        "hand_count_boxes": boxes,
    }


class BandClient(Protocol):
    def band_sums(
        self, geometry: dict[str, Any], crs: str, scale_m: float
    ) -> dict[str, float | None]:
        """Every extract column (sums and height_p90_m) over one ward at one scale."""


# T1.9 scale check (decision F4): the five T1.3 wards plus the three with the highest ratio of
# unmasked volume to GHSL volume in R1 Finding 2. Fixed by ID so the check repeats exactly.
BAND_CHECK_WARDS: tuple[PickedWard, ...] = (
    PickedWard("19100087", "densest", "T1.3"),
    PickedWard("19100115", "tallest", "T1.3"),
    PickedWard("19100045", "suburban", "T1.3"),
    PickedWard("10104009", "small town", "T1.3"),
    PickedWard("10501002", "sparsest", "T1.3"),
    PickedWard("10502004", "high volume ratio", "R1 Finding 2, ratio 4.26"),
    PickedWard("10102006", "high volume ratio", "R1 Finding 2, ratio 3.82"),
    PickedWard("10405011", "high volume ratio", "R1 Finding 2, ratio 3.75"),
)
BAND_CHECK_LARGE_WARD_KM2 = 500.0  # above this, 8 and 16 m only (interactive time limits)
# Linear in the band like count and volume, so held to the same 1% mark, fixed before the run.
SCALE_STABLE_BANDS: tuple[str, ...] = ("building_count", "building_volume_m3", "presence_area_m2")
# Thresholded at 0.5 on averaged presence, so expected to move with scale like built area.
# Their spreads are recorded, not judged: they are 8 m quantities.
THRESHOLDED_BANDS: tuple[str, ...] = ("built_area_m2", "building_volume_built_m3", "height_p90_m")


def outside_built_share(volume: float | None, built_volume: float | None) -> float | None:
    """Share of unmasked volume that lies outside built pixels; empty where volume is 0."""
    if volume is None or built_volume is None or volume <= 0:
        return None
    return 1 - built_volume / volume


def run_band_scale_check(
    client: BandClient, wards: pl.DataFrame, crs_for: Callable[[Any], str]
) -> dict[str, Any]:
    """Every extract column at each scale on the T1.9 check wards, with spreads per band."""
    import shapely

    results: list[dict[str, Any]] = []
    for pick in BAND_CHECK_WARDS:
        row = wards.filter(pl.col("ward_id") == pick.ward_id).row(0, named=True)
        geom = shapely.from_wkb(row["geometry"])
        crs = crs_for(geom)
        large = row["area_km2"] > BAND_CHECK_LARGE_WARD_KM2
        scales = [s for s in SCALES_M if not large or s >= 8]
        sums = {s: client.band_sums(shapely.geometry.mapping(geom), crs, s) for s in scales}
        spreads: dict[str, float | None] = {}
        for band in (*SCALE_STABLE_BANDS, *THRESHOLDED_BANDS):
            values = {s: v[band] for s, v in sums.items()}
            known = {s: v for s, v in values.items() if v is not None}
            spreads[band] = _finite(relative_spread(known)) if len(known) == len(values) else None
        at_8 = sums[8.0]
        results.append(
            {
                "ward_id": pick.ward_id,
                "kind": pick.kind,
                "rule": pick.rule,
                "area_km2": row["area_km2"],
                "crs": crs,
                "values": {f"{s:g}": v for s, v in sums.items()},
                "spread": spreads,
                "stable_within_tolerance": {b: _within(spreads[b]) for b in SCALE_STABLE_BANDS},
                "outside_built_share_8m": outside_built_share(
                    at_8["building_volume_m3"], at_8["building_volume_built_m3"]
                ),
            }
        )
    return {"tolerance": SCALE_TOLERANCE, "wards": results}


def _within(spread: float | None) -> bool:
    return spread is not None and spread <= SCALE_TOLERANCE


def _finite(x: float) -> float | None:
    """JSON has no infinity; an unmeasurable value is written as null."""
    return x if math.isfinite(x) else None
