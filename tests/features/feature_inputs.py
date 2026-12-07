"""Invented input tables for the features stage: four wards, every registered column."""

import json
from pathlib import Path

import polars as pl

from wardpop.ee import context, growth
from wardpop.ee.feature_groups import BUILDINGS_FEATURES, GROUPS
from wardpop.ee.groups import Feature

IDS = ["19100001", "19100002", "10101001", "10101002"]
EC_IDS = ["21001001", "21001002", "21002001", "21002002"]  # a second province, same values
AREA_KM2 = [2.0, 4.0, 10.0, 5.0]
BUILDING_COUNT = [100.0, 200.0, 50.0, 0.0]  # the last ward has no buildings
VOLUME_M3 = [4000.0, 12000.0, 1000.0, 0.0]
PRESENCE_M2 = [20000.0, 40000.0, 5000.0, 0.0]
BUILDINGS_RUN = "2026-11-16T12:54:28+00:00"


def _value(feature: Feature, row: int) -> float | None:
    if feature.unit.startswith("share"):
        return 0.25
    return 1.0 + row


def _table(
    features: tuple[Feature, ...],
    extra: dict[str, list[float]] | None = None,
    ids: list[str] = IDS,
) -> pl.DataFrame:
    data: dict[str, object] = {
        "ward_id": ids,
        "boundary_year": [2020] * len(ids),
    }
    for f in features:
        data[f.name] = [_value(f, i) for i in range(len(ids))]
    for name, values in (extra or {}).items():
        data[name] = values
    return pl.DataFrame(data, schema_overrides={"boundary_year": pl.Int16})


def fake_tables(ids: list[str] = IDS) -> dict[str, pl.DataFrame]:
    buildings = _table(
        BUILDINGS_FEATURES,
        {
            "building_count": BUILDING_COUNT,
            "building_volume_m3": VOLUME_M3,
            "presence_area_m2": PRESENCE_M2,
        },
        ids,
    ).with_columns(pl.lit(2022).alias("imagery_year"))
    tables = {
        "buildings": buildings,
        "growth": _table(growth.FEATURES, ids=ids),
        "context_local": _table(context.LOCAL_FEATURES, {"ward_area_km2": AREA_KM2}, ids),
    }
    for key, group in GROUPS.items():
        tables[key] = _table(group.features, ids=ids)
    return tables


def write_inputs(ee_dir: Path, province: str = "WC", ids: list[str] = IDS) -> None:
    """Write the fake tables and consistent meta files, as the Earth Engine tasks would."""
    ee_dir.mkdir(parents=True, exist_ok=True)
    tables = fake_tables(ids)
    buildings_meta_name = f"buildings_2022_{province}.meta.json"
    names = {
        "buildings": "buildings_2022",
        "growth": "growth_2016_2022",
        "context_local": "context_local",
        **{key: key for key in GROUPS},
    }
    for role, table in tables.items():
        stem = f"{names[role]}_{province}"
        table.write_csv(ee_dir / f"{stem}.csv")
        meta: dict[str, object] = {"created_utc": "2026-11-16T13:00:00+00:00"}
        if role == "buildings":
            meta = {
                "created_utc": BUILDINGS_RUN,
                "method_version": "3",
                "params": {"year": 2022, "presence_threshold": 0.5, "scale_m": 8.0},
            }
        elif role in ("growth", "context_local"):
            meta["inputs"] = {
                buildings_meta_name: {"created_utc": BUILDINGS_RUN, "method_version": "3"}
            }
        else:
            group = GROUPS[role]
            meta["group"] = {"key": group.key, "version": group.version}
        (ee_dir / f"{stem}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


def write_ward_table(interim_dir: Path) -> None:
    """A minimal 2020 ward table: the stage reads only `ward_id` and `province`."""
    interim_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {"ward_id": [*IDS, *EC_IDS], "province": ["WC"] * len(IDS) + ["EC"] * len(EC_IDS)}
    ).write_parquet(interim_dir / "wards_2020.parquet")
