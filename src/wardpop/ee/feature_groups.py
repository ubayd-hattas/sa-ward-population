"""Every feature group the pipeline extracts, and every feature with its unit and definition."""

from dataclasses import dataclass
from types import ModuleType

from wardpop.ee import context, ghsl, growth, landcover, lights, polygons, terrain
from wardpop.ee.groups import Feature, Group

MODULES: dict[str, ModuleType] = {
    m.GROUP.key: m for m in (lights, landcover, ghsl, terrain, polygons, context)
}
GROUPS: dict[str, Group] = {key: m.GROUP for key, m in MODULES.items()}

# The buildings extract (`wardpop.ee.buildings`, method version 3). Defined here, not in that
# module, because `groups` imports `buildings`. Built area, built volume, both heights and the
# 90th percentile use pixels whose presence, averaged to 8 m, is at least 0.5 (decision F1).
BUILDINGS_FEATURES: tuple[Feature, ...] = (
    Feature("building_count", "buildings", "Sum of the layer's fractional building count"),
    Feature(
        "built_area_m2",
        "m2",
        "Area of 8 m pixels whose averaged presence is at least 0.5; an 8 m quantity",
    ),
    Feature(
        "building_volume_m3",
        "m3",
        "Modelled height times pixel area summed over the whole ward, no presence mask",
    ),
    Feature(
        "building_volume_built_m3",
        "m3",
        "Modelled height times pixel area summed over built pixels only; an 8 m quantity",
    ),
    Feature(
        "presence_area_m2",
        "m2",
        "Presence confidence times pixel area, no threshold; a weighted area, not a footprint",
    ),
    Feature(
        "valid_area_m2",
        "m2",
        "Area where count, height and presence all have data; a coverage check",
    ),
    Feature(
        "height_mean_m",
        "m",
        "Built volume over built area: mean height of built pixels; empty where built area is 0",
        nullable=True,
    ),
    Feature(
        "height_p90_m",
        "m",
        "90th percentile height of built pixels; empty where the ward has no built pixel",
        nullable=True,
    ),
    Feature("coverage", "ratio", "Valid area over ward area; a coverage check"),
)


def all_features() -> dict[str, Feature]:
    """Every feature column any feature CSV may hold, by name."""
    features: list[Feature] = [f for g in GROUPS.values() for f in g.features]
    features += list(BUILDINGS_FEATURES) + list(growth.FEATURES) + list(context.LOCAL_FEATURES)
    by_name = {f.name: f for f in features}
    if len(by_name) != len(features):
        raise ValueError("two features share a name")
    return by_name


# Features computed on the laptop in the features stage (decision F16). Each one divides
# scale-stable columns only (decisions F3 and F17), so a change of reduction scale does not
# move them. Built area, built volume and the 90th percentile height are 8 m quantities and are
# deliberately not used here.
DERIVED_FEATURES: tuple[Feature, ...] = (
    Feature(
        "building_count_per_km2",
        "buildings per km2",
        "Building count over ward area",
    ),
    Feature(
        "building_volume_m3_per_km2",
        "m3 per km2",
        "Unmasked building volume over ward area",
    ),
    Feature(
        "presence_area_m2_per_km2",
        "m2 per km2",
        "Presence-weighted building area over ward area",
    ),
    Feature(
        "volume_per_building_m3",
        "m3 per building",
        "Unmasked building volume over building count; empty where the count is 0",
        nullable=True,
    ),
)

