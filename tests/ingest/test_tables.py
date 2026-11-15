from pathlib import Path

import polars as pl
import pytest
from conftest import (
    CORRUPTIONS,
    WARDS_2011,
    WARDS_2016,
    WARDS_2020,
    FakeRaw,
    build_fake_raw,
)

from wardpop.ingest.raw import IngestError
from wardpop.ingest.tables import format_report, run_ingest, write_tables
from wardpop.schemas import AGE_COLUMNS


def test_fake_raw_passes_every_check(fake_raw: FakeRaw) -> None:
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    failed = [c for c in result.checks if not c.ok]
    assert failed == []


def test_all_tables_are_written_with_text_ids(fake_raw: FakeRaw, tmp_path: Path) -> None:
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    paths = write_tables(result, tmp_path / "interim")
    assert sorted(p.name for p in paths) == [
        "census2011_on_2016wards.parquet",
        "census_1996_2011_on_2011wards.parquet",
        "municipal_population_2022.parquet",
        "ward_population_2022.parquet",
        "wards_2011.parquet",
        "wards_2016.parquet",
        "wards_2020.parquet",
    ]
    wards = pl.read_parquet(tmp_path / "interim" / "ward_population_2022.parquet")
    assert wards.schema["ward_id"] == pl.String
    assert wards["ward_id"].to_list() == list(WARDS_2020)
    assert wards.columns[:5] == ["ward_id", "boundary_year", "population", "male", "female"]
    assert wards.columns[5:] == list(AGE_COLUMNS)
    assert set(wards["boundary_year"]) == {2020}


def test_each_vintage_keeps_its_own_wards_and_year(fake_raw: FakeRaw) -> None:
    tables = run_ingest(fake_raw.raw_dir, fake_raw.manifest).tables
    on2016 = tables["census2011_on_2016wards"]
    on2011 = tables["census_1996_2011_on_2011wards"]
    assert on2016["ward_id"].to_list() == list(WARDS_2016)
    assert on2011["ward_id"].to_list() == list(WARDS_2011)
    assert set(on2016["boundary_year"]) == {2016}
    assert set(on2011["boundary_year"]) == {2011}
    assert on2016.columns == ["ward_id", "boundary_year", "persons_2011", "household_heads_2011"]
    assert "Total" not in on2011.columns


def test_values_stay_fractional(fake_raw: FakeRaw) -> None:
    wards = run_ingest(fake_raw.raw_dir, fake_raw.manifest).tables["ward_population_2022"]
    assert (wards["population"] % 1 != 0).any()


def test_municipal_table_has_metros_and_locals_only(fake_raw: FakeRaw) -> None:
    munis = run_ingest(fake_raw.raw_dir, fake_raw.manifest).tables["municipal_population_2022"]
    assert munis.select("muni_code", "muni_category", "district_code", "ward_prefix").rows() == [
        ("CPT", "metro", "CPT", "19100"),
        ("WC011", "local", "DC1", "10101"),
        ("WC012", "local", "DC1", "10102"),
    ]


WARD_TO_MUNI = "2022 wards add up to their municipal totals (total, male, female)"


@pytest.mark.parametrize(
    ("corrupt", "expected"),
    [
        ("municipal_total", {WARD_TO_MUNI}),
        ("superweb_ward", {"2022 spreadsheet and SuperWEB sex export agree, per ward and column"}),
        (
            "age_band",
            {
                "2022 spreadsheet (age): ward rows add up to the sheet's Total row",
                "2022 spreadsheet: the 18 age bands add up to the total, per ward",
                "2022 spreadsheet and SuperWEB age export agree, per ward and column",
            },
        ),
        (
            "district_row",
            {
                "2022 municipal sheet: municipalities add up to districts, provinces and the "
                "Total row"
            },
        ),
        (
            "extra_municipality",
            {
                "2022 municipal sheet: rows per level",
                "2022 ward prefixes and municipalities match one to one",
            },
        ),
        ("national_2011", {"Census 2011 national persons agree on 2016 and 2011 wards"}),
        (
            "boundary_missing_ward",
            {
                "wards 2020: codes match the population table of the same vintage",
                "Total ward area agrees across the 2020, 2016 and 2011 boundary files",
            },
        ),
        ("wrong_ward_no", {"wards 2016: ward number equals digits 6 to 8 of the code"}),
        (
            "wrong_parent",
            {
                "wards 2020: municipality codes and 5-digit ward prefixes match one to one",
                "wards 2020: municipality, district and province agree with the 2022 municipal "
                "sheet",
            },
        ),
        ("small_hole", {"Total ward area agrees across the 2020, 2016 and 2011 boundary files"}),
        (
            "bow_tie",
            {
                "wards 2020: every geometry is a valid polygon in EPSG:3857",
                "Total ward area agrees across the 2020, 2016 and 2011 boundary files",
            },
        ),
        ("outside_box", {"wards 2016: all wards lie inside South Africa's bounding box"}),
        ("wrong_province", {"wards 2016: province attribute matches the first digit of the code"}),
        (
            "foreign_2011_code",
            {"wards 2011: municipality attribute holds exactly the 2016 municipality codes"},
        ),
    ],
)
def test_each_inconsistency_fails_its_own_check(
    tmp_path: Path, corrupt: str, expected: set[str]
) -> None:
    assert corrupt in CORRUPTIONS
    fake = build_fake_raw(tmp_path, corrupt=corrupt)
    result = run_ingest(fake.raw_dir, fake.manifest)
    assert {c.name for c in result.checks if not c.ok} == expected
    with pytest.raises(IngestError, match="Refusing to write"):
        write_tables(result, tmp_path / "interim")


