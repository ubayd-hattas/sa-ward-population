from pathlib import Path

from wardpop import config


def test_dotenv_value_is_read_without_touching_other_keys(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nOTHER=secret\nEE_PROJECT = "my-project"\n', encoding="utf-8")
    assert config.read_dotenv_value("EE_PROJECT", env_file) == "my-project"
    assert config.read_dotenv_value("MISSING", env_file) is None


def test_missing_or_empty_values_give_none(tmp_path: Path) -> None:
    assert config.read_dotenv_value("EE_PROJECT", tmp_path / "nope.env") is None
    empty = tmp_path / ".env"
    empty.write_text("EE_PROJECT=\n", encoding="utf-8")
    assert config.read_dotenv_value("EE_PROJECT", empty) is None


def test_environment_variable_wins_over_dotenv(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("EE_PROJECT=from-file\n", encoding="utf-8")
    assert config.ee_project({"EE_PROJECT": "from-env"}, env_file) == "from-env"
    assert config.ee_project({}, env_file) == "from-file"
    assert config.ee_project({}, tmp_path / "none.env") is None


def test_every_asset_has_a_candidate_id() -> None:
    assert config.EE_ASSETS
    for asset in config.EE_ASSETS:
        assert asset.candidates
        assert all("/" in c for c in asset.candidates)
