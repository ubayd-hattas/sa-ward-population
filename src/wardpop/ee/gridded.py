"""Comparison products (T1.5, baseline B3): WorldPop and GHS-POP people summed in each 2020 ward.

These are comparisons only. They are never a model feature (decision M5): the columns are not
in the feature registry, the CSVs go to their own folder (`COMPARISON_DIR`), which the features
stage never reads, and a test checks both.

A gridded product stores a count of people per cell. Summing counts is only right on the
product's own grid. Read at a coarser scale, Earth Engine takes each output pixel from a
pyramid level that averages the cells below it, so a plain sum of counts shrinks by about the
ratio of pixel areas (a quarter per doubling). Read at a finer scale, each cell is repeated
and the sum grows. Either way the ward totals change without any error. So:

1. The reduction runs in the image's own projection at its own nominal scale, both passed by
   keyword, and each row reports the grid and scale it was read at. The laptop refuses rows
   read at a scale more than 1% from the documented native scale, in another CRS, on more than
   one grid, or with no grid. The same check runs once before any export (`preflight`), on the
   selected image's projection, which must also be the only image the selection matches.
   WorldPop names its grid by its EPSG code. GHS-POP's grid is Mollweide, which has no EPSG
   code, so Earth Engine reports no CRS code for it: it is named by the WKT of the asset's own
   projection instead (decision C12). The WKT names the coordinate system only, not the
   pixel origin, so it cannot show an off-grid read either: the count-versus-density check
   in `check_totals` catches that.
2. A second band, people per m2 (count over the native cell area) times the area of the
   output pixel, gives the same total at any scale. If the two province totals differ by more
   than 0.5%, the grid was not the native one and the rows are refused.

Asset facts, all from the Earth Engine catalog pages read on 25 November 2026:
- WorldPop Global2 R2025A: `WorldPop/GP/100m/R2025A/v1/pop`, an image collection with one image
  per country (`country`, ISO alpha-3) and year (`year`, 2015 to 2030), band `population`
  ("Estimated number of people residing in each grid cell"), pixel size 92.77 m. The CRS is
  from WorldPop's R2025A listing: "Geographic Coordinate System, WGS84", 3 arc-seconds,
  "number of people per pixel".
- GHS-POP R2023A: `JRC/GHSL/P2023A/GHS_POP`, epochs every 5 years from 1975 to 2020 and
  projections for 2025 and 2030, band `population_count` ("absolute number of inhabitants of
  the cell"), 100 m. The catalog page does not state the CRS. The first pilot (7 December
  2026) found that the projection reports no CRS code (Mollweide), so each row carries the
  projection's WKT. The WKT is recorded in the meta file and must be the same in every row.
"""

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

import ee
import pandera.errors
import pandera.polars as pa
import polars as pl
import shapely

from wardpop import config, schemas
from wardpop.ee.budget import check_budget
from wardpop.ee.buildings import eecu_projection
from wardpop.ee.tasks import ExportSpec, TaskClient, run_exports, short_hash
from wardpop.ee.upload import WardChunk

OUTPUT_FOLDER = f"{config.EE_ASSET_FOLDER}/comparison"
# Local CSVs. A folder of their own, so the features stage (which reads `EE_DIR` by file name)
# can never pick one up.
COMPARISON_DIR: Path = config.EE_DIR / "comparison"
BOUNDARY_YEAR = 2020
SCALE_TOLERANCE = 0.01  # read scale against the documented native scale
TOTAL_TOLERANCE = 0.005  # count sum against the density sum, per province
COVERAGE_MIN = 0.98
COVERAGE_MAX = 1.02
RAW_COLUMNS: tuple[str, ...] = ("people", "people_by_density", "valid_area_m2", "read_scale_m")


class GriddedError(Exception):
    """A comparison product's rows are incomplete, read off its grid, or inconsistent."""


