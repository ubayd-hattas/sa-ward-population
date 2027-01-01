"""Figure B on invented wards: which fold predicts a ward, the marks, and the public columns."""

from pathlib import Path
from typing import Any

import polars as pl
import pytest
import shapely

from wardpop.ee.budget import BudgetError
from wardpop.newwards import features
from wardpop.newwards.evaluate import Marks
from wardpop.newwards.features import WardChunk2026, ward_folds
from wardpop.newwards.model import judge_municipal, judge_reproduction, model_table
from wardpop.newwards.release import ReleaseError, ward_file

MATCHES = pl.DataFrame({"ward_id_2020": ["10101001"], "ward_id_2026": ["10101001"]})
PUBLISHED = pl.DataFrame(
    {"ward_id": ["10101001"], "estimate": [500], "interval_low": [400], "interval_high": [650]}
)


def folds() -> pl.DataFrame:
    weights = pl.DataFrame(
        {
            "ward_id_2020": ["10101001", "10101002", "10101003", "10101003", "10201001"],
            "ward_id_2026": ["10101001", "10101002", "10101002", "10101003", "10101003"],
        }
    )
    stored = pl.DataFrame(
        {"ward_id": ["10101001", "10101002", "10101003", "10201001"], "fold": [0, 0, 0, 1]}
    )
    return ward_folds(weights, MATCHES, stored)


def test_a_ward_fed_by_two_folds_has_no_fold() -> None:
    assert folds().rows() == [("10101002", 0), ("10101003", None)]


def test_every_ward_gets_an_estimate_or_a_reason() -> None:
    predicted = pl.DataFrame(
        {"ward_id": ["10101002"], "predicted": [99.6], "low": [80.9], "high": [120.1]}
    )
    table = model_table(predicted, folds(), MATCHES, PUBLISHED).sort("ward_id")
    assert table["model_estimate"].to_list() == [500, 100, None]
    assert table["model_note"].to_list() == [None, None, "spans_folds"]
    with pytest.raises(ValueError, match="one fold"):
        model_table(predicted.head(0), folds(), MATCHES, PUBLISHED)

    figures = table.select(
        "ward_id",
        pl.lit(2026, dtype=pl.Int16).alias("boundary_year"),
        pl.lit("WC011").alias("muni_code"),
        pl.lit("Invented").alias("municipality_name"),
        pl.lit("WC").alias("province"),
        pl.lit(10.0).alias("carried"),
        pl.lit(None, dtype=pl.Float64).alias("carried_low"),
        pl.lit(None, dtype=pl.Float64).alias("carried_high"),
        pl.lit("unchanged").alias("basis"),
        pl.lit(False).alias("very_uncertain"),
    )
    public = ward_file(figures, table)
    assert public["model_estimate"].to_list() == [500, 100, None]
    assert ward_file(figures)["model_note"].to_list() == ["not_run"] * 3
    with pytest.raises(ReleaseError, match="every ward once"):
        ward_file(figures, table.head(2))
    with pytest.raises(ReleaseError, match="model rules"):
        ward_file(figures, table.with_columns(pl.lit("spans_folds").alias("model_note")))


@pytest.mark.parametrize(("stored", "high", "ok"), [(100.0, 120, True), (100.1, 120, False),
                                                    (100.0, 125, False)])  # fmt: skip
def test_n7_needs_the_stored_estimates_and_published_ends(
    stored: float, high: int, ok: bool
) -> None:
    redone = pl.DataFrame({"ward_id": ["a"], "predicted": [100.0], "low": [80.0], "high": [120.0]})
    marks = Marks()
    judge_reproduction(
        marks,
        redone,
        pl.DataFrame({"ward_id": ["a"], "predicted": [stored]}),
        pl.DataFrame({"ward_id": ["a"], "interval_low": [80], "interval_high": [high]}),
    )
    assert marks.passed == {"N7": ok}


