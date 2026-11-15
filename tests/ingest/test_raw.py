from pathlib import Path

import pytest
from conftest import FakeRaw

from wardpop.ingest.raw import IngestError, load_manifest, read_raw

SEX = "statssa_ward_estimates_2022_population_sex"


def test_file_with_matching_hash_is_read(fake_raw: FakeRaw) -> None:
    manifest = load_manifest(fake_raw.manifest)
    raw = read_raw(manifest, fake_raw.raw_dir, SEX)
    assert raw.data.startswith(b"SuperWEB2")
    assert raw.entry.fields["rows"] == 5


def test_changed_file_is_refused(fake_raw: FakeRaw) -> None:
    manifest = load_manifest(fake_raw.manifest)
    path = fake_raw.raw_dir / manifest[SEX].file
    path.write_bytes(path.read_bytes().replace(b"Ward 2022", b"Ward 2O22"))
    with pytest.raises(IngestError, match="Refusing to read it"):
        read_raw(manifest, fake_raw.raw_dir, SEX)


def test_missing_file_is_reported(fake_raw: FakeRaw) -> None:
    manifest = load_manifest(fake_raw.manifest)
    (fake_raw.raw_dir / manifest[SEX].file).unlink()
    with pytest.raises(IngestError, match="downloaded by hand"):
        read_raw(manifest, fake_raw.raw_dir, SEX)


def test_unknown_logical_name_is_refused(fake_raw: FakeRaw) -> None:
    with pytest.raises(IngestError, match="not in the raw manifest"):
        read_raw(load_manifest(fake_raw.manifest), fake_raw.raw_dir, "something_else")


def test_missing_manifest_is_reported(tmp_path: Path) -> None:
    with pytest.raises(IngestError, match="Manifest not found"):
        load_manifest(tmp_path / "raw-manifest.json")


def test_real_manifest_lists_every_file_the_ingest_stage_reads() -> None:
    from wardpop import config
    from wardpop.ingest.tables import SPREADSHEETS, SUPERWEB_SPECS, WARD_FILES

    manifest = load_manifest(config.RAW_MANIFEST)
    for name in (SPREADSHEETS, *(s.logical_name for s in SUPERWEB_SPECS)):
        assert name in manifest
        assert len(manifest[name].sha256) == 64
        assert "rows" in manifest[name].fields
        assert "boundary_year" in manifest[name].fields
        assert {"total", "totals"} & set(manifest[name].fields)
    for spec in WARD_FILES:
        fields = manifest[spec.logical_name].fields
        assert fields["boundary_year"] == spec.boundary_year
        assert fields["records"] >= fields["unique_ward_ids"] > 4000
    assert set(manifest[SPREADSHEETS].fields["municipal_rows"]) == {
        "province",
        "district",
        "metro",
        "local",
    }