@dataclass(frozen=True)
class Product:
    key: str
    version: str  # bump whenever the Earth Engine side or the raw columns change
    asset: str
    band: str
    year: int
    native_scale_m: float
    native_crs: str | None  # None: not documented; the CRS read is recorded instead
    # Image properties that pick one image from the collection. Empty: the year filter alone.
    properties: tuple[tuple[str, str | int], ...]
    # Whether the ward must be covered by unmasked cells. WorldPop's country rasters are
    # "constrained to settlement areas" (catalog), so masked cells there are not a gap.
    check_coverage: bool
    source_note: str
    eecu_per_km2_guess: float = 0.01  # used only to project cost before the first batch
    # How a row names the grid it was read on: the projection's CRS code, or its WKT for a
    # projection with no code (GHS-POP's Mollweide, decision C12). Not part of `key_hash`, so
    # WorldPop's outputs keep their names; a change here goes with a version bump.
    grid_from: Literal["crs", "wkt"] = "crs"

    @property
    def column(self) -> str:
        return f"{self.key}_people"

    def key_hash(self) -> str:
        return short_hash(
            self.key, self.version, self.asset, self.band, str(self.year), repr(self.properties)
        )


WORLDPOP = Product(
    key="worldpop_2022",
    version="1",
    asset="WorldPop/GP/100m/R2025A/v1/pop",
    band="population",
    year=2022,
    native_scale_m=92.77,
    native_crs="EPSG:4326",
    properties=(("country", "ZAF"), ("year", 2022)),
    check_coverage=False,
    source_note=(
        "WorldPop Global2 R2025A, 2022, South Africa image. Top-down: Census 2022 municipal "
        "totals spread to cells (docs/data-sources.md)"
    ),
)
GHS_POP = Product(
    key="ghspop_2020",
    version="2",  # 2: rows carry the projection's WKT (C12)
    asset="JRC/GHSL/P2023A/GHS_POP",
    band="population_count",
    year=2020,  # the latest estimated epoch; 2025 is a projection (docs/data-sources.md)
    native_scale_m=100.0,
    native_crs=None,
    properties=(),
    check_coverage=True,
    source_note="GHS-POP R2023A, 2020 epoch. Disaggregates CIESIN GPW v4.11 using GHSL built-up",
    grid_from="wkt",
)
PRODUCTS: dict[str, Product] = {p.key: p for p in (WORLDPOP, GHS_POP)}


@dataclass(frozen=True)
class GriddedBatch:
    product: Product
    province: str
    district: str
    ward_ids: tuple[str, ...]
    source_assets: tuple[str, ...]
    points: tuple[tuple[float, float], ...]  # a point inside each ward, same order as ward_ids

    @property
    def digest(self) -> str:
        return short_hash(self.product.key_hash(), *self.ward_ids, *self.source_assets)

    @property
    def output(self) -> str:
        return f"{OUTPUT_FOLDER}/{self.product.key}_{self.province}_{self.district}_{self.digest}"

    @property
    def description(self) -> str:
        return f"wardpop_{self.product.key}_{self.province}_{self.district}_{self.digest}"


class GriddedClient(TaskClient, Protocol):
    def ensure_folder(self, relative: str) -> None: ...

    def gridded_grid(self, product: "Product") -> dict[str, object]:
        """`grid_info` for the product: image count, and grid (CRS or WKT) and scale."""

    def start_gridded_export(self, batch: GriddedBatch) -> str: ...

    def read_table(self, relative: str) -> list[dict[str, object]]: ...


def plan_product(
    product: Product, wards: pl.DataFrame, province: str, chunks: list[WardChunk]
) -> list[GriddedBatch]:
    """One batch per district of the province, like the feature groups."""
    subset = wards.filter(pl.col("province") == province)
    sources = tuple(c.asset for c in chunks)
    batches = []
    for district in sorted(subset["district_code"].unique()):
        rows = subset.filter(pl.col("district_code") == district).sort("ward_id")
        inside = shapely.point_on_surface(shapely.from_wkb(rows["geometry"].to_numpy()))
        points = tuple(
            (float(x), float(y))
            for x, y in zip(shapely.get_x(inside), shapely.get_y(inside), strict=True)
        )
        batches.append(
            GriddedBatch(product, province, district, tuple(rows["ward_id"]), sources, points)
        )
    return batches


# --- Earth Engine side. Exercised by live runs only.


def selected(product: Product) -> Any:
    """The product's collection filtered to its year (and country). Must hold exactly 1 image."""
    collection = ee.ImageCollection(product.asset)
    if product.properties:
        for name, value in product.properties:
            collection = collection.filter(ee.Filter.eq(name, value))
    else:
        collection = collection.filterDate(f"{product.year}-01-01", f"{product.year + 1}-01-01")
    return collection


