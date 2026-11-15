"""Scale stability and the threshold choice (T1.3).

The unit tests run everywhere. The live regression test calls Earth Engine and runs only with
WARDPOP_LIVE_EE=1: it fails if building count or volume on the Cape Town test box moves more
than 1% between reduction scales, which would mean the extract's 8 m choice is no longer safe.
"""

import math
import os
from collections.abc import Sequence
from typing import Any

import polars as pl
import pytest
import shapely

from wardpop.ee.checks import (
    SCALE_TOLERANCE,
    THRESHOLDS,
    best_threshold,
    pick_wards,
    relative_spread,
    run_buildings_check,
    threshold_fit,
)


def test_relative_spread_is_measured_from_the_finest_scale() -> None:
    assert relative_spread({2.0: 100.0, 4.0: 101.0, 8.0: 99.5}) == pytest.approx(0.01)
    assert relative_spread({8.0: 0.0, 16.0: 0.0}) == 0.0
    assert relative_spread({8.0: 0.0, 16.0: 1.0}) == math.inf


def test_threshold_fit_prefers_the_threshold_matching_footprints() -> None:
    footprint = [100.0, 200.0, 50.0]
    built = {0.4: [150.0, 300.0, 75.0], 0.5: [101.0, 198.0, 52.0], 0.6: [60.0, 120.0, 30.0]}
    fit = threshold_fit(built, footprint)
    assert fit[0.5] < fit[0.4] and fit[0.5] < fit[0.6]
    assert best_threshold(fit) == 0.5


def test_threshold_ties_go_to_the_middle() -> None:
    assert best_threshold({0.4: 0.1, 0.5: 0.1, 0.6: 0.1}) == 0.5


def frames() -> tuple[pl.DataFrame, pl.DataFrame]:
    rows = [
        # ward, muni, area, count, p90, geometry
        ("19100001", "CPT", 1.0, 10_000.0, 5.0, shapely.box(18.40, -33.95, 18.41, -33.94)),
        ("19100002", "CPT", 10.0, 15_000.0, 40.0, shapely.box(18.41, -33.95, 18.42, -33.94)),
        ("19100003", "CPT", 5.0, 9_000.0, 8.0, shapely.box(18.42, -33.95, 18.43, -33.94)),
        ("10101001", "WC011", 2.0, 3_000.0, 6.0, shapely.box(18.30, -31.60, 18.31, -31.59)),
        ("10101002", "WC011", 4.0, 2_000.0, 6.0, shapely.box(18.31, -31.60, 18.32, -31.59)),
        ("10101003", "WC011", 3.0, 2_400.0, None, shapely.box(18.32, -31.60, 18.33, -31.59)),
        ("10501001", "WC051", 8_000.0, 7_000.0, 5.0, shapely.box(20.8, -33.3, 21.8, -32.3)),
    ]
    buildings = pl.DataFrame(
        {
            "ward_id": [r[0] for r in rows],
            "building_count": [r[3] for r in rows],
            "height_p90_m": [r[4] for r in rows],
        }
    )
    wards = pl.DataFrame(
        {
            "ward_id": [r[0] for r in rows],
            "muni_code": [r[1] for r in rows],
            "area_km2": [r[2] for r in rows],
            "geometry": pl.Series([shapely.to_wkb(r[5]) for r in rows], dtype=pl.Binary),
        }
    )
    return buildings, wards


def test_five_different_wards_are_picked_by_rule() -> None:
    picks = {p.kind: p.ward_id for p in pick_wards(*frames())}
    assert picks == {
        "densest": "19100001",
        "tallest": "19100002",
        "suburban": "19100003",  # CPT densities 10,000, 1,500, 1,800: median 1,800
        "small town": "10101003",  # town densities 1,500, 500, 800: median 800
        "sparsest": "10501001",
    }


def test_ties_near_the_median_go_to_the_lower_code() -> None:
    buildings, wards = frames()
    # Drop 10101003: the two remaining towns (1,500 and 500 per km2) are equally far from 1,000.
    keep = pl.col("ward_id") != "10101003"
    picks = {p.kind: p.ward_id for p in pick_wards(buildings.filter(keep), wards.filter(keep))}
    assert picks["small town"] == "10101001"


