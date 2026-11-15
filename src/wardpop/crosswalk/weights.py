"""Building weights from old wards to new wards, and carrying values across with them.

Rules fixed in docs/notes/crosswalk-test.md: an unchanged old ward moves whole (weight 1) to its
matching new ward; a changed old ward splits by the 2016 building count in each piece, or by area
when its pieces hold fewer than `MIN_BUILDINGS` buildings in total. Every old ward's weights sum
to 1, so totals are conserved by construction.
"""

import pandera.errors
import pandera.polars as pa
import polars as pl

MIN_BUILDINGS = 1.0
WEIGHT_SUM_TOLERANCE = 1e-9


class CrosswalkError(Exception):
    """Weights are incomplete or do not sum to 1."""


def weights_schema(old: int, new: int) -> pa.DataFrameSchema:
    ward = r"^[1-9]\d{7}$"
    return pa.DataFrameSchema(
        {
            f"ward_id_{old}": pa.Column(pl.String, pa.Check.str_matches(ward)),
            f"ward_id_{new}": pa.Column(pl.String, pa.Check.str_matches(ward)),
            "weight": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
            "basis": pa.Column(pl.String, pa.Check.isin(["unchanged", "buildings", "area"])),
            "building_count": pa.Column(pl.Float64, pa.Check.ge(0), nullable=True),
            "area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
        },
        strict=True,
        ordered=True,
        unique=[f"ward_id_{old}", f"ward_id_{new}"],
        name=f"crosswalk_{old}_to_{new}",
    )


def pair_weights(
    atoms: pl.DataFrame,
    counts: pl.DataFrame,
    matches: pl.DataFrame,
    old: int,
    new: int,
) -> pl.DataFrame:
    """One row per (old ward, new ward) piece with its weight.

    `atoms` has ward_id_<year> columns and area_m2; `counts` has atom_id and building_count for
    the atoms that were counted; `matches` is the unchanged table for this pair.
    """
    o, n = f"ward_id_{old}", f"ward_id_{new}"
    unchanged = set(matches[o])
    whole = (
        atoms.filter(pl.col(o).is_in(list(unchanged)))
        .group_by(o)
        .agg(pl.col("area_m2").sum())
        .join(matches.select(o, n), on=o, how="inner", validate="1:1")
        .select(
            o,
            n,
            pl.lit(1.0).alias("weight"),
            pl.lit("unchanged").alias("basis"),
            pl.lit(None, dtype=pl.Float64).alias("building_count"),
            "area_m2",
        )
    )
    changed_atoms = atoms.filter(~pl.col(o).is_in(list(unchanged))).join(
        counts.select("atom_id", "building_count"), on="atom_id", how="left", validate="1:1"
    )
    uncounted = changed_atoms.filter(pl.col("building_count").is_null())
    if uncounted.height:
        raise CrosswalkError(
            f"{old}->{new}: {uncounted.height} atoms of changed wards have no count, "
            f"e.g. {uncounted['atom_id'].to_list()[:5]}"
        )
    pieces = changed_atoms.group_by(o, n).agg(
        pl.col("building_count").sum(), pl.col("area_m2").sum()
    )
    pieces = pieces.with_columns(
        pl.col("building_count").sum().over(o).alias("_count_total"),
        pl.col("area_m2").sum().over(o).alias("_area_total"),
    ).with_columns(
        pl.when(pl.col("_count_total") >= MIN_BUILDINGS)
        .then(pl.col("building_count") / pl.col("_count_total"))
        .otherwise(pl.col("area_m2") / pl.col("_area_total"))
        .alias("weight"),
        pl.when(pl.col("_count_total") >= MIN_BUILDINGS)
        .then(pl.lit("buildings"))
        .otherwise(pl.lit("area"))
        .alias("basis"),
    )
    table = pl.concat(
        [whole, pieces.select(o, n, "weight", "basis", "building_count", "area_m2")],
        how="vertical",
    ).sort(o, n)
    sums = table.group_by(o).agg(pl.col("weight").sum())
    off = sums.filter((pl.col("weight") - 1).abs() > WEIGHT_SUM_TOLERANCE)
    if off.height:
        raise CrosswalkError(f"{old}->{new}: weights of {off.height} old wards do not sum to 1")
    try:
        validated: pl.DataFrame = weights_schema(old, new).validate(table)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise CrosswalkError(f"{old}->{new} weights failed their schema: {err}") from err
    return validated


def carry(
    values: pl.DataFrame, weights: pl.DataFrame, old: int, new: int, columns: list[str]
) -> pl.DataFrame:
    """Move `columns` from old-ward rows (ward_id) to new wards. Returns ward_id + columns."""
    o, n = f"ward_id_{old}", f"ward_id_{new}"
    source = values.rename({"ward_id": o})
    missing = set(source[o]) - set(weights[o])
    if missing:
        raise CrosswalkError(f"{old}->{new}: {len(missing)} old wards have no weights")
    return (
        source.join(weights.select(o, n, "weight"), on=o, how="inner")
        .group_by(n)
        .agg(*(pl.col(c).mul(pl.col("weight")).sum() for c in columns))
        .rename({n: "ward_id"})
        .sort("ward_id")
    )
