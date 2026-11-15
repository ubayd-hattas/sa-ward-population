from wardpop.config import EeAsset
from wardpop.ee.check import (
    CAPE_TOWN_BOX,
    COLLECTION_TYPE,
    BoundingBox,
    check_asset,
    format_report,
    run_checks,
)


class FakeClient:
    """Stands in for Earth Engine: a dict of asset ID to type, and images per (ID, year)."""

    def __init__(
        self,
        types: dict[str, str],
        images: dict[tuple[str, int], int] | None = None,
        count: float = 1234.5,
    ) -> None:
        self.types = types
        self.images = images or {}
        self.count = count

    def asset_type(self, asset_id: str) -> str | None:
        return self.types.get(asset_id)

    def images_in_year(self, asset_id: str, year: int) -> int:
        return self.images.get((asset_id, year), 0)

    def building_count(self, box: BoundingBox, year: int) -> float:
        return self.count


def test_missing_asset_fails_and_names_the_candidates() -> None:
    result = check_asset(FakeClient({}), EeAsset("x", ("a/b", "a/c")))
    assert not result.ok
    assert "a/b" in result.detail
    assert "a/c" in result.detail


def test_asset_without_years_only_needs_to_exist() -> None:
    result = check_asset(FakeClient({"a/b": "IMAGE"}), EeAsset("x", ("a/b",)))
    assert result.ok


def test_second_candidate_is_used_and_flagged() -> None:
    result = check_asset(FakeClient({"a/c": "IMAGE"}), EeAsset("x", ("a/b", "a/c")))
    assert result.ok
    assert "update config" in result.detail


def test_required_year_with_no_images_fails() -> None:
    client = FakeClient({"a/b": COLLECTION_TYPE}, {("a/b", 2022): 5})
    result = check_asset(client, EeAsset("x", ("a/b",), (2016, 2022)))
    assert not result.ok
    assert "2016" in result.detail


def test_required_years_all_present_passes() -> None:
    client = FakeClient({"a/b": COLLECTION_TYPE}, {("a/b", 2016): 3, ("a/b", 2022): 5})
    assert check_asset(client, EeAsset("x", ("a/b",), (2016, 2022))).ok


def test_years_required_on_a_plain_image_fails() -> None:
    result = check_asset(FakeClient({"a/b": "IMAGE"}), EeAsset("x", ("a/b",), (2022,)))
    assert not result.ok


def test_run_checks_ends_with_the_building_count() -> None:
    assets = (EeAsset("x", ("a/b",)),)
    results = run_checks(FakeClient({"a/b": "IMAGE"}, count=10.0), assets)
    assert [r.ok for r in results] == [True, True]
    assert "Building count" in results[-1].name


def test_non_positive_building_count_fails() -> None:
    results = run_checks(FakeClient({"a/b": "IMAGE"}, count=0.0), (EeAsset("x", ("a/b",)),))
    assert not results[-1].ok


def test_report_counts_failures() -> None:
    results = run_checks(FakeClient({}), (EeAsset("x", ("a/b",)),))
    report = format_report(results)
    assert "FAIL" in report
    assert report.endswith("1 ok, 1 failed")


def test_test_box_is_a_valid_cape_town_rectangle() -> None:
    box = CAPE_TOWN_BOX
    assert box.west < box.east
    assert box.south < box.north
    assert 18 < box.west < 19
    assert -35 < box.south < -33
