from pathlib import Path

import pytest
from conftest import FakeRaw
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app

runner = CliRunner()


def test_ingest_without_raw_folder_explains_what_to_do(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    result = runner.invoke(app, ["ingest"])
    assert result.exit_code == 2
    assert "downloaded by hand" in result.output


def test_ingest_writes_tables_and_prints_the_report(
    monkeypatch: pytest.MonkeyPatch, fake_raw: FakeRaw, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "RAW_DIR", fake_raw.raw_dir)
    monkeypatch.setattr(config, "RAW_MANIFEST", fake_raw.manifest)
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "interim")
    result = runner.invoke(app, ["ingest"])
    assert result.exit_code == 0, result.output
    assert "checks passed" in result.output
    assert (tmp_path / "interim" / "ward_population_2022.parquet").is_file()


def test_ingest_stops_on_a_changed_file(
    monkeypatch: pytest.MonkeyPatch, fake_raw: FakeRaw, tmp_path: Path
) -> None:
    (fake_raw.raw_dir / "p16.csv").write_bytes(b"changed")
    monkeypatch.setattr(config, "RAW_DIR", fake_raw.raw_dir)
    monkeypatch.setattr(config, "RAW_MANIFEST", fake_raw.manifest)
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "interim")
    result = runner.invoke(app, ["ingest"])
    assert result.exit_code == 1
    assert "SHA-256" in result.output
    assert not (tmp_path / "interim").exists()
