"""Upload the 2020 ward polygons to Earth Engine as private table assets.

Earth Engine refuses requests over 10 MB, and the polygons of one province can be larger, so
each province goes up in chunks of at most `EE_UPLOAD_CHUNK_BYTES` of GeoJSON, one export task
per chunk. A chunk's asset name ends in a hash of its ward codes and geometry, so a changed
wards table produces new assets instead of reusing stale ones.

After upload each asset is checked inside Earth Engine: the feature count, the exact set of
ward codes, every ward's area against `area_km2` (after the chunk's shared offset), and that
the asset is not public. The MDB boundaries are licensed for internal use only, so they must
stay private.
"""

import json
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Protocol

import polars as pl
import shapely

from wardpop import config
from wardpop.ee.tasks import TaskClient, run_export, short_hash

# Earth Engine measures area on a sphere and `area_km2` is on the WGS84 ellipsoid, so every
# ward in a chunk reads a little high, by an amount that depends on latitude: about 0.02% at
# 34.5 S, 0.19% at 26 S and 0.26% at 22 S (pyproj, sphere of radius 6,371,008.8 m). Gauteng's
# first chunk came out 0.15% to 0.22% high on 5 December 2026, which the old flat 0.2% check
# refused. So each ward is compared with the chunk's median gap: a dropped part or filled hole
# moves one ward by far more than 0.2% from its neighbours. The median itself must lie between
# -0.05% and +0.4%: the sphere only pushes areas up, and never past 0.4% inside South Africa.
# Gauteng also spread about 0.03% wider than the sphere predicts, perhaps from Earth Engine's
# own edge handling (not checked). A chunk of fewer than three wards has no useful median, so
# there each ward's own gap must lie in that range.
AREA_TOLERANCE = 0.002
SHARED_OFFSET_LOW = -0.0005
SHARED_OFFSET_HIGH = 0.004
MIN_WARDS_FOR_MEDIAN = 3
WARDS_FOLDER = f"{config.EE_ASSET_FOLDER}/wards_2020"


class UploadError(Exception):
    """An uploaded ward asset does not match the ward table."""


@dataclass(frozen=True)
class WardAssetSummary:
    count: int
    area_km2: dict[str, float]  # ward_id -> geodesic area computed by Earth Engine
    public: bool


class UploadClient(TaskClient, Protocol):
    def ensure_folder(self, relative: str) -> None: ...

    def start_ward_upload(
        self, features: list[dict[str, Any]], relative: str, description: str
    ) -> str:
        """Start an export of GeoJSON features to a table asset. Returns the task ID."""

    def ward_asset_summary(self, relative: str) -> WardAssetSummary: ...


@dataclass(frozen=True)
class WardChunk:
    province: str
    index: int
    ward_ids: tuple[str, ...]
    features: list[dict[str, Any]]
    geojson_bytes: int
    digest: str

    @property
    def name(self) -> str:
        return f"{self.province}_{self.index:02d}_{self.digest}"

    @property
    def asset(self) -> str:
        return f"{WARDS_FOLDER}/{self.name}"

    @property
    def description(self) -> str:
        return f"wardpop_wards_2020_{self.name}"


def ward_features(wards: pl.DataFrame) -> list[dict[str, Any]]:
    """GeoJSON features carrying only the ward code as a property."""
    geometries = shapely.from_wkb(wards["geometry"].to_numpy())
    return [
        {
            "type": "Feature",
            "geometry": shapely.geometry.mapping(geom),
            "properties": {"ward_id": ward_id},
        }
        for ward_id, geom in zip(wards["ward_id"], geometries, strict=True)
    ]


