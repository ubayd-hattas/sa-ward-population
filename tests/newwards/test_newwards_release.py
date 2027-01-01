"""The public files keep to the contract."""

import hashlib
import json
from pathlib import Path

import polars as pl
import pytest

from wardpop.newwards.release import ReleaseError, ward_file, write_release

FIGURES = pl.DataFrame(
    {
        "ward_id": ["10101002", "10101001"],
        "boundary_year": pl.Series([2026, 2026], dtype=pl.Int16),
        "muni_code": ["WC011", "WC011"],
        "municipality_name": ["Invented", "Invented"],
        "province": ["WC", "WC"],
        "area_km2": [1.0, 1.0],
        "carried": [750.4, 500.0],
        "carried_low": [700.9, None],
        "carried_high": [800.1, None],
        "basis": ["split", "unchanged"],
        "very_uncertain": [False, False],
        "stake": [0.3, 0.0],
    }
)
WEIGHTS = pl.DataFrame(
    {
        "ward_id_2020": ["10101001", "10101002", "10101002"],
        "ward_id_2026": ["10101001", "10101002", "10101001"],
        "weight": [1.0, 0.9999, 0.0001],
    }
)
PEOPLE = pl.DataFrame({"ward_id": ["10101001", "10101002"], "population": [500.0, 750.0]})


def test_files_round_outward_and_carry_their_hash(tmp_path: Path) -> None:
    folder = write_release(FIGURES, WEIGHTS, PEOPLE, {"NC": 0.6867}, 0.7449, tmp_path)
    wards = pl.read_csv(folder / "new_wards_2022.csv", schema_overrides={"ward_id": pl.String})
    assert wards["ward_id"].to_list() == ["10101001", "10101002"]
    assert wards.row(1, named=True)["carried_low"] == 700
    assert wards.row(1, named=True)["carried_high"] == 801
    assert pl.read_csv(folder / "new_wards_sources.csv").height == 2  # 0 people is left out
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, entry in manifest["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == entry["sha256"]
    assert manifest["weak_provinces"] == ["NC"]
    assert manifest["weak_province_coverage"] == {"NC": 0.687}
    assert manifest["small_wards"] == {"under": 5000, "coverage": 0.745}
    readme = (folder / "README.txt").read_bytes()
    assert hashlib.sha256(readme).hexdigest() == manifest["readme_sha256"]
    text = readme.decode()
    assert "NC: 68.7% of its wards" in text and "under 5,000" in text and "74.5%" in text
    words = " ".join(text.split())
    assert "read beside official figures" in words and "not for ward delimitation" in words
    assert "Stats SA" in text
    assert "model_low and model_high are its 90% interval" in text and "spans_folds" in text
    assert "CC BY-NC 4.0" in text and "LICENSE-NEW-WARDS.md" in text


def test_no_small_ward_note_when_none_is_needed(tmp_path: Path) -> None:
    folder = write_release(FIGURES, WEIGHTS, PEOPLE, {}, None, tmp_path)
    assert json.loads((folder / "manifest.json").read_text())["small_wards"] is None
    assert "under 5,000" not in (folder / "README.txt").read_text()


def test_a_figure_that_rounds_to_zero_has_no_range() -> None:
    tiny = FIGURES.with_columns(
        pl.when(pl.col("basis") == "split").then(0.3).otherwise("carried").alias("carried"),
        pl.when(pl.col("basis") == "split").then(0.2).alias("carried_low"),
        pl.when(pl.col("basis") == "split").then(0.4).alias("carried_high"),
    )
    row = ward_file(tiny).row(1, named=True)
    assert (row["carried_2022"], row["carried_low"], row["carried_high"]) == (0, None, None)


def test_a_split_ward_must_have_a_range() -> None:
    broken = FIGURES.with_columns(pl.lit(None, dtype=pl.Float64).alias("carried_low"))
    with pytest.raises(ReleaseError):
        ward_file(broken)
