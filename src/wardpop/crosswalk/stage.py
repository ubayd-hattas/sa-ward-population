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
    mislabelled_atoms,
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
    ATOMS_SCHEMA.validate(atoms.drop("geometry"))
    interim.mkdir(parents=True, exist_ok=True)
    for (old, new), m in matches.items():
        unchanged_schema(old, new).validate(m).write_parquet(unchanged_path(interim, old, new))
    atoms.write_parquet(interim / ATOMS)
    mislabelled_atoms(atoms, vintages).write_parquet(interim / MISLABELLED)
    return atoms


MISLABELLED = "crosswalk_mislabelled_atoms.parquet"

ATOMS_SCHEMA = pa.DataFrameSchema(
    {
        "atom_id": pa.Column(pl.String, pa.Check.str_matches(r"^a\d+$"), unique=True),
        "ward_id_2011": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "ward_id_2016": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "ward_id_2020": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
        "needs_count": pa.Column(pl.Boolean),
    },
    name="crosswalk_atoms",
)

COUNTS_SCHEMA = pa.DataFrameSchema(
    {
        "atom_id": pa.Column(pl.String, unique=True),
        "building_count": pa.Column(pl.Float64, pa.Check.ge(0)),
        "valid_area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
        "area_m2": pa.Column(pl.Float64, pa.Check.ge(0)),
    },
    strict=True,
    name="crosswalk_atom_counts_2016",
)


def unchanged_schema(old: int, new: int) -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        {
            f"ward_id_{old}": pa.Column(pl.String, unique=True),
            f"ward_id_{new}": pa.Column(pl.String, unique=True),
            "symdiff_m2": pa.Column(pl.Float64, pa.Check.in_range(0, 10_000, include_max=False)),
        },
        strict=True,
        name=f"crosswalk_unchanged_{old}_{new}",
    )


@dataclass
class WeightsAndTest:
    test: TestResult
    weights: dict[tuple[int, int], pl.DataFrame]
    dropped_atoms: pl.DataFrame
    area_fallback_wards: dict[tuple[int, int], int]
    count_coverage: float


def weights_and_test(
    interim: Path,
    census_on_2016: pl.DataFrame,
    census_on_2011: pl.DataFrame,
    wards_2016_munis: pl.DataFrame,
) -> WeightsAndTest:
    """Weights for every pair and the fixed test. Writes nothing."""
    atoms = ATOMS_SCHEMA.validate(pl.read_parquet(interim / ATOMS).drop("geometry"))
    counts = COUNTS_SCHEMA.validate(pl.read_parquet(interim / COUNTS))
    dropped = pl.read_parquet(interim / MISLABELLED)
    atoms = atoms.filter(~pl.col("atom_id").is_in(dropped["atom_id"].to_list()))
    counts = counts.filter(~pl.col("atom_id").is_in(dropped["atom_id"].to_list()))
    weights = {}
    fallback = {}
    for old, new in PAIRS:
        matches = unchanged_schema(old, new).validate(
            pl.read_parquet(unchanged_path(interim, old, new))
        )
        table = pair_weights(atoms, counts, matches, old, new)
        weights[(old, new)] = table
        fallback[(old, new)] = table.filter(pl.col("basis") == "area")[f"ward_id_{old}"].n_unique()

    unchanged_2016 = set(pl.read_parquet(unchanged_path(interim, 2011, 2016))["ward_id_2016"])
    test = run_test(
        census_on_2011.select("ward_id", "persons_2011"),
        census_on_2011.select("ward_id", "dwellings_2011"),
        census_on_2016,
        weights[(2011, 2016)],
        wards_2016_munis,
        unchanged_2016,
    )
    coverage = float(counts["valid_area_m2"].sum()) / float(counts["area_m2"].sum())
    return WeightsAndTest(test, weights, dropped, fallback, coverage)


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


def history_table(
    built: WeightsAndTest,
    population_2022: pl.DataFrame,
    census_on_2016: pl.DataFrame,
    census_on_2011: pl.DataFrame,
) -> pl.DataFrame:
    """Census history on the 2020 wards. Only call this when the test passed."""
    if not built.test.persons_pass:
        raise ValueError("the crosswalk test failed: no census history is carried")
    persons_2011 = carry(
        census_on_2016.select("ward_id", "persons_2011"),
        built.weights[(2016, 2020)],
        2016,
        2020,
        ["persons_2011"],
    )
    older = ["persons_1996", "persons_2001"]
    if built.test.households_pass:
        older += ["dwellings_1996", "dwellings_2001", "dwellings_2011"]
    from_2011 = carry(
        census_on_2011.select("ward_id", *older), built.weights[(2011, 2020)], 2011, 2020, older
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
    validated: pl.DataFrame = HISTORY_SCHEMA.validate(history)
    return validated
