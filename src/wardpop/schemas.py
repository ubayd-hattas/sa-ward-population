"""Pandera schemas for every table a stage writes.

A schema is checked at the stage boundary, so a wrong join, a lost leading digit or a
duplicated ward fails at once instead of quietly corrupting later stages.
"""

import pandera.polars as pa
import polars as pl

WARD_ID_PATTERN = r"^[1-9]\d{7}$"  # 8 digits; the first is the province (1 to 9)

# The 18 five-year age bands as Stats SA labels them, and the column names used here.
AGE_BAND_LABELS: tuple[str, ...] = (
    "0-4",
    "5-9",
    "10-14",
    "15-19",
    "20-24",
    "25-29",
    "30-34",
    "35-39",
    "40-44",
    "45-49",
    "50-54",
    "55-59",
    "60-64",
    "65-69",
    "70-74",
    "75-79",
    "80-84",
    "85+",
)
AGE_COLUMNS: tuple[str, ...] = tuple(
    "age_85_plus" if label == "85+" else "age_{:02d}_{:02d}".format(*map(int, label.split("-")))
    for label in AGE_BAND_LABELS
)


def _ward_id() -> pa.Column:
    return pa.Column(pl.String, pa.Check.str_matches(WARD_ID_PATTERN), unique=True)


def _boundary_year(year: int) -> pa.Column:
    return pa.Column(pl.Int16, pa.Check.isin([year]))


def _count() -> pa.Column:
    """A weighted count: fractional, never negative, never null."""
    return pa.Column(pl.Float64, pa.Check.ge(0))


WARD_POPULATION_2022 = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2020),
        "population": _count(),
        "male": _count(),
        "female": _count(),
        **{column: _count() for column in AGE_COLUMNS},
    },
    strict=True,
    ordered=True,
    name="ward_population_2022",
)

MUNICIPAL_POPULATION_2022 = pa.DataFrameSchema(
    {
        "muni_code": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$"), unique=True),
        "muni_name": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "muni_category": pa.Column(pl.String, pa.Check.isin(["metro", "local"])),
        "district_code": pa.Column(pl.String, pa.Check.str_matches(r"^[A-Z]+\d*$")),
        "province_code": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]$")),
        "ward_prefix": pa.Column(pl.String, pa.Check.str_matches(r"^[1-9]\d{4}$"), unique=True),
        "boundary_year": _boundary_year(2020),
        "population": _count(),
        "male": _count(),
        "female": _count(),
    },
    strict=True,
    ordered=True,
    name="municipal_population_2022",
)

CENSUS2011_ON_2016WARDS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2016),
        "persons_2011": _count(),
        "household_heads_2011": _count(),
    },
    strict=True,
    ordered=True,
    name="census2011_on_2016wards",
)

CENSUS_1996_2011_ON_2011WARDS = pa.DataFrameSchema(
    {
        "ward_id": _ward_id(),
        "boundary_year": _boundary_year(2011),
        "persons_1996": _count(),
        "persons_2001": _count(),
        "persons_2011": _count(),
        "dwellings_1996": _count(),
        "dwellings_2001": _count(),
        "dwellings_2011": _count(),
    },
    strict=True,
    ordered=True,
    name="census_1996_2011_on_2011wards",
)
