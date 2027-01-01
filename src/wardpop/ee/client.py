"""The real Earth Engine client. Needs the network and a signed-in user.

Everything here talks to Earth Engine and is exercised by live runs, not unit tests. The
logic that decides what to run lives in `check`, `tasks`, `upload` and `buildings`, which
are tested against fake clients.
"""

from collections.abc import Sequence
from typing import Any

import ee

from wardpop.config import (
    BUILDINGS_COUNT_BAND,
    BUILDINGS_HEIGHT_BAND,
    BUILDINGS_NATIVE_SCALE_M,
    BUILDINGS_PRESENCE_BAND,
    BUILDINGS_TEMPORAL_ID,
    BUILDINGS_V3_ID,
)
from wardpop.ee.buildings import Batch, BuildingParams
from wardpop.ee.check import BoundingBox
from wardpop.ee.pieces import row_point
from wardpop.ee.tasks import ACTIVE_STATES, TaskStatus
from wardpop.ee.upload import WardAssetSummary

AUTHENTICATE_COMMAND = "uv run earthengine authenticate"


class EeAuthError(Exception):
    """Earth Engine could not start because this machine is not signed in."""


class EeSetupError(Exception):
    """The Earth Engine project cannot hold assets yet. Needs the owner, in a browser."""


# IAM members that would make an asset readable outside the project.
PUBLIC_MEMBERS = frozenset({"allUsers", "allAuthenticatedUsers"})

ASSET_ROOT_HELP = (
    "The Earth Engine project has no usable asset folder (projects/<project>/assets), so "
    "nothing can be uploaded. The project owner needs to fix this in a browser; "
    "see docs/ee-setup.md."
)


def initialise(project: str) -> "RealEeClient":
    try:
        ee.Initialize(project=project)
    except ee.EEException as err:
        message = str(err)
        if "authenticate" in message.lower() or "credentials" in message.lower():
            raise EeAuthError(message) from err
        raise
    return RealEeClient(project)


def _year_filter(year: int) -> tuple[str, str]:
    return f"{year}-01-01", f"{year + 1}-01-01"


def building_image(params: BuildingParams, crs: str) -> ee.Image:
    """Per-pixel values times pixel area at `params.scale_m` in `crs`, ready to sum per ward.

    The image is evaluated at the output scale, so Earth Engine reads the layer's stored
    coarser levels (averages of the 0.5 m pixels) instead of every 0.5 m pixel. Reading native
    pixels cost about 20 EECU-seconds per km2 (13.6 EECU-hours for Cape Town alone), which the
    monthly budget cannot carry. Count and volume are averages times area, so they come out the
    same at any of these scales (Cape Town test box, 2 to 8 m: count within 0.1%, volume within
    0.04% of the native sum). Built area thresholds the averaged presence, so it does depend
    on scale: from 2 m to 8 m it fell 1.4% to 6% in Cape Town wards and 12% in a small town
    (T1.3, docs/notes/buildings-check.md). The threshold 0.5 was chosen at 8 m.

    Bands: building_count, built_area_m2 (presence at or above the threshold),
    building_volume_m3 (modelled building height times area, no threshold),
    building_volume_built_m3 (height times area over built pixels only), presence_area_m2
    (presence times area, no threshold), valid_area_m2 (pixels where all three bands have
    data), and height_built (height of built pixels, for the percentile).

    The height band is not zero outside buildings, so unmasked volume also sums height over
    open ground. Built volume keeps only the pixels counted in built area (decision F4).
    """
    start, end = _year_filter(params.year)
    native = ee.Projection(crs).atScale(BUILDINGS_NATIVE_SCALE_M)
    mosaic = (
        ee.ImageCollection(BUILDINGS_TEMPORAL_ID).filterDate(start, end).mosaic()
    ).setDefaultProjection(native)
    count = mosaic.select(BUILDINGS_COUNT_BAND)
    height = mosaic.select(BUILDINGS_HEIGHT_BAND)
    presence = mosaic.select(BUILDINGS_PRESENCE_BAND)
    built = presence.gte(params.presence_threshold)
    per_m2 = ee.Image.cat(
        count.divide(BUILDINGS_NATIVE_SCALE_M**2).rename("building_count"),
        built.rename("built_area_m2"),
        height.rename("building_volume_m3"),
        # Masked where height or presence has no data; unmask(0) below makes that 0, as for
        # the other sums, and valid_area_m2 shows the gap.
        height.multiply(built).rename("building_volume_built_m3"),
        presence.rename("presence_area_m2"),
        # Valid only where all three bands have data, so a gap in count or height shows up as
        # missing coverage instead of passing as zero buildings.
        count.mask().min(height.mask()).min(presence.mask()).gt(0).rename("valid_area_m2"),
    ).unmask(0)
    sums = per_m2.multiply(ee.Image.pixelArea())
    height_built = height.updateMask(built).rename("height_built")
    image: ee.Image = sums.addBands(height_built)
    return image


