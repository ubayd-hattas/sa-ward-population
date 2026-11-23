"""Growth reads the 2016 run at 16 m when it exists (decisions F9 and F19), offline, with fakes."""

import json
from pathlib import Path

import polars as pl
import pytest
from conftest import ward_table
from typer.testing import CliRunner

from wardpop import cli, config
from wardpop.cli import app
from wardpop.ee.growth import GrowthError, earlier_run, growth, scales_used

SOURCE = "GOOGLE/Research/open-buildings-temporal/v1"
WC = ["10101001", "10101002", "19100001", "19100002"]
runner = CliRunner()


def write_run(
    ee_dir: Path,
    stem: str,
    year: int,
    scale: float,
    counts: list[float],
    version: str = "3",
    source: str = SOURCE,
) -> Path:
    """A fake building extract CSV and its meta file. Returns the meta path."""
    ee_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {
            "ward_id": WC,
            "boundary_year": [2020] * len(WC),
            "building_count": counts,
            "building_volume_m3": [c * 10 for c in counts],
            "built_area_m2": [1_000.0] * len(WC),
        }
    ).write_csv(ee_dir / f"{stem}.csv")
    meta = {
        "created_utc": f"2026-11-1{year % 10}T00:00:00+00:00",
        "method_version": version,
        "source": source,
        "params": {"year": year, "presence_threshold": 0.5, "scale_m": scale},
        "batches": [],
    }
    path = ee_dir / f"{stem}.meta.json"
    path.write_text(json.dumps(meta), encoding="utf-8")
    return path


def frame(ee_dir: Path, stem: str) -> pl.DataFrame:
    return pl.read_csv(ee_dir / f"{stem}.csv", schema_overrides={"ward_id": pl.String})


def test_the_16_m_run_is_preferred_when_it_exists(tmp_path: Path) -> None:
    write_run(tmp_path, "buildings_2016_WC", 2016, 8.0, [1.0] * 4)
    assert earlier_run(tmp_path, "WC")[0].name == "buildings_2016_WC.csv"
    write_run(tmp_path, "buildings_2016_WC_s16", 2016, 16.0, [1.0] * 4)
    csv, meta = earlier_run(tmp_path, "WC")
    assert (csv.name, meta.name) == ("buildings_2016_WC_s16.csv", "buildings_2016_WC_s16.meta.json")


def test_neither_2016_run_names_the_16_m_command(tmp_path: Path) -> None:
    with pytest.raises(GrowthError, match="ee extract --province NC --year 2016 --scale 16"):
        earlier_run(tmp_path, "NC")


def test_2016_at_16_m_against_2022_at_8_m_is_accepted(tmp_path: Path) -> None:
    later = write_run(tmp_path, "buildings_2022_WC", 2022, 8.0, [12.0, 5.0, 3.0, 0.0])
    earlier = write_run(tmp_path, "buildings_2016_WC_s16", 2016, 16.0, [10.0, 0.0, 3.0, 0.0])
    out = growth(
        frame(tmp_path, "buildings_2022_WC"), frame(tmp_path, "buildings_2016_WC_s16"), later, earlier
    )
    assert out["count_change"].to_list() == [2.0, 5.0, 0.0, 0.0]
    assert scales_used(later, earlier) == {"2022": 8.0, "2016": 16.0}


def test_other_scale_pairs_and_definitions_are_still_refused(tmp_path: Path) -> None:
    later = write_run(tmp_path, "l", 2022, 8.0, [1.0] * 4)
    table = frame(tmp_path, "l")
    refused = {
        "s32": write_run(tmp_path, "s32", 2016, 32.0, [1.0] * 4),  # a scale never checked
        "src": write_run(tmp_path, "src", 2016, 16.0, [1.0] * 4, source="other/source"),
        "v1": write_run(tmp_path, "v1", 2016, 16.0, [1.0] * 4, version="1"),  # no definition
    }
    for stem, meta in refused.items():
        with pytest.raises(GrowthError):
            growth(table, frame(tmp_path, stem), later, meta)
    # The pair is ordered: 2022 at 16 m against 2016 at 8 m was never checked.
    later16 = write_run(tmp_path, "l16", 2022, 16.0, [1.0] * 4)
    earlier8 = write_run(tmp_path, "e8", 2016, 8.0, [1.0] * 4)
    with pytest.raises(GrowthError, match="settings differ"):
        growth(table, frame(tmp_path, "e8"), later16, earlier8)


