"""The real Earth Engine client. Needs the network and a signed-in user."""

import ee

from wardpop.config import BUILDINGS_COUNT_BAND, BUILDINGS_TEMPORAL_ID
from wardpop.ee.check import BoundingBox

AUTHENTICATE_COMMAND = "uv run earthengine authenticate"


class EeAuthError(Exception):
    """Earth Engine could not start because this machine is not signed in."""


def initialise(project: str) -> "RealEeClient":
    try:
        ee.Initialize(project=project)
    except ee.EEException as err:
        message = str(err)
        if "authenticate" in message.lower() or "credentials" in message.lower():
            raise EeAuthError(message) from err
        raise
    return RealEeClient()


def _year_filter(year: int) -> tuple[str, str]:
    return f"{year}-01-01", f"{year + 1}-01-01"


class RealEeClient:
    def asset_type(self, asset_id: str) -> str | None:
        try:
            info = ee.data.getAsset(asset_id)
        except ee.EEException as err:
            if "not found" in str(err).lower() or "does not exist" in str(err).lower():
                return None
            raise
        return str(info["type"])

    def images_in_year(self, asset_id: str, year: int) -> int:
        start, end = _year_filter(year)
        return int(ee.ImageCollection(asset_id).filterDate(start, end).size().getInfo())

    def building_count(self, box: BoundingBox, year: int) -> float:
        start, end = _year_filter(year)
        tiles = ee.ImageCollection(BUILDINGS_TEMPORAL_ID).filterDate(start, end)
        band = tiles.select(BUILDINGS_COUNT_BAND)
        region = ee.Geometry.Rectangle(
            [box.west, box.south, box.east, box.north], proj="EPSG:4326", geodesic=False
        )
        # Reduce at the layer's own projection, set explicitly, so the sum does not depend
        # on a default projection that a mosaic would not have. The collection covers several
        # continents and many UTM zones, so the projection must come from a tile under the box:
        # `band.first()` is in Brazil. Tiles in other zones overlap the box edge, so the tile
        # holding the box centre is used.
        centre = ee.Geometry.Point([(box.west + box.east) / 2, (box.south + box.north) / 2])
        projection = band.filterBounds(centre).first().projection()
        result = band.mosaic().reduceRegion(
            reducer=ee.Reducer.sum(),
            geometry=region,
            scale=projection.nominalScale(),
            crs=projection,
            maxPixels=10**9,
        )
        return float(result.get(BUILDINGS_COUNT_BAND).getInfo())
