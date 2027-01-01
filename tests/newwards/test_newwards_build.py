"""The whole build on two invented wards: figures are written only if every mark holds."""

from pathlib import Path

import pandera.polars as pa
import polars as pl
import pytest
from test_newwards import NEW, OLD, PEOPLE, counts

from wardpop.ingest.raw import IngestError
from wardpop.newwards import build as b
from wardpop.newwards import evaluate as ev
from wardpop.newwards import pieces as pc
from wardpop.newwards.boundaries import NAMES, unique_names
from wardpop.newwards.carry import municipal_transfers
from wardpop.newwards.ranges import fit


def fake_calibration(ok: bool) -> b.Calibration:
    fitted = pl.DataFrame(
        {"max_weight": [0.0] * 50 + [1.0] * 50, "density": [0.0] * 50 + [1e6] * 50}
    )
    tested = pl.DataFrame(
        {
            "carried": [6_000.0, 6_000.0],
            "province": ["NC", "NC"],
            "covered": [True, False],
            "side": ["inside", "official_below"],
        }
    )
    marks = ev.Marks()
    marks.add("N4", ok, "invented")
    ranges = fit([0.5] * 200, [0.1] * 200)
    return b.Calibration(marks, [], fitted, tested, ranges, ["NC"], True)


def wards(year: int) -> pl.DataFrame:
    ids = {2020: OLD, 2026: NEW}[year].ward_ids.tolist()
    return pl.DataFrame({"ward_id": ids}).with_columns(
        pl.lit(year, dtype=pl.Int16).alias("boundary_year"),
        pl.lit("WC011").alias("muni_code"),
        pl.lit("WC").alias("province"),
        pl.lit(2.0).alias("area_km2"),
    )


def setup(folder: Path, monkeypatch: pytest.MonkeyPatch) -> pl.DataFrame:
    """Write the build's inputs; returns the count table."""
    pieces, matches, _ = pc.cut_vintages(OLD, NEW)
    pieces.write_parquet(folder / pc.ATOMS)
    matches.write_parquet(folder / pc.UNCHANGED)
    areas = pieces.select("atom_id", pl.col("area_m2").alias("valid_area_m2"), "area_m2")
    counted = (
        counts(pieces, {"10101002": 30.0, "10101003": 10.0})
        .join(areas, on="atom_id")
        .with_columns(pl.lit(2022, dtype=pl.Int16).alias("layer_year"))
    )
    counted.write_parquet(folder / pc.COUNTS)
    PEOPLE.write_parquet(folder / "ward_population_2022.parquet")
    names = pl.DataFrame({"muni_code": ["WC011"], "municipality_name": ["Invented"]})
    names.write_parquet(folder / NAMES)
    monkeypatch.setattr(b, "read_wards", wards)
    return counted


def test_a_failed_mark_withdraws_the_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup(tmp_path, monkeypatch)
    release = tmp_path / "release"

    monkeypatch.setattr(b, "calibrate", lambda _: fake_calibration(True))
    built = b.build(tmp_path)
    assert built.marks.passed == {"N4": True, "N1": True, "N2": True, "N3": True, "N6": True}
    rows = {r["ward_id"]: r for r in built.figures.iter_rows(named=True)}
    assert [rows[w]["basis"] for w in sorted(rows)] == ["unchanged", "split", "split"]
    assert rows["10101001"]["carried_low"] is None
    assert rows["10101002"]["carried_low"] < 750 < rows["10101002"]["carried_high"]
    assert built.weak == {"NC": 0.5}
    folder = b.write(built, tmp_path, release)
    assert folder is not None
    assert len(list(folder.iterdir())) == 4
    b.log_run("build", built.marks, tmp_path)

    monkeypatch.setattr(b, "calibrate", lambda _: fake_calibration(False))
    failed = b.build(tmp_path)
    assert b.write(failed, tmp_path, release) is None
    b.log_run("build", failed.marks, tmp_path)
    assert list(folder.iterdir()) == []
    assert not (tmp_path / b.FIGURES).exists()
    assert (tmp_path / b.REPORT).is_file()
    assert len((tmp_path / b.RUNS).read_text(encoding="utf-8").splitlines()) == 2


def test_counts_must_belong_to_the_pieces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    good = setup(tmp_path, monkeypatch)
    pieces = pl.read_parquet(tmp_path / pc.ATOMS)
    assert pc.check_counts(pieces, good).height == good.height
    with pytest.raises(pc.CountsError):
        pc.check_counts(pieces, good.head(1))
    with pytest.raises(pc.CountsError):
        pc.check_counts(pieces, good.with_columns(pl.col("area_m2") * 1.01))
    with pytest.raises(pa.errors.SchemaError):
        pc.check_counts(pieces, good.with_columns(pl.lit(2016, dtype=pl.Int16).alias("layer_year")))


def test_a_municipality_has_one_name() -> None:
    names = pl.DataFrame({"muni_code": ["AA", "AA"], "municipality_name": ["One", " One"]})
    assert unique_names(names).rows() == [("AA", "One")]
    with pytest.raises(IngestError):
        unique_names(names.with_columns(pl.Series("municipality_name", ["One", "Two"])))


def test_a_missing_count_between_municipalities_is_an_error() -> None:
    pieces, _, _ = pc.cut_vintages(OLD, NEW)
    old_m = pl.DataFrame({"ward_id": ["10101001", "10101002"], "muni_code": ["AA", "AA"]})
    new_m = pl.DataFrame({"ward_id": NEW.ward_ids.tolist(), "muni_code": ["AA", "AA", "BB"]})
    partial = counts(pieces, {"10101002": 30.0, "10101003": 10.0}).head(0)
    with pytest.raises(ValueError, match="no building count"):
        municipal_transfers(pieces, partial, old_m, new_m, 2020, 2026)


def test_changed_wards_of_a_weak_province_are_marked() -> None:
    new = pl.DataFrame(
        {
            "province": ["NC", "NC", "WC"],
            "unchanged": [False, True, False],
            "has_range": [False, False, True],
            "outside": [False, False, False],
            "stake": [0.0, 0.0, 0.5],
            "carried": [10.0, 10.0, 10.0],
        }
    )
    out = ev.with_ranges(new, fit([0.5] * 200, [0.1] * 200), ["NC"])
    assert out["very_uncertain"].to_list() == [True, False, False]