def test_n8_leaves_out_blank_and_transferring_municipalities() -> None:
    new = pl.DataFrame({"muni_code": ["A", "A", "B", "C"], "estimate": [60, 42, None, 900]})
    old = pl.DataFrame({"muni_code": ["A", "B", "C"], "estimate": [100, 50, 100]})
    marks = Marks()
    used = judge_municipal(marks, new, old, {"C"})
    assert used["muni_code"].to_list() == ["A"]
    assert used["gap"].to_list() == pytest.approx([0.02])
    assert marks.passed == {"N8": True}
    judge_municipal(marks, new, old, set())
    assert marks.passed == {"N8": False}


def test_2026_wards_go_to_their_own_folder() -> None:
    chunk = WardChunk2026("WC", 0, ("10101001",), [], 0, "abcd")
    assert chunk.asset.endswith("/wards_2026/WC_00_abcd")
    assert "2020" not in chunk.description


class NothingExists:
    """An Earth Engine client with no stored outputs. Starting anything is an error."""

    def asset_exists(self, relative: str) -> bool:
        return False

    def start_group_export(self, batch: object) -> str:
        raise AssertionError("a task was started")

    start_building_export = start_group_export


def test_nothing_starts_when_the_whole_job_does_not_fit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wards = pl.DataFrame(
        {
            "ward_id": ["10101001"],
            "province": ["WC"],
            "district_code": ["DC1"],
            "area_km2": [400_000.0],
            "geometry": [shapely.to_wkb(shapely.box(18.4, -33.9, 18.5, -33.8))],
        }
    )
    asked: list[float] = []

    def refuse(_: Path, hours: float) -> float:
        asked.append(hours)
        raise BudgetError("over")

    monkeypatch.setattr(features, "check_budget", refuse)
    client: Any = NothingExists()
    with pytest.raises(BudgetError):
        features.extract(client, wards, wards, tmp_path, tmp_path / "log.csv", echo=lambda _: None)
    # 103.1 h over 1,091,351 km2 in December, scaled to 400,000 km2.
    assert asked == [pytest.approx(37.8, abs=0.1)]


def box_ward(ward: str, district: str, west: float) -> dict[str, object]:
    return {
        "ward_id": ward,
        "province": "WC",
        "district_code": district,
        "area_km2": 100.0,
        "geometry": shapely.to_wkb(shapely.box(west, -33.9, west + 0.1, -33.8)),
    }


def test_a_ward_that_leaves_the_list_changes_only_its_own_district() -> None:
    everyone = pl.DataFrame(
        [
            box_ward("10101001", "DC1", 18.4),
            box_ward("10101002", "DC1", 18.5),
            box_ward("10201001", "DC2", 18.6),
        ]
    )
    chunks = {"WC": features.chunk_province(everyone, "WC")}
    client: Any = NothingExists()

    def outputs(wards: pl.DataFrame) -> dict[str, set[str]]:
        jobs = features.plan(client, wards, chunks)
        names = [s.output for job in jobs.values() for s, _ in job.tasks]
        return {d: {n for n in names if d in n} for d in ("DC1", "DC2")}

    before = outputs(everyone)
    after = outputs(everyone.filter(pl.col("ward_id") != "10101002"))
    assert before["DC2"] and before["DC2"] == after["DC2"]
    assert before["DC1"].isdisjoint(after["DC1"])


def test_v3_polygons_run_last() -> None:
    wards = pl.DataFrame([box_ward("10101001", "DC1", 18.4)])
    chunks = {"WC": features.chunk_province(wards, "WC")}
    client: Any = NothingExists()
    assert list(features.plan(client, wards, chunks))[-1] == "v3_sizes"


def test_another_ward_list_is_refused_unless_it_is_meant(tmp_path: Path) -> None:
    wards = pl.DataFrame([box_ward("10101001", "DC1", 18.4), box_ward("10101002", "DC1", 18.5)])
    features._hold_selection(wards, tmp_path, allow_new=False)
    features._hold_selection(wards.reverse(), tmp_path, allow_new=False)
    with pytest.raises(ValueError, match="allow-new-list"):
        features._hold_selection(wards.head(1), tmp_path, allow_new=False)
    features._hold_selection(wards.head(1), tmp_path, allow_new=True)