def test_a_ward_without_height_is_never_the_tallest() -> None:
    buildings, wards = frames()
    # 19100002 loses its height (no built area); 10101002 becomes the tallest that has one.
    buildings = buildings.with_columns(
        pl.when(pl.col("ward_id") == "19100002")
        .then(None)
        .when(pl.col("ward_id") == "10101002")
        .then(30.0)
        .otherwise(pl.col("height_p90_m"))
        .alias("height_p90_m")
    )
    picks = {p.kind: p.ward_id for p in pick_wards(buildings, wards)}
    assert picks["tallest"] == "10101002"


def test_threshold_fit_uses_the_median_for_an_even_number_of_wards() -> None:
    footprint = [100.0, 100.0, 100.0, 100.0]
    ratios = [1.0, math.e, math.e**2, math.e**10]  # log ratios 0, 1, 2, 10
    fit = threshold_fit({0.5: [100.0 * r for r in ratios]}, footprint)
    assert fit[0.5] == pytest.approx(1.5)  # median of 0, 1, 2, 10; a mean would give 3.25


class FakeCheckClient:
    """Values chosen so a wrong scale or confidence-cut lookup changes the answer."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, float]] = []

    def raster_sums(
        self, geometry: dict[str, Any], crs: str, scale_m: float, thresholds: Sequence[float]
    ) -> dict[str, float]:
        self.calls.append((crs, scale_m))
        sums = {
            "building_count": 1000.0 * (1 + scale_m / 10_000),
            "building_volume_m3": 5000.0 * (1 + scale_m / 1_000),
        }
        for t in thresholds:
            # Only at 8 m does any threshold match the footprint: 400 * (1.6 - 0.6) = 400.
            sums[f"built_area_m2_t{round(t * 100)}"] = 400.0 * (1.6 - t) if scale_m == 8 else 999.0
        return sums

    def v3_summary(self, geometry: dict[str, Any], cuts: Sequence[float]) -> dict[str, float]:
        # Only the 0.70 cut has the footprint the threshold fit should use.
        return {f"count_c{c:g}": 800.0 for c in cuts} | {
            f"area_m2_c{c:g}": 400.0 if c == 0.7 else 10.0 for c in cuts
        }


def test_run_states_crs_and_scale_and_skips_fine_scales_for_large_wards() -> None:
    client = FakeCheckClient()
    result = run_buildings_check(client, *frames(), crs_for=lambda _: "EPSG:32734")
    assert all(crs == "EPSG:32734" for crs, _ in client.calls)
    sparsest = next(w for w in result["wards"] if w["kind"] == "sparsest")
    assert sorted(sparsest["raster"]) == ["16", "8"]  # 8,000 km2: no 2 or 4 m pass
    densest = next(w for w in result["wards"] if w["kind"] == "densest")
    assert sorted(densest["raster"], key=float) == ["2", "4", "8", "16"]
    assert densest["count_spread"] == pytest.approx(14 / 10_000 / 1.0002, rel=1e-3)
    assert densest["volume_spread"] == pytest.approx(14 / 1_000 / 1.002, rel=1e-3)
    # 0.6 wins only if the fit reads the 8 m built areas and the 0.70 footprints.
    assert result["best_threshold_8m"] == 0.6
    assert set(result["threshold_fit_8m"]) == {f"{t:g}" for t in THRESHOLDS}
    assert len(result["hand_count_boxes"]) == 2


@pytest.mark.skipif(
    os.environ.get("WARDPOP_LIVE_EE") != "1", reason="set WARDPOP_LIVE_EE=1 to call Earth Engine"
)
def test_live_count_and_volume_are_stable_across_scales() -> None:
    from wardpop import config
    from wardpop.ee.client import initialise

    project = config.ee_project()
    assert project, "EE_PROJECT is not set"
    client = initialise(project)
    box = shapely.geometry.mapping(shapely.box(18.465, -33.942, 18.475, -33.932))
    sums = {s: client.raster_sums(box, "EPSG:32734", s, (0.5,)) for s in (2.0, 4.0, 8.0, 16.0)}
    for band in ("building_count", "building_volume_m3"):
        spread = relative_spread({s: v[band] for s, v in sums.items()})
        assert spread <= SCALE_TOLERANCE, f"{band} moved {spread:.2%} across scales"
