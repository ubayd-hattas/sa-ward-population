"""Count buildings in each crosswalk atom, in Earth Engine (T1.8: 2016; M30: 2022).

Atoms go to Earth Engine inside the export request itself, in chunks under the request limit
and under `CHUNK_FEATURES` features so that one `getInfo` can read a chunk's result back. Each
chunk is one export task; all missing tasks are started together. Each exported row carries the
atom's centroid point (table exports to an asset need a geometry), never the polygon.

Count definition (fixed in docs/notes/crosswalk-test.md): the 2016 temporal layer's
`building_fractional_count`, read from the stored coarser levels at 16 m in the chunk's UTM zone,
the same image as the building extract (`wardpop.ee.client.building_image`).
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Protocol

import polars as pl
import shapely

from wardpop import config
from wardpop.ee.buildings import BuildingParams, utm_crs
from wardpop.ee.tasks import ExportOutcome, ExportSpec, TaskClient, run_exports, short_hash

# 16 m since the pilot amendment in docs/notes/crosswalk-test.md (8 m cost four times more).
COUNT_PARAMS = BuildingParams(year=2016, scale_m=16.0)
# The buildings method version whose `building_count` and `valid_area_m2` the atom counts use.
# Pinned here, not read from `wardpop.ee.buildings`: version 3 only added bands, so the cached
# atom counts stay valid and keep their asset names. Change it only if those two bands change.
ATOM_COUNT_METHOD_VERSION = "2"
# Projection for the budget guard before the first batch: the 16 m Cape Town pilot rate.
PILOT_EECU_PER_KM2 = 0.094
CHUNK_BYTES = 3_000_000
CHUNK_FEATURES = 2_000
OUTPUT_FOLDER = f"{config.EE_ASSET_FOLDER}/crosswalk"
SLIVER_M2 = 10_000.0  # an atom smaller than this with no value counts as 0 (test definitions)
COVERAGE_MIN = 0.98


class PiecesError(Exception):
    """Atom counts are missing or the layer does not cover the atoms."""


@dataclass(frozen=True)
class AtomChunk:
    index: int
    atom_ids: tuple[str, ...]
    features: list[dict[str, Any]]
    crs: str
    digest: str
    params: BuildingParams = COUNT_PARAMS

    @property
    def output(self) -> str:
        return f"{OUTPUT_FOLDER}/atoms_{self.params.year}_{self.index:03d}_{self.digest}"

    @property
    def description(self) -> str:
        return f"wardpop_atoms_{self.params.year}_{self.index:03d}_{self.digest}"


class PiecesClient(TaskClient, Protocol):
    def ensure_folder(self, relative: str) -> None: ...

    def start_atom_count(self, chunk: AtomChunk, params: BuildingParams) -> str:
        """Start the count export for one chunk. Returns the task ID."""

    def read_table(self, relative: str) -> list[dict[str, object]]: ...


def chunk_atoms(
    atoms: pl.DataFrame,
    max_bytes: int = CHUNK_BYTES,
    max_features: int = CHUNK_FEATURES,
    params: BuildingParams = COUNT_PARAMS,
) -> list[AtomChunk]:
    """Chunks of atoms in 2020-ward order (neighbours together), under both limits."""
    ordered = atoms.sort(["ward_id_2020", "atom_id"])
    geoms = shapely.from_wkb(ordered["geometry"].to_numpy())
    features: list[dict[str, Any]] = [
        {"type": "Feature", "geometry": shapely.geometry.mapping(g), "properties": {"atom_id": a}}
        for a, g in zip(ordered["atom_id"], geoms, strict=True)
    ]
    sizes = [len(json.dumps(f)) for f in features]
    too_big = [
        f["properties"]["atom_id"] for f, s in zip(features, sizes, strict=True) if s > max_bytes
    ]
    if too_big:
        raise PiecesError(f"atoms larger than one chunk: {too_big[:5]}")
    groups: list[list[int]] = [[]]
    total = 0
    for i, size in enumerate(sizes):
        if groups[-1] and (total + size > max_bytes or len(groups[-1]) >= max_features):
            groups.append([])
            total = 0
        groups[-1].append(i)
        total += size
    chunks = []
    for index, members in enumerate(groups):
        ids = tuple(str(ordered["atom_id"][i]) for i in members)
        minx, miny, maxx, maxy = shapely.total_bounds(geoms[members])
        crs = utm_crs((minx + maxx) / 2, (miny + maxy) / 2)
        digest = short_hash(
            ATOM_COUNT_METHOD_VERSION,
            config.BUILDINGS_TEMPORAL_ID,
            params.key(),
            crs,
            *ids,
            *(ordered["geometry"][i] for i in members),
        )
        chunks.append(AtomChunk(index, ids, [features[i] for i in members], crs, digest, params))
    return chunks


def read_counts(client: PiecesClient, chunks: list[AtomChunk], atoms: pl.DataFrame) -> pl.DataFrame:
    """atom_id, building_count, valid_area_m2 for every counted atom, checked."""
    rows = [row for chunk in chunks for row in client.read_table(chunk.output)]
    frame = pl.DataFrame(
        [
            {
                "atom_id": r.get("atom_id"),
                "building_count": r.get("building_count"),
                "valid_area_m2": r.get("valid_area_m2"),
            }
            for r in rows
        ],
        schema={"atom_id": pl.String, "building_count": pl.Float64, "valid_area_m2": pl.Float64},
    )
    expected = atoms.select("atom_id", "area_m2")
    missing = set(expected["atom_id"]) - set(frame["atom_id"])
    if missing or frame["atom_id"].n_unique() != frame.height:
        raise PiecesError(f"{len(missing)} atoms missing or duplicated, e.g. {sorted(missing)[:5]}")
    joined = frame.join(expected, on="atom_id", how="inner", validate="1:1")
    empty_large = joined.filter(
        pl.col("building_count").is_null() & (pl.col("area_m2") >= SLIVER_M2)
    )
    if empty_large.height:
        raise PiecesError(
            f"{empty_large.height} atoms of 1 ha or more came back with no count, "
            f"e.g. {empty_large['atom_id'].to_list()[:5]}"
        )
    return joined.with_columns(
        pl.col("building_count").fill_null(0.0), pl.col("valid_area_m2").fill_null(0.0)
    ).select("atom_id", "building_count", "valid_area_m2", "area_m2")


def coverage_by_chunk(counts: pl.DataFrame, chunks: list[AtomChunk]) -> list[tuple[int, float]]:
    membership = pl.DataFrame(
        {
            "atom_id": [a for c in chunks for a in c.atom_ids],
            "chunk": [c.index for c in chunks for _ in c.atom_ids],
        }
    )
    per = (
        counts.join(membership, on="atom_id")
        .group_by("chunk")
        .agg((pl.col("valid_area_m2").sum() / pl.col("area_m2").sum()).alias("coverage"))
        .sort("chunk")
    )
    return [(int(c), float(v)) for c, v in per.iter_rows()]


def count_atoms(
    client: PiecesClient,
    atoms: pl.DataFrame,
    log_path: Path,
    echo: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
    params: BuildingParams = COUNT_PARAMS,
) -> tuple[pl.DataFrame, list[ExportOutcome]]:
    chunks = chunk_atoms(atoms, params=params)
    client.ensure_folder(config.EE_ASSET_FOLDER)
    client.ensure_folder(OUTPUT_FOLDER)
    echo(f"{atoms.height:,} atoms in {len(chunks)} chunks")
    specs = [
        ExportSpec(c.description, c.output, partial(client.start_atom_count, c, params))
        for c in chunks
    ]
    outcomes = run_exports(client, specs, log_path, sleep=sleep, echo=echo)
    counts = read_counts(client, chunks, atoms)
    low = [(c, v) for c, v in coverage_by_chunk(counts, chunks) if v < COVERAGE_MIN]
    if low:
        raise PiecesError(
            f"{params.year} layer covers under {COVERAGE_MIN:.0%} of chunks {low[:5]}"
        )
    return counts, outcomes


def row_point(geometry: dict[str, Any]) -> list[float]:
    """A lon/lat point inside (or on) an atom, for the exported row's geometry.

    Earth Engine fails with an internal error when asked for the centroid of a zero-area atom,
    so the point is computed here instead. Falls back to the first vertex for degenerate shapes.
    """
    shape = shapely.geometry.shape(geometry)
    point = shapely.point_on_surface(shape)
    if point.is_empty:
        first = shapely.get_coordinates(shape)[0]
        return [float(first[0]), float(first[1])]
    return [float(point.x), float(point.y)]
