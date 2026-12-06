import json
from pathlib import Path

import polars as pl
import pytest
import shapely
from conftest import FakeEe

from wardpop.ee.upload import UploadError, chunk_province, upload_province

WC = ["10101001", "10101002", "19100001", "19100002"]


def quiet(_: str) -> None:
    pass


def nosleep(_: float) -> None:
    pass


def test_one_chunk_holds_every_province_ward_once(wards: pl.DataFrame) -> None:
    chunks = chunk_province(wards, "WC")
    assert len(chunks) == 1
    assert list(chunks[0].ward_ids) == WC  # code order, other provinces left out
    assert chunks[0].asset.startswith("wardpop/wards_2020/WC_00_")
    props = [f["properties"] for f in chunks[0].features]
    assert props == [{"ward_id": w} for w in WC]


def test_small_limit_splits_into_chunks_under_the_limit(wards: pl.DataFrame) -> None:
    chunks = chunk_province(wards, "WC", max_bytes=250)
    assert [w for c in chunks for w in c.ward_ids] == WC
    assert len(chunks) == 4
    for chunk in chunks:
        assert chunk.geojson_bytes <= 250
        assert sum(len(json.dumps(f)) for f in chunk.features) == chunk.geojson_bytes


def test_ward_bigger_than_a_chunk_is_refused(wards: pl.DataFrame) -> None:
    with pytest.raises(UploadError, match="larger than one upload chunk"):
        chunk_province(wards, "WC", max_bytes=100)


def test_chunk_name_changes_when_geometry_changes(wards: pl.DataFrame) -> None:
    moved = wards.with_columns(
        pl.when(pl.col("ward_id") == "19100001")
        .then(pl.lit(shapely.to_wkb(shapely.box(18.4, -33.95, 18.43, -33.93))))
        .otherwise(pl.col("geometry"))
        .alias("geometry")
    )
    assert chunk_province(wards, "WC")[0].digest != chunk_province(moved, "WC")[0].digest


def test_unknown_province_is_refused(wards: pl.DataFrame) -> None:
    with pytest.raises(UploadError, match="no wards"):
        chunk_province(wards, "XX")


def test_upload_creates_and_verifies_then_rerun_skips(
    fake: FakeEe, wards: pl.DataFrame, tmp_path: Path
) -> None:
    log = tmp_path / "log.csv"
    chunks = upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    assert fake.asset_exists(chunks[0].asset)
    assert {"wardpop", "wardpop/wards_2020"} <= fake.folders
    assert len(fake.started) == 1
    upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    assert len(fake.started) == 1  # nothing new started


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ({"public": True}, "readable by anyone"),
        ({"drop_feature": True}, "features, expected"),
        ({"scale_area": 1.01}, "median over the chunk"),
        ({"scale_area": 0.997}, "median over the chunk"),
        ({"scale_first_ward": 1.01}, "in Earth Engine and"),
        ({"scale_area": 1.0026, "scale_first_ward": 0.997}, "in Earth Engine and"),
    ],
)
def test_verification_catches_bad_assets(
    wards: pl.DataFrame, tmp_path: Path, setting: dict[str, object], message: str
) -> None:
    fake = FakeEe(**setting)  # type: ignore[arg-type]
    with pytest.raises(UploadError, match=message):
        upload_province(fake, wards, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)


@pytest.mark.parametrize("offset", [1.0005, 1.0022, 1.0026])
def test_sphere_offset_shared_by_every_ward_passes(
    wards: pl.DataFrame, tmp_path: Path, offset: float
) -> None:
    """Earth Engine's spherical areas sit high by the same latitude effect for every ward.

    Gauteng read 0.15% to 0.22% high on 5 December 2026; 22 S reads about 0.26% high.
    """
    fake = FakeEe(scale_area=offset)
    upload_province(fake, wards, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)


@pytest.mark.parametrize(
    ("setting", "passes"),
    [
        ({"scale_area": 1.0026}, True),
        ({"scale_area": 0.9965}, False),
        ({"scale_area": 1.0026, "scale_first_ward": 1.003}, False),
    ],
)
def test_small_chunk_checks_each_ward_against_the_sphere_range(
    wards: pl.DataFrame, tmp_path: Path, setting: dict[str, float], passes: bool
) -> None:
    """With one ward the median is the ward itself, so each gap must be one the sphere explains."""
    one = wards.filter(pl.col("province") == "WC").head(1)
    fake = FakeEe(**setting)  # type: ignore[arg-type]
    if passes:
        upload_province(fake, one, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)
    else:
        with pytest.raises(UploadError, match="the sphere can explain"):
            upload_province(fake, one, "WC", tmp_path / "log.csv", echo=quiet, sleep=nosleep)
