"""The guards that keep a national run inside quota (T2.1b prep).

- The 110-hour guard refuses a task whose projection would pass it (decision C2).
- No task starts in a month before that month's T0.9 meter reading is written down (C8).
- Every pixel reduction states `scale` and `crs` (CLAUDE.md rule 7, decision D6).
- A finished export is never run twice (C4).
"""

import ast
import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest
from conftest import readings_doc
from test_groups import GroupFake

from wardpop.ee import budget
from wardpop.ee.budget import BudgetError, check_budget, check_reading, reading_dates
from wardpop.ee.buildings import BuildingParams, extract_province
from wardpop.ee.feature_groups import GROUPS
from wardpop.ee.groups import GroupBatch, extract_group
from wardpop.ee.landcover import CLASSES
from wardpop.ee.upload import upload_province

EE_SRC = Path(__file__).resolve().parents[2] / "src" / "wardpop" / "ee"
REAL_DOC = Path(__file__).resolve().parents[2] / "docs" / "ee-setup.md"
DEC_1 = datetime(2026, 12, 1, 6, tzinfo=UTC)


def quiet(_: str) -> None:
    pass


def nosleep(_: float) -> None:
    pass


def write_log(path: Path, when: datetime, hours: float) -> Path:
    path.write_text(
        "time_utc,description,output,state,eecu_seconds\n"
        f"{when.isoformat(timespec='seconds')},d,o,COMPLETED,{hours * 3600}\n",
        encoding="utf-8",
    )
    return path


# --- the 110-hour guard (C2)


def test_guard_allows_a_projection_that_lands_exactly_on_110(tmp_path: Path) -> None:
    log = write_log(tmp_path / "log.csv", DEC_1, 100.0)
    doc = readings_doc(tmp_path / "doc.md", DEC_1.date())
    assert check_budget(log, 10.0, now=DEC_1, readings_doc=doc) == pytest.approx(100.0)


def test_guard_refuses_a_projection_that_passes_110(tmp_path: Path) -> None:
    log = write_log(tmp_path / "log.csv", DEC_1, 100.0)
    doc = readings_doc(tmp_path / "doc.md", DEC_1.date())
    with pytest.raises(BudgetError, match="pass the 110 h guard"):
        check_budget(log, 10.01, now=DEC_1, readings_doc=doc)


