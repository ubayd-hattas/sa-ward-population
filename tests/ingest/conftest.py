"""Builders for invented raw files in the real layouts, and a complete fake `data/raw`.

All numbers are made up. The fake world is one province with one metro (CPT) and one district
(DC1) holding two local municipalities (WC011, WC012), five 2020 wards, four 2016 wards and
three 2011 wards. Each vintage's wards are vertical strips of the same one-degree box, so the
three boundary files cover the same area, as the real ones do.
"""

import hashlib
import io
import json
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import pytest
import shapely.affinity
from openpyxl import Workbook
from shapely.geometry import Polygon, box

from wardpop.schemas import AGE_BAND_LABELS

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"

WARDS_2020 = ("19100001", "19100002", "10101001", "10101002", "10102001")
WARDS_2016 = ("19100001", "19100002", "10101001", "10101003")
WARDS_2011 = ("10101001", "10101002", "19100001")


BOX = (18.0, -34.0, 19.0, -33.0)  # lon/lat, inside the Western Cape


def strips(n: int) -> list[Polygon]:
    """n vertical strips that together cover BOX exactly."""
    minx, miny, maxx, maxy = BOX
    width = (maxx - minx) / n
    return [box(minx + i * width, miny, minx + (i + 1) * width, maxy) for i in range(n)]


def with_spike(strip: Polygon) -> Polygon:
    """The strip with a zero-width spike on its right edge: invalid, but no area to lose."""
    minx, miny, maxx, maxy = strip.bounds
    mid = (miny + maxy) / 2
    return Polygon(
        [
            (minx, miny),
            (maxx, miny),
            (maxx, mid),
            (maxx + 0.1, mid),
            (maxx, mid),
            (maxx, maxy),
            (minx, maxy),
        ]
    )


def shapefile_zip(
    records: list[dict[str, object]],
    geometries: list[Polygon],
    stem: str,
    work: Path,
    crs: str = "EPSG:3857",
) -> bytes:
    """A zipped shapefile like the MDB downloads. Geometries are given in lon/lat."""
    gdf = gpd.GeoDataFrame(records, geometry=geometries, crs="EPSG:4326").to_crs(crs)
    folder = work / stem
    folder.mkdir(parents=True)
    gdf.to_file(folder / f"{stem}.shp", driver="ESRI Shapefile", engine="pyogrio")
    return make_zip({f.name: f.read_bytes() for f in sorted(folder.iterdir())})


