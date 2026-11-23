"""Land cover shares per ward: ESA WorldCover 2021 (10 m), read at its native 10 m.

WorldCover is categorical, so its coarser stored levels are not averages; small classes moved
by up to 13% (relative) between 10 and 30 m on the Cape Town test box. Shares are of the
area of the ward with WorldCover data, and they sum to 1.
"""

from typing import Any

import ee
import polars as pl

from wardpop.ee.groups import Feature, Group, share

SOURCE = "ESA/WorldCover/v200"
CLASSES: dict[str, tuple[int, ...]] = {
    "tree": (10,),
    "shrub": (20,),
    "grass": (30,),
    "crop": (40,),
    "built": (50,),
    "bare": (60,),
    "water": (80,),
    "wetland": (90, 95),
    "other": (70, 100),  # snow and ice, moss and lichen
}


class LandCoverError(ValueError):
    """Shares do not add up to 1."""


def finalise(raw: pl.DataFrame) -> pl.DataFrame:
    table = raw.select(
        "ward_id",
        *(share(f"{name}_m2", "valid_area_m2").alias(f"lc_{name}_share") for name in CLASSES),
    )
    total = table.select(pl.sum_horizontal(pl.exclude("ward_id"))).to_series()
    if bool(((total - 1).abs() > 1e-6).any()):
        raise LandCoverError("land cover shares do not sum to 1")
    return table


GROUP = Group(
    key="landcover_2021",
    version="1",
    source=SOURCE,
    year=2021,
    scale_m=10.0,
    raw_columns=(*(f"{n}_m2" for n in CLASSES), "valid_area_m2"),
    nullable_raw=(),
    features=tuple(
        Feature(
            f"lc_{name}_share",
            "share of WorldCover area",
            f"Share of the WorldCover 2021 area of the ward in class {', '.join(map(str, codes))}",
        )
        for name, codes in CLASSES.items()
    ),
    finalise=finalise,
    # The Western Cape full run measured 0.0997 EECU-s per km2 (docs/notes/feature-groups.md,
    # land cover row). The guard only projects with this; the cache keys and the staleness
    # checks never read it, so changing it leaves the Western Cape land cover cached.
    eecu_per_km2_guess=0.10,
    settings=(("classes", tuple(CLASSES.items())),),  # a tuple keeps Group hashable
)


def image(year: int) -> Any:
    del year  # one WorldCover map, 2021
    cover = ee.ImageCollection(SOURCE).first().select("Map")
    area = ee.Image.pixelArea()
    bands = [
        cover.remap(list(codes), [1] * len(codes), 0).unmask(0).multiply(area).rename(f"{name}_m2")
        for name, codes in CLASSES.items()
    ]
    valid = cover.mask().gt(0).unmask(0).multiply(area).rename("valid_area_m2")
    return ee.Image.cat(*bands, valid)