def native_image(product: Product) -> Any:
    """The one image of the product for its year (and country), its band only."""
    return ee.Image(selected(product).first()).select(product.band)


def grid_info(product: Product) -> dict[str, object]:
    """Image count, grid and nominal scale of the selected image: two small interactive reads.

    The grid is the CRS code, or for a product read by WKT the projection's WKT (`wkt`), asked
    for instead of the CRS so no missing code is ever put in the dictionary. The size is read
    first, so an empty or ambiguous selection never reaches `first()`.
    """
    images = int(selected(product).size().getInfo())
    if images != 1:
        return {"images": images}
    projection = native_image(product).projection()
    info: dict[str, object] = ee.Dictionary(_grid_fields(product, projection)).getInfo() or {}
    return {"images": images, **info}


def _grid_fields(product: Product, projection: Any) -> dict[str, Any]:
    """The projection facts the preflight and each row report: the grid and nominal scale."""
    if product.grid_from == "wkt":
        return {"wkt": projection.wkt(), "scale_m": projection.nominalScale()}
    return {"crs": projection.crs(), "scale_m": projection.nominalScale()}


def rows(product: Product, wards: Any, points: dict[str, list[float]]) -> Any:
    """Raw rows per ward, read on the product's own grid, each at a point inside its ward."""
    image = native_image(product)
    projection = image.projection()
    native_area = ee.Image.pixelArea().reproject(projection)
    people = image.unmask(0)
    bands = ee.Image.cat(
        people.rename("people"),
        # People per m2 of native cell, times the output pixel's area: the same total at any
        # scale, so a total that differs from `people` shows the grid was not the native one.
        people.divide(native_area).multiply(ee.Image.pixelArea()).rename("people_by_density"),
        image.mask().gt(0).unmask(0).multiply(ee.Image.pixelArea()).rename("valid_area_m2"),
    )
    stats = bands.reduceRegions(
        collection=wards,
        reducer=ee.Reducer.sum(),
        scale=projection.nominalScale(),
        crs=projection,
        tileScale=4,
    )
    where = ee.Dictionary(points)
    read = {f"read_{k}": v for k, v in _grid_fields(product, projection).items()}
    return stats.map(
        lambda f: ee.Feature(
            ee.Geometry.Point(where.get(f.get("ward_id"))),
            f.toDictionary(["ward_id", "people", "people_by_density", "valid_area_m2"]).combine(
                ee.Dictionary(read)
            ),
        )
    )


# --- Laptop side. Tested against fake clients.


def output_schema(product: Product) -> pa.DataFrameSchema:
    """`ward_id`, `boundary_year`, and the product's people: finite and not negative."""
    return pa.DataFrameSchema(
        {
            "ward_id": pa.Column(
                pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN), unique=True
            ),
            "boundary_year": pa.Column(pl.Int16, pa.Check.isin([BOUNDARY_YEAR])),
            product.column: pa.Column(
                pl.Float64,
                [
                    pa.Check(lambda s: s.lazyframe.select(pl.col(s.key).is_finite())),
                    pa.Check.ge(0.0),
                ],
            ),
        },
        strict=True,
        ordered=True,
        name=product.key,
    )


def wkt_name(wkt: str) -> str:
    """A short, stable name for a grid given as WKT: the start of the text's SHA-256."""
    return f"WKT sha256:{hashlib.sha256(wkt.strip().encode('utf-8')).hexdigest()[:16]}"


def grid_name(product: Product, row: Mapping[str, object]) -> str | None:
    """The grid a row was read on, or None if the row does not say.

    A CRS product names it by the `read_crs` code; a WKT product (GHS-POP) by its `read_wkt`
    text, shortened with `wkt_name`. A WKT product never falls back to a CRS code.
    """
    if product.grid_from == "wkt":
        wkt = row.get("read_wkt")
        return wkt_name(wkt) if isinstance(wkt, str) and wkt.strip() else None
    crs = row.get("read_crs")
    return str(crs) if crs else None