def boundary_files(
    work: Path, corrupt: str | None
) -> list[tuple[str, str, bytes, dict[str, object]]]:
    parent = {"19100": ("CPT", "CPT"), "10101": ("WC011", "DC1"), "10102": ("WC012", "DC1")}

    wards20 = [
        w for w in WARDS_2020 if not (corrupt == "boundary_missing_ward" and w == "10102001")
    ]
    rec20: list[dict[str, object]] = []
    for w in wards20:
        muni, district = parent[w[:5]]
        if corrupt == "wrong_parent" and w == "10101002":
            muni = "WC012"
        rec20.append(
            {
                "Province": "Western Cape",
                "Municipali": f"{muni} name",
                "CAT_B": muni,
                "WardNo": int(w[5:]),
                "District": f"{district} name",
                "DistrictCo": district,
                "WardID": w,
                "WardLabel": f"{muni}_{int(w[5:])}",
            }
        )
    geom20: list[Polygon] = strips(len(WARDS_2020))[: len(wards20)]
    if corrupt == "small_hole":  # about 1 km2 out of 10,600: a lost part or a filled hole
        x, y = geom20[0].centroid.coords[0]
        geom20[0] = Polygon(
            geom20[0].exterior.coords,
            [box(x - 0.005, y - 0.005, x + 0.005, y + 0.005).exterior.coords],
        )
    if corrupt == "bow_tie":  # self-crossing ring with zero signed area: cannot be repaired
        minx, miny, maxx, maxy = geom20[-1].bounds
        geom20[-1] = Polygon([(minx, miny), (maxx, maxy), (maxx, miny), (minx, maxy)])

    def old(wards: tuple[str, ...], year: int) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for i, w in enumerate(wards):
            number = str(int(w[5:]))
            if corrupt == "wrong_ward_no" and year == 2016 and w == "10101003":
                number = "4"
            # 2011 records carry 2016 municipality codes, as in the real file.
            muni, district = parent[w[:5]]
            province = "EC" if corrupt == "wrong_province" and year == 2016 and i == 3 else "WC"
            if corrupt == "foreign_2011_code" and year == 2011 and i == 0:
                muni = "WC099"
            out.append(
                {
                    "OBJECTID": i + 1,
                    "ProvinceCo": province,
                    "ProvinceNa": "Western Cape",
                    "LocalMunic": muni,
                    "WardNumber": number,
                    "WardID": w,
                    "LocalMun_1": "name",
                    "DistrictMu": district,
                    "District_1": "name",
                    "Year": year,
                    "Shape__Are": 1.0e9,
                    "Shape__Len": 1.0,
                }
            )
        return out

    rec16, geom16 = old(WARDS_2016, 2016), strips(len(WARDS_2016))
    if corrupt == "outside_box":  # the same strips 20 degrees east: same area, wrong place
        geom16 = [shapely.affinity.translate(g, xoff=20.0) for g in geom16]
    rec11, geom11 = old(WARDS_2011, 2011), strips(len(WARDS_2011))
    geom11[1] = with_spike(geom11[1])
    # Every 2011 record is stored twice, exact copies apart from OBJECTID.
    twice = [{**r, "OBJECTID": r["OBJECTID"] + len(rec11)} for r in rec11]
    if corrupt == "duplicate_differs":
        twice[0]["DistrictMu"] = "DC2"
    copies = list(geom11)
    if corrupt == "duplicate_geometry_differs":
        copies[0] = shapely.affinity.translate(copies[0], xoff=1e-6)
    rec11, geom11 = rec11 + twice, geom11 + copies

    def entry(records: list[dict[str, object]], year: int) -> dict[str, object]:
        return {
            "boundary_year": year,
            "records": len(records),
            "unique_ward_ids": len({r["WardID"] for r in records}),
        }

    crs16 = "EPSG:4326" if corrupt == "wrong_crs" else "EPSG:3857"
    return [
        (
            "MDB_Wards_2020_test.zip",
            "mdb_wards_2020_shapefile",
            shapefile_zip(rec20, geom20, "MDB_Wards_2020", work),
            entry(rec20, 2020),
        ),
        (
            "MDBWard2016.zip",
            "mdb_wards_2016_shapefile",
            shapefile_zip(rec16, geom16, "MDBWard2016", work, crs16),
            entry(rec16, 2016),
        ),
        (
            "MDBWard2011.zip",
            "mdb_wards_2011_shapefile",
            shapefile_zip(rec11, geom11, "MDBWard2011", work),
            entry(rec11, 2011),
        ),
    ]


