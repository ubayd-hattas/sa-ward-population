"""Figure A: Stats SA's 2022 ward figures split between the 2026 wards by building counts."""

import polars as pl
import shapely

from wardpop.crosswalk.pieces import Geoms, area_m2, projected
from wardpop.crosswalk.weights import pair_weights

MIN_WIDTH_M = 20.0  # narrower than this, a piece looks like a redrawn line
MIN_BUILDINGS = 10.0
MIN_TRANSFER_M2 = 1_000_000.0
WHOLE_STAKE = 0.001  # "almost all moved whole": share at stake, and its land version below
WHOLE_LAND_STAKE = 0.01


def width_m(geoms: Geoms) -> list[float]:
    """2 x area / perimeter in the equal-area projection: the width of a long thin strip."""
    perimeter = shapely.length(projected(geoms))
    return [
        float(2 * a / p) if p > 0 else 0.0 for a, p in zip(area_m2(geoms), perimeter, strict=True)
    ]


def municipal_transfers(
    pieces: pl.DataFrame,
    counts: pl.DataFrame,
    old_munis: pl.DataFrame,
    new_munis: pl.DataFrame,
    old: int,
    new: int,
) -> pl.DataFrame:
    """Pairs of municipalities that exchange land in changed wards, and whether that is real.

    `old_munis` and `new_munis` hold ward_id and muni_code of their own vintage. An old
    municipality's main partner is the new one it shares most land with; every other pair is
    judged by the rule in step 3 of the method note.
    """
    o, n = f"ward_id_{old}", f"ward_id_{new}"
    located = pieces.join(
        old_munis.select(pl.col("ward_id").alias(o), pl.col("muni_code").alias("muni_old")), on=o
    ).join(
        new_munis.select(pl.col("ward_id").alias(n), pl.col("muni_code").alias("muni_new")), on=n
    )
    if located.height != pieces.height:
        raise ValueError("a piece's ward has no municipality")
    main = (
        located.group_by("muni_old", "muni_new")
        .agg(pl.col("area_m2").sum())
        .sort(["muni_old", "area_m2", "muni_new"], descending=[False, True, False])
        .unique("muni_old", keep="first")
        .select("muni_old", pl.col("muni_new").alias("main"))
    )
    crossing = (
        located.join(main, on="muni_old")
        .filter(pl.col("needs_count") & (pl.col("muni_new") != pl.col("main")))
        .join(counts.select("atom_id", "building_count"), on="atom_id", how="left")
    )
    if crossing["building_count"].null_count():
        raise ValueError("a piece between municipalities has no building count")
    wide = pl.Series("wide", [w >= MIN_WIDTH_M for w in _widths(crossing)], dtype=pl.Boolean)
    return (
        crossing.with_columns(wide)
        .group_by("muni_old", "muni_new")
        .agg(
            pl.col("area_m2").sum(),
            pl.col("building_count").sum(),
            (
                (pl.col("wide") & (pl.col("building_count") >= MIN_BUILDINGS)).any()
                | (pl.col("area_m2").filter(pl.col("wide")).sum() >= MIN_TRANSFER_M2)
            ).alias("real"),
            pl.col("atom_id"),
        )
        .sort("muni_old", "muni_new")
    )


def _widths(pieces: pl.DataFrame) -> list[float]:
    if pieces.is_empty():
        return []
    return width_m(shapely.from_wkb(pieces["geometry"].to_numpy()))


def noise_pieces(transfers: pl.DataFrame) -> list[str]:
    ids = transfers.filter(~pl.col("real")).select(pl.col("atom_id").explode())
    return [str(i) for i in ids["atom_id"].drop_nulls()]


def without_unchanged_slivers(
    pieces: pl.DataFrame, matches: pl.DataFrame, old: int, new: int
) -> pl.DataFrame:
    """Pieces without the slivers that changed old wards push into an unchanged new ward.

    An unchanged new ward then holds its own old ward's figure and nothing else. Post hoc:
    step 2 of the method note, added after the range test.
    """
    o, n = f"ward_id_{old}", f"ward_id_{new}"
    own = pl.struct(o, n).is_in(matches.select(pl.struct(o, n)).to_series().implode())
    kept = pieces.filter(~pl.col(n).is_in(matches[n].to_list()) | own)
    lost = set(pieces[o]) - set(kept[o])
    if lost:
        raise ValueError(f"{len(lost)} old wards lie only in unchanged wards: {sorted(lost)[:5]}")
    return kept


