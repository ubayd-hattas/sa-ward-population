"""Run Earth Engine batch exports so that a rerun skips finished work, and log EECU.

Earth Engine decides what is done: an export whose output asset exists is skipped, and a
task with the same description that is still queued or running is waited for instead of
started twice. The local log only records what happened and what it cost.

Output names carry a hash of their inputs and of a method version, so changed inputs or
a changed method give a new name instead of reusing an old result.
"""

import csv
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

# Legacy task states, as returned by `Task.list()` and `getTaskStatus`.
ACTIVE_STATES = frozenset({"READY", "RUNNING", "CANCEL_REQUESTED"})
LOG_FIELDS = ("time_utc", "description", "output", "state", "eecu_seconds")


class EeTaskError(Exception):
    """An Earth Engine task failed or was cancelled."""


@dataclass(frozen=True)
class TaskStatus:
    task_id: str
    state: str
    eecu_seconds: float | None = None
    error: str | None = None


class TaskClient(Protocol):
    def asset_exists(self, relative: str) -> bool:
        """Whether an asset exists, by path relative to the project's asset root."""

    def find_active_task(self, description: str) -> TaskStatus | None:
        """A queued or running task with this description, if any."""

    def task_status(self, task_id: str) -> TaskStatus: ...


@dataclass(frozen=True)
class ExportOutcome:
    description: str
    output: str
    state: str  # COMPLETED, or SKIPPED when the output already existed
    eecu_seconds: float | None


def short_hash(*parts: bytes | str) -> str:
    """Eight hex characters identifying a set of inputs."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8") if isinstance(part, str) else part)
        digest.update(b"\x00")
    return digest.hexdigest()[:8]


def append_log(log_path: Path, outcome: ExportOutcome) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    new = not log_path.exists()
    with log_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(LOG_FIELDS)
        writer.writerow(
            [
                datetime.now(UTC).isoformat(timespec="seconds"),
                outcome.description,
                outcome.output,
                outcome.state,
                "" if outcome.eecu_seconds is None else f"{outcome.eecu_seconds:.3f}",
            ]
        )


def run_export(
    client: TaskClient,
    description: str,
    output: str,
    start: Callable[[], str],
    log_path: Path,
    poll_seconds: float = 20.0,
    sleep: Callable[[float], None] = time.sleep,
    echo: Callable[[str], None] = print,
) -> ExportOutcome:
    """Skip if `output` exists, join a running task with the same description, else start."""
    if client.asset_exists(output):
        outcome = ExportOutcome(description, output, "SKIPPED", None)
        append_log(log_path, outcome)
        echo(f"  skip   {description}: output exists")
        return outcome
    active = client.find_active_task(description)
    if active is not None:
        echo(f"  wait   {description}: already {active.state.lower()}")
        task_id = active.task_id
    else:
        task_id = start()
        echo(f"  start  {description}")
    status = client.task_status(task_id)
    while status.state in ACTIVE_STATES:
        sleep(poll_seconds)
        status = client.task_status(task_id)
    outcome = ExportOutcome(description, output, status.state, status.eecu_seconds)
    append_log(log_path, outcome)
    if status.state != "COMPLETED":
        raise EeTaskError(f"{description} ended {status.state}: {status.error or 'no message'}")
    eecu = "unknown" if status.eecu_seconds is None else f"{status.eecu_seconds:,.1f} s"
    echo(f"  done   {description}: {eecu} EECU")
    return outcome


@dataclass(frozen=True)
class ExportSpec:
    description: str
    output: str
    start: Callable[[], str]


def run_exports(
    client: TaskClient,
    specs: list[ExportSpec],
    log_path: Path,
    poll_seconds: float = 30.0,
    sleep: Callable[[float], None] = time.sleep,
    echo: Callable[[str], None] = print,
) -> list[ExportOutcome]:
    """Like `run_export` for many outputs, but starts every missing task before waiting.

    Earth Engine runs several tasks at once, so a long list finishes far sooner than one task
    after another. Every task is waited for and logged; the first failure is raised after all
    tasks have ended, so nothing is left running unlogged.
    """
    waiting: dict[str, ExportSpec] = {}
    outcomes: dict[str, ExportOutcome] = {}
    for spec in specs:
        if client.asset_exists(spec.output):
            outcomes[spec.description] = ExportOutcome(
                spec.description, spec.output, "SKIPPED", None
            )
            append_log(log_path, outcomes[spec.description])
            continue
        active = client.find_active_task(spec.description)
        task_id = active.task_id if active is not None else spec.start()
        waiting[task_id] = spec
    started = len(waiting)
    if specs:
        echo(f"  {len(specs) - started} skipped, {started} running or queued")
    failures: list[str] = []
    while waiting:
        for task_id in list(waiting):
            status = client.task_status(task_id)
            if status.state in ACTIVE_STATES:
                continue
            spec = waiting.pop(task_id)
            outcome = ExportOutcome(
                spec.description, spec.output, status.state, status.eecu_seconds
            )
            outcomes[spec.description] = outcome
            append_log(log_path, outcome)
            if status.state != "COMPLETED":
                failures.append(f"{spec.description} ended {status.state}: {status.error}")
            echo(f"  {status.state.lower():<9} {spec.description} ({len(waiting)} left)")
        if waiting:
            sleep(poll_seconds)
    if failures:
        raise EeTaskError("; ".join(failures))
    return [outcomes[s.description] for s in specs]