def make_xlsx(sheets: dict[str, list[list[object]]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)  # type: ignore[arg-type]
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def make_zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, content in members.items():
            zf.writestr(name, content)
    return buffer.getvalue()


def comma(x: float) -> str:
    return f"{x:.7f}".rstrip("0").rstrip(".").replace(".", ",")


def superweb_csv(
    title: str,
    table: str,
    counting: str,
    column_variable: str | None,
    columns: list[str],
    row_variable: str,
    rows: list[tuple[str, list[float]]],
    total_column: bool,
) -> bytes:
    """An export in the SuperWEB layout. With `column_variable=None` the header line is blank."""
    width = len(columns)
    header = (
        ";".join(
            f'"{c}"' for c in [column_variable, *columns, *(["Total"] if total_column else [])]
        )
        + ";"
        if column_variable is not None
        else ""
    )
    lines = [
        "SuperWEB2(tm)",
        "",
        f'"{title}"',
        f'"{table}"',
        f'"Counting: {counting}"',
        "",
        "Filters:",
        f'"Default Summation";"{counting}"',
        "",
        header,
        f'"{row_variable}";',
    ]
    totals = [0.0] * width
    for label, values in rows:
        cells = [*values, sum(values)] if total_column else values
        lines.append(f'"{label}";' + "".join(f"{comma(v)};" for v in cells))
        totals = [t + v for t, v in zip(totals, values, strict=True)]
    cells = [*totals, sum(totals)] if total_column else totals
    lines.append('"Total";' + "".join(f"{comma(v)};" for v in cells))
    lines += ["", "", "(c) Copyright Statistics South Africa", ""]
    return "\r\n".join(lines).encode("utf-8")


def ages_for(i: int) -> list[float]:
    return [round(50 + 10 * i + 3.25 * j + 0.123457 * (i + 1) * (j + 1), 6) for j in range(18)]


@dataclass
class FakeRaw:
    raw_dir: Path
    manifest: Path


CORRUPTIONS = (
    "municipal_total",  # WC011 and every level above it: the sheet adds up but not to the wards
    "superweb_ward",  # one SuperWEB male value: only the cross-check should notice
    "age_band",  # one spreadsheet age band, not its ward total
    "district_row",  # the DC1 row alone
    "extra_municipality",  # a local municipality with no wards
    "national_2011",  # 2011 persons on 2011 wards no longer match those on 2016 wards
    "boundary_missing_ward",  # a 2020 ward missing from the boundary file
    "wrong_ward_no",  # a 2016 ward number that disagrees with its code
    "wrong_parent",  # a 2020 ward labelled with another municipality
    "duplicate_differs",  # a 2011 copy whose attributes differ (raises)
    "duplicate_geometry_differs",  # a 2011 copy whose geometry differs (raises)
    "small_hole",  # a 1 km2 hole in one 2020 ward
    "bow_tie",  # a 2020 ward whose ring crosses itself
    "outside_box",  # the 2016 wards moved out of South Africa
    "wrong_province",  # a 2016 ward in the wrong province
    "foreign_2011_code",  # a 2011 ward labelled with a code that is not a 2016 municipality
    "wrong_crs",  # the 2016 file in lon/lat instead of Web Mercator (raises)
)


def build_fake_raw(root: Path, corrupt: str | None = None) -> FakeRaw:
    """Write a fake raw folder and a manifest whose hashes and totals match it.

    `corrupt` names one deliberate inconsistency from CORRUPTIONS. The manifest's row counts
    and totals are always computed from what was written, so only the targeted check fails.
    """
    assert corrupt is None or corrupt in CORRUPTIONS
    shift = 0.01
    raw_dir = root / "raw"
    raw_dir.mkdir(parents=True)

    ages = {w: ages_for(i) for i, w in enumerate(WARDS_2020)}
    total = {w: sum(a) for w, a in ages.items()}
    male = {w: round(total[w] * 0.48, 6) for w in WARDS_2020}
    female = {w: total[w] - male[w] for w in WARDS_2020}

    sex_rows: list[list[object]] = [["WARD_CODE", "Male", "Female", "Total"]]
    sex_rows += [[int(w), male[w], female[w], total[w]] for w in WARDS_2020]
    sex_rows.append(["Total", sum(male.values()), sum(female.values()), sum(total.values())])
    sex_rows += [[None, None, None, None]] * 3

    def group(prefixes: tuple[str, ...]) -> list[float]:
        ws = [w for w in WARDS_2020 if w[:5] in prefixes]
        return [sum(male[w] for w in ws), sum(female[w] for w in ws), sum(total[w] for w in ws)]

    def shifted(values: list[float], when: tuple[str, ...] = ("municipal_total",)) -> list[float]:
        return [values[0], values[1], values[2] + (shift if corrupt in when else 0.0)]

    muni_rows: list[list[object]] = [
        ["Prov/District/Metro/Local municipality", "Male", "Female", "Total"],
        ["1 Western Cape", *shifted(group(("19100", "10101", "10102")))],
        ["CPT City of Cape Town", *group(("19100",))],
        [
            "DC1 West Coast",
            *shifted(group(("10101", "10102")), ("municipal_total", "district_row")),
        ],
        ["WC011 Matzikama Local Municipality", *shifted(group(("10101",)))],
        ["WC012 Cederberg Local Municipality", *group(("10102",))],
    ]
    if corrupt == "extra_municipality":
        muni_rows.append(["WC013 Bergrivier Local Municipality", 0.0, 0.0, 0.0])
    muni_rows.append(["Total", *muni_rows[1][1:]])

    age_rows: list[list[object]] = [["Ward_Code", *AGE_BAND_LABELS, "Total"]]
    age_rows += [[int(w), *ages[w], total[w]] for w in WARDS_2020]
    if corrupt == "age_band":
        age_rows[1][1] = ages[WARDS_2020[0]][0] + shift
    age_rows.append(["Total", *[sum(a[j] for a in ages.values()) for j in range(18)], 0.0])
    age_rows[-1][-1] = sum(total.values())

    folder = "Ward Product_Locked spreadsheets/"
    archive = make_zip(
        {
            folder + "PP_Sex_27-10-2025.xlsx": make_xlsx(
                {"Wards_Sex": sex_rows, "Munic_Total_Sex": muni_rows}
            ),
            folder + "PP_Age Group_27-10-2025.xlsx": make_xlsx({"Age_group": age_rows}),
        }
    )

    sex_superweb = [(w, [male[w], female[w]]) for w in WARDS_2020]
    if corrupt == "superweb_ward":
        sex_superweb[0][1][0] += shift
    sex_csv = superweb_csv(
        "Ward by Sex Estimates",
        "Ward 2022 by Sex",
        "Population estimates",
        "Sex",
        ["Male", "Female"],
        "Ward 2022",
        sex_superweb,
        total_column=True,
    )
    age_csv = superweb_csv(
        "Ward by Age Group Estimates",
        "Ward 2022 by Age group",
        "Population estimates",
        "Age group",
        [label.replace("-", " - ") for label in AGE_BAND_LABELS],
        "Ward 2022",
        [(w, ages[w]) for w in WARDS_2020],
        total_column=True,
    )
    p16 = [(f"{w} : Ward {int(w[5:])}", [1000.5 + 100 * i]) for i, w in enumerate(WARDS_2016)]
    h16 = [(f"{w} : Ward {int(w[5:])}", [300.25 + 10 * i]) for i, w in enumerate(WARDS_2016)]
    # National 2011 persons must agree across vintages: same sum, different ward split.
    persons_2011_on_2016 = sum(v[0] for _, v in p16)
    p11 = [
        (
            f"{w}: Ward {int(w[5:])}",
            [
                400.5 + i,
                500.25 + i,
                persons_2011_on_2016 / 3 + (1.0 if corrupt == "national_2011" else 0.0),
            ],
        )
        for i, w in enumerate(WARDS_2011)
    ]
    d11 = [
        (f"{w}: Ward {int(w[5:])}", [90.5 + i, 110.0 + i, 130.75 + i])
        for i, w in enumerate(WARDS_2011)
    ]

    def single(title: str, counting: str, rows: list[tuple[str, list[float]]]) -> bytes:
        return superweb_csv(
            title, "Geography 2016", counting, None, ["value"], "Geography 2016", rows, False
        )

    def series(title: str, counting: str, rows: list[tuple[str, list[float]]]) -> bytes:
        return superweb_csv(
            title,
            "South Africa by 2011 Electoral Wards by Census Year",
            counting,
            "Census Year",
            ["1996", "2001", "2011"],
            "South Africa by 2011 Electoral Wards",
            rows,
            total_column=True,
        )

    sex_csv_total = sum(sum(v) for _, v in sex_superweb)

    files: list[tuple[str, str, bytes, dict[str, object]]] = [
        (
            "Ward-Product_Locked-spreadsheets.zip",
            "statssa_ward_product_spreadsheets",
            archive,
            {
                "rows": 5,
                "total": round(sum(total.values()), 2),
                "municipal_rows": {"province": 1, "district": 1, "metro": 1, "local": 2},
            },
        ),
        (
            "sex.csv",
            "statssa_ward_estimates_2022_population_sex",
            sex_csv,
            {"rows": 5, "total": round(sex_csv_total, 2)},
        ),
        (
            "age.csv",
            "statssa_ward_estimates_2022_population_agegroup",
            age_csv,
            {"rows": 5, "total": round(sum(total.values()), 2)},
        ),
        (
            "p16.csv",
            "statssa_census2011_on_2016wards_population",
            single("Descriptive", "Person adjusted", p16),
            {"rows": 4, "total": round(persons_2011_on_2016, 2)},
        ),
        (
            "h16.csv",
            "statssa_census2011_on_2016wards_households",
            single("Household Head", "household adjusted", h16),
            {"rows": 4, "total": round(sum(v[0] for _, v in h16), 2)},
        ),
        (
            "p11.csv",
            "statssa_census_timeseries_1996_2011_on_2011wards_population",
            series("Descriptive - Census 1996-2011", "Person weighted", p11),
            {
                "rows": 3,
                "totals": {
                    y: round(sum(v[k] for _, v in p11), 2)
                    for k, y in enumerate(("1996", "2001", "2011"))
                },
            },
        ),
        (
            "d11.csv",
            "statssa_census_timeseries_1996_2011_on_2011wards_households",
            series("Dwellings - Census 1996-2011", "Household weighted", d11),
            {
                "rows": 3,
                "totals": {
                    y: round(sum(v[k] for _, v in d11), 2)
                    for k, y in enumerate(("1996", "2001", "2011"))
                },
            },
        ),
    ]
    files += boundary_files(root / "shapefiles", corrupt)
    records = []
    for file, logical_name, content, extra in files:
        if "2016wards" in logical_name:
            year = 2016
        elif "2011wards" in logical_name:
            year = 2011
        else:
            year = 2020
        (raw_dir / file).write_bytes(content)
        records.append(
            {
                "file": file,
                "logical_name": logical_name,
                "boundary_year": year,
                **extra,
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    manifest = root / "raw-manifest.json"
    manifest.write_text(json.dumps({"files": records}, indent=2), encoding="utf-8")
    return FakeRaw(raw_dir, manifest)


@pytest.fixture
def fake_raw(tmp_path: Path) -> FakeRaw:
    return build_fake_raw(tmp_path)


@pytest.fixture
def fixture_bytes() -> Callable[[str], bytes]:
    def read(name: str) -> bytes:
        return (FIXTURES / "superweb" / name).read_bytes()

    return read
