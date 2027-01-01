import csv
from pathlib import Path

import pytest
from conftest import FakeEe

from wardpop.ee.tasks import (
    EeTaskError,
    ExportSpec,
    TaskStatus,
    run_export,
    run_exports,
    short_hash,
)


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


def test_a_cut_off_run_has_its_cost_logged_once_on_the_next(fake: FakeEe, tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    task_id = start_with(fake, "d1", "out/a")
    while fake.task_status(task_id).state != "COMPLETED":
        pass  # the run that started it is gone; Earth Engine finishes on its own
    specs = [ExportSpec("d1", "out/a", lambda: pytest.fail("must not start"))]
    for _ in range(2):
        run_exports(fake, specs, log, echo=lambda _: None)
    assert [(r["state"], r["eecu_seconds"]) for r in log_rows(log)] == [
        ("COMPLETED", "12.500"),
        ("SKIPPED", ""),
        ("SKIPPED", ""),
    ]


def test_a_dropped_connection_while_waiting_does_not_end_the_run(
    fake: FakeEe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, drops = fake.task_status, [ConnectionError("gone"), TimeoutError("slow")]

    def flaky(task_id: str) -> TaskStatus:
        if drops:
            raise drops.pop()
        return real(task_id)

    monkeypatch.setattr(fake, "task_status", flaky)
    specs = [ExportSpec("d1", "out/a", lambda: start_with(fake, "d1", "out/a"))]
    done = run_exports(fake, specs, tmp_path / "log.csv", sleep=lambda _: None, echo=lambda _: None)
    assert done[0].state == "COMPLETED"
    assert fake.started == ["d1"]


def test_an_error_that_does_not_go_away_is_raised(
    fake: FakeEe, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(task_id: str) -> TaskStatus:
        raise ConnectionError("gone")

    monkeypatch.setattr(fake, "task_status", broken)
    specs = [ExportSpec("d1", "out/a", lambda: start_with(fake, "d1", "out/a"))]
    with pytest.raises(ConnectionError):
        run_exports(fake, specs, tmp_path / "log.csv", sleep=lambda _: None, echo=lambda _: None)