# Exported property name -> property written by the combined sum and percentile reducer.
REDUCER_OUTPUTS: dict[str, str] = {
    "building_count": "building_count_sum",
    "built_area_m2": "built_area_m2_sum",
    "building_volume_m3": "building_volume_m3_sum",
    "building_volume_built_m3": "building_volume_built_m3_sum",
    "presence_area_m2": "presence_area_m2_sum",
    "valid_area_m2": "valid_area_m2_sum",
    "height_p90_m": "height_built_p90",
}


def reduce_wards(wards: ee.FeatureCollection, params: BuildingParams, crs: str) -> Any:
    """One row per ward: sums, the 90th percentile of built height, and a centroid point."""
    stats = building_image(params, crs).reduceRegions(
        collection=wards,
        reducer=ee.Reducer.sum().combine(ee.Reducer.percentile([90]), sharedInputs=True),
        scale=params.scale_m,
        crs=crs,
        tileScale=4,
    )
    # Table exports to an asset refuse features without geometry, so each row carries its
    # ward's centroid: a single point, never the polygon.
    return stats.map(
        lambda f: ee.Feature(
            f.geometry().centroid(maxError=1),
            {"ward_id": f.get("ward_id")}
            | {name: f.get(source) for name, source in REDUCER_OUTPUTS.items()},
        )
    )


def _task_status(raw: dict[str, Any]) -> TaskStatus:
    eecu = raw.get("batch_eecu_usage_seconds")
    return TaskStatus(
        task_id=str(raw["id"]),
        state=str(raw["state"]),
        eecu_seconds=None if eecu is None else float(eecu),
        error=raw.get("error_message"),
    )


