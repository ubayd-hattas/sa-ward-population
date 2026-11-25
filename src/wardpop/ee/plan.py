"""Plan the national extraction (T2.1b) on the laptop, without touching Earth Engine.

Nothing here signs in, initialises Earth Engine or makes a network call. The plan reads three
local things: the 2020 ward table (for each province's ward count and area), the EECU log (for
what this month has used so far) and the cached per-province CSVs (for what is already done).

Each step's cost is a measured rate from an earlier run, in EECU-seconds per km2, times the
area still to extract. The rates below are copied from the docs, with the line each comes from,
and are not tuned. The month total adds each step at its measured rate, since that is what the
log will show. A step fits if that total plus the larger of its measured projection and the
code's own guard projection stays within the 110-hour guard (decision C2): the guard inside the
command refuses on its own projection, so a step the measured rate allows can still be refused.
Steps run in the T2.1b order, and once one step does not fit, every later step waits for the
next month too, so the order is kept.

Rate sources are line numbers at commit 551280b; the checklist added to `ee-setup.md` later is
appended at the end of that file, so these lines do not move.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import polars as pl

from wardpop.ee import budget, buildings
from wardpop.ee.budget import GUARD_HOURS, month_eecu_hours
from wardpop.ee.feature_groups import GROUPS
from wardpop.wards import read_wards, ward_table_path

PROVINCES: tuple[str, ...] = ("EC", "FS", "GT", "KZN", "LIM", "MP", "NC", "NW", "WC")
STOP_FACTOR = 1.3  # stop and report if a step costs more than this times its projection (T1.9)

# Area of the eight provinces other than the Western Cape: R1.md line 108.
OTHER_EIGHT_KM2 = 1_091_351.0
# Area of the Western Cape's 2020 wards in `wards_2020.parquet`. It is the area behind the 0.178
# rate on ee-setup.md line 92: 23,006 s (line 87) / 129,462 km2 = 0.1777.
WC_KM2 = 129_462.0


@dataclass(frozen=True)
class Rate:
    seconds_per_km2: float | None  # None: not projected from area (V3 polygons, decision C5)
    source: str


RATE_BUILDINGS_2022 = Rate(
    0.178,
    "ee-setup.md line 92: Western Cape version 3 rate, 0.178 EECU-s per km2 "
    "(23,006 s over 406 wards, line 87)",
)
RATE_BUILDINGS_2016_S16 = Rate(
    6_489 / WC_KM2,
    "ee-setup.md line 110: Western Cape 2016 at 16 m, 6,489 EECU-s over 129,462 km2",
)
RATE_SMALL_GROUPS = Rate(
    3.9 * 3600 / OTHER_EIGHT_KM2,
    "R1.md lines 108 and 115: terrain, lights, GHSL and dense distance together, 3.9 EECU-h "
    "for 1,091,351 km2; no per-group split is recorded",
)
RATE_LANDCOVER = Rate(
    30.2 * 3600 / OTHER_EIGHT_KM2,
    "R1.md lines 108 and 114: land cover at 10 m, 30.2 EECU-h for 1,091,351 km2",
)
RATE_V3 = Rate(
    None,
    "ee-setup.md line 119: V3 polygon tasks log about 0 EECU while running 5 to 90 minutes. "
    "Decision C5: plan by wall-clock time, take the cost from Cloud Monitoring. "
    "Run before land cover (C11)",
)


@dataclass(frozen=True)
class Output:
    """One cached CSV per province, and what its meta file must say for it to count as done."""

    csv: str  # file name with {p} for the province code
    stale: Callable[[dict[str, object]], str | None]  # reason the meta is out of date, or None

    def path(self, ee_dir: Path, province: str) -> Path:
        return ee_dir / self.csv.format(p=province)


@dataclass(frozen=True)
class Step:
    name: str
    outputs: tuple[Output, ...]
    rate: Rate
    guard_rate: float  # EECU-s per km2 the code's own guard projects with before a task starts
    commands: tuple[str, ...]  # with {p} for the province code


def _buildings_stale(year: int, scale_m: float) -> Callable[[dict[str, object]], str | None]:
    def stale(meta: dict[str, object]) -> str | None:
        version = meta.get("method_version")
        if version != buildings.METHOD_VERSION:
            return f"method version {version}, current {buildings.METHOD_VERSION}"
        params = meta.get("params")
        if not isinstance(params, dict):
            return "no params in meta"
        if params.get("year") != year or params.get("scale_m") != scale_m:
            return f"year {params.get('year')} at {params.get('scale_m')} m"
        return None

    return stale


def _group_stale(key: str) -> Callable[[dict[str, object]], str | None]:
    current = GROUPS[key].version

    def stale(meta: dict[str, object]) -> str | None:
        group = meta.get("group")
        version = group.get("version") if isinstance(group, dict) else None
        return None if version == current else f"group version {version}, current {current}"

    return stale


def _group_output(key: str) -> Output:
    return Output(f"{key}_{{p}}.csv", _group_stale(key))


SMALL_GROUP_KEYS = ("terrain_srtm", "lights_2022", "ghsl_2020", "context_dense_2022")

# The T2.1b order from docs/implementation-plan.md: the rest of buildings 2022, buildings 2016
# at the scale T2.1a decided (16 m, decision F19), terrain, lights, GHSL, dense distance, V3,
# then land cover. V3 moved ahead of land cover on 25 November (decision C11).
STEPS: tuple[Step, ...] = (
    Step(
        "buildings 2022 (8 m, version 3)",
        (Output("buildings_2022_{p}.csv", _buildings_stale(2022, 8.0)),),
        RATE_BUILDINGS_2022,
        buildings.EECU_PER_KM2_GUESS,
        ("uv run wardpop ee extract --province {p}",),
    ),
    Step(
        "buildings 2016 (16 m, count and volume, F9/F19)",
        (Output("buildings_2016_{p}_s16.csv", _buildings_stale(2016, 16.0)),),
        RATE_BUILDINGS_2016_S16,
        buildings.EECU_PER_KM2_GUESS,
        ("uv run wardpop ee extract --province {p} --year 2016 --scale 16",),
    ),
    Step(
        "terrain, lights, GHSL, dense distance",
        tuple(_group_output(k) for k in SMALL_GROUP_KEYS),
        RATE_SMALL_GROUPS,
        sum(GROUPS[k].eecu_per_km2_guess for k in SMALL_GROUP_KEYS),
        tuple(f"uv run wardpop ee group --group {k} --province {{p}}" for k in SMALL_GROUP_KEYS),
    ),
    Step(
        "V3 polygons",
        (_group_output("v3_sizes"),),
        RATE_V3,
        GROUPS["v3_sizes"].eecu_per_km2_guess,
        ("uv run wardpop ee group --group v3_sizes --province {p}",),
    ),
    Step(
        "land cover 2021 (10 m)",
        (_group_output("landcover_2021"),),
        RATE_LANDCOVER,
        GROUPS["landcover_2021"].eecu_per_km2_guess,
        ("uv run wardpop ee group --group landcover_2021 --province {p}",),
    ),
)


def output_status(output: Output, ee_dir: Path, province: str) -> str:
    """'done', 'missing', or 'stale: <reason>' for one cached CSV."""
    csv = output.path(ee_dir, province)
    meta_path = csv.with_suffix(".meta.json")
    if not csv.is_file():
        return "missing"
    if not meta_path.is_file():
        return "stale: no meta file"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        return f"stale: meta unreadable ({err})"
    if not isinstance(meta, dict):
        return "stale: meta is not an object"
    reason = output.stale(meta)
    return "done" if reason is None else f"stale: {reason}"


@dataclass(frozen=True)
class Item:
    step: Step
    province: str  # a province code, or "8 provinces" when the ward table is missing
    wards: int | None
    area_km2: float
    statuses: tuple[str, ...]  # one per output of the step
    projected_hours: float  # 0 when done; 0 logged for V3 (cost unknown, C5)
    guard_hours: float  # what the command's own guard projects before it starts; 0 when done
    cumulative_hours: float  # month total after this item, if it runs (done items add nothing)
    fits: bool

    @property
    def done(self) -> bool:
        return all(s == "done" for s in self.statuses)

    @property
    def stop_mark_hours(self) -> float:
        return self.projected_hours * STOP_FACTOR


def projected_hours(rate: Rate, area_km2: float) -> float:
    return 0.0 if rate.seconds_per_km2 is None else rate.seconds_per_km2 * area_km2 / 3600


def guard_projection(step: Step, area_km2: float) -> float:
    return step.guard_rate * area_km2 / 3600


def province_areas(wards: pl.DataFrame) -> dict[str, tuple[int, float]]:
    """Ward count and total area per province code."""
    rows = wards.group_by("province").agg(pl.len(), pl.col("area_km2").sum()).iter_rows()
    return {str(p): (int(n), float(a)) for p, n, a in rows}


def build_plan(
    ee_dir: Path,
    used_hours: float,
    wards: pl.DataFrame | None,
    guard_hours: float = GUARD_HOURS,
    steps: tuple[Step, ...] = STEPS,
) -> list[Item]:
    """Every step for every province in order, with its projection and whether it fits.

    Without a ward table there is no per-province area, so each step gets one item for the
    other eight provinces at R1's recorded area, and the Western Cape is counted as its CSVs say.
    """
    areas = province_areas(wards) if wards is not None else None
    cumulative = used_hours
    blocked = False
    items: list[Item] = []
    units: list[tuple[str, int | None, float, tuple[str, ...]]]
    if areas is not None:
        units = [(p, *areas.get(p, (0, 0.0)), (p,)) for p in PROVINCES]
    else:
        others = tuple(p for p in PROVINCES if p != "WC")
        units = [("WC", None, WC_KM2, ("WC",)), ("8 provinces", None, OTHER_EIGHT_KM2, others)]
    for step in steps:
        for label, n_wards, area, members in units:
            statuses = tuple(
                _combine([output_status(o, ee_dir, p) for p in members]) for o in step.outputs
            )
            done = all(s == "done" for s in statuses)
            hours = 0.0 if done else projected_hours(step.rate, area)
            guard = 0.0 if done else guard_projection(step, area)
            fits = not done and not blocked and cumulative + max(hours, guard) <= guard_hours
            if not done and not fits:
                blocked = True
            if fits:
                cumulative += hours
            items.append(
                Item(step, label, n_wards, area, statuses, hours, guard, cumulative, fits or done)
            )
    return items


def _combine(statuses: list[str]) -> str:
    """One status for several provinces: done only if all are done."""
    if all(s == "done" for s in statuses):
        return "done"
    done = sum(s == "done" for s in statuses)
    return statuses[0] if len(statuses) == 1 else f"{done} of {len(statuses)} done"


def format_plan(
    items: list[Item],
    used_hours: float,
    month: str,
    log_found: bool,
    wards_found: bool,
    guard_hours: float = GUARD_HOURS,
    reading: date | None = None,
) -> list[str]:
    """The plan as plain ASCII lines (Windows consoles cannot print every character)."""
    lines = [
        f"National extraction plan (T2.1b) for {month}. Read-only: no Earth Engine call.",
        f"Guard: {guard_hours:.0f} logged EECU-hours a month (decision C2).",
    ]
    if reading is None:
        lines.append(
            f"T0.9 meter reading for {month}: NOT recorded in docs/ee-setup.md. Every extract "
            "and group task is refused until it is (decision C8)."
        )
    else:
        lines.append(f"T0.9 meter reading for {month}: recorded, read on {reading:%d %b %Y}.")
    if log_found:
        lines.append(f"Logged so far in {month}: {used_hours:.2f} h (EECU log).")
    else:
        lines.append("No EECU log found: starting from 0 h logged this month.")
    if not wards_found:
        lines.append(
            "No ward table (data/interim/wards_2020.parquet): no per-province ward counts or "
            "areas. Each step is projected for the other eight provinces together, at the area "
            f"recorded in R1 ({OTHER_EIGHT_KM2:,.0f} km2). Run `uv run wardpop ingest` for the "
            "per-province plan."
        )
    lines += ["", "Rates (EECU-s per km2), measured, with the guard's own pre-task projection:"]
    for step in dict.fromkeys(i.step for i in items):
        rate = step.rate.seconds_per_km2
        shown = "not projected" if rate is None else f"{rate:.4f}"
        note = ""
        if rate is not None and step.guard_rate < rate:
            note = "  << guard projects LESS than measured"
        lines.append(f"  {step.name}: {shown}; guard {step.guard_rate:.4f}{note}")
        lines.append(f"    source: {step.rate.source}")
    header = (
        f"  {'province':<11} {'wards':>5} {'km2':>9} {'status':<22} "
        f"{'proj h':>7} {'stop h':>7} {'month h':>8}  verdict"
    )
    current: Step | None = None
    for item in items:
        if item.step is not current:
            current = item.step
            lines += ["", f"{current.name}", header]
        status = ", ".join(item.statuses) if len(set(item.statuses)) > 1 else item.statuses[0]
        if item.done:
            verdict, proj, stop, total = "done (cached)", "-", "-", "-"
        else:
            verdict = "fits" if item.fits else "waits for next month"
            unmeasured = item.step.rate.seconds_per_km2 is None
            if item.guard_hours > item.projected_hours and (unmeasured or not item.fits):
                verdict += f" (guard projects {item.guard_hours:.2f} h)"
            if item.step.rate.seconds_per_km2 is None:
                verdict += " (cost from Cloud Monitoring, C5)"
            proj = f"{item.projected_hours:.2f}"
            stop = f"{item.stop_mark_hours:.2f}"
            total = f"{item.cumulative_hours:.2f}" if item.fits else "-"
        wards = "?" if item.wards is None else str(item.wards)
        lines.append(
            f"  {item.province:<11} {wards:>5} {item.area_km2:>9,.0f} {status[:22]:<22} "
            f"{proj:>7} {stop:>7} {total:>8}  {verdict}"
        )
    todo = [i for i in items if not i.done]
    fit = [i for i in todo if i.fits]
    wait = [i for i in todo if not i.fits]
    planned = sum(i.projected_hours for i in fit)
    lines += [
        "",
        f"Fits this month: {len(fit)} of {len(todo)} items still to run, "
        f"{planned:.2f} h projected, month total {used_hours + planned:.2f} of "
        f"{guard_hours:.0f} h.",
    ]
    if wait:
        names = sorted({i.step.name for i in wait}, key=[s.name for s in STEPS].index)
        lines.append(f"Waits for next month: {len(wait)} items ({'; '.join(names)}).")
    else:
        lines.append("Nothing waits for next month at the measured rates.")
    lines.append(
        f"Stop mark: stop and report if a step logs more than {STOP_FACTOR} times its "
        "projection ('stop h')."
    )
    return lines


def plan_lines(interim_dir: Path, ee_dir: Path, month: datetime) -> list[str]:
    """Read the local inputs and return the printed plan. Reads files only."""
    log = ee_dir / "eecu-log.csv"
    used = month_eecu_hours(log, month)
    wards_path = ward_table_path(2020, interim_dir)
    wards = read_wards(2020, interim_dir) if wards_path.is_file() else None
    items = build_plan(ee_dir, used, wards)
    this_month = [
        d
        for d in budget.reading_dates(budget.EE_SETUP_DOC)
        if (d.year, d.month) == (month.year, month.month)
    ]
    return format_plan(
        items,
        used,
        month.strftime("%Y-%m"),
        log.is_file(),
        wards is not None,
        reading=max(this_month) if this_month else None,
    )