def test_group_guard_stops_before_any_export(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GroupFake(wards)
    log = tmp_path / "log.csv"
    chunks = upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    started = len(fake.started)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    with log.open("a", encoding="utf-8") as f:
        f.write(f"{now},spent,spent,COMPLETED,{110 * 3600}\n")
    with pytest.raises(BudgetError):
        extract_group(
            fake, GROUPS["lights_2022"], wards, "WC", chunks, tmp_path / "ee", log, echo=quiet
        )
    assert len(fake.started) == started


# --- the T0.9 reading (C8)


def test_the_real_doc_parses_the_november_reading() -> None:
    assert date(2026, 11, 16) in reading_dates(REAL_DOC)


def test_no_reading_this_month_refuses_before_the_hours_are_read(tmp_path: Path) -> None:
    log = write_log(tmp_path / "log.csv", DEC_1, 0.0)
    doc = readings_doc(tmp_path / "doc.md", date(2026, 11, 16))  # November only
    with pytest.raises(BudgetError, match=r"no T0.9 reading .* December 2026"):
        check_budget(log, 0.1, now=DEC_1, readings_doc=doc)
    readings_doc(doc, date(2026, 11, 16), date(2026, 12, 1))
    assert check_budget(log, 0.1, now=DEC_1, readings_doc=doc) == 0.0


def test_a_missing_doc_or_table_refuses(tmp_path: Path) -> None:
    with pytest.raises(BudgetError):
        check_reading(tmp_path / "none.md", DEC_1)
    other = tmp_path / "other.md"
    other.write_text("| a | b | 3 | 1 Dec 2026 |\n", encoding="utf-8")  # no T0.9 heading
    with pytest.raises(BudgetError):
        check_reading(other, DEC_1)


def test_a_row_without_googles_figure_does_not_count(tmp_path: Path) -> None:
    doc = readings_doc(tmp_path / "doc.md")
    text = doc.read_text(encoding="utf-8").replace(
        "|---|---|---|---|\n", "|---|---|---|---|\n| November 2026 | 70.23 | to do | 1 Dec 2026 |\n"
    )
    doc.write_text(text, encoding="utf-8")
    assert reading_dates(doc) == []
    with pytest.raises(BudgetError):
        check_reading(doc, DEC_1)


def test_long_month_names_are_read(tmp_path: Path) -> None:
    doc = readings_doc(tmp_path / "doc.md")
    text = doc.read_text(encoding="utf-8").replace(
        "|---|---|---|---|\n",
        "|---|---|---|---|\n| November 2026 | 70.23 | 61.0 | 1 December 2026 |\n",
    )
    doc.write_text(text, encoding="utf-8")
    assert check_reading(doc, DEC_1) == date(2026, 12, 1)


def test_a_read_on_date_after_today_refuses(tmp_path: Path) -> None:
    late = readings_doc(tmp_path / "doc.md", date(2026, 12, 2))  # read "tomorrow"
    with pytest.raises(BudgetError, match=r"after today .* '1 Dec 2026'"):
        check_reading(late, DEC_1)
    # Even with a good reading this month, a future row still refuses.
    both = readings_doc(tmp_path / "both.md", date(2026, 12, 1), date(2027, 1, 1))
    with pytest.raises(BudgetError, match="after today"):
        check_reading(both, DEC_1)
    log = write_log(tmp_path / "log.csv", DEC_1, 0.0)
    with pytest.raises(BudgetError, match="after today"):
        check_budget(log, 0.1, now=DEC_1, readings_doc=late)


def table_with(tmp_path: Path, month: str, read_on: str) -> Path:
    """A T0.9 doc with one row: a Google figure, the Month and Read on cells given."""
    doc = readings_doc(tmp_path / "doc.md")
    text = doc.read_text(encoding="utf-8").replace(
        "|---|---|---|---|\n", f"|---|---|---|---|\n| {month} | 70.23 | 61.0 | {read_on} |\n"
    )
    doc.write_text(text, encoding="utf-8")
    return doc


@pytest.mark.parametrize("read_on", ["2026-12-01", "1/12/2026", "Dec 1 2026", "1st Dec 2026"])
def test_an_unreadable_read_on_date_refuses_with_the_format(tmp_path: Path, read_on: str) -> None:
    doc = table_with(tmp_path, "November 2026", read_on)
    with pytest.raises(BudgetError, match=r"cannot be read: .*'1 Dec 2026'"):
        check_reading(doc, DEC_1)


def test_the_future_date_message_says_utc_and_the_sast_hour(tmp_path: Path) -> None:
    doc = readings_doc(tmp_path / "doc.md", date(2026, 12, 1))
    late_night = datetime(2026, 11, 30, 23, 30, tzinfo=UTC)  # 01:30 SAST on 1 December
    with pytest.raises(BudgetError, match=r"today \(UTC\).*02:00 SAST on the 1st"):
        check_reading(doc, late_night)


def test_novembers_figure_read_on_1_december_unlocks_december(tmp_path: Path) -> None:
    # Ubayd reads November's full-month figure on 1 December: the read date decides.
    doc = table_with(tmp_path, "November 2026", "1 Dec 2026")
    assert check_reading(doc, DEC_1) == date(2026, 12, 1)


def test_a_row_read_before_its_month_began_refuses(tmp_path: Path) -> None:
    doc = table_with(tmp_path, "December 2026", "30 Nov 2026")
    with pytest.raises(BudgetError, match="before that month began"):
        check_reading(doc, DEC_1)


def test_a_reading_made_today_is_accepted(tmp_path: Path) -> None:
    doc = readings_doc(tmp_path / "doc.md", DEC_1.date())
    assert check_reading(doc, DEC_1) == date(2026, 12, 1)


def test_the_missing_reading_message_names_the_date_format(tmp_path: Path) -> None:
    doc = readings_doc(tmp_path / "doc.md", date(2026, 11, 16))
    with pytest.raises(BudgetError, match=r"'1 Dec 2026' in the 'Read on' column"):
        check_reading(doc, DEC_1)


def test_no_building_export_starts_without_this_months_reading(
    wards: pl.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = GroupFake(wards)
    log = tmp_path / "log.csv"
    chunks = upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    started = len(fake.started)
    stale = readings_doc(tmp_path / "doc.md", date(2000, 1, 1))
    monkeypatch.setattr(budget, "EE_SETUP_DOC", stale)
    with pytest.raises(BudgetError, match=r"no T0.9 reading"):
        extract_province(
            fake, wards, "WC", chunks, BuildingParams(), tmp_path / "ee", log, echo=quiet
        )
    with pytest.raises(BudgetError, match=r"no T0.9 reading"):
        extract_group(
            fake, GROUPS["terrain_srtm"], wards, "WC", chunks, tmp_path / "ee", log, echo=quiet
        )
    assert len(fake.started) == started


# --- scale and crs on every reduction (rule 7)

PIXEL_REDUCTIONS = {"reduceRegion", "reduceRegions"}
# Table reductions read no pixels, so they take no scale or crs. Each one is listed with its
# reason; a new one fails the test until someone looks at it.
TABLE_REDUCTIONS = {"reduceColumns"}
KNOWN_TABLE_REDUCTIONS = {
    # The median polygon area over a FeatureCollection of V3 centroids: a column statistic.
    ("polygons.py", "reduceColumns"),
}


def reduction_calls(src: Path = EE_SRC) -> list[tuple[str, int, str, set[str], bool]]:
    """(file, line, method, keyword names, has **kwargs) for every reduction call."""
    found = []
    for path in sorted(src.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in PIXEL_REDUCTIONS | TABLE_REDUCTIONS
            ):
                names = {k.arg for k in node.keywords if k.arg is not None}
                splat = any(k.arg is None for k in node.keywords)
                found.append((path.name, node.lineno, node.func.attr, names, splat))
    return found


def test_the_scan_finds_the_known_reductions() -> None:
    # A scanner that finds nothing proves nothing: these are the reductions as of T2.1b prep.
    calls = reduction_calls()
    files = {(f, m) for f, _, m, _, _ in calls}
    assert ("client.py", "reduceRegions") in files
    assert ("client.py", "reduceRegion") in files
    assert ("context.py", "reduceRegions") in files
    assert len([c for c in calls if c[2] in PIXEL_REDUCTIONS]) >= 6


def unstated(src: Path = EE_SRC) -> list[str]:
    """Pixel reductions that do not name both `scale` and `crs` (or hide them in **kwargs)."""
    return [
        f"{f}:{line} {m}"
        for f, line, m, names, splat in reduction_calls(src)
        if m in PIXEL_REDUCTIONS and (splat or not {"scale", "crs"} <= names)
    ]


def test_every_pixel_reduction_sets_scale_and_crs_by_keyword() -> None:
    assert unstated() == []


def test_table_reductions_are_only_the_known_ones() -> None:
    table = {(f, m) for f, _, m, _, _ in reduction_calls() if m in TABLE_REDUCTIONS}
    assert table == KNOWN_TABLE_REDUCTIONS


def test_the_scanner_catches_a_reduction_without_crs(tmp_path: Path) -> None:
    source = "img.reduceRegions(collection=c, reducer=r, scale=8)\n"
    node = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call))
    assert isinstance(node.func, ast.Attribute)
    names = {k.arg for k in node.keywords}
    assert node.func.attr in PIXEL_REDUCTIONS and not {"scale", "crs"} <= names