class RealEeClient:
    def __init__(self, project: str) -> None:
        self._root = f"projects/{project}/assets"

    def _abs(self, relative: str) -> str:
        return f"{self._root}/{relative}"

    def asset_exists(self, relative: str) -> bool:
        return self.asset_type(self._abs(relative)) is not None

    def ensure_folder(self, relative: str) -> None:
        if self.asset_exists(relative):
            return
        try:
            ee.data.createFolder(self._abs(relative))
        except ee.EEException as err:
            if "does not exist" in str(err) or "not found" in str(err).lower():
                raise EeSetupError(ASSET_ROOT_HELP) from err
            raise

    def find_active_task(self, description: str) -> TaskStatus | None:
        for task in ee.batch.Task.list():
            config = task.config or {}
            active = task.state in ACTIVE_STATES and task.id is not None
            if active and config.get("description") == description:
                return self.task_status(str(task.id))
        return None

    def find_completed_task(self, description: str) -> TaskStatus | None:
        for task in ee.batch.Task.list():  # newest first
            config = task.config or {}
            done = task.state == "COMPLETED" and task.id is not None
            if done and config.get("description") == description:
                return self.task_status(str(task.id))
        return None

    def task_status(self, task_id: str) -> TaskStatus:
        status = _task_status(ee.data.getTaskStatus(task_id)[0])
        if status.error is None:
            return status
        return TaskStatus(
            status.task_id, status.state, status.eecu_seconds, self.scrub(status.error)
        )

    def scrub(self, text: str) -> str:
        """Error text with the project ID replaced, safe to print or log."""
        return text.replace(self._root, "projects/<project>/assets")

    def start_ward_upload(
        self, features: list[dict[str, Any]], relative: str, description: str
    ) -> str:
        collection = ee.FeatureCollection(
            [
                ee.Feature(ee.Geometry(f["geometry"], "EPSG:4326", False), f["properties"])
                for f in features
            ]
        )
        task = ee.batch.Export.table.toAsset(
            collection=collection, description=description, assetId=self._abs(relative)
        )
        task.start()
        return str(task.id)

    def ward_asset_summary(self, relative: str) -> WardAssetSummary:
        areas = (
            ee.FeatureCollection(self._abs(relative))
            .map(
                lambda f: ee.Feature(
                    None,
                    {
                        "ward_id": f.get("ward_id"),
                        "area_km2": f.geometry().area(maxError=1).divide(1e6),
                    },
                )
            )
            .getInfo()["features"]
        )
        policy = ee.data.getIamPolicy(self._abs(relative))
        members = {m for b in policy.get("bindings", []) for m in b.get("members", [])}
        return WardAssetSummary(
            count=len(areas),
            area_km2={
                str(a["properties"]["ward_id"]): float(a["properties"]["area_km2"]) for a in areas
            },
            public=bool(members & PUBLIC_MEMBERS),
        )

    def start_building_export(self, batch: Batch) -> str:
        wards = (
            ee.FeatureCollection([ee.FeatureCollection(self._abs(a)) for a in batch.source_assets])
            .flatten()
            .filter(ee.Filter.inList("ward_id", list(batch.ward_ids)))
        )
        table = reduce_wards(wards, batch.params, batch.crs)
        task = ee.batch.Export.table.toAsset(
            collection=table, description=batch.description, assetId=self._abs(batch.output)
        )
        task.start()
        return str(task.id)

    def read_table(self, relative: str) -> list[dict[str, object]]:
        features = ee.FeatureCollection(self._abs(relative)).getInfo()["features"]
        return [dict(f["properties"]) for f in features]

    def start_atom_count(self, chunk: Any, params: BuildingParams) -> str:
        atoms = ee.FeatureCollection(
            [
                ee.Feature(
                    ee.Geometry(f["geometry"], "EPSG:4326", False),
                    {**f["properties"], "point": row_point(f["geometry"])},
                )
                for f in chunk.features
            ]
        )
        stats = (
            building_image(params, chunk.crs)
            .select(["building_count", "valid_area_m2"])
            .reduceRegions(
                collection=atoms,
                reducer=ee.Reducer.sum(),
                scale=params.scale_m,
                crs=chunk.crs,
                tileScale=4,
            )
        )
        rows = stats.map(
            # A point computed on the laptop: Earth Engine cannot take the centroid of a
            # zero-area atom.
            lambda f: ee.Feature(
                ee.Geometry.Point(f.get("point")),
                {
                    "atom_id": f.get("atom_id"),
                    "building_count": f.get("building_count"),
                    "valid_area_m2": f.get("valid_area_m2"),
                },
            )
        )
        task = ee.batch.Export.table.toAsset(
            collection=rows, description=chunk.description, assetId=self._abs(chunk.output)
        )
        task.start()
        return str(task.id)

    def start_group_export(self, batch: Any) -> str:
        """Reduce one feature group over one batch of wards and export the rows."""
        task = ee.batch.Export.table.toAsset(
            collection=self.group_table(batch),
            description=batch.description,
            assetId=self._abs(batch.output),
        )
        task.start()
        return str(task.id)

    def gridded_grid(self, product: Any) -> dict[str, object]:
        """Image count, CRS and nominal scale of a comparison product's selected image."""
        from wardpop.ee import gridded

        return gridded.grid_info(product)

    def start_gridded_export(self, batch: Any) -> str:
        """Sum one comparison product (T1.5) over one batch of wards and export the rows."""
        from wardpop.ee import gridded

        wards = (
            ee.FeatureCollection([ee.FeatureCollection(self._abs(a)) for a in batch.source_assets])
            .flatten()
            .filter(ee.Filter.inList("ward_id", list(batch.ward_ids)))
        )
        points = {w: list(p) for w, p in zip(batch.ward_ids, batch.points, strict=True)}
        task = ee.batch.Export.table.toAsset(
            collection=gridded.rows(batch.product, wards, points),
            description=batch.description,
            assetId=self._abs(batch.output),
        )
        task.start()
        return str(task.id)

    def group_table(self, batch: Any) -> Any:
        """The rows a group export writes: raw columns per ward, at a point inside the ward."""
        from wardpop.ee.feature_groups import MODULES

        group = batch.group
        module = MODULES[group.key]
        if group.key == "context_dense_2022":
            points = ee.FeatureCollection(
                [
                    ee.Feature(ee.Geometry.Point(list(p)), {"ward_id": w})
                    for w, p in zip(batch.ward_ids, batch.points, strict=True)
                ]
            )
            rows = module.rows(points, batch.crs)
        else:
            wards = (
                ee.FeatureCollection(
                    [ee.FeatureCollection(self._abs(a)) for a in batch.source_assets]
                )
                .flatten()
                .filter(ee.Filter.inList("ward_id", list(batch.ward_ids)))
            )
            if group.key == "v3_sizes":
                rows = module.rows(wards)
            else:
                rows = module.image(group.year).reduceRegions(
                    collection=wards,
                    reducer=ee.Reducer.sum(),
                    scale=group.scale_m,
                    crs=batch.crs,
                    tileScale=4,
                )
        # Each row gets a point computed on the laptop: table exports need a geometry, and the
        # ward polygon must not leave.
        where = ee.Dictionary(
            {w: list(p) for w, p in zip(batch.ward_ids, batch.points, strict=True)}
        )
        return rows.map(
            lambda f: ee.Feature(
                ee.Geometry.Point(where.get(f.get("ward_id"))),
                f.toDictionary(["ward_id", *group.raw_columns]),
            )
        )

    def raster_sums(
        self,
        geometry: dict[str, Any],
        crs: str,
        scale_m: float,
        thresholds: Sequence[float],
        year: int = 2022,
    ) -> dict[str, float]:
        """Count, volume and built area at several thresholds, same definitions as the extract."""
        params = BuildingParams(year=year, scale_m=scale_m)
        base = building_image(params, crs).select(["building_count", "building_volume_m3"])
        start, end = _year_filter(year)
        presence = (
            ee.ImageCollection(BUILDINGS_TEMPORAL_ID)
            .filterDate(start, end)
            .mosaic()
            .setDefaultProjection(ee.Projection(crs).atScale(BUILDINGS_NATIVE_SCALE_M))
            .select(BUILDINGS_PRESENCE_BAND)
        )
        built = [
            presence.gte(t)
            .unmask(0)
            .multiply(ee.Image.pixelArea())
            .rename(f"built_area_m2_t{round(t * 100)}")
            for t in thresholds
        ]
        result = base.addBands(ee.Image.cat(built)).reduceRegion(
            reducer=ee.Reducer.sum(),
            geometry=ee.Geometry(geometry, "EPSG:4326", False),
            crs=crs,
            scale=scale_m,
            maxPixels=10**11,
            tileScale=4,
        )
        return {str(k): float(v) for k, v in result.getInfo().items()}

    def band_sums(
        self, geometry: dict[str, Any], crs: str, scale_m: float, year: int = 2022
    ) -> dict[str, float | None]:
        """Every extract column over one ward, with the extract's own image and reducer."""
        params = BuildingParams(year=year, scale_m=scale_m)
        result = building_image(params, crs).reduceRegion(
            reducer=ee.Reducer.sum().combine(ee.Reducer.percentile([90]), sharedInputs=True),
            geometry=ee.Geometry(geometry, "EPSG:4326", False),
            crs=crs,
            scale=scale_m,
            maxPixels=10**11,
            tileScale=4,
        )
        info: dict[str, Any] = result.getInfo() or {}
        return {
            name: None if info.get(source) is None else float(info[source])
            for name, source in REDUCER_OUTPUTS.items()
        }

    def v3_summary(self, geometry: dict[str, Any], cuts: Sequence[float]) -> dict[str, float]:
        """Count and footprint area of V3 polygons whose centre point lies in the ward."""
        region = ee.Geometry(geometry, "EPSG:4326", False)
        centres = (
            ee.FeatureCollection(BUILDINGS_V3_ID)
            .filterBounds(region)
            .map(
                lambda f: ee.Feature(
                    ee.Geometry(f.get("longitude_latitude")),
                    {"confidence": f.get("confidence"), "area": f.get("area_in_meters")},
                )
            )
            .filterBounds(region)
        )
        stats = {}
        for cut in cuts:
            chosen = centres.filter(ee.Filter.gte("confidence", cut))
            stats[f"count_c{cut:g}"] = chosen.size()
            stats[f"area_m2_c{cut:g}"] = chosen.aggregate_sum("area")
        info: dict[str, Any] = ee.Dictionary(stats).getInfo() or {}
        return {k: float(v) for k, v in info.items()}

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
