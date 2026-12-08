"""Comparison products (T1.5): fake Earth Engine runs, the native-grid checks, the guards, and
the rule that these sums never reach a model (decision M5). `wardpop all` reads the cached
sums in its `train-b3` stage (P17) but never makes an Earth Engine call to produce them (P9)."""

import ast
import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from conftest import FakeEe, readings_doc
from test_guards import reduction_calls, unstated
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.ee import budget, gridded
from wardpop.ee.budget import BudgetError
from wardpop.ee.feature_groups import GROUPS, MODEL_FEATURES, all_features, table_features
from wardpop.ee.gridded import (
    GHS_POP,
    PRODUCTS,
    WORLDPOP,
    GriddedBatch,
    GriddedError,
    Product,
    assemble,
    extract_product,
)
from wardpop.ee.upload import chunk_province
from wardpop.models import b3

SRC = Path(__file__).resolve().parents[2] / "src" / "wardpop"
WC = ["10101001", "10101002", "19100001", "19100002"]
PEOPLE = {"19100001": 12_000.5, "19100002": 9_500.0, "10101001": 310.25, "10101002": 0.0}
# A shortened Mollweide WKT, the kind of text `projection.wkt()` returns for GHS-POP. The code
# never reads its content: it only names the grid by it and refuses rows that disagree.
MOLLWEIDE = (
    'PROJCS["World_Mollweide", GEOGCS["GCS_WGS_1984", DATUM["WGS_1984", '
    'SPHEROID["WGS_1984", 6378137.0, 298.257223563]]], PROJECTION["Mollweide"], '
    'PARAMETER["central_meridian", 0.0], UNIT["Meter", 1.0]]'
)
# WorldPop's key hash as main computed it when its nine provinces were exported (7 December).
WORLDPOP_KEY_HASH = "27bd1cf8"
OTHER_WKT = MOLLWEIDE.replace('central_meridian", 0.0', 'central_meridian", 20.0')


def quiet(_: str) -> None:
    pass


def nosleep(_: float) -> None:
    pass


class GriddedFake(FakeEe):
    """Rows as Earth Engine would return them for a read at `read_scale_m`.

    A read at k times the native scale takes each output pixel from a pyramid level that
    averages k x k cells, so a plain sum of counts comes out k**2 times too small, while the
    density band (people per m2 times pixel area) keeps the total.
    """

    def __init__(
        self,
        wards: pl.DataFrame,
        read_scale_m: float | None = None,
        reported_scale_m: float | None = None,
        read_crs: str = "EPSG:4326",
        crs_by_ward: dict[str, str] | None = None,
        people: dict[str, float] | None = None,
        coverage: float = 1.0,
        grid_images: int = 1,
        grid_scale_m: float | None = None,
        grid_crs: str | None = None,
        read_wkt: str | None = MOLLWEIDE,
        wkt_by_ward: dict[str, str | None] | None = None,
        grid_wkt: str | None = None,
        **kw: Any,
    ) -> None:
        super().__init__(**kw)
        self.grid_images = grid_images
        self.grid_scale_m = grid_scale_m
        self.grid_crs = grid_crs
        self.read_wkt = read_wkt
        self.wkt_by_ward = wkt_by_ward or {}
        self.grid_wkt = grid_wkt
        self.grid_calls = 0
        self.areas = dict(wards.select("ward_id", "area_km2").iter_rows())
        self.read_scale_m = read_scale_m
        self.reported_scale_m = reported_scale_m
        self.read_crs = read_crs
        self.crs_by_ward = crs_by_ward or {}
        self.people = PEOPLE if people is None else people
        self.cover = coverage
        self.gridded_batches: list[GriddedBatch] = []

    def gridded_grid(self, product: Product) -> dict[str, object]:
        """What `grid_info` reads: by default one image, in `read_crs` (or on `read_wkt` for a
        product read by WKT), at the native scale."""
        self.grid_calls += 1
        if self.grid_images != 1:
            return {"images": self.grid_images}
        scale = product.native_scale_m if self.grid_scale_m is None else self.grid_scale_m
        if product.grid_from == "wkt":
            wkt = self.read_wkt if self.grid_wkt is None else self.grid_wkt
            return {"images": 1, "wkt": wkt, "scale_m": scale}
        crs = self.read_crs if self.grid_crs is None else self.grid_crs
        return {"images": 1, "crs": crs, "scale_m": scale}

    def grid_fields(self, product: Product, ward_id: str) -> dict[str, object]:
        """The grid a row reports, under the same key `gridded.rows` gives it."""
        if product.grid_from == "wkt":
            return {"read_wkt": self.wkt_by_ward.get(ward_id, self.read_wkt)}
        return {"read_crs": self.crs_by_ward.get(ward_id, self.read_crs)}

    def start_gridded_export(self, batch: GriddedBatch) -> str:
        self.gridded_batches.append(batch)
        native = batch.product.native_scale_m
        scale = native if self.read_scale_m is None else self.read_scale_m
        shrink = (native / scale) ** 2  # pyramid mean: k x k cells become one
        reported = scale if self.reported_scale_m is None else self.reported_scale_m
        rows = [
            {
                "ward_id": w,
                "people": self.people[w] * shrink,
                "people_by_density": self.people[w],
                "valid_area_m2": self.areas[w] * 1e6 * self.cover,
                "read_scale_m": reported,
                **self.grid_fields(batch.product, w),
            }
            for w in batch.ward_ids
        ]
        return self._start(batch.description, batch.output, rows)


