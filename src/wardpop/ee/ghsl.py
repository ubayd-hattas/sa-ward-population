"""GHSL built-up surface and volume per ward, 2020 epoch (R2023A), read at the native 100 m.

The bands hold totals per 100 m cell, so they are turned into per-m2 densities and multiplied
by pixel area. Non-residential surface moved 17% between 100 and 200 m on the test box, hence
100 m. GHSL is a second opinion on buildings from a different sensor and method.
"""

from typing import Any

import ee
import polars as pl

from wardpop.ee.groups import Feature, Group, share

SURFACE = "JRC/GHSL/P2023A/GHS_BUILT_S"
VOLUME = "JRC/GHSL/P2023A/GHS_BUILT_V"
CELL_M2 = 100.0 * 100.0


def finalise(raw: pl.DataFrame) -> pl.DataFrame:
    return raw.select(
        "ward_id",
        pl.col("built_surface").alias("ghsl_built_surface_m2"),
        pl.col("built_surface_nres").alias("ghsl_built_surface_nres_m2"),
        pl.col("built_volume_total").alias("ghsl_built_volume_m3"),
        pl.col("built_volume_nres").alias("ghsl_built_volume_nres_m3"),
        share("built_surface_nres", "built_surface").alias("ghsl_nres_surface_share"),
    )


GROUP = Group(
    key="ghsl_2020",
    version="1",
    source=f"{SURFACE}; {VOLUME}",
    year=2020,
    scale_m=100.0,
    raw_columns=(
        "built_surface",
        "built_surface_nres",
        "built_volume_total",
        "built_volume_nres",
        "valid_area_m2",
    ),
    nullable_raw=(),
    features=(
        Feature("ghsl_built_surface_m2", "m2", "GHSL 2020 built-up surface summed over the ward"),
        Feature(
            "ghsl_built_surface_nres_m2",
            "m2",
            "GHSL 2020 non-residential built-up surface summed over the ward",
        ),
        Feature("ghsl_built_volume_m3", "m3", "GHSL 2020 built-up volume summed over the ward"),
        Feature(
            "ghsl_built_volume_nres_m3",
            "m3",
            "GHSL 2020 non-residential built-up volume summed over the ward",
        ),
        Feature(
            "ghsl_nres_surface_share",
            "share",
            "Non-residential share of GHSL 2020 built-up surface; empty where the ward has none",
            nullable=True,
        ),
    ),
    finalise=finalise,
    eecu_per_km2_guess=0.01,
    settings=(("cell_m2", CELL_M2),),
)


def image(year: int) -> Any:
    def epoch(collection: str) -> Any:
        return (
            ee.ImageCollection(collection).filterDate(f"{year}-01-01", f"{year + 1}-01-01").first()
        )

    surface = epoch(SURFACE)
    volume = epoch(VOLUME)
    area = ee.Image.pixelArea()
    sums = ee.Image.cat(surface, volume).unmask(0).divide(CELL_M2).multiply(area)
    valid = surface.select(0).mask().gt(0).unmask(0).multiply(area).rename("valid_area_m2")
    return sums.addBands(valid)