def test_every_check_runs_on_a_complete_manifest(fake_raw: FakeRaw) -> None:
    # 40 table checks; 10 per boundary file (9 for 2011); 3 code-set checks, the 2020
    # parents, the 2011 attribute vintage and the total-area agreement.
    assert len(run_ingest(fake_raw.raw_dir, fake_raw.manifest).checks) == 75


@pytest.mark.parametrize(
    ("logical_name", "key"),
    [
        ("statssa_ward_estimates_2022_population_sex", "total"),
        ("statssa_census_timeseries_1996_2011_on_2011wards_population", "totals"),
        ("statssa_census2011_on_2016wards_households", "rows"),
        ("statssa_ward_product_spreadsheets", "municipal_rows"),
        ("statssa_ward_product_spreadsheets", "boundary_year"),
    ],
)
def test_missing_manifest_expectation_stops_the_run(
    fake_raw: FakeRaw, logical_name: str, key: str
) -> None:
    import json

    manifest = json.loads(fake_raw.manifest.read_text(encoding="utf-8"))
    for record in manifest["files"]:
        if record["logical_name"] == logical_name:
            del record[key]
    fake_raw.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IngestError, match="lacks"):
        run_ingest(fake_raw.raw_dir, fake_raw.manifest)


def test_wrong_boundary_year_in_manifest_stops_the_run(fake_raw: FakeRaw) -> None:
    import json

    manifest = json.loads(fake_raw.manifest.read_text(encoding="utf-8"))
    for record in manifest["files"]:
        if record["logical_name"] == "statssa_census2011_on_2016wards_population":
            record["boundary_year"] = 2020
    fake_raw.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IngestError, match="boundary year 2020"):
        run_ingest(fake_raw.raw_dir, fake_raw.manifest)


def test_empty_result_is_not_ok() -> None:
    from wardpop.ingest.tables import IngestResult

    assert not IngestResult().ok


def test_manifest_total_mismatch_fails(fake_raw: FakeRaw) -> None:
    import json

    # Only the expected total changes; the file and its hash are untouched.
    manifest = json.loads(fake_raw.manifest.read_text(encoding="utf-8"))
    for record in manifest["files"]:
        if record["logical_name"] == "statssa_census2011_on_2016wards_population":
            record["total"] += 1.0
    fake_raw.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    failed = [c.name for c in result.checks if not c.ok]
    assert failed == ["Census 2011 persons, 2016 wards: total"]


def test_wrong_file_under_a_logical_name_is_refused(fake_raw: FakeRaw) -> None:
    import hashlib
    import json

    # Point the sex entry at the age export: the hash matches, but the title does not.
    manifest = json.loads(fake_raw.manifest.read_text(encoding="utf-8"))
    by_name = {r["logical_name"]: r for r in manifest["files"]}
    age = by_name["statssa_ward_estimates_2022_population_agegroup"]
    sex = by_name["statssa_ward_estimates_2022_population_sex"]
    sex["file"] = age["file"]
    sex["sha256"] = hashlib.sha256((fake_raw.raw_dir / age["file"]).read_bytes()).hexdigest()
    fake_raw.manifest.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IngestError, match="Ward by Sex Estimates"):
        run_ingest(fake_raw.raw_dir, fake_raw.manifest)


def test_report_lists_files_checks_and_tables(fake_raw: FakeRaw, tmp_path: Path) -> None:
    result = run_ingest(fake_raw.raw_dir, fake_raw.manifest)
    written = write_tables(result, tmp_path / "interim")
    report = format_report(result, written, root=tmp_path)
    assert "statssa_ward_product_spreadsheets" in report
    assert f"{len(result.checks)} of {len(result.checks)} checks passed" in report
    assert "interim/ward_population_2022.parquet  5 rows x 23 columns" in report
    assert "FAIL" not in report
    report.encode("ascii")  # prints on any Windows console
