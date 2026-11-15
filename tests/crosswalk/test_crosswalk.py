"""Crosswalk logic on small invented wards.

Old wards A (west) and B (east) cover a 2 by 1 box. New wards: C equals A exactly; D and E split
B north and south. A third vintage cuts everything along x = 0.5. Codes are invented.
"""

import numpy as np
import polars as pl
import pytest
import shapely

from wardpop.crosswalk.evaluate import format_report, run_test
from wardpop.crosswalk.pieces import Vintage, build_atoms, overlay, polygonal, unchanged_matches
from wardpop.crosswalk.stage import NEGATIVE_GROWTH_FLAG
from wardpop.crosswalk.weights import CrosswalkError, carry, pair_weights

# Lon/lat boxes near Cape Town, small enough to be ordinary wards.
X0, Y0, S = 18.40, -33.95, 0.01


def box(x0: float, y0: float, x1: float, y1: float) -> shapely.Geometry:
    return shapely.box(X0 + x0 * S, Y0 + y0 * S, X0 + x1 * S, Y0 + y1 * S)


def vintage(year: int, wards: dict[str, shapely.Geometry]) -> Vintage:
    ids = sorted(wards)
    return Vintage(year, np.array(ids, dtype=str), np.array([wards[i] for i in ids], dtype=object))


V2011 = vintage(2011, {"10101001": box(0, 0, 1, 1), "10101002": box(1, 0, 2, 1)})
V2016 = vintage(
    2016,
    {"19100001": box(0, 0, 1, 1), "19100002": box(1, 0.5, 2, 1), "19100003": box(1, 0, 2, 0.5)},
)
V2020 = vintage(2020, {"19100001": box(0, 0, 0.5, 1), "19100004": box(0.5, 0, 2, 1)})


def test_unchanged_needs_near_identical_geometry() -> None:
    m = unchanged_matches(V2011, V2016)
    assert m.select("ward_id_2011", "ward_id_2016").rows() == [("10101001", "19100001")]
    nudged = vintage(2016, {"19100001": box(0, 0, 1.005, 1), "19100002": box(1.005, 0, 2, 1)})
    # A 4.6 m by 1.1 km strip, about 5,100 m2 of difference: still under 1 ha.
    assert unchanged_matches(V2011, nudged).height == 2
    moved = vintage(2016, {"19100001": box(0, 0, 1.5, 1), "19100002": box(1.5, 0, 2, 1)})
    assert unchanged_matches(V2011, moved).height == 0


def test_atoms_tile_the_area_once() -> None:
    atoms = build_atoms(V2011, V2016, V2020)
    total = float(atoms["area_m2"].sum())
    from wardpop.crosswalk.pieces import area_m2

    assert total == pytest.approx(float(area_m2(V2011.geoms).sum()), rel=1e-9)
    assert atoms["atom_id"].n_unique() == atoms.height
    assert atoms.height == 4  # A split at x = 0.5 into two; B split into its north and south
    assert set(atoms["ward_id_2020"]) == {"19100001", "19100004"}


def test_cuts_keep_polygons_only() -> None:
    a = np.array([box(0, 0, 1, 1)], dtype=object)
    b = np.array([box(1, 0, 2, 1)], dtype=object)  # touches along a line only
    _, _, cut = overlay(a, b)
    assert len(cut) == 0
    collection = shapely.GeometryCollection([box(0, 0, 1, 1), shapely.LineString([(0, 0), (1, 1)])])
    assert isinstance(polygonal(collection), shapely.Polygon)


def counts_for(atoms: pl.DataFrame, by_ward_2016: dict[str, float]) -> pl.DataFrame:
    """Give each atom its 2016 ward's count split by area share."""
    share = atoms.with_columns(
        (pl.col("area_m2") / pl.col("area_m2").sum().over("ward_id_2016")).alias("s")
    )
    return share.select(
        "atom_id",
        (pl.col("s") * pl.col("ward_id_2016").replace_strict(by_ward_2016)).alias("building_count"),
    )


