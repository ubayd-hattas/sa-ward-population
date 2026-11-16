"""Every feature group the pipeline extracts, and every feature with its unit and definition."""

from types import ModuleType

from wardpop.ee import context, ghsl, growth, landcover, lights, polygons, terrain
from wardpop.ee.groups import Feature, Group

MODULES: dict[str, ModuleType] = {
    m.GROUP.key: m for m in (lights, landcover, ghsl, terrain, polygons, context)
}
GROUPS: dict[str, Group] = {key: m.GROUP for key, m in MODULES.items()}


def all_features() -> dict[str, Feature]:
    """Every feature column any feature CSV may hold, by name."""
    features: list[Feature] = [f for g in GROUPS.values() for f in g.features]
    features += list(growth.FEATURES) + list(context.LOCAL_FEATURES)
    by_name = {f.name: f for f in features}
    if len(by_name) != len(features):
        raise ValueError("two features share a name")
    return by_name
