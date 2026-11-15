"""Smoke check: are the Earth Engine assets there, and does one real reduction run?

The logic only talks to an `EeClient`, so it is tested with a fake one and never needs a
network or a sign-in. The real client lives in `wardpop.ee.client`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from wardpop.config import BUILDINGS_TEMPORAL_ID, EE_ASSETS, EeAsset


@dataclass(frozen=True)
class BoundingBox:
    """A lon/lat rectangle in EPSG:4326."""

    west: float
    south: float
    east: float
    north: float


# About 1 km by 1 km of residential Cape Town (Observatory and Salt River), drawn by hand.
CAPE_TOWN_BOX = BoundingBox(west=18.465, south=-33.942, east=18.475, north=-33.932)

COLLECTION_TYPE = "IMAGE_COLLECTION"


class EeClient(Protocol):
    def asset_type(self, asset_id: str) -> str | None:
        """The Earth Engine asset type (for example `IMAGE_COLLECTION`), or None if missing."""

    def images_in_year(self, asset_id: str, year: int) -> int:
        """How many images of a collection fall inside the calendar year."""

    def building_count(self, box: BoundingBox, year: int) -> float:
        """Sum of the fractional building count band over the box, at the layer's native scale."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


def check_asset(client: EeClient, asset: EeAsset) -> CheckResult:
    """Confirm the first existing candidate ID, then that each required year has images."""
    found = next(
        ((c, t) for c in asset.candidates if (t := client.asset_type(c)) is not None), None
    )
    if found is None:
        return CheckResult(asset.name, False, f"not found: {', '.join(asset.candidates)}")
    asset_id, asset_type = found
    note = "" if asset_id == asset.candidates[0] else " (not the first listed ID, update config)"
    if not asset.years:
        return CheckResult(asset.name, True, f"{asset_id} [{asset_type}]{note}")
    if asset_type != COLLECTION_TYPE:
        return CheckResult(asset.name, False, f"{asset_id} is {asset_type}, but years are required")
    counts = {year: client.images_in_year(asset_id, year) for year in asset.years}
    missing = [year for year, n in counts.items() if n == 0]
    summary = ", ".join(f"{year}: {n} images" for year, n in counts.items())
    if missing:
        return CheckResult(asset.name, False, f"{asset_id} has no images for {missing} ({summary})")
    return CheckResult(asset.name, True, f"{asset_id} [{summary}]{note}")


def check_building_count(client: EeClient, box: BoundingBox, year: int) -> CheckResult:
    name = f"Building count in test box, {year}"
    total = client.building_count(box, year)
    if total <= 0:
        return CheckResult(name, False, f"sum is {total}, expected a positive number")
    detail = (
        f"raw sum of {BUILDINGS_TEMPORAL_ID} fractional count = {total:,.1f}. "
        "A smoke value only: how this maps to a building count is decided in T1.3."
    )
    return CheckResult(name, True, detail)


def run_checks(
    client: EeClient,
    assets: Sequence[EeAsset] = EE_ASSETS,
    box: BoundingBox = CAPE_TOWN_BOX,
    year: int = 2022,
) -> list[CheckResult]:
    results = [check_asset(client, asset) for asset in assets]
    results.append(check_building_count(client, box, year))
    return results


def format_report(results: Sequence[CheckResult]) -> str:
    lines = [f"{'ok  ' if r.ok else 'FAIL'}  {r.name}: {r.detail}" for r in results]
    failed = sum(1 for r in results if not r.ok)
    lines.append(f"{len(results) - failed} ok, {failed} failed")
    return "\n".join(lines)
