"""Opt-in checks against the real Earth Engine. Skipped unless WARDPOP_LIVE_EE=1.

They need a signed-in machine and EE_PROJECT, cost a few EECU-seconds, and confirm what the
fake client cannot: the reduction graph runs and returns the property names the export uses.
"""

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("WARDPOP_LIVE_EE") != "1", reason="set WARDPOP_LIVE_EE=1 to call Earth Engine"
)


def test_reduction_returns_every_exported_property_and_a_point() -> None:
    import ee
    import numpy as np
    import shapely

    from wardpop import config
    from wardpop.ee.buildings import BuildingParams
    from wardpop.ee.client import REDUCER_OUTPUTS, initialise, reduce_wards
    from wardpop.ingest.geometry import geodesic_area_km2

    project = config.ee_project()
    assert project, "EE_PROJECT is not set"
    initialise(project)
    box = shapely.box(18.465, -33.942, 18.475, -33.932)  # the T0.3 Cape Town test box
    wards = ee.FeatureCollection(
        [
            ee.Feature(
                ee.Geometry(shapely.geometry.mapping(box), "EPSG:4326", False), {"ward_id": "x"}
            )
        ]
    )
    rows = reduce_wards(wards, BuildingParams(), "EPSG:32734").getInfo()["features"]
    # Table exports to an asset refuse features with no geometry; each row must carry a point,
    # never the ward polygon. (The first Western Cape run failed on exactly this.)
    assert rows[0]["geometry"] is not None
    assert rows[0]["geometry"]["type"] == "Point"
    props = rows[0]["properties"]
    assert set(REDUCER_OUTPUTS) <= set(props)
    area_m2 = float(geodesic_area_km2(np.array([box], dtype=object))[0]) * 1e6
    assert props["valid_area_m2"] / area_m2 == pytest.approx(1.0, abs=0.01)
    assert props["building_count"] > 0
    assert props["built_area_m2"] > 0
