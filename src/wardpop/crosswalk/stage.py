"""The crosswalk stage: cut (laptop), count (Earth Engine), build (weights, test, history).

Files (all git-ignored):

- `interim/crosswalk_atoms.parquet`: every atom with its three ward codes, area, whether it
  needs a count, and geometry (WKB).
- `interim/crosswalk_unchanged_<old>_<new>.parquet`: unchanged ward matches per pair.
- `interim/crosswalk_atom_counts_2016.parquet`: 2016 building count per counted atom.
- `interim/crosswalk_<old>_to_<new>.parquet`: the weights.
- `processed/census_history_on_2020wards.parquet`: only if the test passes.
"""

from dataclasses import dataclass
from pathlib import Path

import pandera.polars as pa
import polars as pl

from wardpop import schemas
from wardpop.crosswalk.evaluate import TestResult, run_test
from wardpop.crosswalk.pieces import (
    atoms_to_count,
    build_atoms,
    load_vintage,
    unchanged_matches,
)
from wardpop.crosswalk.weights import carry, pair_weights

PAIRS: tuple[tuple[int, int], ...] = ((2011, 2016), (2016, 2020), (2011, 2020))
ATOMS = "crosswalk_atoms.parquet"
COUNTS = "crosswalk_atom_counts_2016.parquet"
HISTORY = "census_history_on_2020wards.parquet"
# Computed from the 2022 target: for reporting only, never a feature (method.md 3b, point 4).
NEGATIVE_GROWTH_FLAG = "reporting_only_negative_growth"


def unchanged_path(interim: Path, old: int, new: int) -> Path:
    return interim / f"crosswalk_unchanged_{old}_{new}.parquet"


def weights_path(interim: Path, old: int, new: int) -> Path:
    return interim / f"crosswalk_{old}_to_{new}.parquet"


def cut(interim: Path) -> pl.DataFrame:
    vintages = {y: load_vintage(y) for y in (2011, 2016, 2020)}
    matches = {p: unchanged_matches(vintages[p[0]], vintages[p[1]]) for p in PAIRS}
    atoms = build_atoms(vintages[2011], vintages[2016], vintages[2020])
    atoms = atoms.with_columns(atoms_to_count(atoms, matches).alias("needs_count"))
    interim.mkdir(parents=True, exist_ok=True)
    for (old, new), m in matches.items():
        m.write_parquet(unchanged_path(interim, old, new))
    atoms.write_parquet(interim / ATOMS)
    return atoms


@dataclass
class BuildResult:
    test: TestResult
    weights: dict[tuple[int, int], pl.DataFrame]
    history: pl.DataFrame | None


HISTORY_SCHEMA = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN), unique=True),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([2020])),
        "persons_2011": pa.Column(pl.Float64, pa.Check.ge(0)),
        "persons_1996": pa.Column(pl.Float64, pa.Check.ge(0)),
        "persons_2001": pa.Column(pl.Float64, pa.Check.ge(0)),
        "dwellings_1996": pa.Column(pl.Float64, pa.Check.ge(0), required=False),
        "dwellings_2001": pa.Column(pl.Float64, pa.Check.ge(0), required=False),
        "dwellings_2011": pa.Column(pl.Float64, pa.Check.ge(0), required=False),
        NEGATIVE_GROWTH_FLAG: pa.Column(pl.Boolean),
    },
    strict=True,
    name="census_history_on_2020wards",
)


def build(
    interim: Path,
    population_2022: pl.DataFrame,
    census_on_2016: pl.DataFrame,
    census_on_2011: pl.DataFrame,
    wards_2016_munis: pl.DataFrame,
) -> BuildResult:
    """Weights for every pair, the fixed test, and the history table if it passes."""
    atoms = pl.read_parquet(interim / ATOMS).drop("geometry")
    counts = pl.read_parquet(interim / COUNTS)
    weights = {}
    for old, new in PAIRS:
        matches = pl.read_parquet(unchanged_path(interim, old, new))
        weights[(old, new)] = pair_weights(atoms, counts, matches, old, new)

    unchanged_2016 = set(pl.read_parquet(unchanged_path(interim, 2011, 2016))["ward_id_2016"])
    test = run_test(
        census_on_2011.select("ward_id", "persons_2011"),
        census_on_2011.select("ward_id", "dwellings_2011"),
        census_on_2016,
        weights[(2011, 2016)],
        wards_2016_munis,
        unchanged_2016,
    )

    history = None
    if test.persons_pass:
        persons_2011 = carry(
            census_on_2016.select("ward_id", "persons_2011"),
            weights[(2016, 2020)],
            2016,
            2020,
            ["persons_2011"],
        )
        older = ["persons_1996", "persons_2001"]
        if test.households_pass:
            older += ["dwellings_1996", "dwellings_2001", "dwellings_2011"]
        from_2011 = carry(
            census_on_2011.select("ward_id", *older), weights[(2011, 2020)], 2011, 2020, older
        )
        history = (
            persons_2011.join(from_2011, on="ward_id", how="full", coalesce=True)
            .join(population_2022.select("ward_id", "population"), on="ward_id", how="left")
            .with_columns(
                pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
                (pl.col("population") < pl.col("persons_2011")).alias(NEGATIVE_GROWTH_FLAG),
            )
            .select("ward_id", "boundary_year", "persons_2011", *older, NEGATIVE_GROWTH_FLAG)
            .sort("ward_id")
        )
        history = HISTORY_SCHEMA.validate(history)
    return BuildResult(test, weights, history)
