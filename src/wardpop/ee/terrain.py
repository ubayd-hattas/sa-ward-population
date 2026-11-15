"""Terrain per ward: SRTM 30 m elevation and slope, read at the native 30 m.

Slope computed on a coarser grid is flatter (9.2 against 8.5 degrees between 30 and 90 m on the
test box), so the reduction stays at 30 m.
"""

from typing import Any

import ee
import polars as pl

from wardpop.ee.groups import Feature, Group

SOURCE = "USGS/SRTMGL1_003"


def finalise(raw: pl.DataFrame) -> pl.DataFrame:
    return raw.select(
        "ward_id",
        (pl.col("elevation_area") / pl.col("valid_area_m2")).alias("elevation_mean_m"),
        (pl.col("slope_area") / pl.col("valid_area_m2")).alias("slope_mean_deg"),
    )


GROUP = Group(
    key="terrain_srtm",
    version="1",
    source=SOURCE,
    year=2000,
    scale_m=30.0,
    raw_columns=("elevation_area", "slope_area", "valid_area_m2"),
    nullable_raw=(),
    features=(
        Feature("elevation_mean_m", "m", "Area-weighted mean SRTM elevation over the ward"),
        Feature(
            "slope_mean_deg", "degrees", "Area-weighted mean slope from SRTM at 30 m over the ward"
        ),
    ),
    finalise=finalise,
    eecu_per_km2_guess=0.03,
)


def image(year: int) -> Any:
    del year  # SRTM is a single survey from 2000
    dem = ee.Image(SOURCE).select("elevation")
    slope = ee.Terrain.slope(dem)
    area = ee.Image.pixelArea()
    return ee.Image.cat(
        dem.unmask(0).multiply(area).rename("elevation_area"),
        slope.unmask(0).multiply(area).rename("slope_area"),
        dem.mask().gt(0).unmask(0).multiply(area).rename("valid_area_m2"),
    )
