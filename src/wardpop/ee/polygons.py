"""Building size distribution per ward from the Open Buildings V3 polygons.

A polygon belongs to the ward holding its centre point (the V3 `longitude_latitude` property),
at confidence 0.70 or more, as in the T1.3 buildings check. Bin edges are the first guess from
method.md (20, 60, 150 and 400 m2) and are not tuned against population. The bins add up to the
total by construction, and `finalise` checks it.
"""

from typing import Any

import ee
import polars as pl

from wardpop.config import BUILDINGS_V3_ID
from wardpop.ee.groups import Feature, Group, share

CONFIDENCE = 0.70
EDGES_M2 = (20, 60, 150, 400)
BINS = ("lt20", "20_60", "60_150", "150_400", "ge400")


class PolygonsError(ValueError):
    """Size bins do not add up to the total."""


def finalise(raw: pl.DataFrame) -> pl.DataFrame:
    gap = raw.select(
        (pl.sum_horizontal(*(f"count_{b}" for b in BINS)) - pl.col("count_total")).abs().max()
    ).item()
    if gap and gap > 0:
        raise PolygonsError(f"size bins differ from the total by up to {gap}")
    return raw.select(
        "ward_id",
        pl.col("count_total").alias("v3_count"),
        *(share(f"count_{b}", "count_total").alias(f"v3_share_{b}") for b in BINS),
        pl.when(pl.col("count_total") > 0)
        .then(pl.col("area_median"))
        .otherwise(None)
        .alias("v3_area_median_m2"),
    )


GROUP = Group(
    key="v3_sizes",
    version="1",
    source=BUILDINGS_V3_ID,
    year=2023,
    scale_m=0.0,  # vector data: no raster scale
    raw_columns=("count_total", *(f"count_{b}" for b in BINS), "area_median"),
    nullable_raw=("area_median",),
    features=(
        Feature(
            "v3_count", "buildings", "V3 polygons (confidence 0.70 or more) centred in the ward"
        ),
        *(
            Feature(
                f"v3_share_{b}",
                "share of V3 polygons",
                f"Share of the ward's V3 polygons in size bin {b} m2; empty with no polygons",
                nullable=True,
            )
            for b in BINS
        ),
        Feature(
            "v3_area_median_m2",
            "m2",
            "Median footprint area of the ward's V3 polygons (Earth Engine's histogram-based "
            "estimate); empty with no polygons",
            nullable=True,
        ),
    ),
    finalise=finalise,
    coverage_column=None,
    eecu_per_km2_guess=0.1,
    settings=(("confidence", CONFIDENCE), ("edges_m2", EDGES_M2)),
)


def rows(wards: Any) -> Any:
    polygons = ee.FeatureCollection(BUILDINGS_V3_ID)

    def per_ward(ward: Any) -> Any:
        geom = ward.geometry()
        centres = (
            polygons.filterBounds(geom)
            .filter(ee.Filter.gte("confidence", CONFIDENCE))
            .map(
                lambda f: ee.Feature(
                    ee.Geometry(f.get("longitude_latitude")),
                    {
                        "a": f.get("area_in_meters"),
                        "bin": ee.Number(f.get("area_in_meters"))
                        .gte(EDGES_M2[0])
                        .add(ee.Number(f.get("area_in_meters")).gte(EDGES_M2[1]))
                        .add(ee.Number(f.get("area_in_meters")).gte(EDGES_M2[2]))
                        .add(ee.Number(f.get("area_in_meters")).gte(EDGES_M2[3]))
                        .format("%d"),
                    },
                )
            )
            .filterBounds(geom)
        )
        histogram = ee.Dictionary(centres.aggregate_histogram("bin"))
        counts = {f"count_{b}": histogram.get(str(i), 0) for i, b in enumerate(BINS)}
        total = centres.size()
        median = ee.Algorithms.If(
            total.gt(0), centres.reduceColumns(ee.Reducer.median(), ["a"]).get("median"), None
        )
        return ee.Feature(
            None,
            {"ward_id": ward.get("ward_id"), "count_total": total, "area_median": median} | counts,
        )

    return wards.map(per_ward)
