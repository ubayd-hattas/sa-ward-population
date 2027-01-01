"""Figure B, step 2: the model's features on the changed 2026 wards, from Earth Engine.

The reductions, versions and checks are the ones behind the 2020 table (`wardpop.ee`,
`wardpop.features`). Two things differ and are written down in the method note: 2016 buildings
are read at 16 m in every province (decision F19), and only wards that one fold can predict are
extracted. The shared code stamps its rows with the 2020 vintage; `relabel` puts the right year
on them before anything is written.

Ward shapes are uploaded in chunks made from all 2026 wards, whatever is extracted, and each
district reads only the chunks that hold its wards. So when a ward enters or leaves the list,
only its own district is counted again.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

import polars as pl

from wardpop import config
from wardpop.ee import buildings as bd
from wardpop.ee.budget import check_budget
from wardpop.ee.context import local_context
from wardpop.ee.feature_groups import GROUPS
from wardpop.ee.groups import OUTPUT_FOLDER as GROUPS_FOLDER
from wardpop.ee.groups import GroupsClient, assemble_group, plan_group
from wardpop.ee.growth import growth
from wardpop.ee.tasks import ExportSpec, TaskClient, run_exports, short_hash
from wardpop.ee.upload import UploadClient, WardChunk, chunk_province, verify_chunk
from wardpop.features.build import build_features

FEATURES = "new_wards_features.parquet"
SELECTION = "new_wards_selection.json"  # the ward list and shapes the extraction began with
FEATURES_META = "new_wards_features.meta.json"  # the same, for the finished table
FOLDER = f"{config.EE_ASSET_FOLDER}/wards_2026"
PARAMS = {
    2022: bd.BuildingParams(year=2022),
    2016: bd.BuildingParams(year=2016, scale_m=16.0),
}
# EECU-seconds per km2, from the hours logged in December 2026 over the eight provinces that ran.
# V3 polygon tasks log about 0 (decision C5), so they are not in the projection.
_EIGHT_KM2 = 1_091_351.0
_DECEMBER_HOURS = {
    "buildings_2022": 52.01,
    "landcover_2021": 33.44,
    "buildings_2016": 13.93,
    "terrain_srtm": 2.90,
    "ghsl_2020": 0.35,
    "lights_2022": 0.24,
    "context_dense_2022": 0.23,
}
RATES = {name: hours * 3600 / _EIGHT_KM2 for name, hours in _DECEMBER_HOURS.items()}


class FeatureClient(GroupsClient, bd.BuildingsClient, UploadClient, Protocol):
    """Everything the extraction asks of Earth Engine."""


class WardChunk2026(WardChunk):
    """The same chunk in a folder and under a name of its own vintage."""

    @property
    def asset(self) -> str:
        return f"{FOLDER}/{self.name}"

    @property
    def description(self) -> str:
        return f"wardpop_wards_2026_{self.name}"


Chunks = Mapping[str, list[WardChunk]]


def ward_folds(weights: pl.DataFrame, matches: pl.DataFrame, folds: pl.DataFrame) -> pl.DataFrame:
    """ward_id, fold for every changed 2026 ward; `fold` is empty where several folds feed it.

    `weights` holds the kept pieces of `carry_figure`; `folds` has ward_id and fold (2020 wards).
    """
    linked = weights.filter(~pl.col("ward_id_2026").is_in(matches["ward_id_2026"].to_list())).join(
        folds, left_on="ward_id_2020", right_on="ward_id", how="left", validate="m:1"
    )
    if linked["fold"].null_count():
        raise ValueError("a 2020 ward has no fold")
    return (
        linked.group_by(pl.col("ward_id_2026").alias("ward_id"))
        .agg(pl.col("fold").unique().alias("_folds"))
        .select(
            "ward_id",
            pl.when(pl.col("_folds").list.len() == 1)
            .then(pl.col("_folds").list.first())
            .alias("fold"),
        )
        .sort("ward_id")
    )


def relabel(table: pl.DataFrame) -> pl.DataFrame:
    return table.with_columns(pl.lit(2026, dtype=pl.Int16).alias("boundary_year"))


@dataclass(frozen=True)
class Job:
    """Every task of one reduction, the area each reads and how its rows become a table."""

    tasks: list[tuple[ExportSpec, float]]  # with the km2 of its wards
    rate: float  # EECU-seconds per km2
    read: Callable[[], pl.DataFrame]

    def pending_hours(self, client: TaskClient) -> float:
        return sum(
            km2 * self.rate / 3600 for s, km2 in self.tasks if not client.asset_exists(s.output)
        )


def _area(wards: pl.DataFrame, ids: tuple[str, ...]) -> float:
    return float(wards.filter(pl.col("ward_id").is_in(list(ids)))["area_km2"].sum())


def by_district(
    wards: pl.DataFrame, province: str, chunks: list[WardChunk]
) -> list[tuple[pl.DataFrame, list[WardChunk]]]:
    """Each district's wards, with the chunks that hold them."""
    parts = []
    subset = wards.filter(pl.col("province") == province)
    for district in sorted(subset["district_code"].unique()):
        rows = subset.filter(pl.col("district_code") == district)
        ids = set(rows["ward_id"])
        parts.append((rows, [c for c in chunks if ids & set(c.ward_ids)]))
    return parts


