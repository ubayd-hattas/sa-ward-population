import io

import polars as pl
import pytest
from conftest import make_xlsx, make_zip
from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook

from wardpop.ingest.raw import IngestError
from wardpop.ingest.spreadsheets import (
    local_ward_prefix,
    open_member,
    read_municipal_sheet,
    read_ward_sheet,
)

HEADER: list[object] = ["WARD_CODE", "Male", "Female", "Total"]


def workbook(sheets: dict[str, list[list[object]]]) -> Workbook:
    return load_workbook(io.BytesIO(make_xlsx(sheets)), read_only=True, data_only=True)


def ward_sheet(rows: list[list[object]]) -> Workbook:
    return workbook({"Wards": [HEADER, *rows]})


def test_ward_codes_become_eight_digit_text() -> None:
    wb = ward_sheet(
        [[19100001, 1.5, 2.5, 4.0], [94706039, 0.25, 0.75, 1.0], ["Total", 1.75, 3.25, 5.0]]
    )
    sheet = read_ward_sheet(wb, "Wards", "test")
    assert sheet.frame.schema["ward_id"] == pl.String
    assert sheet.frame["ward_id"].to_list() == ["19100001", "94706039"]
    assert sheet.columns == ("Male", "Female", "Total")
    assert sheet.total_row == {"Male": 1.75, "Female": 3.25, "Total": 5.0}


def test_padding_rows_after_total_are_ignored() -> None:
    rows: list[list[object]] = [[19100001, 1.0, 2.0, 3.0], ["Total", 1.0, 2.0, 3.0]]
    rows += [[None, None, None, None]] * 3
    assert read_ward_sheet(ward_sheet(rows), "Wards", "test").frame.height == 1


@pytest.mark.parametrize("code", [19100001.5, "19100001", None, 1910001])
def test_codes_that_are_not_eight_digit_integers_raise(code: object) -> None:
    wb = ward_sheet([[code, 1.0, 2.0, 3.0], ["Total", 1.0, 2.0, 3.0]])
    with pytest.raises(IngestError, match="ward code"):
        read_ward_sheet(wb, "Wards", "test")


def test_duplicate_codes_raise() -> None:
    wb = ward_sheet(
        [[19100001, 1.0, 2.0, 3.0], [19100001, 1.0, 2.0, 3.0], ["Total", 2.0, 4.0, 6.0]]
    )
    with pytest.raises(IngestError, match="duplicate ward codes"):
        read_ward_sheet(wb, "Wards", "test")


def test_missing_total_row_raises() -> None:
    with pytest.raises(IngestError, match="no Total row"):
        read_ward_sheet(ward_sheet([[19100001, 1.0, 2.0, 3.0]]), "Wards", "test")


def test_content_after_total_raises() -> None:
    wb = ward_sheet([["Total", 1.0, 2.0, 3.0], [19100001, 1.0, 2.0, 3.0]])
    with pytest.raises(IngestError, match="after the Total row"):
        read_ward_sheet(wb, "Wards", "test")


def test_text_value_raises() -> None:
    wb = ward_sheet([[19100001, "1,5", 2.0, 3.0], ["Total", 1.0, 2.0, 3.0]])
    with pytest.raises(IngestError, match="not a number"):
        read_ward_sheet(wb, "Wards", "test")


def test_missing_sheet_raises() -> None:
    with pytest.raises(IngestError, match="no sheet"):
        read_ward_sheet(ward_sheet([]), "Other", "test")


@pytest.mark.parametrize(
    ("code", "prefix"),
    [("WC011", "10101"), ("LIM476", "94706"), ("KZN212", "52102"), ("NW371", "63701")],
)
def test_local_municipality_prefix(code: str, prefix: str) -> None:
    assert local_ward_prefix(code) == prefix


def test_municipal_sheet_levels_and_prefixes() -> None:
    wb = workbook(
        {
            "Munic": [
                ["Prov/District/Metro/Local municipality", "Male", "Female", "Total"],
                ["1 Western Cape", 6.0, 6.0, 12.0],
                ["CPT City of Cape Town", 4.0, 4.0, 8.0],
                ["DC1 West Coast", 2.0, 2.0, 4.0],
                ["WC011 Matzikama Local Municipality", 2.0, 2.0, 4.0],
                ["Total", 6.0, 6.0, 12.0],
            ]
        }
    )
    sheet = read_municipal_sheet(wb, "Munic", "test")
    levels = [(r.level, r.code, r.district_code, r.ward_prefix) for r in sheet.rows]
    assert levels == [
        ("province", "1", None, None),
        ("metro", "CPT", "CPT", "19100"),
        ("district", "DC1", None, None),
        ("local", "WC011", "DC1", "10101"),
    ]
    assert sheet.rows[3].name == "Matzikama Local Municipality"
    assert sheet.rows[3].province_code == "1"


MUNI_HEADER: list[object] = ["Prov/District/Metro/Local municipality", "Total"]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([["1 Western Cape", 1.0], ["XYZ Somewhere", 1.0]], "cannot classify"),
        ([["1 Western Cape", 1.0], ["WC9999 Too Many Digits", 1.0]], "cannot classify"),
        ([["1 Western Cape", 1.0], ["WesternCape", 1.0]], "is not '<code> <name>'"),
        ([["DC1 West Coast", 1.0]], "before any province row"),
        ([["1 Western Cape", 1.0], ["WC011 Matzikama", 1.0]], "not under a district"),
        (
            [["1 Western Cape", 1.0], ["CPT City of Cape Town", 1.0], ["WC011 Matzikama", 1.0]],
            "not under a district",
        ),
    ],
)
def test_unclassified_or_misplaced_municipal_rows_raise(
    rows: list[list[object]], message: str
) -> None:
    sheet = [MUNI_HEADER, *rows, ["Total", 1.0]]
    with pytest.raises(IngestError, match=message):
        read_municipal_sheet(workbook({"Munic": sheet}), "Munic", "test")


def test_local_in_the_wrong_province_raises() -> None:
    rows: list[list[object]] = [
        ["Prov/District/Metro/Local municipality", "Total"],
        ["2 Eastern Cape", 1.0],
        ["DC10 Sarah Baartman", 1.0],
        ["WC011 Matzikama Local Municipality", 1.0],
        ["Total", 1.0],
    ]
    with pytest.raises(IngestError, match="not in province 2"):
        read_municipal_sheet(workbook({"Munic": rows}), "Munic", "test")


def test_zip_member_is_found_by_pattern_and_read_without_extracting() -> None:
    archive = make_zip({"folder/PP_Sex_1.xlsx": make_xlsx({"Wards": [HEADER]})})
    assert open_member(archive, "PP_Sex_*.xlsx", "test").sheetnames == ["Wards"]


@pytest.mark.parametrize("members", [{}, {"a/PP_Sex_1.xlsx": b"", "b/PP_Sex_2.xlsx": b""}])
def test_zip_member_must_match_exactly_once(members: dict[str, bytes]) -> None:
    with pytest.raises(IngestError, match="expected one member"):
        open_member(make_zip(members), "PP_Sex_*.xlsx", "test")