def test_changed_ward_splits_by_buildings_and_unchanged_moves_whole() -> None:
    atoms = build_atoms(V2011, V2016, V2020)
    counts = counts_for(atoms, {"19100001": 50.0, "19100002": 30.0, "19100003": 10.0})
    w = pair_weights(atoms, counts, unchanged_matches(V2011, V2016), 2011, 2016)
    rows = {(o, n): (wt, b) for o, n, wt, b, *_ in w.rows()}
    assert rows[("10101001", "19100001")] == (1.0, "unchanged")
    assert rows[("10101002", "19100002")][0] == pytest.approx(0.75)
    assert rows[("10101002", "19100003")][0] == pytest.approx(0.25)
    assert w.group_by("ward_id_2011").agg(pl.col("weight").sum())["weight"].to_list() == [
        pytest.approx(1.0),
        pytest.approx(1.0),
    ]


def test_ward_without_buildings_falls_back_to_area() -> None:
    atoms = build_atoms(V2011, V2016, V2020)
    counts = counts_for(atoms, {"19100001": 50.0, "19100002": 0.0, "19100003": 0.0})
    w = pair_weights(atoms, counts, unchanged_matches(V2011, V2016), 2011, 2016)
    b = w.filter(pl.col("ward_id_2011") == "10101002")
    assert set(b["basis"]) == {"area"}
    # North and south halves differ slightly in area (latitude), hence the tolerance.
    assert b["weight"].to_list() == [pytest.approx(0.5, rel=1e-3), pytest.approx(0.5, rel=1e-3)]


def test_missing_count_for_a_changed_ward_stops() -> None:
    atoms = build_atoms(V2011, V2016, V2020)
    counts = counts_for(atoms, {"19100001": 1.0, "19100002": 1.0, "19100003": 1.0}).head(1)
    with pytest.raises(CrosswalkError, match="have no count"):
        pair_weights(atoms, counts, unchanged_matches(V2011, V2016), 2011, 2016)


def test_carry_conserves_totals_and_refuses_unknown_wards() -> None:
    atoms = build_atoms(V2011, V2016, V2020)
    counts = counts_for(atoms, {"19100001": 50.0, "19100002": 30.0, "19100003": 10.0})
    w = pair_weights(atoms, counts, unchanged_matches(V2011, V2016), 2011, 2016)
    values = pl.DataFrame({"ward_id": ["10101001", "10101002"], "persons_2011": [100.0, 40.0]})
    moved = carry(values, w, 2011, 2016, ["persons_2011"])
    assert moved["persons_2011"].sum() == pytest.approx(140.0)
    assert moved.filter(pl.col("ward_id") == "19100002")["persons_2011"].item() == pytest.approx(30)
    with pytest.raises(CrosswalkError, match="no weights"):
        carry(
            pl.DataFrame({"ward_id": ["10101009"], "persons_2011": [1.0]}),
            w,
            2011,
            2016,
            ["persons_2011"],
        )


def run_small_test(stats: dict[str, float]) -> str:
    atoms = build_atoms(V2011, V2016, V2020)
    counts = counts_for(atoms, {"19100001": 50.0, "19100002": 30.0, "19100003": 10.0})
    w = pair_weights(atoms, counts, unchanged_matches(V2011, V2016), 2011, 2016)
    ids = ["19100001", "19100002", "19100003"]
    result = run_test(
        pl.DataFrame({"ward_id": ["10101001", "10101002"], "persons_2011": [100.0, 40.0]}),
        pl.DataFrame({"ward_id": ["10101001", "10101002"], "dwellings_2011": [30.0, 12.0]}),
        pl.DataFrame(
            {
                "ward_id": ids,
                "persons_2011": [stats[i] for i in ids],
                "household_heads_2011": [stats[i] * 0.3 for i in ids],
            }
        ),
        w,
        pl.DataFrame({"ward_id": ids, "muni_code": ["CPT"] * 3}),
        {"19100001"},
    )
    return format_report(result)