def selection(wards: pl.DataFrame) -> dict[str, object]:
    """What identifies a ward list: how many, and a hash of their codes and shapes."""
    rows = wards.sort("ward_id")
    return {"wards": rows.height, "shapes": short_hash(*rows["ward_id"], *rows["geometry"])}


def _hold_selection(wards: pl.DataFrame, interim: Path, allow_new: bool) -> None:
    """Keep the list the extraction began with. Another list costs hours, so it needs a flag."""
    path, now = interim / SELECTION, selection(wards)
    if path.is_file() and json.loads(path.read_text(encoding="utf-8")) != now and not allow_new:
        raise ValueError(
            "the ward list or shapes differ from those the extraction began with, so finished "
            "districts would be counted again: pass --allow-new-list if that is meant"
        )
    path.write_text(json.dumps(now), encoding="utf-8")


def _buildings_job(
    client: FeatureClient, wards: pl.DataFrame, chunks: Chunks, year: int, rate: float
) -> Job:
    params = PARAMS[year]
    batches = {
        p: [
            b
            for district, used in by_district(wards, p, c)
            for b in bd.plan_batches(district, p, used, params)
        ]
        for p, c in chunks.items()
    }

    def read() -> pl.DataFrame:
        return pl.concat(
            bd.assemble([r for b in part for r in client.read_table(b.output)], wards, p, params)
            for p, part in batches.items()
        )

    tasks = [
        (
            ExportSpec(b.description, b.output, partial(client.start_building_export, b)),
            _area(wards, b.ward_ids),
        )
        for part in batches.values()
        for b in part
    ]
    return Job(tasks, rate, read)


def _group_job(
    client: FeatureClient, wards: pl.DataFrame, chunks: Chunks, key: str, rate: float
) -> Job:
    group = GROUPS[key]
    batches = {
        p: [
            b
            for district, used in by_district(wards, p, c)
            for b in plan_group(group, district, p, used)
        ]
        for p, c in chunks.items()
    }

    def read() -> pl.DataFrame:
        return pl.concat(
            assemble_group(group, [r for b in part for r in client.read_table(b.output)], wards, p)
            for p, part in batches.items()
        )

    tasks = [
        (
            ExportSpec(b.description, b.output, partial(client.start_group_export, b)),
            _area(wards, b.ward_ids),
        )
        for part in batches.values()
        for b in part
    ]
    return Job(tasks, rate, read)


