"""Night lights per ward: VIIRS annual 2022, `average_masked` (fires and background removed).

Pixels are about 464 m, larger than the smallest wards, so the reduction reads at 100 m with
each ward's partial pixels weighted by their share; the smallest ward (0.21 km2) gets a value.
"""

from typing import Any

import ee
import polars as pl

from wardpop.ee.groups import Feature, Group

SOURCE = "NOAA/VIIRS/DNB/ANNUAL_V22"
BAND = "average_masked"


def finalise(raw: pl.DataFrame) -> pl.DataFrame:
    return raw.select(
        "ward_id",
        (pl.col("radiance_area") / pl.col("valid_area_m2")).alias("lights_mean"),
        (pl.col("radiance_area") / 1e6).alias("lights_sum"),
    )


GROUP = Group(
    key="lights_2022",
    version="1",
    source=SOURCE,
    year=2022,
    scale_m=100.0,
    raw_columns=("radiance_area", "valid_area_m2"),
    nullable_raw=(),
    features=(
        Feature(
            "lights_mean",
            "nW/cm2/sr",
            "Area-weighted mean of VIIRS 2022 average_masked radiance over the ward",
        ),
        Feature(
            "lights_sum",
            "nW/cm2/sr x km2",
            "VIIRS 2022 average_masked radiance summed over the area of the ward",
        ),
    ),
    finalise=finalise,
    eecu_per_km2_guess=0.01,
    settings=(("band", BAND),),
)


def image(year: int) -> Any:
    lights = (
        ee.ImageCollection(SOURCE)
        .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
        .first()
        .select(BAND)
    )
    area = ee.Image.pixelArea()
    return ee.Image.cat(
        lights.unmask(0).multiply(area).rename("radiance_area"),
        lights.mask().gt(0).unmask(0).multiply(area).rename("valid_area_m2"),
    )