def chunk_province(
    wards: pl.DataFrame, province: str, max_bytes: int = config.EE_UPLOAD_CHUNK_BYTES
) -> list[WardChunk]:
    """Split one province's wards, in code order, into chunks under `max_bytes` of GeoJSON."""
    subset = wards.filter(pl.col("province") == province).sort("ward_id")
    if subset.is_empty():
        raise UploadError(f"no wards for province {province!r}")
    features = ward_features(subset)
    sizes = [len(json.dumps(f)) for f in features]
    too_big = [
        f["properties"]["ward_id"] for f, s in zip(features, sizes, strict=True) if s > max_bytes
    ]
    if too_big:
        raise UploadError(f"wards larger than one upload chunk on their own: {too_big}")

    groups: list[list[int]] = [[]]
    total = 0
    for i, size in enumerate(sizes):
        if groups[-1] and total + size > max_bytes:
            groups.append([])
            total = 0
        groups[-1].append(i)
        total += size

    chunks = []
    for index, members in enumerate(groups):
        ids = tuple(str(subset["ward_id"][i]) for i in members)
        digest = short_hash(*ids, *(subset["geometry"][i] for i in members))
        chunks.append(
            WardChunk(
                province=province,
                index=index,
                ward_ids=ids,
                features=[features[i] for i in members],
                geojson_bytes=sum(sizes[i] for i in members),
                digest=digest,
            )
        )
    return chunks


def _offset_in_range(gap: float) -> bool:
    return SHARED_OFFSET_LOW <= gap <= SHARED_OFFSET_HIGH


def verify_chunk(client: UploadClient, chunk: WardChunk, wards: pl.DataFrame) -> None:
    summary = client.ward_asset_summary(chunk.asset)
    if summary.public:
        raise UploadError(f"{chunk.asset} is readable by anyone; ward boundaries must stay private")
    if summary.count != len(chunk.ward_ids):
        raise UploadError(
            f"{chunk.asset}: {summary.count} features, expected {len(chunk.ward_ids)}"
        )
    if set(summary.area_km2) != set(chunk.ward_ids):
        raise UploadError(f"{chunk.asset}: ward codes differ from the chunk")
    stored = dict(
        wards.filter(pl.col("ward_id").is_in(list(chunk.ward_ids)))
        .select("ward_id", "area_km2")
        .iter_rows()
    )
    gaps = {w: (summary.area_km2[w] - stored[w]) / stored[w] for w in chunk.ward_ids}
    shared = statistics.median(gaps.values())
    if len(gaps) < MIN_WARDS_FOR_MEDIAN:
        outside = [w for w in chunk.ward_ids if not _offset_in_range(gaps[w])]
        if outside:
            w = outside[0]
            raise UploadError(
                f"{chunk.asset}: ward {w} has area {summary.area_km2[w]:.4f} km2 in Earth "
                f"Engine and {stored[w]:.4f} km2 in the ward table ({gaps[w]:+.3%}), outside "
                f"the {SHARED_OFFSET_LOW:+.2%} to {SHARED_OFFSET_HIGH:+.1%} the sphere can explain"
            )
        return
    if not _offset_in_range(shared):
        raise UploadError(
            f"{chunk.asset}: Earth Engine areas differ from the ward table by {shared:+.3%} "
            f"(median over the chunk), outside the {SHARED_OFFSET_LOW:+.2%} to "
            f"{SHARED_OFFSET_HIGH:+.1%} the sphere can explain"
        )
    worst = max(gaps, key=lambda w: abs(gaps[w] - shared))
    if abs(gaps[worst] - shared) > AREA_TOLERANCE:
        raise UploadError(
            f"{chunk.asset}: ward {worst} has area {summary.area_km2[worst]:.4f} km2 in Earth "
            f"Engine and {stored[worst]:.4f} km2 in the ward table, {gaps[worst]:+.3%} against "
            f"the chunk's {shared:+.3%}"
        )


def upload_province(
    client: UploadClient,
    wards: pl.DataFrame,
    province: str,
    log_path: Path,
    echo: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> list[WardChunk]:
    """Upload (or confirm) every chunk of one province, then verify each asset."""
    chunks = chunk_province(wards, province)
    client.ensure_folder(config.EE_ASSET_FOLDER)
    client.ensure_folder(WARDS_FOLDER)
    echo(f"{province}: {len(chunks)} chunk(s), {sum(c.geojson_bytes for c in chunks) / 1e6:.1f} MB")
    for chunk in chunks:
        run_export(
            client,
            chunk.description,
            chunk.asset,
            partial(client.start_ward_upload, chunk.features, chunk.asset, chunk.description),
            log_path,
            sleep=sleep,
            echo=echo,
        )
        verify_chunk(client, chunk, wards)
        echo(f"  ok     {chunk.asset}: {len(chunk.ward_ids)} wards, private, areas agree")
    return chunks
