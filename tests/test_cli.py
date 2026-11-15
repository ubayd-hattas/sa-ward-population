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
