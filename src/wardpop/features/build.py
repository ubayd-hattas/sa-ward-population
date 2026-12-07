"""Join the Earth Engine feature tables into `features.parquet`, for one province or all.

Inputs are the per-province CSVs in `data/interim/ee/`: the buildings extract (method version 3),
buildings growth, local context and one CSV per feature group. They are joined on `ward_id` (a
string, ward vintage 2020), the derived features of decision F16 are added, and the result is
checked against a pandera schema before anything is written.

No population figure is joined here, now or later (decision M5). The model reads its features
through `model_feature_table`, which selects the explicit allow-list (decision F7) and nothing
else.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandera.errors
import polars as pl

from wardpop import config
from wardpop.ee.feature_groups import (
    DERIVED_FEATURES,
    GROUPS,
    ID_COLUMNS,
    MODEL_FEATURES,
    table_features,
)
from wardpop.ee.groups import BOUNDARY_YEAR, feature_schema
from wardpop.wards import ward_table_path

BUILDINGS_YEAR = 2022
BUILDINGS_METHOD_VERSION = "3"
FEATURES_FILE = "features.parquet"
NATIONAL = "ZA"  # `--province ZA`: every province with 2020 wards, one table (T2.1c)


class FeaturesError(Exception):
    """An input is missing, stale or inconsistent, or the joined table fails its schema."""


@dataclass(frozen=True)
class Source:
    """One input CSV and the rule its meta file must satisfy."""

    name: str
    csv: Path
    meta: Path

    @property
    def meta_name(self) -> str:
        return self.meta.name


def sources(province: str, ee_dir: Path) -> dict[str, Source]:
    """Every input table for a province, by role."""

    def at(stem: str) -> Source:
        return Source(
            stem, ee_dir / f"{stem}_{province}.csv", ee_dir / f"{stem}_{province}.meta.json"
        )

    found = {
        "buildings": at(f"buildings_{BUILDINGS_YEAR}"),
        "growth": at("growth_2016_2022"),
        "context_local": at("context_local"),
    }
    for key in GROUPS:
        found[key] = at(key)
    return found


def _meta(source: Source) -> dict[str, object]:
    if not source.csv.is_file() or not source.meta.is_file():
        raise FeaturesError(f"missing input {source.csv.name} or its meta file")
    loaded: dict[str, object] = json.loads(source.meta.read_text(encoding="utf-8"))
    return loaded


def check_sources(found: dict[str, Source]) -> dict[str, dict[str, object]]:
    """Refuse stale inputs. Returns each input's meta, for the features meta file."""
    metas = {role: _meta(source) for role, source in found.items()}

    buildings = metas["buildings"]
    params = buildings.get("params")
    if buildings.get("method_version") != BUILDINGS_METHOD_VERSION:
        raise FeaturesError(
            f"{found['buildings'].csv.name} is method version {buildings.get('method_version')!r}, "
            f"expected {BUILDINGS_METHOD_VERSION!r}"
        )
    if not isinstance(params, dict) or params.get("year") != BUILDINGS_YEAR:
        raise FeaturesError(f"{found['buildings'].csv.name} is not the {BUILDINGS_YEAR} extract")

    # Derived tables remember which buildings run they were built from. A rerun of the
    # buildings extract after that would leave them describing different numbers.
    for role in ("growth", "context_local"):
        inputs = metas[role].get("inputs")
        recorded = inputs.get(found["buildings"].meta_name) if isinstance(inputs, dict) else None
        if not isinstance(recorded, dict) or recorded.get("created_utc") != buildings.get(
            "created_utc"
        ):
            raise FeaturesError(
                f"{found[role].csv.name} was built from a different buildings run than "
                f"{found['buildings'].csv.name}; rebuild it"
            )

    for key, group in GROUPS.items():
        recorded_group = metas[key].get("group")
        if not isinstance(recorded_group, dict) or (
            recorded_group.get("key"),
            recorded_group.get("version"),
        ) != (group.key, group.version):
            raise FeaturesError(
                f"{found[key].csv.name} is not group {group.key} version {group.version}; "
                "rerun that extract"
            )
    return metas


