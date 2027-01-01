"""Cut ward vintages against each other on the laptop (method.md 3b, docs/notes/crosswalk-test.md).

Geometry is cut in EPSG:4326, where the stored ward tables are valid, and only polygonal parts
are kept. Areas are measured afterwards in the equal-area projection. Shapely and pyproj only:
GeoPandas stays in the ingest stage.

Two products:

- **Unchanged matches** per pair of vintages: an old ward and a new ward that differ by less
  than `UNCHANGED_M2` of symmetric difference. Their value moves with weight 1, uncounted.
- **Atoms**: all three vintages cut together, so each atom lies in exactly one 2011, one 2016
  and one 2020 ward. Buildings are counted once per atom; a pair's piece is a union of atoms.
"""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import polars as pl
import shapely
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon

from wardpop import config
from wardpop.wards import read_wards

UNCHANGED_M2 = 10_000.0  # 1 ha; fixed in docs/notes/crosswalk-test.md before counting
YEARS = (2011, 2016, 2020)

Geoms = npt.NDArray[np.object_]

_TO_EQUAL_AREA = Transformer.from_crs(config.STORED_CRS, config.EQUAL_AREA_CRS, always_xy=True)


@dataclass(frozen=True)
class Vintage:
    year: int
    ward_ids: npt.NDArray[np.str_]
    geoms: Geoms


def load_vintage(year: int) -> Vintage:
    wards = read_wards(year).sort("ward_id")
    return Vintage(
        year,
        np.array(wards["ward_id"].to_list(), dtype=str),
        shapely.from_wkb(wards["geometry"].to_numpy()),
    )


