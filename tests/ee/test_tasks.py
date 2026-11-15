import csv
from pathlib import Path

import pytest
from conftest import FakeEe

from wardpop.ee.tasks import EeTaskError, run_export, short_hash


def start_with(fake: FakeEe, description: str, output: str) -> str:
    return fake._start(description, output, [{"ward_id": "19100001"}])


def log_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_starts_waits_and_logs_eecu(fake: FakeEe, tmp_path: Path) -> None:
    log = tmp_path / "eecu-log.csv"
    sleeps: list[float] = []
    outcome = run_export(
        fake,
        "d1",
        "out/a",
        lambda: start_with(fake, "d1", "out/a"),
        log,
        sleep=sleeps.append,
        echo=lambda _: None,
    )
    assert outcome.state == "COMPLETED"
    assert outcome.eecu_seconds == 12.5
    assert fake.asset_exists("out/a")
    assert len(sleeps) == 2  # polled through READY and RUNNING
    assert log_rows(log)[0]["eecu_seconds"] == "12.500"


def test_existing_output_is_skipped(fake: FakeEe, tmp_path: Path) -> None:
    fake.assets["out/a"] = []
    outcome = run_export(
        fake,
        "d1",
        "out/a",
        lambda: pytest.fail("must not start"),
        tmp_path / "log.csv",
        echo=lambda _: None,
    )
    assert outcome.state == "SKIPPED"
    assert fake.started == []
    assert log_rows(tmp_path / "log.csv")[0]["state"] == "SKIPPED"


def test_running_task_is_joined_not_started_twice(fake: FakeEe, tmp_path: Path) -> None:
    start_with(fake, "d1", "out/a")
    outcome = run_export(
        fake,
        "d1",
        "out/a",
        lambda: pytest.fail("must not start"),
        tmp_path / "log.csv",
        sleep=lambda _: None,
        echo=lambda _: None,
    )
    assert outcome.state == "COMPLETED"
    assert fake.started == ["d1"]


def test_failed_task_raises_and_is_logged(fake: FakeEe, tmp_path: Path) -> None:
    fake.fail_tasks = True
    with pytest.raises(EeTaskError, match="FAILED: boom"):
        run_export(
            fake,
            "d1",
            "out/a",
            lambda: start_with(fake, "d1", "out/a"),
            tmp_path / "log.csv",
            sleep=lambda _: None,
            echo=lambda _: None,
        )
    assert log_rows(tmp_path / "log.csv")[0]["state"] == "FAILED"
    assert not fake.asset_exists("out/a")


def test_short_hash_is_stable_and_sensitive() -> None:
    assert short_hash("a", b"b") == short_hash("a", b"b")
    assert short_hash("a", b"b") != short_hash("a", b"c")
    assert short_hash("ab", "c") != short_hash("a", "bc")  # parts are separated
    assert len(short_hash("x")) == 8
