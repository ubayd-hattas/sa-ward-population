"""The national plan (T2.1b prep) reads local files only and never touches Earth Engine."""

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.ee import buildings, plan
from wardpop.ee.feature_groups import GROUPS
from wardpop.ee.plan import (
    OTHER_EIGHT_KM2,
    PROVINCES,
    STEPS,
    Output,
    Rate,
    Step,
    build_plan,
    format_plan,
    output_status,
)

REPO = Path(__file__).resolve().parents[2]


def write_buildings(ee_dir: Path, name: str, year: int, scale: float, version: str) -> None:
    ee_dir.mkdir(parents=True, exist_ok=True)
    (ee_dir / f"{name}.csv").write_text("ward_id\n", encoding="utf-8")
    meta = {"method_version": version, "params": {"year": year, "scale_m": scale}}
    (ee_dir / f"{name}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


def write_group(ee_dir: Path, key: str, province: str, version: str) -> None:
    ee_dir.mkdir(parents=True, exist_ok=True)
    (ee_dir / f"{key}_{province}.csv").write_text("ward_id\n", encoding="utf-8")
    meta = {"group": {"key": key, "version": version}}
    (ee_dir / f"{key}_{province}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_steps_follow_the_t21b_order() -> None:
    names = [s.name for s in STEPS]
    assert [n.split(" (")[0] for n in names] == [
        "buildings 2022",
        "buildings 2016",
        "terrain, lights, GHSL, dense distance",
        "V3 polygons",
        "land cover 2021",
    ]
    small = STEPS[2].outputs
    assert [o.csv for o in small] == [
        "terrain_srtm_{p}.csv",
        "lights_2022_{p}.csv",
        "ghsl_2020_{p}.csv",
        "context_dense_2022_{p}.csv",
    ]
    assert len(PROVINCES) == 9


def test_2016_is_planned_at_16_m_as_f19_decided() -> None:
    step = STEPS[1]
    assert step.outputs[0].csv == "buildings_2016_{p}_s16.csv"
    assert step.commands == ("uv run wardpop ee extract --province {p} --year 2016 --scale 16",)


def test_cited_rates_match_the_cited_lines() -> None:
    # A cited line that moves or changes makes this fail, so a rate cannot drift from its source.
    setup = (REPO / "docs" / "ee-setup.md").read_text(encoding="utf-8").splitlines()
    review = (REPO / "docs" / "review-notes" / "R1.md").read_text(encoding="utf-8").splitlines()
    assert "0.178 EECU-seconds per km²" in setup[92 - 1]
    assert "23,006" in setup[87 - 1]
    assert setup[110 - 1] == "| Total | 406 | 6,489 (1.80 h) |"
    assert "1,091,351 km²" in review[108 - 1]
    assert review[114 - 1] == "| Land cover at 10 m | 30.2 |"
    assert review[115 - 1] == "| Terrain, lights, GHSL, dense distance | 3.9 |"
    assert "about 0" in setup[119 - 1]
    assert plan.RATE_BUILDINGS_2022.seconds_per_km2 == 0.178
    assert plan.RATE_BUILDINGS_2016_S16.seconds_per_km2 == pytest.approx(6_489 / 129_462)
    assert plan.RATE_LANDCOVER.seconds_per_km2 == pytest.approx(30.2 * 3600 / 1_091_351)
    assert plan.RATE_SMALL_GROUPS.seconds_per_km2 == pytest.approx(3.9 * 3600 / 1_091_351)
    assert plan.RATE_V3.seconds_per_km2 is None  # decision C5: never guessed


def test_status_done_only_with_a_current_meta(tmp_path: Path) -> None:
    out = STEPS[0].outputs[0]
    assert output_status(out, tmp_path, "EC") == "missing"
    write_buildings(tmp_path, "buildings_2022_EC", 2022, 8.0, buildings.METHOD_VERSION)
    assert output_status(out, tmp_path, "EC") == "done"
    write_buildings(tmp_path, "buildings_2022_EC", 2022, 8.0, "2")
    assert output_status(out, tmp_path, "EC").startswith("stale: method version 2")
    (tmp_path / "buildings_2022_EC.meta.json").unlink()
    assert output_status(out, tmp_path, "EC") == "stale: no meta file"
    (tmp_path / "buildings_2022_EC.meta.json").write_text("{not json", encoding="utf-8")
    assert output_status(out, tmp_path, "EC").startswith("stale: meta unreadable")


def test_a_2016_run_at_8_m_does_not_count_as_the_16_m_run(tmp_path: Path) -> None:
    out = STEPS[1].outputs[0]
    write_buildings(tmp_path, "buildings_2016_WC_s16", 2016, 16.0, buildings.METHOD_VERSION)
    assert output_status(out, tmp_path, "WC") == "done"
    write_buildings(tmp_path, "buildings_2016_WC_s16", 2016, 8.0, buildings.METHOD_VERSION)
    assert output_status(out, tmp_path, "WC").startswith("stale")


def test_group_status_checks_the_group_version(tmp_path: Path) -> None:
    out = next(s for s in STEPS if s.name.startswith("land cover")).outputs[0]
    write_group(tmp_path, "landcover_2021", "EC", GROUPS["landcover_2021"].version)
    assert output_status(out, tmp_path, "EC") == "done"
    write_group(tmp_path, "landcover_2021", "EC", "old")
    assert output_status(out, tmp_path, "EC").startswith("stale: group version old")


def ward_areas(areas: dict[str, float]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "ward_id": [f"{i}0000001" for i in range(len(areas))],
            "province": list(areas),
            "area_km2": list(areas.values()),
        }
    )


def simple_steps() -> tuple[Step, ...]:
    # 3,600 EECU-s per km2 makes one km2 cost one hour, so the arithmetic is easy to read.
    return tuple(
        Step(name, (Output(f"{name}_{{p}}.csv", lambda _: None),), Rate(3600.0, "test"), 1.0, ())
        for name in ("first", "second")
    )


def test_items_fit_until_the_guard_then_everything_later_waits(tmp_path: Path) -> None:
    wards = ward_areas({p: 1.0 for p in PROVINCES})  # one hour per province per step
    items = build_plan(tmp_path, 100.0, wards, guard_hours=110.0, steps=simple_steps())
    assert len(items) == 18
    fits = [i for i in items if i.fits]
    assert len(fits) == 10  # 100 + 10 one-hour items = 110, exactly the guard
    assert fits[-1].cumulative_hours == pytest.approx(110.0)
    first_wait = items.index(next(i for i in items if not i.fits))
    assert all(not i.fits for i in items[first_wait:])  # order is kept: nothing jumps ahead


def test_the_guard_refuses_a_projection_that_passes_110(tmp_path: Path) -> None:
    wards = ward_areas({"EC": 10.5})
    items = build_plan(tmp_path, 100.0, wards, guard_hours=110.0, steps=simple_steps()[:1])
    ec = next(i for i in items if i.province == "EC")
    assert ec.projected_hours == pytest.approx(10.5)
    assert not ec.fits


def test_cached_provinces_cost_nothing_and_do_not_block(tmp_path: Path) -> None:
    steps = simple_steps()
    (tmp_path / "first_EC.csv").write_text("x", encoding="utf-8")
    (tmp_path / "first_EC.meta.json").write_text("{}", encoding="utf-8")
    wards = ward_areas({"EC": 50.0, "FS": 5.0})
    items = build_plan(tmp_path, 100.0, wards, guard_hours=110.0, steps=steps)
    ec, fs = items[0], items[1]
    assert ec.done and ec.projected_hours == 0.0 and ec.fits
    assert fs.fits and fs.cumulative_hours == pytest.approx(105.0)


def test_fit_is_judged_on_the_guard_projection_when_it_is_higher(tmp_path: Path) -> None:
    # V3 logs about 0 EECU, but the command's guard projects it at 0.1 EECU-s per km2 first.
    v3 = Step("V3 polygons", (Output("v3_{p}.csv", lambda _: None),), Rate(None, "t"), 0.1, ())
    wards = ward_areas({"EC": 36_000.0, "NC": 396_000.0})  # guard: 1 h and 11 h
    items = build_plan(tmp_path, 100.0, wards, guard_hours=110.0, steps=(v3,))
    ec, nc = (next(i for i in items if i.province == p) for p in ("EC", "NC"))
    assert ec.fits and ec.projected_hours == 0.0 and ec.guard_hours == pytest.approx(1.0)
    assert ec.cumulative_hours == pytest.approx(100.0)  # the log gains nothing from V3
    assert not nc.fits  # 100 + 11 h guard projection passes 110 (it fitted at 0 h before)
    text = "\n".join(format_plan(items, 100.0, "2026-12", True, True))
    assert "waits for next month (guard projects 11.00 h)" in text


def test_december_run_order_fits_v3_and_land_cover(tmp_path: Path) -> None:
    # Province areas behind the step 6 table in docs/ee-setup.md (hours at 0.178 EECU-s per km2).
    hours_2022 = {
        "EC": 8.35,
        "FS": 6.42,
        "GT": 0.90,
        "KZN": 4.67,
        "LIM": 6.22,
        "MP": 3.78,
        "NC": 18.44,
        "NW": 5.19,
    }
    wards = ward_areas({p: h * 3600 / 0.178 for p, h in hours_2022.items()})
    items = build_plan(tmp_path, 0.0, wards)  # no WC row: area 0, nothing to run
    landcover = [i for i in items if i.step.name.startswith("land cover") and i.province != "WC"]
    assert all(i.fits for i in landcover)
    assert landcover[-1].cumulative_hours == pytest.approx(103.26, abs=0.1)
    v3 = {i.province: i.fits for i in items if i.step.name.startswith("V3")}
    assert all(v3[p] for p in hours_2022)  # V3 runs before land cover (C11)
    names = [i.step.name for i in items]
    assert names.index("V3 polygons") < names.index("land cover 2021 (10 m)")


def test_without_a_ward_table_the_eight_provinces_use_r1s_area(tmp_path: Path) -> None:
    items = build_plan(tmp_path, 0.0, None)
    eight = [i for i in items if i.province == "8 provinces"]
    assert len(eight) == len(STEPS)
    assert all(i.area_km2 == OTHER_EIGHT_KM2 for i in eight)
    assert eight[0].projected_hours == pytest.approx(0.178 * OTHER_EIGHT_KM2 / 3600)
    assert eight[0].statuses == ("0 of 8 done",)


def test_format_flags_a_guard_rate_below_the_measured_rate(tmp_path: Path) -> None:
    low = Step("low guard", (Output("low_{p}.csv", lambda _: None),), Rate(0.2, "test"), 0.1, ())
    items = build_plan(tmp_path, 0.0, None, steps=(low,))
    text = "\n".join(format_plan(items, 0.0, "2026-12", False, False))
    assert "No ward table" in text and "No EECU log found" in text
    line = next(line for line in text.splitlines() if line.startswith("  low guard"))
    assert "guard projects LESS than measured" in line
    assert all(ord(c) < 128 for c in text)  # Windows consoles


def test_no_real_guard_projects_less_than_its_measured_rate(tmp_path: Path) -> None:
    # Land cover's guard was 0.05 against a measured 0.0997 until the PR #42 review.
    text = "\n".join(format_plan(build_plan(tmp_path, 0.0, None), 0.0, "2026-12", False, False))
    assert "guard projects LESS than measured" not in text
    assert GROUPS["landcover_2021"].eecu_per_km2_guess == 0.10


def test_cli_plan_runs_with_no_data_and_never_signs_in(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import ee

    from wardpop.ee import client

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("plan-national must not touch Earth Engine")

    monkeypatch.setattr(ee, "Initialize", refuse)
    monkeypatch.setattr(ee, "Authenticate", refuse)
    monkeypatch.setattr(client, "initialise", refuse)
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "interim")
    monkeypatch.setattr(config, "EE_DIR", tmp_path / "interim" / "ee")
    result = CliRunner().invoke(app, ["ee", "plan-national", "--month", "2026-12"])
    assert result.exit_code == 0, result.output
    assert "No ward table" in result.output
    assert "No EECU log found" in result.output
    assert "Fits this month" in result.output


def test_cli_plan_rejects_a_bad_month() -> None:
    result = CliRunner().invoke(app, ["ee", "plan-national", "--month", "December"])
    assert result.exit_code == 2


def test_plan_says_whether_this_months_meter_reading_is_recorded(tmp_path: Path) -> None:
    items = build_plan(tmp_path, 0.0, None)
    unread = "\n".join(format_plan(items, 0.0, "2026-12", False, False))
    assert "T0.9 meter reading for 2026-12: NOT recorded" in unread
    read = format_plan(items, 0.0, "2026-12", False, False, reading=date(2026, 12, 1))
    assert "T0.9 meter reading for 2026-12: recorded, read on 01 Dec 2026." in read
