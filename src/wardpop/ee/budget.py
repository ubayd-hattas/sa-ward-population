"""The monthly EECU budget, read from the task log, and a guard for long runs.

The Community tier gives 150 EECU-hours a month (docs/data-sources.md, "Free tiers"). Ubayd set
120 as the working cap. Only batch tasks report EECU, so interactive requests are not counted
here; the cap leaves room for them.
"""

import csv
from datetime import UTC, datetime
from pathlib import Path

MONTHLY_CAP_HOURS = 120.0


class BudgetError(Exception):
    """The next batch would take this month's EECU past the cap."""


def month_eecu_hours(log_path: Path, now: datetime | None = None) -> float:
    """EECU-hours logged for tasks in the current calendar month (UTC)."""
    if not log_path.is_file():
        return 0.0
    current = (now or datetime.now(UTC)).strftime("%Y-%m")
    total = 0.0
    with log_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["time_utc"].startswith(current) and row["eecu_seconds"]:
                total += float(row["eecu_seconds"])
    return total / 3600


def check_budget(
    log_path: Path,
    projected_hours: float,
    cap_hours: float = MONTHLY_CAP_HOURS,
    now: datetime | None = None,
) -> float:
    """Raise if the month's EECU plus `projected_hours` would pass the cap. Returns hours used."""
    used = month_eecu_hours(log_path, now)
    if used + projected_hours > cap_hours:
        raise BudgetError(
            f"this month has used {used:.1f} EECU-hours; the next batch is projected at "
            f"{projected_hours:.1f} h, which would pass the {cap_hours:.0f} h cap"
        )
    return used