# The model's features: an explicit allow-list (decision F7). A column is a model feature only
# if it is named here. Adding a feature means adding its name to this tuple on purpose, in the
# same pull request that adds the feature. `MODEL_FEATURES` and `NOT_MODEL_FEATURES` together
# must cover every registered feature exactly once; a test enforces that.
MODEL_FEATURES: tuple[str, ...] = (
    # Buildings, 2022 layer (method version 3).
    "building_count",
    "built_area_m2",
    "building_volume_m3",
    "building_volume_built_m3",
    "presence_area_m2",
    "height_mean_m",
    "height_p90_m",
    # Buildings growth, 2016 to 2022 (count and volume only, decision F9).
    "count_2016",
    "volume_2016_m3",
    "count_change",
    "volume_change_m3",
    "count_ratio",
    "volume_ratio",
    # Local context (ward area is allowed, decision F8) and distance to dense building.
    "ward_area_km2",
    "built_share",
    "dense_distance_km",
    # Night lights, 2022.
    "lights_mean",
    "lights_sum",
    # Land cover, 2021. `lc_other_share` is the reference class and is left out (decision F6).
    "lc_tree_share",
    "lc_shrub_share",
    "lc_grass_share",
    "lc_crop_share",
    "lc_built_share",
    "lc_bare_share",
    "lc_water_share",
    "lc_wetland_share",
    # GHSL built-up, 2020 epoch.
    "ghsl_built_surface_m2",
    "ghsl_built_surface_nres_m2",
    "ghsl_built_volume_m3",
    "ghsl_built_volume_nres_m3",
    "ghsl_nres_surface_share",
    # Terrain.
    "elevation_mean_m",
    "slope_mean_deg",
    # Open Buildings V3 polygons, size distribution (decision F10).
    "v3_count",
    "v3_share_lt20",
    "v3_share_20_60",
    "v3_share_60_150",
    "v3_share_150_400",
    "v3_share_ge400",
    "v3_area_median_m2",
    # Derived on the laptop (decision F16).
    "building_count_per_km2",
    "building_volume_m3_per_km2",
    "presence_area_m2_per_km2",
    "volume_per_building_m3",
)

# Registered columns that are not model features, with the reason. Identifiers are listed in
# `ID_COLUMNS`. No population column is ever joined into the features table (decision M5).
NOT_MODEL_FEATURES: dict[str, str] = {
    "valid_area_m2": "coverage check, not a feature",
    "coverage": "coverage check, not a feature",
    "lc_other_share": "decision F6: reference class of the nine land cover shares",
}
ID_COLUMNS: tuple[str, ...] = ("ward_id", "boundary_year")


def table_features() -> tuple[Feature, ...]:
    """Every feature column of the features table, in column order after the identifiers."""
    ordered = [
        *BUILDINGS_FEATURES,
        *growth.FEATURES,
        *context.LOCAL_FEATURES,
        *(f for g in GROUPS.values() for f in g.features),
        *DERIVED_FEATURES,
    ]
    names = [f.name for f in ordered]
    if len(set(names)) != len(names):
        raise ValueError("two features share a name")
    return tuple(ordered)


@dataclass(frozen=True)
class RegistryEntry:
    name: str
    unit: str
    definition: str
    source: str
    nullable: bool
    model_use: bool
    reason: str  # why a column is not a model feature; empty for model features


def feature_sources() -> dict[str, str]:
    """Where each feature column comes from, in words, for the data dictionary."""
    sources: dict[str, str] = {}
    for f in BUILDINGS_FEATURES:
        sources[f.name] = "Open Buildings 2.5D Temporal 2022 layer, buildings extract method 3, 8 m"
    for f in growth.FEATURES:
        sources[f.name] = "Open Buildings 2.5D Temporal, 2016 and 2022 layers (two extract runs)"
    for f in context.LOCAL_FEATURES:
        sources[f.name] = (
            "2020 ward polygons (MDB), area in the equal-area projection"
            if f.name == "ward_area_km2"
            else "Buildings extract (built area) over the ward polygon area"
        )
    for g in GROUPS.values():
        for f in g.features:
            sources[f.name] = f"{g.source}, {g.year}, read at {g.scale_m:g} m"
    for f in DERIVED_FEATURES:
        sources[f.name] = "Computed on the laptop from scale-stable columns (decision F16)"
    return sources


def registry() -> list[RegistryEntry]:
    """Every column of the features table with unit, source and whether a model may use it."""
    sources = feature_sources()
    entries = []
    for f in table_features():
        allowed = f.name in MODEL_FEATURES
        entries.append(
            RegistryEntry(
                name=f.name,
                unit=f.unit,
                definition=f.definition,
                source=sources[f.name],
                nullable=f.nullable,
                model_use=allowed,
                reason="" if allowed else NOT_MODEL_FEATURES.get(f.name, "not on the allow-list"),
            )
        )
    return entries
