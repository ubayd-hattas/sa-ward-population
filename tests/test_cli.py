import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import IMPLEMENTED, STAGES, app

runner = CliRunner()


def test_help_lists_every_stage() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for stage in STAGES:
        assert stage in result.output


@pytest.mark.parametrize("stage", [s for s in STAGES if s not in IMPLEMENTED])
def test_stage_stub_exits_cleanly(stage: str) -> None:
    result = runner.invoke(app, [stage])
    assert result.exit_code == 0
    assert "not implemented" in result.output


def test_stage_names_match_the_spec() -> None:
    assert list(STAGES) == [
        "ingest",
        "crosswalk",
        "ee",
        "features",
        "folds",
        "train",
        "evaluate",
        "export",
        "all",
    ]


def test_ee_group_lists_check() -> None:
    result = runner.invoke(app, ["ee", "--help"])
    assert result.exit_code == 0
    assert "check" in result.output


def test_ee_check_without_a_project_explains_what_to_do(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(config.EE_PROJECT_VAR, raising=False)
    monkeypatch.setattr(config, "DOTENV", tmp_path / "missing.env")
    result = runner.invoke(app, ["ee", "check"])
    assert result.exit_code == 2
    assert config.EE_PROJECT_VAR in result.output


def test_ee_group_lists_upload_and_extract() -> None:
    result = runner.invoke(app, ["ee", "--help"])
    assert "upload-wards" in result.output
    assert "extract" in result.output


@pytest.mark.parametrize("args", [["ee", "upload-wards"], ["ee", "extract", "--province", "WC"]])
def test_ee_commands_need_the_ward_table_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, args: list[str]
) -> None:
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "interim")
    result = runner.invoke(app, args)
    assert result.exit_code == 2
    assert "wardpop ingest" in result.output


def test_check_buildings_needs_the_extract_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "EE_DIR", tmp_path / "ee")
    result = runner.invoke(app, ["ee", "check-buildings"])
    assert result.exit_code == 2
    assert "ee extract --province WC" in result.output


def test_features_stops_with_the_next_step_when_inputs_are_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "EE_DIR", tmp_path / "ee")
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "interim")
    result = runner.invoke(app, ["features"])
    assert result.exit_code == 2
    assert "features stopped" in result.output


def _write_building_run(path: Path, counts: list[float], volumes: list[float]) -> None:
    lines = ["ward_id,building_count,building_volume_m3"]
    lines += [
        f"1010100{i},{c},{v}" for i, (c, v) in enumerate(zip(counts, volumes, strict=True), 1)
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def ee_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    ee = tmp_path / "data" / "interim" / "ee"
    ee.mkdir(parents=True)
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "EE_DIR", ee)
    return ee


def test_check_scale_needs_both_runs_first(ee_dir: Path) -> None:
    _write_building_run(ee_dir / "buildings_2016_WC.csv", [100.0], [5000.0])
    result = runner.invoke(app, ["ee", "check-scale"])
    assert result.exit_code == 2
    assert "buildings_2016_WC_s16.csv" in result.output


def test_check_scale_writes_a_passing_report(ee_dir: Path) -> None:
    _write_building_run(ee_dir / "buildings_2016_WC.csv", [100.0, 200.0], [5000.0, 8000.0])
    _write_building_run(ee_dir / "buildings_2016_WC_s16.csv", [100.0, 200.1], [5000.0, 8000.0])
    result = runner.invoke(app, ["ee", "check-scale"])
    assert result.exit_code == 0, result.output
    report = json.loads((ee_dir / "scale-check-2016_WC_s16.json").read_text(encoding="utf-8"))
    assert report["passes"] is True
    assert report["wards"] == 2
    assert "data/interim/ee/scale-check-2016_WC_s16.json" in result.output


def test_check_scale_reports_a_failing_ward(ee_dir: Path) -> None:
    _write_building_run(ee_dir / "buildings_2016_WC.csv", [100.0, 200.0], [5000.0, 8000.0])
    _write_building_run(ee_dir / "buildings_2016_WC_s16.csv", [100.0, 200.0], [5000.0, 8200.0])
    result = runner.invoke(app, ["ee", "check-scale"])
    assert result.exit_code == 0, result.output
    report = json.loads((ee_dir / "scale-check-2016_WC_s16.json").read_text(encoding="utf-8"))
    assert report["passes"] is False
    assert report["building_volume_m3"]["max_ward"] == "10101002"
    assert report["building_count"]["passes"] is True


def test_check_scale_stops_when_the_runs_cover_different_wards(ee_dir: Path) -> None:
    _write_building_run(ee_dir / "buildings_2016_WC.csv", [100.0, 200.0], [5000.0, 8000.0])
    _write_building_run(ee_dir / "buildings_2016_WC_s16.csv", [100.0], [5000.0])
    result = runner.invoke(app, ["ee", "check-scale"])
    assert result.exit_code == 1
    assert "different wards" in result.output
    assert not (ee_dir / "scale-check-2016_WC_s16.json").exists()


def test_folds_needs_the_ward_table_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "interim")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "processed")
    result = runner.invoke(app, ["folds"])
    assert result.exit_code == 2
    assert "wardpop ingest" in result.output
    assert not (tmp_path / "processed").exists()
