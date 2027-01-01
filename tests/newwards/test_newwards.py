"""The 2020 to 2026 carry on small invented wards. Codes are invented."""

import numpy as np
import polars as pl
import pytest
import shapely

from wardpop.crosswalk.pieces import Vintage, _threaded
from wardpop.newwards.carry import (
    carried,
    carry_figure,
    municipal_transfers,
    noise_pieces,
    split_weights,
    without_unchanged_slivers,
)
from wardpop.newwards.pieces import ATOMS_SCHEMA, cut_vintages

X0, Y0, S = 18.40, -33.95, 0.01  # one cell is about 1 km2


def box(x0: float, y0: float, x1: float, y1: float) -> shapely.Geometry:
    return shapely.box(X0 + x0 * S, Y0 + y0 * S, X0 + x1 * S, Y0 + y1 * S)


def vintage(year: int, wards: dict[str, shapely.Geometry]) -> Vintage:
    ids = sorted(wards)
    return Vintage(year, np.array(ids, dtype=str), np.array([wards[i] for i in ids], dtype=object))


OLD = vintage(2020, {"10101001": box(0, 0, 2, 2), "10101002": box(2, 0, 4, 2)})
# 001 is unchanged; 002 is split 1:1 by area between 002 and 003.
NEW = vintage(
    2026, {"10101001": box(0, 0, 2, 2), "10101002": box(2, 0, 3, 2), "10101003": box(3, 0, 4, 2)}
)
PEOPLE = pl.DataFrame({"ward_id": ["10101001", "10101002"], "population": [500.0, 1000.0]})


def counts(pieces: pl.DataFrame, by_new: dict[str, float]) -> pl.DataFrame:
    need = pieces.filter("needs_count")
    return need.select(
        "atom_id",
        pl.col("ward_id_2026")
        .replace_strict(by_new, return_dtype=pl.Float64)
        .alias("building_count"),
    )


def test_split_follows_buildings_and_keeps_the_total() -> None:
    pieces, matches, dropped = cut_vintages(OLD, NEW)
    ATOMS_SCHEMA.validate(pieces.drop("geometry"))
    assert dropped.height == 0
    assert matches["ward_id_2020"].to_list() == ["10101001"]
    assert not pieces.filter(pl.col("ward_id_2020") == "10101001")["needs_count"].any()
    weights = split_weights(
        pieces, counts(pieces, {"10101002": 30.0, "10101003": 10.0}), matches, 2020, 2026
    )
    out = carried(PEOPLE, weights, 2020, 2026)
    assert out["carried"].to_list() == pytest.approx([500, 750, 250])
    assert out["carried"].sum() == pytest.approx(PEOPLE["population"].sum())
    # 250 of the 750 and all of the 250 could have gone the other way.
    assert out["stake"].to_list() == pytest.approx([0.0, 1 / 3, 1.0])


@pytest.mark.parametrize(
    ("width", "buildings", "real"),
    [
        (0.05, 9.0, False),  # 46 m wide, 0.1 km2, too few buildings
        (0.05, 10.0, True),  # a small settlement changes municipality
        (0.015, 100.0, False),  # 14 m wide: a redrawn line, whatever it touches
        (1.0, 0.0, True),  # 2 km2 of empty land
    ],
)
def test_only_real_transfers_cross_a_municipal_line(
    width: float, buildings: float, real: bool
) -> None:
    new = vintage(2026, {"10101001": box(0, 0, 4 - width, 2), "10102001": box(4 - width, 0, 4, 2)})
    pieces, matches, _ = cut_vintages(OLD, new)
    old_m = pl.DataFrame({"ward_id": ["10101001", "10101002"], "muni_code": ["AA", "AA"]})
    new_m = pl.DataFrame({"ward_id": ["10101001", "10102001"], "muni_code": ["AA", "BB"]})
    count = counts(pieces, {"10101001": 90.0, "10102001": buildings})
    transfers = municipal_transfers(pieces, count, old_m, new_m, 2020, 2026)
    assert transfers.select("muni_old", "muni_new", "real").rows() == [("AA", "BB", real)]
    assert len(noise_pieces(transfers)) == (0 if real else 1)
    if real:
        figures, _, _ = carry_figure(pieces, count, matches, PEOPLE, old_m, new_m, 2020, 2026)
        assert figures["carried"].sum() == pytest.approx(1500)
        assert not figures["moved_whole"].any()


def test_threads_keep_the_order() -> None:
    left = np.array([box(0, 0, 1 + i / 100, 1) for i in range(300)], dtype=object)
    right = np.array([box(0.5, 0, 3, 1)] * 300, dtype=object)
    expected = shapely.intersection(left, right)
    assert shapely.equals_exact(_threaded(shapely.intersection, left, right), expected, 0).all()


def test_an_unchanged_ward_keeps_exactly_its_own_figure() -> None:
    # The line between 001 and 002 moved by about 5 m: 001 is unchanged and gets a sliver of 002.
    new = vintage(
        2026,
        {
            "10101001": box(0, 0, 2.004, 2),
            "10101002": box(2.004, 0, 3, 2),
            "10101003": box(3, 0, 4, 2),
        },
    )
    pieces, matches, _ = cut_vintages(OLD, new)
    assert matches["ward_id_2020"].to_list() == ["10101001"]
    count = counts(pieces, {"10101001": 5.0, "10101002": 30.0, "10101003": 10.0})
    assert count.height == 3
    munis = pl.DataFrame({"ward_id": list(new.ward_ids), "muni_code": ["AA"] * 3})
    figures, _, _ = carry_figure(pieces, count, matches, PEOPLE, munis, munis, 2020, 2026)
    assert figures.sort("ward_id")["carried"].to_list() == pytest.approx([500, 750, 250])
    with pytest.raises(ValueError, match="only in unchanged wards"):
        without_unchanged_slivers(
            pieces.filter(pl.col("ward_id_2026") == "10101001"), matches, 2020, 2026
        )