@pytest.fixture
def ee_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    ee = tmp_path / "data" / "interim" / "ee"
    ee.mkdir(parents=True)
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "EE_DIR", ee)
    monkeypatch.setattr(cli, "_ward_table", ward_table)
    return ee


def growth_meta(ee_dir: Path) -> dict[str, object]:
    meta: dict[str, object] = json.loads(
        (ee_dir / "growth_2016_2022_WC.meta.json").read_text(encoding="utf-8")
    )
    return meta


def test_cli_uses_the_16_m_file_and_records_the_scale(ee_dir: Path) -> None:
    write_run(ee_dir, "buildings_2022_WC", 2022, 8.0, [12.0, 5.0, 3.0, 0.0])
    write_run(ee_dir, "buildings_2016_WC", 2016, 8.0, [9.0, 0.0, 3.0, 0.0])
    write_run(ee_dir, "buildings_2016_WC_s16", 2016, 16.0, [10.0, 0.0, 3.0, 0.0])
    result = runner.invoke(app, ["ee", "local-features", "--province", "WC"])
    assert result.exit_code == 0, result.output
    assert "buildings_2016_WC_s16.csv" in result.output
    meta = growth_meta(ee_dir)
    assert meta["scale_m"] == {"2022": 8.0, "2016": 16.0}
    assert "buildings_2016_WC_s16.meta.json" in meta["inputs"]  # type: ignore[operator]
    out = pl.read_csv(ee_dir / "growth_2016_2022_WC.csv", schema_overrides={"ward_id": pl.String})
    assert out["count_2016"].to_list() == [10.0, 0.0, 3.0, 0.0]


def test_cli_falls_back_to_the_8_m_file(ee_dir: Path) -> None:
    write_run(ee_dir, "buildings_2022_WC", 2022, 8.0, [12.0, 5.0, 3.0, 0.0])
    write_run(ee_dir, "buildings_2016_WC", 2016, 8.0, [9.0, 0.0, 3.0, 0.0], version="2")
    result = runner.invoke(app, ["ee", "local-features", "--province", "WC"])
    assert result.exit_code == 0, result.output
    assert growth_meta(ee_dir)["scale_m"] == {"2022": 8.0, "2016": 8.0}


def test_cli_stops_when_neither_2016_file_exists(ee_dir: Path) -> None:
    write_run(ee_dir, "buildings_2022_WC", 2022, 8.0, [1.0] * 4)
    result = runner.invoke(app, ["ee", "local-features", "--province", "WC"])
    assert result.exit_code == 2
    assert "ee extract --province WC --year 2016 --scale 16" in result.output
    assert not (ee_dir / "growth_2016_2022_WC.csv").exists()


def test_cli_refuses_a_16_m_file_with_another_definition(ee_dir: Path) -> None:
    write_run(ee_dir, "buildings_2022_WC", 2022, 8.0, [1.0] * 4)
    write_run(ee_dir, "buildings_2016_WC_s16", 2016, 16.0, [1.0] * 4, version="1")
    result = runner.invoke(app, ["ee", "local-features", "--province", "WC"])
    assert result.exit_code == 1
    assert "method version '1'" in result.output
    assert not (ee_dir / "growth_2016_2022_WC.csv").exists()


def test_cli_stops_when_the_16_m_meta_is_missing(ee_dir: Path) -> None:
    write_run(ee_dir, "buildings_2022_WC", 2022, 8.0, [1.0] * 4)
    write_run(ee_dir, "buildings_2016_WC_s16", 2016, 16.0, [1.0] * 4)
    (ee_dir / "buildings_2016_WC_s16.meta.json").unlink()
    result = runner.invoke(app, ["ee", "local-features", "--province", "WC"])
    assert result.exit_code == 2
    assert "buildings_2016_WC_s16.meta.json" in result.output
