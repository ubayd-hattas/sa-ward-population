"""Context features per ward: distance to the nearest dense area, ward area and built share.

Dense area (a first guess, not tuned against population): a 1 km pixel of the 2022 building
layer with at least `DENSE_PER_KM2` buildings. Distance is measured from a point inside the
ward (computed on the laptop) with a distance transform over `SEARCH_PIXELS` pixels; a ward with
no dense pixel within reach comes back empty and stops the run. The 1 km grid is laid in each
district's UTM zone, so values repeat exactly only while a district keeps the same zone (the
zone comes from the district's bounds, so it does).

Ward area and built share need no Earth Engine and are added from local tables. Built share
inherits the scale problem of built area at 8 m (T1.3: down to 0.35 of the V3 footprints in a
small-town ward), so it underestimates where buildings are small or scattered.
"""

from typing import Any

import ee
import pandera.errors
import polars as pl

from wardpop.ee.buildings import BuildingParams
from wardpop.ee.groups import Feature, Group, feature_schema, with_boundary_year

DENSE_PER_KM2 = 1_000.0
GRID_M = 1_000.0
SEARCH_PIXELS = 512  # 512 km at 1 km pixels


def finalise(raw: pl.DataFrame) -> pl.DataFrame:
    return raw.select("ward_id", (pl.col("distance_m") / 1000).alias("dense_distance_km"))


GROUP = Group(
    key="context_dense_2022",
    version="2",  # 2: distances beyond the search radius are empty
    source="Open Buildings 2.5D Temporal 2022 count at 1 km",
    year=2022,
    scale_m=GRID_M,
    raw_columns=("distance_m",),
    nullable_raw=(),
    features=(
        Feature(
            "dense_distance_km",
            "km",
            "Distance from a point inside the ward to the nearest 1 km cell with at least "
            "1,000 buildings (2022 layer)",
        ),
    ),
    finalise=finalise,
    coverage_column=None,
    eecu_per_km2_guess=0.001,
    settings=(
        ("dense_per_km2", DENSE_PER_KM2),
        ("grid_m", GRID_M),
        ("search_pixels", SEARCH_PIXELS),
    ),
)

LOCAL_FEATURES = (
    Feature("ward_area_km2", "km2", "Ward area in the equal-area projection"),
    Feature(
        "built_share",
        "share of ward area",
        "Built area (presence at least 0.5 at 8 m) over ward area; underestimates small or "
        "scattered buildings",
    ),
)


def rows(points: Any, crs: str) -> Any:
    from wardpop.ee.client import building_image

    params = BuildingParams(year=2022, scale_m=GRID_M)
    count_km2 = (
        building_image(params, crs)
        .select("building_count")
        .divide(ee.Image.pixelArea())
        .multiply(1e6)
        .reproject(ee.Projection(crs).atScale(GRID_M))
    )
    dense = count_km2.gte(DENSE_PER_KM2)
    distance = (
        dense.fastDistanceTransform(SEARCH_PIXELS, "pixels", "squared_euclidean")
        .sqrt()
        .multiply(GRID_M)
    )
    # Out of reach, the transform returns about 46,341 km (the square root of the largest
    # 32-bit integer, in pixels), not an empty pixel. Mask it so such a ward stops the run.
    distance = (
        distance.updateMask(distance.lte(SEARCH_PIXELS * GRID_M))
        .reproject(ee.Projection(crs).atScale(GRID_M))
        .rename("distance_m")
    )
    sampled = distance.reduceRegions(
        collection=points, reducer=ee.Reducer.first(), scale=GRID_M, crs=crs
    )
    return sampled.map(
        lambda f: ee.Feature(None, {"ward_id": f.get("ward_id"), "distance_m": f.get("first")})
    )


class LocalContextError(ValueError):
    """The building extract does not match the ward table."""


def local_context(wards: pl.DataFrame, buildings: pl.DataFrame, province: str) -> pl.DataFrame:
    """Ward area and built share, from the ward table and the building extract."""
    table = (
        wards.filter(pl.col("province") == province)
        .select("ward_id", "area_km2")
        .join(
            buildings.select("ward_id", "built_area_m2"), on="ward_id", how="left", validate="1:1"
        )
    )
    if table["built_area_m2"].null_count():
        raise LocalContextError("building extract is missing wards")
    out = table.select(
        "ward_id",
        pl.col("area_km2").alias("ward_area_km2"),
        (pl.col("built_area_m2") / (pl.col("area_km2") * 1e6)).alias("built_share"),
    ).sort("ward_id")
    try:
        validated: pl.DataFrame = feature_schema("context_local", LOCAL_FEATURES).validate(
            with_boundary_year(out)
        )
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise LocalContextError(f"local context failed its schema: {err}") from err
    return validated
