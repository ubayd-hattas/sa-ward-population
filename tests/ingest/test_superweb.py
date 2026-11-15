from collections.abc import Callable

import polars as pl
import pytest

from wardpop.ingest.raw import IngestError
from wardpop.ingest.superweb import read_superweb

Read = Callable[[str], bytes]


def test_decimal_comma_and_total_column(fixture_bytes: Read) -> None:
    table = read_superweb(fixture_bytes("ward_by_sex.csv"), "sex")
    assert table.title == "Ward by Sex Estimates"
    assert table.counting == "Counting: Population estimates"
    assert table.columns == ("Male", "Female")  # Total column checked, then dropped
    assert table.total_column_max_gap == pytest.approx(0.0)
    assert table.frame["Male"].to_list() == [1000.5, 20.125]
    assert table.frame["Female"].to_list() == [1100.25, 30.0]


def test_total_row_is_returned_separately_not_as_a_ward(fixture_bytes: Read) -> None:
    table = read_superweb(fixture_bytes("ward_by_sex.csv"), "sex")
    assert "Total" not in table.frame["ward_id"].to_list()
    assert table.frame.height == 2
    assert table.total_row == {"Male": 1020.625, "Female": 1130.25}


@pytest.mark.parametrize(
    ("name", "label_format", "ward_ids"),
    [
        ("ward_by_sex.csv", "code", ["19100001", "10101001"]),
        ("persons_2016.csv", "code : Ward n", ["19100001", "19100012", "94706105"]),
        ("persons_1996_2011.csv", "code: Ward n", ["10101001", "10101002"]),
    ],
)
def test_three_label_formats(
    fixture_bytes: Read, name: str, label_format: str, ward_ids: list[str]
) -> None:
    table = read_superweb(fixture_bytes(name), name)
    assert table.label_format == label_format
    assert table.frame["ward_id"].to_list() == ward_ids


def test_ward_ids_are_text(fixture_bytes: Read) -> None:
    table = read_superweb(fixture_bytes("persons_2016.csv"), "p16")
    assert table.frame.schema["ward_id"] == pl.String
    assert all(len(w) == 8 for w in table.frame["ward_id"])


def test_single_value_column_without_header(fixture_bytes: Read) -> None:
    table = read_superweb(fixture_bytes("persons_2016.csv"), "p16")
    assert table.columns == ("value",)
    assert table.total_column_max_gap is None
    assert table.frame["value"].to_list() == [2500.5, 300.25, 40.0]


def test_census_years_total_column_is_dropped(fixture_bytes: Read) -> None:
    table = read_superweb(fixture_bytes("persons_1996_2011.csv"), "ts")
    assert table.columns == ("1996", "2001", "2011")
    assert table.total_column_max_gap == pytest.approx(0.0)


def test_total_column_gap_is_measured(fixture_bytes: Read) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(b"2100,75;", b"2101,75;")
    assert read_superweb(data, "sex").total_column_max_gap == pytest.approx(1.0)


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"])
def test_lf_and_crlf_parse_the_same(fixture_bytes: Read, ending: bytes) -> None:
    text = fixture_bytes("ward_by_sex.csv").replace(b"\r\n", b"\n").replace(b"\n", ending)
    assert read_superweb(text, "sex").frame["Male"].to_list() == [1000.5, 20.125]


@pytest.mark.parametrize("bad", [b"1.000,5", b"-", b"", b"1 000,5", b"1e3"])
def test_bad_cells_raise_instead_of_becoming_null(fixture_bytes: Read, bad: bytes) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(b"1000,5;", bad + b";", 1)
    with pytest.raises(IngestError, match="not a number"):
        read_superweb(data, "sex")


def test_duplicate_ward_codes_raise(fixture_bytes: Read) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(b'"10101001"', b'"19100001"')
    with pytest.raises(IngestError, match="duplicate ward codes"):
        read_superweb(data, "sex")


def test_unknown_row_inside_the_wards_raises(fixture_bytes: Read) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(b'"10101001"', b'"Unspecified"')
    with pytest.raises(IngestError, match="not a ward label"):
        read_superweb(data, "sex")


def test_short_code_is_not_a_ward(fixture_bytes: Read) -> None:
    # A code that lost its leading digit (or was stored as a number) must not pass.
    data = fixture_bytes("ward_by_sex.csv").replace(b'"10101001"', b'"0101001"')
    with pytest.raises(IngestError, match="not a ward label"):
        read_superweb(data, "sex")


def test_label_number_must_match_code(fixture_bytes: Read) -> None:
    data = fixture_bytes("persons_2016.csv").replace(b"Ward 12", b"Ward 13")
    with pytest.raises(IngestError, match="label says Ward 13"):
        read_superweb(data, "p16")


def test_mixed_label_formats_raise(fixture_bytes: Read) -> None:
    data = fixture_bytes("persons_2016.csv").replace(b"19100012 : Ward 12", b"19100012: Ward 12")
    with pytest.raises(IngestError, match="label format"):
        read_superweb(data, "p16")


def test_missing_total_row_raises(fixture_bytes: Read) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(b'"Total";1020', b'"10102001";1020')
    with pytest.raises(IngestError, match=r"no Total row|blank line"):
        read_superweb(data, "sex")


def test_wrong_field_count_raises(fixture_bytes: Read) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(b"20,125;30;", b"20,125;")
    with pytest.raises(IngestError, match="fields, expected"):
        read_superweb(data, "sex")


def test_missing_trailing_semicolon_raises(fixture_bytes: Read) -> None:
    data = fixture_bytes("persons_2016.csv").replace(b'Ward 105";40;', b'Ward 105";40')
    with pytest.raises(IngestError, match="end with ';'"):
        read_superweb(data, "p16")


def test_content_after_total_raises(fixture_bytes: Read) -> None:
    data = fixture_bytes("ward_by_sex.csv").replace(
        b"(c) Copyright", b'"99999999";1;2;3;\n(c) Copyright'
    )
    with pytest.raises(IngestError, match="after the Total row"):
        read_superweb(data, "sex")


def test_not_a_superweb_file_raises() -> None:
    with pytest.raises(IngestError, match="SuperWEB2 banner"):
        read_superweb(b"ward_id,population\n19100001,10\n", "other")