def read_csv_table(path: Path) -> pl.DataFrame:
    """Read one feature CSV: ward IDs as text, every other column as a float."""
    raw = pl.read_csv(path, infer_schema=False)
    return raw.with_columns(
        pl.col("ward_id"),
        pl.col("boundary_year").cast(pl.Int16),
        pl.exclude("ward_id", "boundary_year").cast(pl.Float64),
    )


def derive(table: pl.DataFrame) -> pl.DataFrame:
    """Add the derived features of decision F16."""
    area = pl.col("ward_area_km2")
    names = [f.name for f in DERIVED_FEATURES]
    return table.with_columns(
        (pl.col("building_count") / area).alias(names[0]),
        (pl.col("building_volume_m3") / area).alias(names[1]),
        (pl.col("presence_area_m2") / area).alias(names[2]),
        pl.when(pl.col("building_count") > 0)
        .then(pl.col("building_volume_m3") / pl.col("building_count"))
        .otherwise(None)
        .alias(names[3]),
    )


def build_features(tables: dict[str, pl.DataFrame], expected_ward_ids: list[str]) -> pl.DataFrame:
    """Join the input tables and check the result. Pure: no file access."""
    expected = set(expected_ward_ids)
    for role, table in tables.items():
        if set(table["ward_id"]) != expected or table["ward_id"].n_unique() != table.height:
            raise FeaturesError(f"{role}: ward codes differ from the ward table")
        if set(table["boundary_year"]) != {BOUNDARY_YEAR}:
            raise FeaturesError(f"{role}: every row must be on {BOUNDARY_YEAR} wards")

    # `imagery_year` is the same for every ward (the meta file records it), so it is not a
    # column of the table. The buildings CSV's other columns all go in.
    joined = tables["buildings"].drop("imagery_year", strict=False)
    for role, table in tables.items():
        if role == "buildings":
            continue
        overlap = (set(joined.columns) & set(table.columns)) - {"ward_id", "boundary_year"}
        if overlap:
            raise FeaturesError(f"{role}: columns also in an earlier table: {sorted(overlap)}")
        joined = joined.join(table.drop("boundary_year"), on="ward_id", how="inner", validate="1:1")
    ordered = [
        "ward_id",
        "boundary_year",
        *(f.name for f in table_features() if f not in DERIVED_FEATURES),
    ]
    missing = [c for c in ordered if c not in joined.columns]
    extra = [c for c in joined.columns if c not in ordered]
    if missing or extra:
        raise FeaturesError(f"columns do not match the registry: missing {missing}, extra {extra}")
    table = derive(joined.select(ordered).sort("ward_id"))
    if table.height != len(expected):
        raise FeaturesError(f"joined {table.height} rows, expected {len(expected)}")
    try:
        validated: pl.DataFrame = feature_schema("features", table_features()).validate(table)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise FeaturesError(f"features table failed its schema: {err}") from err
    return validated


def model_feature_table(table: pl.DataFrame) -> pl.DataFrame:
    """The columns a model may see: the allow-list, in allow-list order, and nothing else."""
    absent = [name for name in MODEL_FEATURES if name not in table.columns]
    if absent:
        raise FeaturesError(f"features table lacks allow-listed columns: {absent}")
    return table.select(MODEL_FEATURES)


def _ward_provinces(interim_dir: Path | None = None) -> pl.DataFrame:
    path = ward_table_path(BOUNDARY_YEAR, interim_dir)
    if not path.is_file():
        raise FeaturesError(f"no {BOUNDARY_YEAR} ward table at {path.name}; run `wardpop ingest`")
    return pl.read_parquet(path, columns=["ward_id", "province"])


def expected_wards(province: str, interim_dir: Path | None = None) -> list[str]:
    wards = _ward_provinces(interim_dir)
    ids: list[str] = wards.filter(pl.col("province") == province)["ward_id"].to_list()
    if not ids:
        raise FeaturesError(f"no wards for province {province!r}")
    return ids


