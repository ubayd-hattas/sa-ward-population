"""The monthly EECU budget, read from the task log, and a guard for long runs.

The Community tier gives 150 EECU-hours a month (docs/data-sources.md, "Free tiers"). Ubayd set
120 as the working cap. Only batch tasks report EECU, so interactive requests and V3 polygon tasks
are not fully counted here. The guard therefore stops at 110 logged hours, holding 10 for that
unlogged use (decision C2).

The log is only a floor, so no task starts in a month until Ubayd has read Google's own counter
that month and written it in the T0.9 table of `docs/ee-setup.md` (decision C8, task T0.9: "repeat
on the first of each month"). `check_budget` refuses before it looks at the hours.
"""

import csv
import re
from datetime import UTC, date, datetime
from pathlib import Path

from wardpop import config

MONTHLY_CAP_HOURS = 120.0  # our own cap, under the tier's 150
GUARD_HOURS = 110.0  # what the log may reach: the cap less 10 h for unlogged use (C2)

EE_SETUP_DOC: Path = config.REPO_ROOT / "docs" / "ee-setup.md"
READINGS_HEADING = "Monthly readings (task T0.9"  # the line that introduces the T0.9 table
READ_ON_FORMATS = ("%d %b %Y", "%d %B %Y")  # "1 Dec 2026" or "1 December 2026"


class BudgetError(Exception):
    """The next batch would take this month's EECU past the cap, or the meter is unread."""


def reading_dates(doc: Path) -> list[date]:
    """The 'Read on' dates of T0.9 rows that hold a figure from Google's counter.

    A row counts only if its Google column starts with a number, so a row added with an empty
    or placeholder figure does not unlock the month.
    """
    if not doc.is_file():
        return []
    lines = doc.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(READINGS_HEADING)), None)
    if start is None:
        return []
    dates: list[date] = []
    in_table = False
    for line in lines[start + 1 :]:
        if not line.startswith("|"):
            if in_table:
                break  # the table has ended
            continue
        in_table = True
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not re.match(r"\d", cells[2]):
            continue  # header, separator, or no figure from Google
        for fmt in READ_ON_FORMATS:
            try:
                dates.append(datetime.strptime(cells[-1], fmt).date())
                break
            except ValueError:
                continue
    return dates


READ_ON_EXAMPLE = "1 Dec 2026"  # how the Read on column is written; "1 December 2026" also works


def check_reading(doc: Path, now: datetime | None = None) -> date:
    """Raise unless the T0.9 table holds a reading made this calendar month (UTC).

    A 'Read on' date after today is refused: a reading cannot be made in the future, so the row
    is a typo or was written ahead of time, and it must not unlock the month.
    """
    today = (now or datetime.now(UTC)).date()
    dates = reading_dates(doc)
    future = sorted(d for d in dates if d > today)
    if future:
        raise BudgetError(
            f"the T0.9 table in {doc.name} has a 'Read on' date after today ({today:%d %b %Y}): "
            f"{future[0]:%d %b %Y}. Write the date the meter was read, as '{READ_ON_EXAMPLE}', "
            "then run this again (decision C8)"
        )
    this_month = [d for d in dates if (d.year, d.month) == (today.year, today.month)]
    if not this_month:
        raise BudgetError(
            f"no T0.9 reading recorded in {doc.name} for {today:%B %Y}. Read 'Completed "
            "EECU-seconds' (or the quota row) in Cloud Console, add a row with Google's figure "
            f"and the date read, written as '{READ_ON_EXAMPLE}' in the 'Read on' column, to the "
            "monthly readings table, then run this again (decision C8)"
        )
    return max(this_month)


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
    cap_hours: float = GUARD_HOURS,
    now: datetime | None = None,
    readings_doc: Path | None = None,
) -> float:
    """Raise if this month's meter is unread, or if the month's EECU plus `projected_hours`
    would pass the cap. Returns hours used."""
    check_reading(EE_SETUP_DOC if readings_doc is None else readings_doc, now)
    used = month_eecu_hours(log_path, now)
    if used + projected_hours > cap_hours:
        raise BudgetError(
            f"this month has used {used:.1f} EECU-hours; the next batch is projected at "
            f"{projected_hours:.1f} h, which would pass the {cap_hours:.0f} h guard"
        )
    return used
