import pandera.errors
import polars as pl
import pytest

from wardpop import schemas


def census_2016(ward_ids: list[str], year: int = 2016, persons: float = 10.5) -> pl.DataFrame:
    n = len(ward_ids)
    return pl.DataFrame(
        {
            "ward_id": ward_ids,
            "boundary_year": pl.Series([year] * n, dtype=pl.Int16),
            "persons_2011": [persons] * n,
            "household_heads_2011": [3.25] * n,
        }
    )


def test_valid_table_passes() -> None:
    schemas.CENSUS2011_ON_2016WARDS.validate(census_2016(["19100001", "94706039"]))


@pytest.mark.parametrize(
    "frame",
    [
        census_2016(["19100001", "19100001"]),  # duplicate ward
        census_2016(["1910001"]),  # lost a digit
        census_2016(["09100001"]),  # province digit 0 does not exist
        census_2016(["19100001"], year=2020),  # wrong vintage
        census_2016(["19100001"], persons=-1.0),  # negative count
    ],
)
def test_bad_tables_fail(frame: pl.DataFrame) -> None:
    with pytest.raises(pandera.errors.SchemaError):
        schemas.CENSUS2011_ON_2016WARDS.validate(frame)


def test_integer_ward_ids_fail() -> None:
    frame = census_2016(["19100001"]).with_columns(pl.col("ward_id").cast(pl.Int64))
    with pytest.raises(pandera.errors.SchemaError):
        schemas.CENSUS2011_ON_2016WARDS.validate(frame)


def test_extra_column_fails() -> None:
    frame = census_2016(["19100001"]).with_columns(pl.lit(1.0).alias("Total"))
    with pytest.raises(pandera.errors.SchemaError):
        schemas.CENSUS2011_ON_2016WARDS.validate(frame)


def test_age_columns() -> None:
    assert len(schemas.AGE_COLUMNS) == 18
    assert schemas.AGE_COLUMNS[0] == "age_00_04"
    assert schemas.AGE_COLUMNS[1] == "age_05_09"
    assert schemas.AGE_COLUMNS[-1] == "age_85_plus"
