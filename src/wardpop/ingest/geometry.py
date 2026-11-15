"""Read the MDB ward boundary shapefiles into ward geometry tables.

Each zip is read from memory (pyogrio, through GeoPandas); nothing is extracted into
`data/raw`. For each file, in this order:

1. Read only the fields the pipeline needs. `Shape__Are` and `Shape__Len` are never read:
   they are measured in Web Mercator and are wrong as ground areas.
2. Require the source projection to be Web Mercator (EPSG:3857).
3. Drop duplicate records, but only when every copy is identical in geometry and attributes.
   Anything else raises: two different polygons with one code cannot be resolved here.
4. Repair invalid polygons in the source projection and keep only their polygonal parts.
5. Reproject to longitude and latitude (EPSG:4326) for storage, and repair again if needed.
6. Measure area in an Albers equal-area projection. Check it against the geodesic area on the
   WGS 84 ellipsoid, an independent calculation that uses no projection at all.
7. Derive municipality, district and province from the attributes and check them against the
   ward code, whose digits carry the same information.

GeoPandas is used only in the ingest stage. Later stages read the stored GeoParquet files,
whose geometry column is plain WKB and readable without GeoPandas.
"""

import io
import re
import warnings
from collections.abc import Iterator
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import numpy.typing as npt
import pandas as pd
import pandera.errors
import polars as pl
import shapely
from pyproj import Geod
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon

from wardpop import config, schemas
from wardpop.ingest.raw import IngestError, RawFile
from wardpop.ingest.report import IngestResult, gap, sample
from wardpop.ingest.spreadsheets import PROVINCE_DIGIT

SOURCE_EPSG = 3857
AREA_TOLERANCE = 0.001  # relative gap allowed between equal-area and geodesic area
REPAIR_TOLERANCE = 1e-6  # relative area change a geometry repair may cause
CROSS_VINTAGE_AREA_TOLERANCE = 1e-6  # same country outline; the real spread is about 1e-8
SA_BOUNDS = (16.0, -35.5, 33.5, -22.0)  # lon/lat box with a margin around the ward data
WARD_ID = re.compile(r"^[1-9]\d{7}$")
GEOD = Geod(ellps="WGS84")

PROVINCE_NAMES: dict[str, str] = {
    "Western Cape": "WC",
    "Eastern Cape": "EC",
    "Northern Cape": "NC",
    "Free State": "FS",
    "KwaZulu-Natal": "KZN",
    "North West": "NW",
    "Gauteng": "GT",
    "Mpumalanga": "MP",
    "Limpopo": "LIM",
}


@dataclass(frozen=True)
class WardFileSpec:
    """Where each needed attribute lives in one boundary file."""

    logical_name: str
    table: str
    boundary_year: int
    ward_no: str
    muni: str
    district: str
    province: str  # a province name in 2020, a letter code ("WC") in 2016 and 2011
    # The delimitation the municipality and district attributes belong to. In the 2011 file
    # they are 2016 codes (each 2011 ward is labelled with the 2016 municipality it lies in),
    # so they are not 2011 parents and are not copied into the 2011 table.
    parent_codes_year: int

    @property
    def label(self) -> str:
        return f"wards {self.boundary_year}"

    @property
    def fields(self) -> list[str]:
        return ["WardID", self.ward_no, self.muni, self.district, self.province]


WARD_FILES: tuple[WardFileSpec, ...] = (
    WardFileSpec(
        "mdb_wards_2020_shapefile",
        "wards_2020",
        2020,
        "WardNo",
        "CAT_B",
        "DistrictCo",
        "Province",
        2020,
    ),
    WardFileSpec(
        "mdb_wards_2016_shapefile",
        "wards_2016",
        2016,
        "WardNumber",
        "LocalMunic",
        "DistrictMu",
        "ProvinceCo",
        2016,
    ),
    WardFileSpec(
        "mdb_wards_2011_shapefile",
        "wards_2011",
        2011,
        "WardNumber",
        "LocalMunic",
        "DistrictMu",
        "ProvinceCo",
        2016,
    ),
)