def split_weights(
    pieces: pl.DataFrame, counts: pl.DataFrame, matches: pl.DataFrame, old: int, new: int
) -> pl.DataFrame:
    """Weights per piece; pieces that are boundary noise must already be left out."""
    return pair_weights(pieces, counts, matches, old, new)


def carried(population: pl.DataFrame, weights: pl.DataFrame, old: int, new: int) -> pl.DataFrame:
    """ward_id, carried, stake: the carried figure and the share of it that is at stake.

    `population` holds ward_id and population of the old wards. For an old ward with figure P
    that sends a share w here, P * min(w, 1 - w) is at stake; the stake is that sum over the
    carried figure.
    """
    o, n = f"ward_id_{old}", f"ward_id_{new}"
    w = pl.col("weight")
    return (
        weights.join(population.select(pl.col("ward_id").alias(o), "population"), on=o, how="left")
        .group_by(n)
        .agg(
            (pl.col("population") * w).sum().alias("carried"),
            (pl.col("population") * pl.min_horizontal(w, 1 - w)).sum().alias("_at_stake"),
        )
        .with_columns(
            pl.when(pl.col("carried") > 0)
            .then(pl.col("_at_stake") / pl.col("carried"))
            .otherwise(0.0)
            .alias("stake")
        )
        .select(pl.col(n).alias("ward_id"), "carried", "stake")
        .sort("ward_id")
    )


def land_stake(pieces: pl.DataFrame, old: int, new: int) -> pl.DataFrame:
    """ward_id, land_stake: the share at stake with land area in place of people."""
    v = pl.col("area_m2") / pl.col("area_m2").sum().over(f"ward_id_{old}")
    return (
        pieces.with_columns(v.alias("_v"))
        .group_by(pl.col(f"ward_id_{new}").alias("ward_id"))
        .agg(
            (
                (pl.col("area_m2") * pl.min_horizontal("_v", 1 - pl.col("_v"))).sum()
                / pl.col("area_m2").sum()
            ).alias("land_stake")
        )
    )


def carry_figure(
    pieces: pl.DataFrame,
    counts: pl.DataFrame,
    matches: pl.DataFrame,
    population: pl.DataFrame,
    old_munis: pl.DataFrame,
    new_munis: pl.DataFrame,
    old: int,
    new: int,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Steps 2 to 4 for one pair of vintages: (figures per new ward, weights, transfers).

    Figures: ward_id, carried, stake, land_stake, max_weight, unchanged, moved_whole.
    """
    pieces = without_unchanged_slivers(pieces, matches, old, new)
    transfers = municipal_transfers(pieces, counts, old_munis, new_munis, old, new)
    noise = noise_pieces(transfers)
    kept = pieces.filter(~pl.col("atom_id").is_in(noise)).drop("geometry")
    weights = split_weights(kept, counts, matches, old, new)
    n = f"ward_id_{new}"
    figures = (
        carried(population, weights, old, new)
        .join(land_stake(kept, old, new), on="ward_id", how="left")
        .join(
            weights.group_by(pl.col(n).alias("ward_id")).agg(
                pl.col("weight").max().alias("max_weight")
            ),
            on="ward_id",
        )
        .with_columns(pl.col("ward_id").is_in(matches[n].to_list()).alias("unchanged"))
        .with_columns(
            (
                ~pl.col("unchanged")
                & (pl.col("stake") < WHOLE_STAKE)
                & (pl.col("land_stake") < WHOLE_LAND_STAKE)
            ).alias("moved_whole")
        )
    )
    missing = set(new_munis["ward_id"]) - set(figures["ward_id"])
    if missing:
        raise ValueError(f"{len(missing)} {new} wards got no piece, e.g. {sorted(missing)[:5]}")
    return figures, weights, transfers
