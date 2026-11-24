"""The simplified outlines for the private map, on synthetic polygons (task T5.4m)."""

import json
from pathlib import Path
from typing import Any

import polars as pl
import pytest
import shapely
from shapely.geometry import Polygon

from wardpop.ingest import private_map

IDS = ["10000001", "10000002", "10000003"]


def _wavy(west: float, south: float, size: float = 0.02, wiggle: float = 0.00002) -> Polygon:
    """A square whose top edge has 80 tiny zigzags, well under a 100 m tolerance."""
    top = [(west + size * k / 80, south + size + wiggle * (k % 2)) for k in range(80, -1, -1)]
    return Polygon([(west, south), (west + size, south), *top])


def _table(geometries: list[Polygon], ids: list[str] | None = None) -> pl.DataFrame:
    ids = ids or IDS[: len(geometries)]
    return pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": pl.Series([2020] * len(ids), dtype=pl.Int16),
            "area_km2": [4.0] * len(ids),
            "geometry": pl.Series([shapely.to_wkb(g) for g in geometries], dtype=pl.Binary),
        }
    )


def _points(feature: dict[str, Any]) -> int:
    return sum(len(ring) for ring in feature["geometry"]["coordinates"])


def test_simplifying_drops_vertices_and_keeps_ids_and_year() -> None:
    wards = _table([_wavy(18.4, -33.95), _wavy(18.5, -33.95), _wavy(18.6, -33.95)])
    collection = private_map.simplified_collection(wards)
    assert [f["properties"]["ward_id"] for f in collection["features"]] == IDS
    for feature in collection["features"]:
        assert isinstance(feature["properties"]["ward_id"], str)
        assert feature["properties"]["boundary_year"] == 2020
        assert feature["properties"]["area_km2"] == 4.0
        assert feature["geometry"]["type"] == "Polygon"
        assert _points(feature) < 20  # the 80 zigzags are gone
    assert collection["private_notice"].startswith("PRIVATE")
    assert private_map.check_collection(collection, IDS) == []


def test_a_larger_tolerance_keeps_fewer_points() -> None:
    wards = _table([_wavy(18.4, -33.95, wiggle=0.0008)])
    fine = private_map.simplified_collection(wards, tolerance_m=10)
    coarse = private_map.simplified_collection(wards, tolerance_m=500)
    assert _points(coarse["features"][0]) < _points(fine["features"][0])


def test_a_bad_tolerance_is_refused() -> None:
    with pytest.raises(private_map.PrivateMapError):
        private_map.simplified_collection(_table([_wavy(18.4, -33.95)]), tolerance_m=0)


def test_a_missing_ward_is_named(tmp_path: Path) -> None:
    path = tmp_path / "wards_2020.parquet"
    _table([_wavy(18.4, -33.95)], ["10000001"]).write_parquet(path)
    with pytest.raises(private_map.PrivateMapError, match="10000002"):
        private_map.read_ward_geometry(path, ["10000001", "10000002"])


def test_the_file_lands_under_private_only(tmp_path: Path) -> None:
    path = tmp_path / "wards_2020.parquet"
    _table([_wavy(18.4, -33.95), _wavy(18.5, -33.95)], IDS[:2]).write_parquet(path)
    target = private_map.write_private_map(path, IDS[:2], tmp_path / "release")
    assert target == tmp_path / "release" / "private" / "wards_wc_simplified.geojson"
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["type"] == "FeatureCollection"
    assert len(written["features"]) == 2


def test_a_point_outside_the_western_cape_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "wards_2020.parquet"
    _table([_wavy(28.0, -26.0)], ["10000001"]).write_parquet(path)  # near Johannesburg
    with pytest.raises(private_map.PrivateMapError, match="outside"):
        private_map.write_private_map(path, ["10000001"], tmp_path / "release")