# --- caching (C4)


def test_a_cached_group_starts_no_task_on_rerun(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GroupFake(wards)
    log = tmp_path / "log.csv"
    chunks = upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    args = (fake, GROUPS["lights_2022"], wards, "WC", chunks, tmp_path / "ee", log)
    extract_group(*args, echo=quiet, sleep=nosleep)
    started = len(fake.started)
    extract_group(*args, echo=quiet, sleep=nosleep)
    assert len(fake.started) == started


class LandCoverFake(GroupFake):
    """Land cover rows whose class areas add up to the valid area, so the shares sum to 1."""

    def start_group_export(self, batch: GroupBatch) -> str:
        self.group_batches.append(batch)
        rows: list[dict[str, object]] = []
        for w in batch.ward_ids:
            area = self.areas[w] * 1e6
            row: dict[str, object] = {f"{n}_m2": area / len(CLASSES) for n in CLASSES}
            rows.append({"ward_id": w, **row, "valid_area_m2": area})
        return self._start(batch.description, batch.output, rows)


def test_a_new_guard_rate_keeps_the_cached_land_cover(wards: pl.DataFrame, tmp_path: Path) -> None:
    """The Western Cape land cover was run with a 0.05 guard; 0.10 must not make it look stale.

    A rerun there costs about 3.6 EECU-hours, so neither the export key nor the plan's status
    may read the guard rate. (The features stage compares only the group key and version.)
    """
    from wardpop.ee.plan import STEPS, output_status

    current = GROUPS["landcover_2021"]
    old = replace(current, eecu_per_km2_guess=0.05)
    assert old.key_hash() == current.key_hash()
    fake = LandCoverFake(wards)
    log = tmp_path / "log.csv"
    chunks = upload_province(fake, wards, "WC", log, echo=quiet, sleep=nosleep)
    ee_dir = tmp_path / "ee"
    extract_group(fake, old, wards, "WC", chunks, ee_dir, log, echo=quiet, sleep=nosleep)
    meta = json.loads((ee_dir / "landcover_2021_WC.meta.json").read_text(encoding="utf-8"))
    assert meta["group"]["eecu_per_km2_guess"] == 0.05  # the full record, guard rate included
    landcover_step = next(s for s in STEPS if s.name.startswith("land cover"))
    assert output_status(landcover_step.outputs[0], ee_dir, "WC") == "done"
    started = len(fake.started)
    extract_group(fake, current, wards, "WC", chunks, ee_dir, log, echo=quiet, sleep=nosleep)
    assert len(fake.started) == started  # every batch skipped: no task, no EECU
