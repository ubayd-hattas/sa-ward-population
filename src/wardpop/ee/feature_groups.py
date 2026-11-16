"""Every feature group the pipeline extracts, and every feature with its unit and definition."""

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