def check_grid(product: Product, rows_: list[dict[str, object]]) -> str:
    """Raise unless every row was read on one grid at the native scale. Returns its name.

    The per-row grid and scale confirm which grid the image was read on. They come from the
    image's projection, so they cannot show a read Earth Engine resampled; the count-versus-
    density check in `check_totals` is what catches an off-grid read.
    """
    if not rows_:
        raise GriddedError(f"{product.key}: no rows to check")
    what = "WKT projection" if product.grid_from == "wkt" else "CRS"
    names = [grid_name(product, r) for r in rows_]
    if any(n is None for n in names):
        raise GriddedError(f"{product.key}: a row reports no {what}, so its grid is unknown")
    crs_values = {str(n) for n in names}
    if len(crs_values) != 1:
        raise GriddedError(f"{product.key}: rows read in several {what} {sorted(crs_values)}")
    crs = crs_values.pop()
    if product.native_crs is not None and crs != product.native_crs:
        raise GriddedError(f"{product.key}: read in {crs}, native CRS is {product.native_crs}")
    for r in rows_:
        scale = r.get("read_scale_m")
        if not isinstance(scale, int | float) or (
            abs(float(scale) / product.native_scale_m - 1) > SCALE_TOLERANCE
        ):
            raise GriddedError(
                f"{product.key}: ward {r.get('ward_id')} read at {scale} m, native scale is "
                f"{product.native_scale_m:g} m; a sum of counts off the native grid is wrong"
            )
    return crs


def check_totals(product: Product, raw: pl.DataFrame) -> tuple[float, float]:
    """Raise if the count sum and the density sum disagree. Returns both totals."""
    counted = float(raw["people"].sum())
    by_density = float(raw["people_by_density"].sum())
    if by_density > 0 and abs(counted / by_density - 1) > TOTAL_TOLERANCE:
        raise GriddedError(
            f"{product.key}: the cell counts sum to {counted:,.0f} people but the density "
            f"band gives {by_density:,.0f}; the reduction did not read the native grid"
        )
    if by_density == 0 and counted != 0:
        raise GriddedError(f"{product.key}: counts sum to {counted:,.0f}, the density band to 0")
    return counted, by_density


def assemble(
    product: Product,
    rows_: list[dict[str, object]],
    wards: pl.DataFrame,
    province: str,
    ward_ids: list[str] | None = None,
) -> tuple[pl.DataFrame, dict[str, object]]:
    """Raw rows to the checked output table, and the facts for the meta file."""
    crs = check_grid(product, rows_)
    raw = pl.DataFrame(
        [{c: r.get(c) for c in ("ward_id", *RAW_COLUMNS)} for r in rows_],
        schema={"ward_id": pl.String, **{c: pl.Float64 for c in RAW_COLUMNS}},
    )
    expected = wards.filter(pl.col("province") == province)
    if ward_ids is not None:
        expected = expected.filter(pl.col("ward_id").is_in(ward_ids))
    if set(raw["ward_id"]) != set(expected["ward_id"]) or raw["ward_id"].n_unique() != raw.height:
        raise GriddedError(f"{product.key} {province}: ward codes differ from the ward table")
    empty = [c for c in RAW_COLUMNS if raw[c].null_count()]
    if empty:
        raise GriddedError(f"{product.key} {province}: empty values in {empty}")
    if product.check_coverage:
        cover = raw.join(expected.select("ward_id", "area_km2"), on="ward_id").with_columns(
            (pl.col("valid_area_m2") / (pl.col("area_km2") * 1e6)).alias("_cover")
        )
        off = cover.filter(~pl.col("_cover").is_between(COVERAGE_MIN, COVERAGE_MAX))
        if off.height:
            raise GriddedError(
                f"{product.key} {province}: {off.height} wards outside {COVERAGE_MIN:.0%} to "
                f"{COVERAGE_MAX:.0%} coverage, e.g. {off['ward_id'].to_list()[:5]}"
            )
    counted, by_density = check_totals(product, raw)
    table = raw.sort("ward_id").select(
        "ward_id",
        pl.lit(BOUNDARY_YEAR, dtype=pl.Int16).alias("boundary_year"),
        pl.col("people").alias(product.column),
    )
    try:
        validated: pl.DataFrame = output_schema(product).validate(table)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise GriddedError(f"{product.key} {province} failed its schema: {err}") from err
    facts: dict[str, object] = {
        "read_crs": crs,
        "people_total": counted,
        "people_total_by_density": by_density,
    }
    if product.grid_from == "wkt":  # the full text behind the short name, for the meta file
        facts["read_wkt"] = str(rows_[0].get("read_wkt")).strip()
    return validated, facts