def test_test_passes_when_carried_values_match() -> None:
    report = run_small_test({"19100001": 100.0, "19100002": 30.0, "19100003": 10.0})
    assert "Crosswalk (items 1 to 3): PASS" in report


def test_test_fails_on_ward_errors_even_with_totals_right() -> None:
    # Same totals, but Stats SA puts 20 and 20 where the buildings say 30 and 10.
    report = run_small_test({"19100001": 100.0, "19100002": 20.0, "19100003": 20.0})
    assert "1. National total" in report and "-> PASS" in report.splitlines()[0]
    assert "Crosswalk (items 1 to 3): FAIL" in report


def test_negative_growth_flag_is_named_reporting_only() -> None:
    # The flag is computed from the 2022 target; the prefix lets the features stage drop it.
    assert NEGATIVE_GROWTH_FLAG.startswith("reporting_only_")


def test_mislabelled_atom_is_found() -> None:
    from wardpop.crosswalk.pieces import mislabelled_atoms

    atoms = build_atoms(V2011, V2016, V2020)
    vintages = {2011: V2011, 2016: V2016, 2020: V2020}
    assert mislabelled_atoms(atoms, vintages).height == 0
    # Relabel one atom with a 2016 ward it does not touch, as the faulty intersection did.
    target = atoms.filter(pl.col("ward_id_2016") == "19100001")["atom_id"][0]
    wrong = atoms.with_columns(
        pl.when(pl.col("atom_id") == target)
        .then(pl.lit("19100002"))
        .otherwise(pl.col("ward_id_2016"))
        .alias("ward_id_2016")
    )
    assert mislabelled_atoms(wrong, vintages)["atom_id"].to_list() == [target]


def test_stage_cut_build_and_history(tmp_path: object, monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    import wardpop.crosswalk.stage as stage

    interim = Path(str(tmp_path))
    monkeypatch.setattr(
        stage, "load_vintage", lambda year: {2011: V2011, 2016: V2016, 2020: V2020}[year]
    )
    atoms = stage.cut(interim)
    assert (interim / stage.MISLABELLED).is_file()
    counts = counts_for(
        atoms.drop("geometry"), {"19100001": 50.0, "19100002": 30.0, "19100003": 10.0}
    ).join(atoms.select("atom_id", "area_m2"), on="atom_id")
    counts.with_columns(pl.col("area_m2").alias("valid_area_m2")).select(
        "atom_id", "building_count", "valid_area_m2", "area_m2"
    ).write_parquet(interim / stage.COUNTS)

    on_2011 = pl.DataFrame(
        {
            "ward_id": ["10101001", "10101002"],
            "persons_1996": [80.0, 30.0],
            "persons_2001": [90.0, 35.0],
            "persons_2011": [100.0, 40.0],
            "dwellings_1996": [20.0, 8.0],
            "dwellings_2001": [25.0, 10.0],
            "dwellings_2011": [30.0, 12.0],
        }
    )
    on_2016 = pl.DataFrame(
        {
            "ward_id": ["19100001", "19100002", "19100003"],
            "persons_2011": [100.0, 30.0, 10.0],
            "household_heads_2011": [30.0, 9.0, 3.0],
        }
    )
    munis = pl.DataFrame({"ward_id": on_2016["ward_id"], "muni_code": ["CPT"] * 3})
    built = stage.weights_and_test(interim, on_2016, on_2011, munis)
    assert built.test.persons_pass and built.test.households_pass
    population = pl.DataFrame({"ward_id": ["19100001", "19100004"], "population": [10.0, 500.0]})
    history = stage.history_table(built, population, on_2016, on_2011)
    assert history["ward_id"].to_list() == ["19100001", "19100004"]
    assert history["persons_2011"].sum() == pytest.approx(140.0)
    assert history["dwellings_2011"].sum() == pytest.approx(42.0)
    # 19100001 had about 50 people in 2011 (half of the old ward) and 10 in 2022.
    assert history.filter(pl.col("ward_id") == "19100001")[NEGATIVE_GROWTH_FLAG].item()