def run(
    fake: GriddedFake,
    wards: pl.DataFrame,
    out: Path,
    product: Product = WORLDPOP,
    districts: list[str] | None = None,
    log: Path | None = None,
) -> Path | None:
    return extract_product(
        fake,
        product,
        wards,
        "WC",
        chunk_province(wards, "WC"),
        out,
        out / "log.csv" if log is None else log,
        districts=districts,
        echo=quiet,
        sleep=nosleep,
    )


# --- fake runs


def test_worldpop_writes_one_checked_csv(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards)
    path = run(fake, wards, tmp_path)
    assert path == tmp_path / "worldpop_2022_WC.csv"
    table = pl.read_csv(path, schema_overrides={"ward_id": pl.String})
    assert table.columns == ["ward_id", "boundary_year", "worldpop_2022_people"]
    assert table["ward_id"].to_list() == WC
    assert table["boundary_year"].to_list() == [2020] * 4
    assert table["worldpop_2022_people"].to_list() == [PEOPLE[w] for w in WC]  # fractional kept
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert "never a model feature" in meta["purpose"]
    assert meta["read_crs"] == "EPSG:4326"
    assert meta["people_total"] == pytest.approx(sum(PEOPLE.values()))
    assert meta["product"]["asset"] == "WorldPop/GP/100m/R2025A/v1/pop"
    assert [b["district"] for b in meta["batches"]] == ["CPT", "DC1"]
    # Every batch is in the Western Cape only: the Eastern Cape ward is left alone.
    assert {w for b in fake.gridded_batches for w in b.ward_ids} == set(WC)


def test_baseline_b3_accepts_what_this_stage_writes(
    wards: pl.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path)
    out = tmp_path / "ee" / "comparison"
    people = {w: p + 1.0 for w, p in PEOPLE.items()}
    run(GriddedFake(wards, people=people), wards, out)
    read = b3.read_product(WORLDPOP, wards.filter(pl.col("province") == "WC"), out)
    assert dict(read.sums.iter_rows()) == people
    assert sorted(read.inputs) == [
        "ee/comparison/worldpop_2022_WC.csv",
        "ee/comparison/worldpop_2022_WC.meta.json",
    ]