def plan(client: FeatureClient, wards: pl.DataFrame, chunks: Chunks) -> dict[str, Job]:
    """Cheapest first, then V3 polygons, which have no rate and run last (decision C5)."""
    jobs = {k: _group_job(client, wards, chunks, k, RATES.get(k, 0.0)) for k in GROUPS}
    for year in PARAMS:
        key = f"buildings_{year}"
        jobs[key] = _buildings_job(client, wards, chunks, year, RATES[key])
    return dict(sorted(jobs.items(), key=lambda item: (item[0] not in RATES, item[1].rate)))


def _write_meta(folder: Path, year: int) -> Path:
    """What `growth` reads to check that two building runs may be compared."""
    path = folder / f"new_wards_buildings_{year}.meta.json"
    meta = {
        "source": config.BUILDINGS_TEMPORAL_ID,
        "method_version": bd.METHOD_VERSION,
        "params": asdict(PARAMS[year]),
    }
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


def assemble_features(
    tables: dict[str, pl.DataFrame], wards: pl.DataFrame, interim: Path
) -> pl.DataFrame:
    """One checked row per ward, in the layout the model was trained on."""
    parts = {k: t for k, t in tables.items() if k != "buildings_2016"}
    parts = {"buildings": parts.pop("buildings_2022"), **parts}
    metas = [_write_meta(interim, year) for year in (2022, 2016)]
    parts["growth"] = growth(parts["buildings"], tables["buildings_2016"], *metas)
    parts["context_local"] = pl.concat(
        local_context(
            wards,
            parts["buildings"].filter(
                pl.col("ward_id").is_in(wards.filter(pl.col("province") == p)["ward_id"].to_list())
            ),
            p,
        )
        for p in sorted(wards["province"].unique())
    )
    return relabel(build_features(parts, wards["ward_id"].to_list()))


def extract(
    client: FeatureClient,
    wards: pl.DataFrame,
    everyone: pl.DataFrame,
    interim: Path,
    log: Path,
    echo: Callable[[str], None] = print,
    dry_run: bool = False,
    allow_new: bool = False,
) -> pl.DataFrame | None:
    """The feature table of `wards`, some or all of `everyone`, the whole 2026 ward table.

    Finished tasks are skipped.
    Nothing starts unless the whole of what is left fits under the monthly guard.
    """
    chunks: dict[str, list[WardChunk]] = {
        p: [WardChunk2026(**vars(c)) for c in chunk_province(everyone, p)]
        for p in sorted(wards["province"].unique())
    }
    jobs = plan(client, wards, chunks)
    hours = {name: job.pending_hours(client) for name, job in jobs.items()}
    echo(f"{wards.height:,} wards, {float(wards['area_km2'].sum()):,.0f} km2")
    for name, h in hours.items():
        echo(f"  {name}: {h:.2f} EECU-hours projected")
    used = check_budget(log, sum(hours.values()))
    echo(f"Total {sum(hours.values()):.1f} h; the month stands at {used:.1f} h")
    if dry_run:
        return None
    _hold_selection(wards, interim, allow_new)

    for folder in (config.EE_ASSET_FOLDER, FOLDER, GROUPS_FOLDER, bd.OUTPUT_FOLDER):
        client.ensure_folder(folder)
    ids = set(wards["ward_id"])
    uploads = [c for part in chunks.values() for c in part if ids & set(c.ward_ids)]
    run_exports(
        client,
        [
            ExportSpec(
                c.description,
                c.asset,
                partial(client.start_ward_upload, c.features, c.asset, c.description),
            )
            for c in uploads
        ],
        log,
        echo=echo,
    )
    for c in uploads:
        verify_chunk(client, c, everyone)

    tables = {}
    for name, job in jobs.items():
        echo(name)
        check_budget(log, job.pending_hours(client))
        run_exports(client, [s for s, _ in job.tasks], log, echo=echo)
        tables[name] = job.read()
    table = assemble_features(tables, wards, interim)
    table.write_parquet(interim / FEATURES)
    (interim / FEATURES_META).write_text(json.dumps(selection(wards)), encoding="utf-8")
    return table