Geometries = npt.NDArray[np.object_]


def _read(raw: RawFile, spec: WardFileSpec, result: IngestResult) -> gpd.GeoDataFrame:
    """Read the needed fields from the zip bytes. Notes GDAL's winding-order correction."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        gdf = gpd.read_file(io.BytesIO(raw.data), columns=spec.fields, engine="pyogrio")
    winding = [w for w in caught if "winding order" in str(w.message)]
    for w in caught:
        if w not in winding:
            warnings.warn(str(w.message), w.category, stacklevel=2)
    if winding:
        result.notes.append(
            f"{spec.label}: GDAL reversed the ring order of some polygons while reading "
            "(the shapefile stores some rings the wrong way round; shapes are unchanged)"
        )
    missing = [f for f in spec.fields if f not in gdf.columns]
    if missing:
        raise IngestError(f"{raw.entry.file}: missing fields {missing}")
    if gdf.crs is None or gdf.crs.to_epsg() != SOURCE_EPSG:
        raise IngestError(f"{raw.entry.file}: projection is {gdf.crs}, expected EPSG:3857")
    if bool(gdf.geometry.isna().any()) or bool(gdf.geometry.is_empty.any()):
        raise IngestError(f"{raw.entry.file}: records with no geometry")
    return gdf


def _text(value: object, where: str, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise IngestError(f"{where}: {what} {value!r} is not text")
    return value.strip()


def _ward_no(value: object, where: str) -> int:
    """2020 stores the ward number as an integer, 2016 and 2011 as text."""
    if isinstance(value, bool):
        raise IngestError(f"{where}: ward number {value!r}")
    if isinstance(value, int | np.integer):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise IngestError(f"{where}: ward number {value!r} is not a whole number")


def _province(value: str, where: str) -> str:
    """Province letter code from a name ('Western Cape') or a code ('WC')."""
    if value in PROVINCE_NAMES:
        return PROVINCE_NAMES[value]
    if value in PROVINCE_DIGIT:
        return value
    raise IngestError(f"{where}: unknown province {value!r}")


def _drop_exact_duplicates(
    gdf: gpd.GeoDataFrame, spec: WardFileSpec, result: IngestResult
) -> gpd.GeoDataFrame:
    later_mask = gdf["ward_id"].duplicated(keep="first")
    if not bool(later_mask.any()):
        result.check(f"{spec.label}: duplicate records", True, "none")
        return gdf
    first = gdf[~later_mask]
    later = gdf[later_mask]
    reference = first.set_index("ward_id").loc[later["ward_id"]]
    attrs = spec.fields[1:]
    same_attrs = (
        later[attrs].astype(str).to_numpy() == reference[attrs].astype(str).to_numpy()
    ).all(axis=1)
    same_geometry = shapely.equals_exact(
        np.asarray(later.geometry.array), np.asarray(reference.geometry.array), tolerance=0
    )
    different = sorted(later["ward_id"][~(same_attrs & same_geometry)])
    if different:
        raise IngestError(
            f"{spec.label}: ward codes repeated with different content {sample(different)}"
        )
    copies = sorted(set(gdf["ward_id"].value_counts()[later["ward_id"].unique()]))
    result.check(
        f"{spec.label}: duplicate records are exact copies (geometry point for point)",
        True,
        f"{len(later):,} copies dropped, first kept; each repeated code appears {copies} times",
    )
    return first.reset_index(drop=True)


def _polygon_parts(geom: shapely.Geometry) -> Iterator[Polygon]:
    if isinstance(geom, Polygon):
        if not geom.is_empty:
            yield geom
    elif isinstance(geom, MultiPolygon | GeometryCollection):
        for part in geom.geoms:
            yield from _polygon_parts(part)


def polygonal(geom: shapely.Geometry) -> shapely.Geometry:
    """The polygonal part of a repaired geometry; slivers reduced to lines or points go."""
    parts = list(_polygon_parts(geom))
    if not parts:
        raise IngestError("a repaired geometry has no polygonal part left")
    if len(parts) == 1:
        return parts[0]
    merged = MultiPolygon(parts)
    return merged if merged.is_valid else shapely.union_all(parts)


def _repair(
    geometries: Geometries, ward_ids: list[str], label: str, where: str, result: IngestResult
) -> Geometries:
    invalid = ~shapely.is_valid(geometries)
    out = geometries.copy()
    change = 0.0
    if invalid.any():
        before = shapely.area(geometries[invalid])
        fixed = np.array(
            [polygonal(shapely.make_valid(g)) for g in geometries[invalid]], dtype=object
        )
        # A zero-area source polygon (a bow tie) has no meaningful relative change: fail it.
        relative = np.divide(
            np.abs(shapely.area(fixed) - before),
            before,
            out=np.full(before.shape, np.inf),
            where=before > 0,
        )
        change = float(np.max(relative))
        out[invalid] = fixed
    types = shapely.get_type_id(out)
    ok = (
        bool(shapely.is_valid(out).all())
        and bool(np.isin(types, [3, 6]).all())  # Polygon, MultiPolygon
        and not bool(shapely.is_empty(out).any())
        and change <= REPAIR_TOLERANCE
    )
    repaired = [w for w, bad in zip(ward_ids, invalid, strict=True) if bad]
    result.check(
        f"{label}: every geometry is a valid polygon {where}",
        ok,
        f"{len(repaired)} repaired {sample(repaired)}, largest area change {gap(change)}",
    )
    return out


def geodesic_area_km2(geometries: Geometries) -> npt.NDArray[np.float64]:
    """Area on the WGS 84 ellipsoid from lon/lat coordinates, with no projection involved.

    pyproj returns a signed area that depends on ring direction, so rings are first oriented
    the same way (shells counter-clockwise, holes clockwise).
    """
    oriented = shapely.orient_polygons(geometries)
    return np.array([GEOD.geometry_area_perimeter(g)[0] / 1e6 for g in oriented])


def equal_area_km2(geometries: Geometries, crs: str) -> npt.NDArray[np.float64]:
    """Area after projecting `geometries` (in `crs`) to the equal-area projection."""
    projected = gpd.GeoSeries(geometries, crs=crs).to_crs(config.EQUAL_AREA_CRS)
    return np.asarray(projected.area.to_numpy(), dtype=np.float64) / 1e6


@dataclass(frozen=True)
class WardBoundaries:
    table: gpd.GeoDataFrame
    attribute_munis: set[str]  # municipality codes as written in the file, of any vintage


def read_ward_boundaries(raw: RawFile, spec: WardFileSpec, result: IngestResult) -> WardBoundaries:
    label = spec.label
    gdf = _read(raw, spec, result)
    fields = raw.entry.fields
    result.check(
        f"{label}: record count",
        len(gdf) == fields["records"],
        f"{len(gdf):,} (manifest {fields['records']:,})",
    )

    gdf["ward_id"] = [
        _text(v, f"{label} record {i}", "WardID") for i, v in enumerate(gdf["WardID"])
    ]
    bad_ids = [w for w in gdf["ward_id"] if not WARD_ID.match(w)]
    if bad_ids:
        raise IngestError(f"{label}: ward codes that are not 8 digits {sample(bad_ids)}")
    gdf = _drop_exact_duplicates(gdf, spec, result)
    result.check(
        f"{label}: unique ward codes",
        len(gdf) == fields["unique_ward_ids"],
        f"{len(gdf):,} (manifest {fields['unique_ward_ids']:,})",
    )
    ward_ids = list(gdf["ward_id"])

    source = _repair(np.asarray(gdf.geometry.array), ward_ids, label, "in EPSG:3857", result)
    lonlat = np.asarray(gpd.GeoSeries(source, crs=gdf.crs).to_crs(config.STORED_CRS).array)
    stored = _repair(lonlat, ward_ids, label, "after reprojection to EPSG:4326", result)

    area = equal_area_km2(stored, config.STORED_CRS)
    geodesic = geodesic_area_km2(stored)
    relative = np.abs(area - geodesic) / geodesic
    result.check(
        f"{label}: equal-area and geodesic areas agree",
        float(relative.max()) <= AREA_TOLERANCE,
        f"largest relative gap {gap(float(relative.max()))}, total {area.sum():,.0f} km2",
    )
    minx, miny, maxx, maxy = shapely.total_bounds(stored)
    inside = minx >= SA_BOUNDS[0] and miny >= SA_BOUNDS[1]
    inside = inside and maxx <= SA_BOUNDS[2] and maxy <= SA_BOUNDS[3]
    result.check(
        f"{label}: all wards lie inside South Africa's bounding box",
        bool(inside),
        f"lon {minx:.2f} to {maxx:.2f}, lat {miny:.2f} to {maxy:.2f}",
    )

    where = [f"{label} ward {w}" for w in ward_ids]
    ward_no = [_ward_no(v, at) for v, at in zip(gdf[spec.ward_no], where, strict=True)]
    wrong_no = [w for w, n in zip(ward_ids, ward_no, strict=True) if n != int(w[5:])]
    result.check(
        f"{label}: ward number equals digits 6 to 8 of the code",
        not wrong_no,
        f"mismatches {sample(wrong_no)}",
    )
    province = [
        _province(_text(v, at, "province"), at)
        for v, at in zip(gdf[spec.province], where, strict=True)
    ]
    province_code = [PROVINCE_DIGIT[p] for p in province]
    wrong_province = [w for w, d in zip(ward_ids, province_code, strict=True) if d != w[0]]
    result.check(
        f"{label}: province attribute matches the first digit of the code",
        not wrong_province,
        f"mismatches {sample(wrong_province)}",
    )
    muni = [_text(v, at, "municipality") for v, at in zip(gdf[spec.muni], where, strict=True)]
    district = [_text(v, at, "district") for v, at in zip(gdf[spec.district], where, strict=True)]
    pairs = {(w[:5], m) for w, m in zip(ward_ids, muni, strict=True)}
    prefixes = {p for p, _ in pairs}
    munis = {m for _, m in pairs}
    own_parents = spec.parent_codes_year == spec.boundary_year
    if own_parents:
        result.check(
            f"{label}: municipality codes and 5-digit ward prefixes match one to one",
            len(pairs) == len(prefixes) == len(munis),
            f"{len(munis)} municipalities, {len(prefixes)} prefixes",
        )
    else:
        result.notes.append(
            f"{label}: the file's municipality and district attributes are "
            f"{spec.parent_codes_year} codes ({len(munis)} municipalities against "
            f"{len(prefixes)} ward-code prefixes), so muni_code and district_code are left "
            f"empty; digits 1 to 5 of ward_id identify the {spec.boundary_year} municipality"
        )
    empty: list[str | None] = [None] * len(ward_ids)

    table = gpd.GeoDataFrame(
        {
            "ward_id": pd.Series(ward_ids, dtype=str),
            "boundary_year": pd.Series([spec.boundary_year] * len(ward_ids), dtype="int16"),
            "ward_no": pd.Series(ward_no, dtype="int16"),
            "muni_code": pd.Series(muni if own_parents else empty, dtype=str),
            "district_code": pd.Series(district if own_parents else empty, dtype=str),
            "province_code": pd.Series(province_code, dtype=str),
            "province": pd.Series(province, dtype=str),
            "area_km2": pd.Series(area, dtype="float64"),
        },
        geometry=gpd.GeoSeries(stored, crs=config.STORED_CRS),
    )
    return WardBoundaries(table, munis)


def as_polars(gdf: gpd.GeoDataFrame) -> pl.DataFrame:
    """Attributes plus geometry as WKB: what a later stage sees when it reads the file."""
    attrs = pl.from_pandas(pd.DataFrame(gdf.drop(columns="geometry")))
    wkb = shapely.to_wkb(np.asarray(gdf.geometry.array))
    return attrs.with_columns(pl.Series("geometry", list(wkb), dtype=pl.Binary))


def validate_wards(gdf: gpd.GeoDataFrame, spec: WardFileSpec) -> None:
    own_parents = spec.parent_codes_year == spec.boundary_year
    if schemas.WARD_PARENT_CODES[spec.boundary_year] != own_parents:
        raise IngestError(f"{spec.label}: schema and reader disagree on parent codes")
    schema = schemas.wards_schema(spec.boundary_year)
    try:
        schema.validate(as_polars(gdf))
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise IngestError(f"{schema.name} failed its schema: {err}") from err


def cross_checks(
    boundaries: dict[int, WardBoundaries],
    population: dict[int, pl.DataFrame],
    municipal_2022: pl.DataFrame,
    result: IngestResult,
) -> None:
    """Checks between a boundary file and the tables of the same vintage.

    One check compares code lists across vintages, never wards: the 2011 file's municipality
    attribute must consist of 2016 municipality codes only.
    """
    wards = {year: b.table for year, b in boundaries.items()}
    for spec in WARD_FILES:
        if spec.parent_codes_year == spec.boundary_year:
            continue
        written = boundaries[spec.boundary_year].attribute_munis
        known = set(wards[spec.parent_codes_year]["muni_code"])
        result.check(
            f"{spec.label}: municipality attribute holds exactly the "
            f"{spec.parent_codes_year} municipality codes",
            written == known,
            f"{len(written)} codes; not {spec.parent_codes_year} codes {sample(written - known)}, "
            f"{spec.parent_codes_year} codes missing {sample(known - written)}",
        )
    for year, gdf in wards.items():
        boundary, table = set(gdf["ward_id"]), set(population[year]["ward_id"])
        only_boundary, only_table = boundary - table, table - boundary
        result.check(
            f"wards {year}: codes match the population table of the same vintage",
            not only_boundary and not only_table,
            f"{len(boundary & table):,} shared; only in boundary file {sample(only_boundary)}, "
            f"only in population table {sample(only_table)}",
        )

    # 2020 parents against the 2022 municipal sheet (same 2020 delimitation). This is also an
    # independent check of the metro ward prefixes used when the municipal table was built.
    parents = pl.from_pandas(
        pd.DataFrame(wards[2020][["ward_id", "muni_code", "district_code", "province_code"]])
    ).with_columns(pl.col("ward_id").str.slice(0, 5).alias("ward_prefix"))
    joined = parents.join(
        municipal_2022.select("ward_prefix", "muni_code", "district_code", "province_code"),
        on="ward_prefix",
        how="left",
        suffix="_sheet",
    )
    disagree = joined.filter(
        (pl.col("muni_code") != pl.col("muni_code_sheet"))
        | (pl.col("district_code") != pl.col("district_code_sheet"))
        | (pl.col("province_code") != pl.col("province_code_sheet"))
        | pl.col("muni_code_sheet").is_null()
    )
    result.check(
        "wards 2020: municipality, district and province agree with the 2022 municipal sheet",
        disagree.height == 0,
        f"{joined['muni_code'].n_unique()} municipalities; disagreeing wards "
        f"{sample(list(disagree['ward_id']))}",
    )

    totals = {year: float(gdf["area_km2"].sum()) for year, gdf in wards.items()}
    spread = max(totals.values()) / min(totals.values()) - 1
    result.check(
        "Total ward area agrees across the 2020, 2016 and 2011 boundary files",
        spread <= CROSS_VINTAGE_AREA_TOLERANCE,
        ", ".join(f"{y}: {a:,.0f} km2" for y, a in totals.items()) + f" (spread {gap(spread)})",
    )
