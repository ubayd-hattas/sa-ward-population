"""Per-province ward outlines for the map, on synthetic polygons (task G9)."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
import shapely
from shapely.geometry import Polygon

from wardpop import schemas
from wardpop.ingest import outlines

# One ward per province, and a second one in the Western Cape.
IDS = {
    "WC": ["10100001", "10100002"],
    "EC": ["20100001"],
    "NC": ["30100001"],
    "FS": ["40100001"],
    "KZN": ["50100001"],
    "NW": ["60100001"],
    "GT": ["70100001"],
    "MP": ["80100001"],
    "LIM": ["90100001"],
}


def _wavy(west: float, south: float, size: float = 0.05, wiggle: float = 0.00002) -> Polygon:
    """A square whose top edge has 80 tiny zigzags, well under the tolerance."""
    top = [(west + size * k / 80, south + size + wiggle * (k % 2)) for k in range(80, -1, -1)]
    return Polygon([(west, south), (west + size, south), *top])


def _area_km2(polygon: Polygon) -> float:
    import geopandas as gpd

    from wardpop import config

    series = gpd.GeoSeries([polygon], crs=config.STORED_CRS).to_crs(config.EQUAL_AREA_CRS)
    return float(series.area.iloc[0] / 1e6)


def _frame() -> pl.DataFrame:
    rows: list[tuple[str, str, Polygon]] = []
    for i, (province, ids) in enumerate(IDS.items()):
        for j, ward_id in enumerate(ids):
            rows.append((ward_id, province, _wavy(18.0 + i * 1.2 + j * 0.2, -33.5 + j * 0.1)))
    return pl.DataFrame(
        {
            "ward_id": [r[0] for r in rows],
            "boundary_year": pl.Series([2020] * len(rows), dtype=pl.Int16),
            "province": [r[1] for r in rows],
            "area_km2": [_area_km2(r[2]) for r in rows],
            "geometry": pl.Series([shapely.to_wkb(r[2]) for r in rows], dtype=pl.Binary),
        }
    )


def _points(feature: dict[str, Any]) -> int:
    return sum(len(ring) for ring in feature["geometry"]["coordinates"])


def test_a_province_file_holds_only_its_own_wards_with_three_properties() -> None:
    part = outlines.simplify_province(_frame(), "WC")
    collection = json.loads(part.text)
    assert part.ward_ids == IDS["WC"]
    areas = _frame().filter(pl.col("province") == "WC")["area_km2"].to_list()
    assert [f["properties"] for f in collection["features"]] == [
        {"ward_id": "10100001", "boundary_year": 2020, "area_km2": round(areas[0], 4)},
        {"ward_id": "10100002", "boundary_year": 2020, "area_km2": round(areas[1], 4)},
    ]
    assert collection["credit"] == outlines.CREDIT
    assert "Not a product of MDB" in collection["notice"]
    assert "private" not in part.text.lower()
    assert collection["province"] == "WC"
    assert all(isinstance(f["properties"]["ward_id"], str) for f in collection["features"])


def test_simplifying_drops_the_zigzags_and_keeps_the_area() -> None:
    part = outlines.simplify_province(_frame(), "WC")
    for feature in json.loads(part.text)["features"]:
        assert _points(feature) < 20
    assert float(np.max(part.area_change)) < 0.01
    west, south, east, north = part.bounds
    assert 17.9 < west < east < 18.4
    assert -33.6 < south < north < -33.3


def test_a_larger_tolerance_keeps_fewer_points() -> None:
    frame = _frame()
    small = outlines.simplify_province(frame, "EC", tolerance_m=10)
    large = outlines.simplify_province(frame, "EC", tolerance_m=1000)
    assert _points(json.loads(large.text)["features"][0]) <= _points(
        json.loads(small.text)["features"][0]
    )


@pytest.mark.parametrize("tolerance", [0, -5, float("nan"), float("inf")])
def test_a_bad_tolerance_is_refused(tolerance: float) -> None:
    with pytest.raises(outlines.OutlineError, match="tolerance"):
        outlines.simplify_province(_frame(), "WC", tolerance_m=tolerance)


def test_a_province_with_no_wards_is_refused() -> None:
    frame = _frame().filter(pl.col("province") != "GT")
    with pytest.raises(outlines.OutlineError, match="no wards in province GT"):
        outlines.simplify_province(frame, "GT")


def test_a_ward_that_vanishes_is_refused() -> None:
    sliver = Polygon([(18.0, -33.0), (18.0001, -33.0), (18.0, -33.0001)])
    frame = pl.DataFrame(
        {
            "ward_id": ["10100009"],
            "boundary_year": pl.Series([2020], dtype=pl.Int16),
            "province": ["WC"],
            "area_km2": [0.0001],
            "geometry": pl.Series([shapely.to_wkb(sliver)], dtype=pl.Binary),
        }
    )
    with pytest.raises(outlines.OutlineError, match="no polygon left"):
        outlines.simplify_province(frame, "WC", tolerance_m=5000, precision_deg=0.1)


def _parts() -> list[outlines.ProvinceOutlines]:
    frame = _frame()
    return [outlines.simplify_province(frame, p) for p in schemas.PROVINCES]


def test_the_size_table_has_a_row_per_province_in_kb_and_passes_its_schema() -> None:
    parts = _parts()
    table = outlines.size_table(parts)
    assert table["province"].to_list() == list(schemas.PROVINCES)
    assert table["wards"].to_list() == [len(IDS[p]) for p in schemas.PROVINCES]
    assert (table["raw_bytes"] == [len(p.text.encode()) for p in parts]).all()
    assert (table["gzip_bytes"] > 0).all()
    text = outlines.markdown_table(table, 250)
    assert text.count("\n| ") == len(schemas.PROVINCES) + 1 + 1  # header row, nine rows, total
    assert "| WC | 2 |" in text
    assert "| All nine | 10 |" in text


def test_a_file_over_the_size_budget_is_refused() -> None:
    parts = _parts()
    big = outlines.ProvinceOutlines(
        province="WC",
        ward_ids=parts[0].ward_ids,
        text="x" * (outlines.SIZE_BUDGET_BYTES + 1),
        area_change=parts[0].area_change,
        bounds=parts[0].bounds,
    )
    with pytest.raises(Exception, match="raw_bytes"):
        outlines.size_table([big, *parts[1:]])


def test_the_nine_files_must_hold_exactly_the_released_wards() -> None:
    parts = _parts()
    released = [i for ids in IDS.values() for i in ids]
    assert outlines.check_wards(parts, released) == []
    assert any("no outline" in e for e in outlines.check_wards(parts, [*released, "99999999"]))
    assert any("not released wards" in e for e in outlines.check_wards(parts, released[:-1]))
    assert any("more than one" in e for e in outlines.check_wards([*parts, parts[0]], released))


def test_an_outline_outside_south_africa_is_refused() -> None:
    parts = _parts()
    moved = outlines.ProvinceOutlines(
        province="WC",
        ward_ids=parts[0].ward_ids,
        text=parts[0].text,
        area_change=parts[0].area_change,
        bounds=(0.0, 51.0, 1.0, 52.0),
    )
    errors = outlines.check_wards([moved, *parts[1:]], [i for ids in IDS.values() for i in ids])
    assert any("outside the South Africa box" in e for e in errors)


def _inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    released = [i for ids in IDS.values() for i in ids]
    release = tmp_path / "release"
    release.mkdir()
    pl.DataFrame({"ward_id": released}).write_parquet(release / "ward_estimates_2022.parquet")
    errors = tmp_path / "errors"
    errors.mkdir()
    pl.DataFrame(
        {
            "ward_id": released,
            "boundary_year": pl.Series([2020] * len(released), dtype=pl.Int16),
            "log_error": [0.01 * k - 0.05 for k in range(len(released))],
        }
    ).write_parquet(errors / "residuals_district_5fold.parquet")
    monkeypatch.setattr(outlines.wards, "read_wards", lambda year, interim_dir=None: _frame())
    return {"release": release, "errors": errors, "interim": tmp_path / "interim"}


def _write(out: Path, tmp_path: Path, paths: dict[str, Path]) -> pl.DataFrame:
    return outlines.write_outlines(
        out, tmp_path / "private-map", paths["interim"], paths["release"], paths["errors"]
    )


def test_the_whole_run_writes_nine_files_an_index_residuals_and_a_size_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _inputs(tmp_path, monkeypatch)
    out = tmp_path / "public-map"
    table = _write(out, tmp_path, paths)
    files = sorted(p.name for p in (out / "outlines").iterdir())
    assert files == sorted([*(f"{p}.geojson" for p in schemas.PROVINCES), "index.json"])
    index = json.loads((out / "outlines" / "index.json").read_text(encoding="utf-8"))
    assert [p["province"] for p in index["provinces"]] == list(schemas.PROVINCES)
    assert sum(p["wards"] for p in index["provinces"]) == 10
    assert index["provinces"][0]["bounds"][0] < index["provinces"][0]["bounds"][2]
    residuals = json.loads(
        (tmp_path / "private-map" / "ward_residuals.json").read_text(encoding="utf-8")
    )
    assert not list(out.rglob("*residual*"))
    assert len(residuals["wards"]) == 10
    assert "geometry" not in json.dumps(residuals)
    assert (out / outlines.SIZES_FILE).read_text(encoding="utf-8").startswith("Simplification")
    assert table.height == 9


def test_a_second_run_leaves_no_stale_province_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _inputs(tmp_path, monkeypatch)
    out = tmp_path / "public-map"
    (out / "outlines").mkdir(parents=True)
    (out / "outlines" / "OLD.geojson").write_text("{}", encoding="utf-8")
    _write(out, tmp_path, paths)
    assert not (out / "outlines" / "OLD.geojson").exists()


@pytest.mark.parametrize(
    ("out", "private", "match"),
    [
        ("release-copy", "private-map", "named public-map"),
        ("public-map", "elsewhere", "named private-map"),
        ("public-map", "public-map/private-map", "inside the other"),
        ("private-map/public-map", "private-map", "inside the other"),
    ],
)
def test_the_two_folders_must_have_their_names_and_stay_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, out: str, private: str, match: str
) -> None:
    paths = _inputs(tmp_path, monkeypatch)
    with pytest.raises(outlines.OutlineError, match=match):
        outlines.write_outlines(
            tmp_path / out, tmp_path / private, paths["interim"], paths["release"], paths["errors"]
        )
    assert not (tmp_path / out).exists()


def test_nothing_is_written_when_the_outlines_miss_a_released_ward(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _inputs(tmp_path, monkeypatch)
    pl.DataFrame({"ward_id": ["10100001", "10100002", "99999999"]}).write_parquet(
        paths["release"] / "ward_estimates_2022.parquet"
    )
    out = tmp_path / "public-map"
    with pytest.raises(outlines.OutlineError, match="not sound"):
        _write(out, tmp_path, paths)
    assert not out.exists()


def test_a_missing_release_file_names_the_flag(tmp_path: Path) -> None:
    with pytest.raises(outlines.OutlineError, match="--release-dir"):
        outlines.write_outlines(
            tmp_path / "public-map",
            tmp_path / "private-map",
            tmp_path,
            tmp_path / "nowhere",
            tmp_path / "errors",
        )


def test_the_command_line_reports_a_refusal_and_exits_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _inputs(tmp_path, monkeypatch)
    code = outlines.main(
        [
            "--out", str(tmp_path / "somewhere-else"),
            "--interim-dir", str(paths["interim"]),
            "--release-dir", str(paths["release"]),
            "--errors-dir", str(paths["errors"]),
        ]
    )  # fmt: skip
    assert code == 2
    assert "outlines stopped" in capsys.readouterr().out


def test_the_command_line_prints_the_size_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = _inputs(tmp_path, monkeypatch)
    code = outlines.main(
        [
            "--out", str(tmp_path / "public-map"),
            "--private-out", str(tmp_path / "private-map"),
            "--interim-dir", str(paths["interim"]),
            "--release-dir", str(paths["release"]),
            "--errors-dir", str(paths["errors"]),
        ]
    )  # fmt: skip
    assert code == 0
    assert "| Province | Wards |" in capsys.readouterr().out


def test_the_wards_are_checked_against_the_data_release_not_the_package_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from wardpop.export import release

    seen: list[Path] = []

    def stop(*args: Any) -> pl.DataFrame:
        seen.append(args[3])
        raise outlines.OutlineError("stop")

    monkeypatch.setattr(outlines, "write_outlines", stop)
    assert outlines.main([]) == 2
    assert seen == [release.release_dir()]