def projected(geoms: Geoms) -> Geoms:
    """Lon/lat geometries in the equal-area projection."""

    def project(xy: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        x, y = _TO_EQUAL_AREA.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    return np.asarray(shapely.transform(geoms, project), dtype=object)


def area_m2(geoms: Geoms) -> npt.NDArray[np.float64]:
    """Equal-area area of lon/lat geometries, in m2."""
    return np.asarray(shapely.area(projected(geoms)), dtype=np.float64)


def _polygon_parts(geom: shapely.Geometry) -> Iterator[Polygon]:
    if isinstance(geom, Polygon):
        if not geom.is_empty:
            yield geom
    elif isinstance(geom, MultiPolygon | GeometryCollection):
        for part in geom.geoms:
            yield from _polygon_parts(part)


def polygonal(geom: shapely.Geometry) -> shapely.Geometry | None:
    """The polygonal part of a cut, made valid; None when nothing polygonal is left."""
    if not shapely.is_valid(geom):
        geom = shapely.make_valid(geom)
    parts = list(_polygon_parts(geom))
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    merged = MultiPolygon(parts)
    return merged if merged.is_valid else shapely.union_all(parts)


THREADS = 6
THREAD_CHUNK = 64


def _threaded(op: Callable[[Geoms, Geoms], Geoms], a: Geoms, b: Geoms) -> Geoms:
    """A two-argument Shapely operation in chunks on threads. Shapely lets go of Python's lock
    while it works, so this only changes the speed: same results, same order."""
    starts = range(0, len(a), THREAD_CHUNK)
    with ThreadPoolExecutor(THREADS) as pool:
        parts = pool.map(lambda i: op(a[i : i + THREAD_CHUNK], b[i : i + THREAD_CHUNK]), starts)
        out = [np.asarray(p, dtype=object) for p in parts]
    return np.concatenate(out) if out else np.array([], dtype=object)


def overlay(a: Geoms, b: Geoms) -> tuple[npt.NDArray[np.intp], npt.NDArray[np.intp], Geoms]:
    """Every non-empty polygonal intersection of a geometry in `a` with one in `b`."""
    tree = STRtree(b)
    ia, ib = tree.query(a, predicate="intersects")
    cut = _threaded(shapely.intersection, a[ia], b[ib])
    kept = [polygonal(g) for g in cut]
    mask = np.array([g is not None for g in kept])
    geoms = np.array([g for g in kept if g is not None], dtype=object)
    return ia[mask], ib[mask], geoms


def unchanged_matches(
    old: Vintage,
    new: Vintage,
    tolerance_m2: float = UNCHANGED_M2,
    cuts: tuple[npt.NDArray[np.intp], npt.NDArray[np.intp], Geoms] | None = None,
) -> pl.DataFrame:
    """Old wards that one new ward reproduces to within `tolerance_m2` of symmetric difference.

    Columns: ward_id_<old year>, ward_id_<new year>, symdiff_m2. At most one row per old ward
    and per new ward. `cuts` is `overlay(old.geoms, new.geoms)` when the caller already has it.
    """
    io, inn, cut = overlay(old.geoms, new.geoms) if cuts is None else cuts
    best = (
        pl.DataFrame({"o": io, "n": inn, "shared": area_m2(cut)})
        .sort(["shared", "o", "n"], descending=[True, False, False])
        .unique("o", keep="first", maintain_order=True)
    )
    o = best["o"].to_numpy()
    n = best["n"].to_numpy()
    sym = area_m2(_threaded(shapely.symmetric_difference, old.geoms[o], new.geoms[n]))
    matches = pl.DataFrame(
        {
            f"ward_id_{old.year}": old.ward_ids[o],
            f"ward_id_{new.year}": new.ward_ids[n],
            "symdiff_m2": sym,
        }
    ).filter(pl.col("symdiff_m2") < tolerance_m2)
    # A new ward matched by two old wards cannot be unchanged for both; keep neither.
    dup = matches[f"ward_id_{new.year}"].is_duplicated()
    return matches.filter(~dup).sort(f"ward_id_{old.year}")


def build_atoms(v2011: Vintage, v2016: Vintage, v2020: Vintage) -> pl.DataFrame:
    """All three vintages cut together.

    Columns: atom_id, ward_id_2011, ward_id_2016, ward_id_2020, area_m2, geometry (WKB).
    """
    i16, i20, cut = overlay(v2016.geoms, v2020.geoms)
    i11, ipiece, atoms = overlay(v2011.geoms, cut)
    frame = pl.DataFrame(
        {
            "ward_id_2011": v2011.ward_ids[i11],
            "ward_id_2016": v2016.ward_ids[i16[ipiece]],
            "ward_id_2020": v2020.ward_ids[i20[ipiece]],
            "area_m2": area_m2(atoms),
            "geometry": pl.Series(list(shapely.to_wkb(atoms)), dtype=pl.Binary),
        }
    ).sort(["ward_id_2011", "ward_id_2016", "ward_id_2020"])
    return frame.with_row_index("atom_id").with_columns(
        pl.format("a{}", pl.col("atom_id")).alias("atom_id")
    )


def atoms_to_count(atoms: pl.DataFrame, matches: dict[tuple[int, int], pl.DataFrame]) -> pl.Series:
    """True for atoms in an old ward that is changed in at least one pair."""
    need = pl.lit(False)
    for (old, _new), m in matches.items():
        unchanged = m[f"ward_id_{old}"].to_list()
        need = need | ~pl.col(f"ward_id_{old}").is_in(unchanged)
    return atoms.select(need.alias("count")).to_series()


MAX_OUTSIDE_SHARE = 0.01  # amendment in docs/notes/crosswalk-test.md: drop atoms beyond this


def mislabelled_atoms(atoms: pl.DataFrame, vintages: dict[int, Vintage]) -> pl.DataFrame:
    """Atoms with more than 1% of their area outside one of their three labelled wards.

    The geometry library can return a faulty intersection that lies outside its inputs; such an
    atom double-counts area and points weights at a piece that does not exist.
    Columns: atom_id, outside_m2 (worst over the three vintages), outside_share.
    """
    geoms = shapely.from_wkb(atoms["geometry"].to_numpy())
    worst = np.zeros(len(geoms))
    for year, vintage in vintages.items():
        index = {w: i for i, w in enumerate(vintage.ward_ids)}
        wards = vintage.geoms[[index[w] for w in atoms[f"ward_id_{year}"]]]
        worst = np.maximum(worst, area_m2(_threaded(shapely.difference, geoms, wards)))
    area = atoms["area_m2"].to_numpy()
    share = np.divide(worst, area, out=np.zeros_like(worst), where=area > 0)
    return (
        pl.DataFrame({"atom_id": atoms["atom_id"], "outside_m2": worst, "outside_share": share})
        .filter(pl.col("outside_share") > MAX_OUTSIDE_SHARE)
        .sort("atom_id")
    )
