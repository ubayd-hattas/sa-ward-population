from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from conftest import readings_doc

from wardpop.ee.budget import (
    GUARD_HOURS,
    MONTHLY_CAP_HOURS,
    BudgetError,
    check_budget,
    month_eecu_hours,
)

NOW = datetime(2026, 11, 20, tzinfo=UTC)


def write_log(path: Path, rows: list[tuple[str, str]]) -> Path:
    lines = ["time_utc,description,output,state,eecu_seconds"]
    lines += [f"{t},d,o,COMPLETED,{s}" for t, s in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_only_this_month_counts(tmp_path: Path) -> None:
    log = write_log(
        tmp_path / "log.csv",
        [
            ("2026-10-31T23:00:00+00:00", "36000"),
            ("2026-11-01T01:00:00+00:00", "7200"),
            ("2026-11-19T10:00:00+00:00", ""),
            ("2026-11-19T11:00:00+00:00", "3600"),
        ],
    )
    assert month_eecu_hours(log, NOW) == pytest.approx(3.0)


def test_missing_log_is_zero(tmp_path: Path) -> None:
    assert month_eecu_hours(tmp_path / "none.csv", NOW) == 0.0


def test_guard_stops_before_the_cap(tmp_path: Path) -> None:
    log = write_log(tmp_path / "log.csv", [("2026-11-02T00:00:00+00:00", str(100 * 3600))])
    # A doc read on or before NOW: the shared fixture's doc is read on the real today, which is
    # after NOW and would be refused as a future reading.
    doc = readings_doc(tmp_path / "doc.md", date(2026, 11, 16))
    assert check_budget(log, 9.0, now=NOW, readings_doc=doc) == pytest.approx(100.0)
    with pytest.raises(BudgetError, match="pass the 110 h guard"):
        check_budget(log, 11.0, now=NOW, readings_doc=doc)


def test_guard_holds_ten_hours_below_the_cap() -> None:
    # Decision C2: the log counts batch tasks only, so 10 h of the cap stay for unlogged use.
    assert GUARD_HOURS == MONTHLY_CAP_HOURS - 10 == 110.0
