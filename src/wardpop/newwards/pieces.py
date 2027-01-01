"""Cut the 2020 wards against the 2026 wards into pieces that lie in one ward of each year."""

from pathlib import Path

import pandera.polars as pa
import polars as pl
import shapely

from wardpop import schemas
from wardpop.crosswalk.pieces import (
    Vintage,
    area_m2,
    load_vintage,
    mislabelled_atoms,
    overlay,
    unchanged_matches,
)
from wardpop.crosswalk.stage import unchanged_schema
from wardpop.ee.buildings import BuildingParams

OLD, NEW = 2020, 2026
ATOMS = "new_wards_pieces.parquet"
UNCHANGED = "new_wards_unchanged.parquet"
MISLABELLED = "new_wards_mislabelled.parquet"
COUNTS = "new_wards_counts_2022.parquet"
COUNT_PARAMS = BuildingParams(year=2022, scale_m=16.0)

ATOMS_SCHEMA = pa.DataFrameSchema(
    {
        "atom_id": pa.Column(pl.String, pa.Check.str_matches(r"^a\d+$"), unique=True),
        "ward_id_2020": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "ward_id_2026": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
        "needs_count": pa.Column(pl.Boolean),
    },
    strict=True,
    unique=["ward_id_2020", "ward_id_2026"],
    name="new_wards_pieces",
)


COUNTS_SCHEMA = pa.DataFrameSchema(
    {
        "atom_id": pa.Column(pl.String, pa.Check.str_matches(r"^a\d+$"), unique=True),
        "building_count": pa.Column(pl.Float64, pa.Check.ge(0)),
        "valid_area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
        "area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
        "layer_year": pa.Column(pl.Int16, pa.Check.isin([COUNT_PARAMS.year])),
    },
    strict=True,
    name="new_wards_counts_2022",
)


class CountsError(ValueError):
    """The count file does not belong to these pieces, or is incomplete."""


def check_counts(pieces: pl.DataFrame, counts: pl.DataFrame) -> pl.DataFrame:
    """The counts, if there is exactly one for every piece that needs one, with the same area.

    `atom_id` is only a row number, so the area is what ties a count to its piece: after a new
    cut the same id can name another piece.
    """
    checked: pl.DataFrame = COUNTS_SCHEMA.validate(counts)
    need = pieces.filter("needs_count").select("atom_id", pl.col("area_m2").alias("_piece_m2"))
    unmatched = set(need["atom_id"]) ^ set(checked["atom_id"])
    if unmatched:
        raise CountsError(f"{len(unmatched)} pieces without a count, or counts without a piece")
    joined = checked.join(need, on="atom_id", validate="1:1")
    moved = joined.filter((pl.col("area_m2") - pl.col("_piece_m2")).abs() > 1.0)
    if moved.height:
        raise CountsError(f"{moved.height} counts were made for other pieces: run the count again")
    return checked


def cut_vintages(old: Vintage, new: Vintage) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """(pieces, unchanged matches, mislabelled pieces). Mislabelled pieces are left out."""
    cuts = overlay(old.geoms, new.geoms)
    matches = unchanged_matches(old, new, cuts=cuts)
    io, inn, geoms = cuts
    o, n = f"ward_id_{old.year}", f"ward_id_{new.year}"
    pieces = (
        pl.DataFrame(
            {
                o: old.ward_ids[io],
                n: new.ward_ids[inn],
                "area_m2": area_m2(geoms),
                "geometry": pl.Series(list(shapely.to_wkb(geoms)), dtype=pl.Binary),
            }
        )
        .sort(o, n)
        .with_row_index("atom_id")
        .with_columns(
            pl.format("a{}", pl.col("atom_id")).alias("atom_id"),
            (~pl.col(o).is_in(matches[o].to_list())).alias("needs_count"),
        )
        .select("atom_id", o, n, "area_m2", "needs_count", "geometry")
    )
    dropped = mislabelled_atoms(pieces, {old.year: old, new.year: new})
    kept = pieces.filter(~pl.col("atom_id").is_in(dropped["atom_id"].to_list()))
    return kept, matches, dropped


def cut(interim: Path) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    pieces, matches, dropped = cut_vintages(load_vintage(OLD), load_vintage(NEW))
    ATOMS_SCHEMA.validate(pieces.drop("geometry"))
    unchanged_schema(OLD, NEW).validate(matches)
    pieces.write_parquet(interim / ATOMS)
    matches.write_parquet(interim / UNCHANGED)
    dropped.write_parquet(interim / MISLABELLED)
    return pieces, matches, dropped