def test_ghspop_is_read_on_the_wkt_grid_of_its_asset(
    wards: pl.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision C12: Mollweide has no EPSG code, so the rows name the grid by its WKT."""
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path)
    out = tmp_path / "ee" / "comparison"
    lines: list[str] = []
    fake = GriddedFake(wards, read_crs="")  # Earth Engine gives no CRS code for this grid
    path = extract_product(
        fake, GHS_POP, wards, "WC", chunk_province(wards, "WC"), out, tmp_path / "log.csv",
        echo=lines.append, sleep=nosleep,
    )  # fmt: skip
    assert path is not None
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["read_crs"] == gridded.wkt_name(MOLLWEIDE)
    assert meta["read_wkt"] == MOLLWEIDE
    assert meta["product"]["grid_from"] == "wkt"
    assert any(MOLLWEIDE in line for line in lines)  # the preflight shows the grid in full
    table = pl.read_csv(path, schema_overrides={"ward_id": pl.String})
    assert table.columns == ["ward_id", "boundary_year", "ghspop_2020_people"]
    # Baseline B3 accepts what this run writes.
    read = b3.read_product(GHS_POP, wards.filter(pl.col("province") == "WC"), out)
    assert read.read_crs == gridded.wkt_name(MOLLWEIDE)


def test_the_wkt_name_is_stable_and_tells_grids_apart() -> None:
    assert gridded.wkt_name(MOLLWEIDE) == gridded.wkt_name(f"  {MOLLWEIDE}\n")
    assert gridded.wkt_name(MOLLWEIDE) != gridded.wkt_name(OTHER_WKT)
    assert gridded.wkt_name(MOLLWEIDE).startswith("WKT sha256:")


class FakeProjection:
    """Records which projection facts a product asks Earth Engine for."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def crs(self) -> str:
        self.asked.append("crs")
        return "crs"

    def wkt(self) -> str:
        self.asked.append("wkt")
        return "wkt"

    def nominalScale(self) -> float:
        self.asked.append("nominalScale")
        return 1.0


def test_ghspop_asks_for_the_wkt_and_never_the_crs_code() -> None:
    projection = FakeProjection()
    assert set(gridded._grid_fields(GHS_POP, projection)) == {"wkt", "scale_m"}
    assert "crs" not in projection.asked


def test_worldpop_still_asks_for_its_crs_code() -> None:
    projection = FakeProjection()
    assert set(gridded._grid_fields(WORLDPOP, projection)) == {"crs", "scale_m"}
    assert projection.asked == ["crs", "nominalScale"]
    assert WORLDPOP.grid_from == "crs"


def test_worldpop_outputs_keep_their_names() -> None:
    """The nine WorldPop provinces are already exported: their asset names must not move."""
    assert WORLDPOP.version == "1"
    assert WORLDPOP.key_hash() == WORLDPOP_KEY_HASH


def test_a_worldpop_meta_written_before_c12_is_still_accepted(
    wards: pl.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The metas on disk name no `grid_from`: B3 must still take them."""
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path)
    out = tmp_path / "ee" / "comparison"
    path = run(GriddedFake(wards, people={w: p + 1.0 for w, p in PEOPLE.items()}), wards, out)
    assert path is not None
    meta_path = path.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    del meta["product"]["grid_from"]
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    read = b3.read_product(WORLDPOP, wards.filter(pl.col("province") == "WC"), out)
    assert read.read_crs == "EPSG:4326"


def test_pilot_checks_but_writes_nothing(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards)
    assert run(fake, wards, tmp_path, districts=["CPT"]) is None
    assert not list(tmp_path.glob("worldpop_*"))
    assert [b.district for b in fake.gridded_batches] == ["CPT"]


def test_a_rerun_starts_no_task(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards)
    run(fake, wards, tmp_path)
    started = len(fake.started)
    run(fake, wards, tmp_path)
    assert len(fake.started) == started


def test_the_two_products_never_share_an_output(wards: pl.DataFrame) -> None:
    chunks = chunk_province(wards, "WC")
    outputs = {
        b.output for p in PRODUCTS.values() for b in gridded.plan_product(p, wards, "WC", chunks)
    }
    assert len(outputs) == 4  # two products, two districts
    assert all(o.startswith(f"{config.EE_ASSET_FOLDER}/comparison/") for o in outputs)


def test_a_new_version_gets_a_new_output(wards: pl.DataFrame) -> None:
    chunks = chunk_province(wards, "WC")
    old = gridded.plan_product(WORLDPOP, wards, "WC", chunks)[0]
    new = gridded.plan_product(replace(WORLDPOP, version="2"), wards, "WC", chunks)[0]
    assert old.output != new.output


# --- the native grid: a sum of counts off the native grid is silently wrong


def test_a_read_at_twice_the_native_scale_is_refused(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards, read_scale_m=2 * WORLDPOP.native_scale_m)
    with pytest.raises(GriddedError, match=r"native scale is 92\.77 m"):
        run(fake, wards, tmp_path)
    assert not list(tmp_path.glob("worldpop_*"))


def test_a_pyramid_read_is_caught_by_the_totals_even_if_the_scale_looks_right(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    # The counts came from a level 2 x coarser, but the row claims the native scale.
    fake = GriddedFake(
        wards,
        read_scale_m=2 * WORLDPOP.native_scale_m,
        reported_scale_m=WORLDPOP.native_scale_m,
    )
    with pytest.raises(GriddedError, match="did not read the native grid"):
        run(fake, wards, tmp_path)


def test_a_finer_read_that_repeats_cells_is_caught(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(
        wards, read_scale_m=WORLDPOP.native_scale_m / 2, reported_scale_m=WORLDPOP.native_scale_m
    )
    with pytest.raises(GriddedError, match="did not read the native grid"):
        run(fake, wards, tmp_path)


def test_scale_within_one_percent_is_accepted(wards: pl.DataFrame, tmp_path: Path) -> None:
    # Earth Engine reports the 3 arc-second grid as about 92.77 m; small rounding is fine.
    fake = GriddedFake(wards, reported_scale_m=92.766)
    assert run(fake, wards, tmp_path) is not None


def test_worldpop_in_another_crs_is_refused(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards, read_crs="EPSG:32734")
    with pytest.raises(GriddedError, match="native CRS is EPSG:4326"):
        run(fake, wards, tmp_path)
    assert fake.started == []  # caught by the preflight


def test_rows_in_another_crs_than_the_preflight_are_refused(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    fake = GriddedFake(wards, grid_crs="EPSG:4326", read_crs="EPSG:32734")
    with pytest.raises(GriddedError, match="native CRS is EPSG:4326"):
        run(fake, wards, tmp_path)


# --- the preflight: checked before any export starts


@pytest.mark.parametrize("images", [0, 2])
def test_a_selection_of_not_exactly_one_image_starts_no_task(
    wards: pl.DataFrame, tmp_path: Path, images: int
) -> None:
    fake = GriddedFake(wards, grid_images=images)
    with pytest.raises(GriddedError, match=f"matches {images} images"):
        run(fake, wards, tmp_path)
    assert fake.started == []
    assert fake.folders == set()


def test_a_preflight_off_the_native_scale_starts_no_task(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    fake = GriddedFake(wards, grid_scale_m=2 * WORLDPOP.native_scale_m)
    with pytest.raises(GriddedError, match=r"native scale is 92\.77 m"):
        run(fake, wards, tmp_path)
    assert fake.started == []


@pytest.mark.parametrize("wkt", [None, "", "  "])
def test_a_ghspop_preflight_with_no_wkt_starts_no_task(
    wards: pl.DataFrame, tmp_path: Path, wkt: str | None
) -> None:
    # A CRS code alone does not stand in for the WKT: the grid is unknown.
    fake = GriddedFake(wards, read_crs="ESRI:54009")
    fake.gridded_grid = lambda product: {  # type: ignore[method-assign]
        "images": 1,
        "crs": "ESRI:54009",
        "wkt": wkt,
        "scale_m": 100.0,
    }
    with pytest.raises(GriddedError, match="reports no WKT projection"):
        run(fake, wards, tmp_path, product=GHS_POP)
    assert fake.started == []


def test_a_worldpop_preflight_with_no_crs_starts_no_task(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    fake = GriddedFake(wards)
    fake.gridded_grid = lambda product: {"images": 1, "scale_m": 92.77}  # type: ignore[method-assign]
    with pytest.raises(GriddedError, match="reports no CRS"):
        run(fake, wards, tmp_path)
    assert fake.started == []


def test_a_ghspop_preflight_off_the_native_scale_starts_no_task(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    fake = GriddedFake(wards, grid_scale_m=1000.0)
    with pytest.raises(GriddedError, match="native scale is 100 m"):
        run(fake, wards, tmp_path, product=GHS_POP)
    assert fake.started == []


def test_a_ghspop_row_with_no_wkt_is_refused(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards, wkt_by_ward={"19100002": None})
    with pytest.raises(GriddedError, match="reports no WKT projection"):
        run(fake, wards, tmp_path, product=GHS_POP)
    assert not list(tmp_path.glob("ghspop_*"))


def test_ghspop_rows_on_two_grids_are_refused(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards, wkt_by_ward={"19100001": OTHER_WKT})
    with pytest.raises(GriddedError, match="several WKT projection"):
        run(fake, wards, tmp_path, product=GHS_POP)
    assert not list(tmp_path.glob("ghspop_*"))


def test_ghspop_rows_on_another_grid_than_the_preflight_are_refused(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    fake = GriddedFake(wards, grid_wkt=OTHER_WKT)
    with pytest.raises(GriddedError, match="the preflight found"):
        run(fake, wards, tmp_path, product=GHS_POP)
    assert not list(tmp_path.glob("ghspop_*"))


def test_a_ghspop_pilot_checks_the_grid_too(wards: pl.DataFrame, tmp_path: Path) -> None:
    ok = GriddedFake(wards)
    assert run(ok, wards, tmp_path, product=GHS_POP, districts=["CPT"]) is None
    mixed = GriddedFake(wards, wkt_by_ward={"19100001": OTHER_WKT})
    with pytest.raises(GriddedError, match="several WKT projection"):
        run(mixed, wards, tmp_path, product=GHS_POP, districts=["CPT"])


def test_the_preflight_runs_after_the_guard(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards)
    log = tmp_path / "log.csv"
    now = datetime.now(UTC).isoformat(timespec="seconds")
    log.write_text(
        f"time_utc,description,output,state,eecu_seconds\n{now},spent,spent,COMPLETED,"
        f"{110 * 3600}\n",
        encoding="utf-8",
    )
    with pytest.raises(BudgetError):
        run(fake, wards, tmp_path, log=log)
    assert fake.grid_calls == 0


def test_check_grid_with_no_rows_says_so() -> None:
    with pytest.raises(GriddedError, match="no rows to check"):
        gridded.check_grid(WORLDPOP, [])


def test_rows_in_two_crs_are_refused(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards, crs_by_ward={"19100001": "EPSG:32734"})
    with pytest.raises(GriddedError, match="several CRS"):
        run(fake, wards, tmp_path)


def test_ghspop_coverage_gap_is_refused(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards, coverage=0.5)
    with pytest.raises(GriddedError, match="coverage"):
        run(fake, wards, tmp_path, product=GHS_POP)


def test_worldpop_settlement_mask_is_not_a_coverage_gap(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    # WorldPop's country rasters are constrained to settlement areas: masked cells are expected.
    fake = GriddedFake(wards, coverage=0.1)
    assert run(fake, wards, tmp_path) is not None


# --- the output schema


def test_negative_people_fail_the_schema(wards: pl.DataFrame) -> None:
    rows: list[dict[str, object]] = [
        {
            "ward_id": w,
            "people": -1.0 if w == "19100001" else 5.0,
            "people_by_density": -1.0 if w == "19100001" else 5.0,
            "valid_area_m2": 1.0,
            "read_scale_m": 92.77,
            "read_crs": "EPSG:4326",
        }
        for w in WC
    ]
    with pytest.raises(GriddedError, match="schema"):
        assemble(WORLDPOP, rows, wards, "WC")


def test_missing_or_extra_wards_are_refused(wards: pl.DataFrame) -> None:
    row: dict[str, object] = {
        "people": 1.0,
        "people_by_density": 1.0,
        "valid_area_m2": 1.0,
        "read_scale_m": 92.77,
        "read_crs": "EPSG:4326",
    }
    with pytest.raises(GriddedError, match="ward codes differ"):
        assemble(WORLDPOP, [{"ward_id": w, **row} for w in WC[:3]], wards, "WC")


def test_an_empty_value_is_refused(wards: pl.DataFrame) -> None:
    rows: list[dict[str, object]] = [
        {
            "ward_id": w,
            "people": None if w == "19100002" else 1.0,
            "people_by_density": 1.0,
            "valid_area_m2": 1.0,
            "read_scale_m": 92.77,
            "read_crs": "EPSG:4326",
        }
        for w in WC
    ]
    with pytest.raises(GriddedError, match="empty values"):
        assemble(WORLDPOP, rows, wards, "WC")


def test_the_schema_is_strict_about_columns() -> None:
    schema = gridded.output_schema(WORLDPOP)
    assert list(schema.columns) == ["ward_id", "boundary_year", "worldpop_2022_people"]
    assert schema.strict is True


# --- the same guards as every extract (C2, C10)


def test_no_task_starts_without_this_months_reading(
    wards: pl.DataFrame, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = GriddedFake(wards)
    monkeypatch.setattr(budget, "EE_SETUP_DOC", readings_doc(tmp_path / "doc.md", date(2000, 1, 1)))
    with pytest.raises(BudgetError, match=r"no T0.9 reading"):
        run(fake, wards, tmp_path)
    assert fake.started == []
    assert fake.grid_calls == 0  # the reading gate comes before any Earth Engine read


def test_no_task_starts_past_the_110_hour_guard(wards: pl.DataFrame, tmp_path: Path) -> None:
    fake = GriddedFake(wards)
    log = tmp_path / "log.csv"
    now = datetime.now(UTC).isoformat(timespec="seconds")
    log.write_text(
        f"time_utc,description,output,state,eecu_seconds\n{now},spent,spent,COMPLETED,"
        f"{110 * 3600}\n",
        encoding="utf-8",
    )
    with pytest.raises(BudgetError, match="110 h guard"):
        run(fake, wards, tmp_path, log=log)
    assert fake.started == []


def test_the_reduction_states_scale_and_crs() -> None:
    calls = [c for c in reduction_calls() if c[0] == "gridded.py"]
    assert [c[2] for c in calls] == ["reduceRegions"]
    assert {"scale", "crs"} <= calls[0][3]
    assert unstated() == []


# --- comparisons only: never a feature (M5); `wardpop all` reads the cached sums in
# `train-b3` (P17) but makes no Earth Engine call (P9)


def test_product_columns_are_not_registered_features() -> None:
    registered = set(all_features()) | {f.name for f in table_features()}
    for product in PRODUCTS.values():
        assert product.column not in registered
        assert product.column not in MODEL_FEATURES
        assert product.key not in GROUPS


def test_comparison_csvs_live_outside_what_the_features_stage_reads() -> None:
    from wardpop.features.build import sources

    assert gridded.COMPARISON_DIR != config.EE_DIR
    read = {s.csv.parent for s in sources("WC", config.EE_DIR).values()}
    assert gridded.COMPARISON_DIR not in read
    names = {s.csv.name for s in sources("WC", config.EE_DIR).values()}
    for product in PRODUCTS.values():
        assert gridded.output_paths(product, "WC", gridded.COMPARISON_DIR)[0].name not in names


def imports_of(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found |= {f"{node.module}.{a.name}" for a in node.names}
    return found


# Baseline B3 (task A4) reads the comparison CSVs as a prediction to score, never as a feature,
# and needs `COMPARISON_DIR`, `output_paths` and the product versions to refuse stale inputs.
# It is the only exemption, and it has a module of its own: `gbm.py` and `conformal.py` import
# `baselines.py`, so an exemption there would put the comparisons within reach of training.
MAY_IMPORT_COMPARISONS = frozenset({"models/b3.py"})


@pytest.mark.parametrize("package", ["features", "models", "export", "evaluate"])
def test_no_model_side_code_imports_the_comparison_module(package: str) -> None:
    folder = SRC / package
    if not folder.is_dir():
        pytest.skip(f"no {package} package yet")
    for path in folder.glob("*.py"):
        if f"{package}/{path.name}" in MAY_IMPORT_COMPARISONS:
            continue
        imported = imports_of(path)
        assert "wardpop.ee.gridded" not in imported, path.name
        assert "wardpop.ee" not in imported or "gridded" not in path.read_text(encoding="utf-8")


def test_the_exemption_is_only_the_b3_baseline() -> None:
    assert sorted(MAY_IMPORT_COMPARISONS) == ["models/b3.py"]
    assert "wardpop.ee.gridded" in imports_of(SRC / "models" / "b3.py")
    assert not (SRC / "features" / "build.py").read_text(encoding="utf-8").count("gridded")


def module_files(src: Path) -> dict[str, Path]:
    """Every module of the package in `src` (the `wardpop` folder), by dotted name."""
    found = {}
    for path in src.rglob("*.py"):
        parts = list(path.relative_to(src.parent).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        found[".".join(parts)] = path
    return found


def reached_from(
    start: str, modules: dict[str, Path], skip: frozenset[tuple[str, str]] = frozenset()
) -> set[str]:
    """Every package module `start` imports, directly or through others, at any depth.

    Imports inside functions count too. Importing a module also runs its parent packages.
    `skip` leaves out the named (importer, imported) steps.
    """
    seen: set[str] = set()
    queue = [start]
    while queue:
        name = queue.pop()
        if name in seen or name not in modules:
            continue
        seen.add(name)
        for imported in imports_of(modules[name]):
            parts = imported.split(".")
            names = (".".join(parts[: i + 1]) for i in range(len(parts)))
            queue.extend(n for n in names if (name, n) not in skip)
    return seen


COMPARISON_MODULES = {"wardpop.ee.gridded", "wardpop.models.b3"}
# One path to `gridded` is older than B3: the feature registry leads to the Earth Engine
# adapter, which imports `gridded` inside its two comparison export methods. That one step is
# left out of the walk, and the test below holds the adapter to the Earth Engine side.
ADAPTER_STEP = frozenset({("wardpop.ee.client", "wardpop.ee.gridded")})
TRAINING_SIDE = ("models", "features", "validation", "export", "evaluate")


def test_no_training_module_reaches_the_comparisons_even_indirectly() -> None:
    modules = module_files(SRC)
    checked = {
        name
        for name in modules
        if name.count(".") >= 1
        and name.split(".")[1] in TRAINING_SIDE
        and name != "wardpop.models.b3"
    }
    assert {f"wardpop.models.{m}" for m in ("baselines", "gbm", "conformal", "tuning")} <= checked
    for name in sorted(checked):
        assert "wardpop.models.b3" not in reached_from(name, modules), name
        reached = reached_from(name, modules, ADAPTER_STEP) & COMPARISON_MODULES
        assert not reached, (name, sorted(reached))
    # The walk does find them from the one module that may read them.
    assert reached_from("wardpop.models.b3", modules) >= COMPARISON_MODULES
    # The walk follows a second step: gbm reaches baselines' own imports.
    assert "wardpop.validation.metrics" in reached_from("wardpop.models.gbm", modules)


def test_the_adapter_uses_gridded_only_to_query_earth_engine() -> None:
    tree = ast.parse((SRC / "ee" / "client.py").read_text(encoding="utf-8"))
    used = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "gridded"
    }
    assert used == {"grid_info", "rows"}  # neither reads a local file
    assert "COMPARISON_DIR" not in (SRC / "ee" / "client.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "line",
    [
        "from wardpop.models import b3",
        "def f() -> None:\n    from wardpop.models.b3 import run_b3",
        "import wardpop.ee.gridded",
    ],
)
def test_the_walk_sees_an_indirect_import(tmp_path: Path, line: str) -> None:
    package = tmp_path / "wardpop"
    for relative, text in {
        "__init__.py": "",
        "models/__init__.py": "",
        "models/gbm.py": "from wardpop.models import helper\n",
        "models/helper.py": f"{line}\n",
        "models/b3.py": "from wardpop.ee import gridded\n",
        "ee/__init__.py": "",
        "ee/gridded.py": "",
    }.items():
        (package / relative).parent.mkdir(parents=True, exist_ok=True)
        (package / relative).write_text(text, encoding="utf-8")
    found = reached_from("wardpop.models.gbm", module_files(package), ADAPTER_STEP)
    assert found & COMPARISON_MODULES


def test_the_scanner_would_see_a_model_import(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text("from wardpop.ee import gridded\n", encoding="utf-8")
    assert "wardpop.ee.gridded" in imports_of(bad)


def test_wardpop_all_never_runs_a_comparison_extract() -> None:
    from wardpop.pipeline import default_stages

    stages = default_stages()
    ee_stage = next(s for s in stages if s.name == "ee")
    assert ee_stage.run is None
    for stage in stages:
        for path in (*stage.inputs, *stage.outputs):
            assert gridded.COMPARISON_DIR not in Path(path).parents, (stage.name, path)
    assert "wardpop.ee.gridded" not in imports_of(SRC / "pipeline.py")


def test_unknown_product_exits_before_earth_engine() -> None:
    result = CliRunner().invoke(app, ["ee", "gridded", "--product", "meta", "--province", "WC"])
    assert result.exit_code == 2
    assert "worldpop_2022" in result.output