def provinces(province: str, interim_dir: Path | None = None) -> list[str]:
    """The provinces a run covers: every province in the ward table for `NATIONAL`."""
    if province != NATIONAL:
        return [province]
    found: list[str] = sorted(_ward_provinces(interim_dir)["province"].unique().to_list())
    if not found:
        raise FeaturesError("the ward table lists no provinces")
    return found


def refuse_to_shrink(path: Path, province: str) -> None:
    """Refuse a one-province run over a stored national table.

    The pilot pipeline (`wardpop all`) still builds the Western Cape table, and its pilot
    schemes include `random_5fold`, which covers every ward. A national table under the pilot
    stages would put national scores into the Western Cape pilot results, so the two must not
    share the file silently. Remove the file by hand to go back to the pilot table.
    """
    if province == NATIONAL or not path.with_suffix(".meta.json").is_file():
        return
    stored = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    if stored.get("province") == NATIONAL:
        raise FeaturesError(
            f"{path.name} holds the national table (T2.1c); a {province} run would replace it. "
            "The pilot pipeline is not national yet (see docs/notes/feature-groups.md)"
        )


def run_features(
    province: str = NATIONAL,
    ee_dir: Path | None = None,
    interim_dir: Path | None = None,
    out_dir: Path | None = None,
) -> tuple[pl.DataFrame, Path]:
    """Read, check, join, validate and write `features.parquet` with a meta file.

    Each province is checked and joined on its own, with every stale-input check, then the
    provinces are stacked and the whole table is validated again. For `NATIONAL` the ward
    codes must equal the 2020 ward table exactly.
    """
    ee_dir = config.EE_DIR if ee_dir is None else ee_dir
    out_dir = config.PROCESSED_DIR if out_dir is None else out_dir
    path = out_dir / FEATURES_FILE
    refuse_to_shrink(path, province)
    covered = provinces(province, interim_dir)
    parts: list[pl.DataFrame] = []
    inputs: dict[str, dict[str, object]] = {}
    for code in covered:
        found = sources(code, ee_dir)
        metas = check_sources(found)
        ids = expected_wards(code, interim_dir)
        parts.append(
            build_features({role: read_csv_table(s.csv) for role, s in found.items()}, ids)
        )
        inputs.update(
            {
                s.csv.name: {"created_utc": metas[role].get("created_utc")}
                for role, s in found.items()
            }
        )
    table = pl.concat(parts, how="vertical").sort("ward_id")
    if province == NATIONAL:
        # Guards a ward with no province in the ward table, which no province run would pick up.
        all_ids = set(_ward_provinces(interim_dir)["ward_id"].to_list())
        if set(table["ward_id"]) != all_ids or table["ward_id"].n_unique() != table.height:
            raise FeaturesError("national table: ward codes differ from the 2020 ward table")
    try:
        table = feature_schema("features", table_features()).validate(table)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise FeaturesError(f"features table failed its schema: {err}") from err
    out_dir.mkdir(parents=True, exist_ok=True)
    table.write_parquet(path)
    meta = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "province": province,
        "provinces": covered,
        "rows": table.height,
        "columns": table.columns,
        "model_features": list(MODEL_FEATURES),
        "id_columns": list(ID_COLUMNS),
        "buildings_imagery_year": BUILDINGS_YEAR,
        "inputs": inputs,
    }
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return table, path


def format_report(table: pl.DataFrame, path: Path, root: Path) -> str:
    empty = {c: n for c in table.columns if (n := table[c].null_count())}
    lines = [
        f"Wrote {path.relative_to(root).as_posix()}: {table.height} wards, {table.width} columns",
        f"Model features (allow-list): {len(MODEL_FEATURES)}",
        "Empty values (allowed by the feature's definition): "
        + (", ".join(f"{c} {n}" for c, n in empty.items()) or "none"),
    ]
    return "\n".join(lines)
