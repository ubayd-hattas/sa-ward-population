import pytest
from typer.testing import CliRunner

from wardpop.cli import STAGES, app

runner = CliRunner()


def test_help_lists_every_stage() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for stage in STAGES:
        assert stage in result.output


@pytest.mark.parametrize("stage", list(STAGES))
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
