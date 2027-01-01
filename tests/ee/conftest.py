"""A fake Earth Engine for the upload and extract logic, and a small invented ward table.

The fake keeps assets and tasks in memory. A started task reports READY, then RUNNING, then
COMPLETED with an EECU figure, and only then does its output asset appear, as in Earth Engine.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
import shapely
from shapely.geometry import box

from wardpop.ee import budget
from wardpop.ee.buildings import Batch
from wardpop.ee.tasks import TaskStatus
from wardpop.ee.upload import WardAssetSummary
from wardpop.ingest.geometry import geodesic_area_km2

# Western Cape: two wards in Cape Town, two in DC1 (one with no buildings), and one Eastern
# Cape ward that WC runs must leave alone. Areas are real geodesic areas of the boxes.
WARDS = [
    ("19100001", "CPT", "WC", box(18.40, -33.95, 18.42, -33.93)),
    ("19100002", "CPT", "WC", box(18.42, -33.95, 18.44, -33.93)),
    ("10101001", "DC1", "WC", box(18.30, -31.60, 18.40, -31.50)),
    ("10101002", "DC1", "WC", box(18.40, -31.60, 18.50, -31.50)),
    ("29200001", "BUF", "EC", box(27.80, -33.00, 27.82, -32.98)),
]
EMPTY_WARD = "10101002"


def ward_table() -> pl.DataFrame:
    geoms = np.array([g for *_, g in WARDS], dtype=object)
    return pl.DataFrame(
        {
            "ward_id": [w for w, *_ in WARDS],
            "district_code": [d for _, d, *_ in WARDS],
            "province": [p for _, _, p, _ in WARDS],
            "area_km2": geodesic_area_km2(geoms),
            "geometry": pl.Series(list(shapely.to_wkb(geoms)), dtype=pl.Binary),
        }
    )


@dataclass
class FakeEe:
    public: bool = False
    drop_feature: bool = False
    scale_area: float = 1.0
    scale_first_ward: float = 1.0
    fail_tasks: bool = False
    assets: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    folders: set[str] = field(default_factory=set)
    tasks: dict[str, list[TaskStatus]] = field(default_factory=dict)
    pending_output: dict[str, tuple[str, list[dict[str, Any]]]] = field(default_factory=dict)
    descriptions: dict[str, str] = field(default_factory=dict)
    started: list[str] = field(default_factory=list)
    batches: list[Batch] = field(default_factory=list)
    empty_atoms: set[str] = field(default_factory=set)
    coverage: float = 1.0
    atom_params: Any = None

    # --- tasks
    def asset_exists(self, relative: str) -> bool:
        return relative in self.assets or relative in self.folders

    def find_active_task(self, description: str) -> TaskStatus | None:
        for task_id, desc in self.descriptions.items():
            if desc == description and len(self.tasks[task_id]) > 1:
                return self.tasks[task_id][0]
        return None

    def find_completed_task(self, description: str) -> TaskStatus | None:
        for task_id, desc in self.descriptions.items():
            if desc == description and self.tasks[task_id][0].state == "COMPLETED":
                return self.tasks[task_id][0]
        return None

    def task_status(self, task_id: str) -> TaskStatus:
        queue = self.tasks[task_id]
        status = queue.pop(0) if len(queue) > 1 else queue[0]
        if status.state == "COMPLETED" and task_id in self.pending_output:
            output, rows = self.pending_output.pop(task_id)
            self.assets[output] = rows
        return status

    def _start(self, description: str, output: str, rows: list[dict[str, Any]]) -> str:
        task_id = f"T{len(self.started) + 1}"
        self.started.append(description)
        self.descriptions[task_id] = description
        last = (
            TaskStatus(task_id, "FAILED", 1.0, "boom")
            if self.fail_tasks
            else TaskStatus(task_id, "COMPLETED", 12.5)
        )
        self.tasks[task_id] = [
            TaskStatus(task_id, "READY"),
            TaskStatus(task_id, "RUNNING"),
            last,
        ]
        self.pending_output[task_id] = (output, rows)
        return task_id

    # --- upload
    def ensure_folder(self, relative: str) -> None:
        self.folders.add(relative)

    def start_ward_upload(
        self, features: list[dict[str, Any]], relative: str, description: str
    ) -> str:
        return self._start(description, relative, features)

    def ward_asset_summary(self, relative: str) -> WardAssetSummary:
        features = self.assets[relative][1:] if self.drop_feature else self.assets[relative]
        geoms = np.array([shapely.geometry.shape(f["geometry"]) for f in features], dtype=object)
        areas = geodesic_area_km2(geoms) * self.scale_area
        areas[0] *= self.scale_first_ward
        return WardAssetSummary(
            count=len(features),
            area_km2={
                f["properties"]["ward_id"]: float(a) for f, a in zip(features, areas, strict=True)
            },
            public=self.public,
        )

    # --- buildings
    def start_building_export(self, batch: Batch) -> str:
        self.batches.append(batch)
        areas = dict(ward_table().select("ward_id", "area_km2").iter_rows())
        rows: list[dict[str, Any]] = []
        for ward_id in batch.ward_ids:
            empty = ward_id == EMPTY_WARD
            rows.append(
                {
                    "ward_id": ward_id,
                    "building_count": 0.0 if empty else 1500.25,
                    "built_area_m2": 0.0 if empty else 200_000.0,
                    "building_volume_m3": 0.0 if empty else 1_200_000.0,
                    # Less than unmasked volume, so the mean height tells the two apart.
                    "building_volume_built_m3": 0.0 if empty else 1_000_000.0,
                    "presence_area_m2": 0.0 if empty else 260_000.0,
                    "valid_area_m2": areas[ward_id] * 1e6,
                    "height_p90_m": None if empty else 9.5,
                }
            )
        return self._start(batch.description, batch.output, rows)

    # --- crosswalk atoms
    def start_atom_count(self, chunk: Any, params: Any) -> str:
        self.atom_params = params
        rows = []
        for f in chunk.features:
            geom = shapely.geometry.shape(f["geometry"])
            area = float(geodesic_area_km2(np.array([geom], dtype=object))[0]) * 1e6
            empty = f["properties"]["atom_id"] in self.empty_atoms
            rows.append(
                {
                    "atom_id": f["properties"]["atom_id"],
                    "building_count": None if empty else 2.5,
                    "valid_area_m2": None if empty else area * self.coverage,
                }
            )
        return self._start(chunk.description, chunk.output, rows)

    def read_table(self, relative: str) -> list[dict[str, object]]:
        return [dict(r) for r in self.assets[relative]]


def readings_doc(path: Path, *read_on: date) -> Path:
    """A minimal ee-setup.md whose T0.9 table holds a reading on each date given."""
    rows = [f"| {d:%B %Y} | 1.00 | 2.00 (7,200 of 540,000) | {d.day} {d:%b %Y} |" for d in read_on]
    lines = [
        "Monthly readings (task T0.9, Ubayd, on the first of each month):",
        "",
        "| Month | Log, batch (h) | Google's count, all use (h) | Read on |",
        "|---|---|---|---|",
        *rows,
        "",
        "Text after the table.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def meter_read_this_month(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> Path:
    """Point the C8 reading check at a doc read today, so tests do not depend on the real doc.

    Tests of the check itself pass their own `readings_doc`.
    """
    doc = readings_doc(
        tmp_path_factory.mktemp("doc") / "ee-setup.md",
        datetime.now(UTC).date(),
        date(2026, 11, 16),
    )
    monkeypatch.setattr(budget, "EE_SETUP_DOC", doc)
    return doc


@pytest.fixture
def wards() -> pl.DataFrame:
    return ward_table()


@pytest.fixture
def fake() -> FakeEe:
    return FakeEe()