def preflight(client: GriddedClient, product: Product, echo: Callable[[str], None] = print) -> str:
    """Before any export: exactly one image selected, read on one grid at the native scale.

    Uses the same `check_grid` as the exported rows, so a wrong image, CRS, grid or scale costs
    two small reads instead of a province of exports. Returns the grid's name. For a product
    read by WKT the WKT is echoed in full, so the run log shows which grid it is.
    """
    info = client.gridded_grid(product)
    images = info.get("images")
    if images != 1:
        raise GriddedError(
            f"{product.key}: the selection {product.properties or product.year} matches "
            f"{images} images in {product.asset}, not exactly 1"
        )
    row = {
        "ward_id": "(preflight)",
        "read_crs": info.get("crs"),
        "read_wkt": info.get("wkt"),
        "read_scale_m": info.get("scale_m"),
    }
    name = check_grid(product, [row])
    if product.grid_from == "wkt":
        echo(f"{product.key}: grid {name} is the asset's own projection, WKT: {info.get('wkt')}")
    return name


def output_paths(product: Product, province: str, out_dir: Path) -> tuple[Path, Path]:
    stem = f"{product.key}_{province}"
    return out_dir / f"{stem}.csv", out_dir / f"{stem}.meta.json"


def extract_product(
    client: GriddedClient,
    product: Product,
    wards: pl.DataFrame,
    province: str,
    chunks: list[WardChunk],
    out_dir: Path,
    log_path: Path,
    districts: list[str] | None = None,
    echo: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> Path | None:
    """Sum one product within each ward of a province, under the same guards as every extract.

    `check_budget` refuses before any task starts unless this month's meter reading is written
    down (decision C10) and the month's logged EECU plus this run's projection stays within the
    110-hour guard (C2).
    """
    batches = plan_product(product, wards, province, chunks)
    if districts:
        batches = [b for b in batches if b.district in districts]
        if not batches:
            raise GriddedError(f"{product.key} {province}: no districts {districts}")
    ids = [w for b in batches for w in b.ward_ids]
    km2 = float(wards.filter(pl.col("ward_id").is_in(ids))["area_km2"].sum())
    used = check_budget(log_path, km2 * product.eecu_per_km2_guess / 3600)
    echo(f"{product.key}: {len(batches)} batches, {km2:,.0f} km2; month so far {used:.1f} EECU-h")
    crs = preflight(client, product, echo)  # after the guards, as every Earth Engine read is
    echo(f"{product.key}: one image, read on {crs} at its native scale")
    client.ensure_folder(config.EE_ASSET_FOLDER)
    client.ensure_folder(OUTPUT_FOLDER)
    specs = [ExportSpec(b.description, b.output, _starter(client, b)) for b in batches]
    outcomes = run_exports(client, specs, log_path, sleep=sleep, echo=echo)
    for line in eecu_projection(batches, outcomes, wards, what="comparison product"):
        echo(f"{product.key}: {line}")
    rows_ = [r for b in batches for r in client.read_table(b.output)]
    table, facts = assemble(product, rows_, wards, province, ward_ids=ids if districts else None)
    if facts["read_crs"] != crs:
        raise GriddedError(
            f"{product.key} {province}: rows were read on {facts['read_crs']}, the preflight "
            f"found {crs}"
        )
    if districts:
        echo(f"{product.key}: pilot rows pass every check ({table.height} wards); no CSV written")
        return None
    csv_path, meta_path = output_paths(product, province, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    table.write_csv(csv_path)
    meta = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "purpose": "comparison only (baseline B3); never a model feature (decision M5)",
        "product": asdict(product),
        **facts,
        # Baseline B3 refuses a CSV that is not the one this meta describes.
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "batches": [
            {
                "district": b.district,
                "output_asset": b.output,
                "state": o.state,
                "eecu_seconds": o.eecu_seconds,
            }
            for b, o in zip(batches, outcomes, strict=True)
        ],
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return csv_path


def _starter(client: GriddedClient, batch: GriddedBatch) -> Callable[[], str]:
    def start() -> str:
        return client.start_gridded_export(batch)

    return start
