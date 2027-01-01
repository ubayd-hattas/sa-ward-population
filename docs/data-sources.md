# Data sources

Read date for every link below: 15 November 2026. Status is one of:

- **VERIFIED**: I opened the page, or a search returned the fact from the primary source.
- **PARTLY**: confirmed through search summaries only, or one detail is missing.
- **UNVERIFIED**: not confirmed. Do not rely on it. Each remaining one has a stated reason in its row.

Web facts were read on 15 November 2026. The Stats SA files were downloaded by Ubayd on the same day and checked by script.

## What the files show (T0.1, done 15 November 2026)

Ubayd downloaded the Stats SA files by hand. I read the technical note and checked the spreadsheets and SuperWEB exports with a script. I fetched nothing from statssa.gov.za.

**The ward target is mostly Census 2022 itself.** The product is called "Ward Level Small Area Population Estimates, 2022" and Stats SA describes every figure in it as an estimate. The technical note (pages 1 to 8) says:

- All 133,364 Census 2022 enumeration areas were assigned to the 4,468 wards of the 2020 delimitation by centroid.
- 287 wards (6.42%) had an "unresolved censal collection status". The note says these wards showed negative growth between 2011 and 2022.
- Raking started from Census 2011 counts (by age group, sex and population group, placed on the same wards) and scaled them to PES-adjusted Census 2022 municipal totals.
- For 4,349 wards (97.34%) the published figure is the Census 2022 figure for that ward ("raking with replacement"). For 119 wards (2.66%) the published figure is the raked value built from the 2011 distribution ("raking without replacement").
- The published files do not say which wards are the 119 or the 287.

So my earlier guess, that the target leans on the 2011 distribution everywhere, was wrong. It does so in 119 wards.

**Answers to the five open checks:**

| Check | Answer | Status |
|---|---|---|
| Ward count | 4,468, unique, in the spreadsheets and both SuperWEB exports. 9 provinces, 213 municipalities (205 local, 8 metro), 44 districts. | VERIFIED |
| Columns | Spreadsheets: ward code plus Male, Female, Total; 18 five-year age bands; 5 population groups. Each has a municipal sheet. No method flag, no ward name, no municipality column. | VERIFIED |
| Ward ID format | 8 digits. Digit 1 is the province (1 Western Cape to 9 Limpopo). Digits 1 to 5 identify the municipality (`10101` is WC011 Matzikama, `19100` is Cape Town). Digits 6 to 8 are the ward number. Stored as numbers in Excel, so they must be read as text. | VERIFIED |
| What was raked to what | Starting cells: Census 2011 counts by age, sex and population group on the 2020 wards. Fixed totals: PES-adjusted Census 2022 municipal totals for those variables. The raked result is kept for 119 wards and replaced by Census 2022 ward figures for 4,349. | VERIFIED (technical note) |
| Do wards sum to municipal totals? | Yes. Summing wards by their 5-digit prefix reproduces all 213 municipal totals to within 0.000000002 people. National total 62,027,502.62, matching the published 62,027,503. | VERIFIED |

Other facts from the check:

- **Values are fractional.** Every ward figure has decimals (weighted, PES-adjusted), and so do the municipal totals. Round only at publication.
- The spreadsheet and the SuperWEB "Ward by Sex" export agree to within 0.000001 per ward.
- Ward populations range from 73 to 126,728, median 9,980. Fourteen wards are under 1,000.
- Western Cape: 406 wards, 25 municipalities, 6 cross-validation groups (5 districts and Cape Town).
- The municipal check in `method.md` is the ward target added up. It is a view of the same comparison at a coarser level.

**Not confirmed:**

- **Boundaries.** Resolved on 15 November 2026 (task T0.6, code side). Three MDB ward shapefiles are now on disk and their codes match the tables exactly. See "Boundary files" below. Their licence position is under "MDB licence position" below.
- **Census 2022 reference night:** midnight of 2 to 3 February 2022, per Ubayd from [Stats SA's results release](https://www.statssa.gov.za/?p=16716) and the census "How the count was done" document. I did not fetch Stats SA pages myself.
- `printedoutput.pdf` (122 pages, images, no text layer): Ubayd will deal with it. Nothing uses it.

## Files on disk

Raw files stay exactly as downloaded in `data/raw/`, which is git-ignored. `data/raw-manifest.json` (committed) maps each file to a logical name and records its SHA-256.

| File in `data/raw/` | Logical name | Content | Boundary | Rows | Total checked |
|---|---|---|---|---|---|
| `Ward-Product_Locked-spreadsheets.zip` | ward product spreadsheets | 2022 ward estimates by sex, age group, population group, plus municipal sheets | 2020 delimitation (Stats SA labels it "Ward 2022") | 4,468 | 62,027,502.62 |
| `Ward-statistical-product-technical-note.pdf` | technical note | Method, 12 pages | | | |
| `table_2026-11-15_11-09-47.csv` | `statssa_ward_estimates_2022_population_sex` | SuperWEB, Ward Estimates 2022, Ward by Sex | same | 4,468 | 62,027,502.62 |
| `table_2026-11-15_11-11-28.csv` | `statssa_ward_estimates_2022_population_agegroup` | SuperWEB, Ward by Age Group, 18 bands | same | 4,468 | 62,027,502.62 |
| `table_2026-11-15_11-02-42.csv` | `statssa_census2011_on_2016wards_population` | SuperWEB, Census 2011 persons on 2016 boundaries | 2016 wards, 213 municipalities | 4,392 | 51,770,560.22 (matches published) |
| `table_2026-11-15_11-06-25.csv` | `statssa_census2011_on_2016wards_households` | SuperWEB, Census 2011 household heads on 2016 boundaries | 2016 wards | 4,392 | 15,065,018.48 (4.3% above the published 14,450,161) |
| `table_2026-11-15_11-13-03.csv` | `statssa_census_timeseries_1996_2011_on_2011wards_population` | SuperWEB, persons 1996, 2001, 2011 | 2011 wards, 234 municipalities | 4,277 | 40,583,572.87 / 44,819,777.72 / 51,770,560.22 (all match) |
| `table_2026-11-15_11-14-22.csv` | `statssa_census_timeseries_1996_2011_on_2011wards_households` | SuperWEB, dwellings 1996, 2001, 2011 | 2011 wards | 4,277 | 9,059,571.16 / 11,205,704.96 / 14,450,161.49 (all match) |
| `Districts-Maps_ward_products.zip`, `Provincial-Maps_31102025.zip` | maps | JPG images. The pipeline does not use them. | | | |
| `MDB_Wards_2020_-5148050534900295426.zip` | `mdb_wards_2020_shapefile` | MDB ward polygons, "Wards 2021" on the portal (2020 delimitation) | 2020 | 4,468 | codes match the 2022 tables exactly |
| `MDBWard2016.zip` | `mdb_wards_2016_shapefile` | MDB ward polygons | 2016 | 4,392 | codes match the 2011-on-2016 tables exactly |
| `MDBWard2011.zip` | `mdb_wards_2011_shapefile` | MDB ward polygons, every record stored twice | 2011 | 8,554 records, 4,277 unique | codes match the 1996 to 2011 tables exactly |
| `printedoutput.pdf` | unidentified | Image-only PDF. Ubayd will deal with it. | | | |

**How `wardpop ingest` reads these files (T1.1a).** Code: `src/wardpop/ingest/`.

- Files are found by logical name in the manifest. Each file is read once, its SHA-256 is checked against the manifest, and the same bytes are parsed. A changed file stops the run before anything is written.
- SuperWEB exports: banner and header block, then a column header line (blank when there is one value column), a row-variable line, one line per ward, a `Total` line, and a copyright footer. Separator `;`, every line ends in `;`, decimal comma, no thousands separator. A cell that is not a plain number stops the run. Ward labels are `19100001` (2022 files), `19100001 : Ward 1` (2016 files) or `10101001: Ward 1` (1996 to 2011 files); the ward number must equal digits 6 to 8. The `Total` row is used only for checks. A `Total` column is checked against the sum of the other columns and dropped (in the time-series files it adds the three census years, which means nothing).
- Spreadsheets are read from inside the zip. The 2022 ward table comes from them (full double precision, same workbook as the municipal totals). The SuperWEB 2022 exports are a per-ward cross-check; the two agree to within 0.000001 people.
- The municipal table comes from the sex workbook's `Munic_Total_Sex` sheet, the only fractional municipal sheet. Its rows mix provinces, districts, metros and local municipalities; only the 213 metros and locals are kept. Each gets the 5-digit ward prefix of its wards: for a local, province digit + district digits + `0` + local digit (`WC011` is `10101`, `LIM476` is `94706`); for the 8 metros, a fixed list (`CPT` 19100, `BUF` 29200, `NMA` 29300, `MAN` 49400, `ETH` 59500, `EKU` 79700, `JHB` 79800, `TSH` 79900). The ward-to-municipality sum check confirms the list.
- Output column names keep the source's meaning: `household_heads_2011` for the 2016-boundary household file, `dwellings_<year>` for the time-series "Dwellings" profile (its counting unit is "Household weighted").

## Boundary files

Downloaded by Ubayd on 15 November 2026 with the Download button on the [MDB open data portal](https://dataportal-mdb-sa.opendata.arcgis.com/) (dataset pages: [Wards 2021](https://dataportal-mdb-sa.opendata.arcgis.com/datasets/279fbf82a48f46678ddd498627af3f0a/about), [Wards 2016](https://dataportal-mdb-sa.opendata.arcgis.com/datasets/a19b92da789f4c949f17a88d14690568/about), [Wards 2011](https://dataportal-mdb-sa.opendata.arcgis.com/datasets/97cb14748cef423a94f7b7154387b2dc/about)). Stats SA's ward page links to this portal as its source for ward shapefiles. Checked by script on the same day.

| Check | 2020 file | 2016 file | 2011 file |
|---|---|---|---|
| Records | 4,468 | 4,392 | 8,554 |
| Unique `WardID` | 4,468 | 4,392 | 4,277 |
| Codes only in file / only in table | 0 / 0 | 0 / 0 | 0 / 0 |
| Code format | 8 digits | 8 digits | 8 digits |
| Empty geometries | 0 | 0 | 0 |
| Records with more than one ring (multipart, or with holes) | 48 (4 multipart, 44 with holes) | 50 (4, 46) | 102 records, 51 wards (8 and 94 records) |
| 5-digit municipality prefixes | 213 | 213 | 234 |
| Projection | Web Mercator (EPSG:3857 as written in the `.prj`) | same | same |
| Useful attributes | `WardID`, `WardNo`, `Province`, `Municipali`, `CAT_B` (municipality code), `District`, `DistrictCo`, `Date` | `WardID`, `ProvinceCo`, `LocalMunic` (code), `DistrictMu` (code), `Year` | same as 2016 |

- **The 2020 file and the 2022 tables share all 4,468 codes**, so the target joins to its polygons by code with no gaps. Its 213 municipality codes and 52 district and metro codes agree with the Stats SA municipal sheet.
- **The 2011 doubling is exact duplication.** Every one of the 4,277 ward codes appears exactly twice, once in records 0 to 4,276 and again in 4,277 to 8,553. All 4,277 pairs have identical geometry (point for point) and identical attributes apart from `OBJECTID`. Cause: the file was published with its records repeated; it is not a multipart or split-polygon effect and not a second code field. **It is usable after dropping duplicates on `WardID`** (keep the first). Ingest must do this and assert 4,277 rows afterwards. The 51 wards with multipart geometry are real multipart wards.
- **Coordinates are Web Mercator, which distorts area.** `Shape__Are` in the 2011 and 2016 files is in Web Mercator square metres and is wrong as a ground area, by a factor that grows towards the south. Ingest reprojects to an equal-area projection before measuring anything and never uses `Shape__Are`.
- **Shared codes are not shared polygons.** Of the 4,349 codes present in both the 2016 and 2020 files, only 50.3% have an identical bounding box. For 2011 against 2020 it is 23.7% (of 3,837 shared codes), and for 2011 against 2016 it is 37.5% (of 3,836). So about half of the codes shared between 2016 and 2020 are different polygons. This is the evidence behind the "never join vintages by code" rule.
- **The 2011 file's municipality and district attributes are 2016 codes** (found in T1.1b). Its 4,277 ward codes have 234 five-digit prefixes (the 2011 municipalities), but `LocalMunic` holds only 213 codes, all of them 2016 municipality codes: each 2011 ward is labelled with the 2016 municipality it lies in, and one 2011 municipality's wards can carry up to three. So `wards_2011` leaves `muni_code` and `district_code` empty; digits 1 to 5 of `ward_id` identify the 2011 municipality. The 2016 and 2020 attributes match their own ward codes one to one.
- **How `wardpop ingest` reads them (T1.1b).** Each zip is read from memory and SHA-256 checked. `Shape__Are` and `Shape__Len` are never read. Exact duplicates are dropped (2011 only), invalid polygons are repaired in the source projection (one 2011 ward, `52902022`, a ring self-intersection; area change 3e-15), and geometry is stored in EPSG:4326 as GeoParquet. `area_km2` is measured in an Albers equal-area projection centred on South Africa (`config.EQUAL_AREA_CRS`) and agrees with the geodesic area on the WGS 84 ellipsoid to within 0.006% for every ward. The three vintages cover the same total area, 1,220,813 km2, to within 1e-8. GDAL reverses the ring order of some 2020 polygons while reading (stored the wrong way round in the file); shapes are unchanged. Later stages read the tables with `wardpop.wards.read_wards`, which needs no GeoPandas.

## MDB licence position

Rewritten 22 December 2026 (decision L10). Until then the map waited for an MDB reply.

- **What the used item says.** The 2020 ward polygons come from the item "MDB Wards 2021" (ArcGIS id `279fbf82a48f46678ddd498627af3f0a`, owner MDBUser1). Its licence field is empty, read again on 22 December 2026. On 15 November 2026 all three portal pages (2011, 2016, 2021) said "No License Provided. Request permission to use".
- **What MDB says about its ward data elsewhere.** MDB's item "MDB Wards 2026" (ArcGIS id `30b6e281a5074eddbf1a3f82aa00459e`, same owner) has a licence text. Read on 22 December 2026 from [the item's public JSON](https://www.arcgis.com/sharing/rest/content/items/30b6e281a5074eddbf1a3f82aa00459e?f=json), field `licenseInfo`, HTML tags removed, wording and spelling unchanged:

  > MDB releases the municipal and ward boundary data in the public domain, i.e. for public use with only limited restrictions to ensure that the data is not misused. The user of municipal and ward boundary data shall not sell the data to third parties or appropriate it for commercial use. The user of municipal and boundary data may use it in research, publications, value-added products such as applications, but the user must appropriately recognise and acknowledge the MDB as the producer and custodian of these dataset. The user of municipal and boundary data shall not change the content of the original dataset and pass it on to third parties as the product of the MDB. If there is any errors with the dataset from MDB, the user is expected to bring it to the attention of MDB – as it is prescribed in the Spatial Data Infrastructure Act 54 of 2003, so that the qualityand integrity of the data can be improved.

- **How this project reads it.** The text speaks of "the municipal and ward boundary data" in general, but it sits on the 2026 item. That it also covers the 2020 delimitation is our reading, not something MDB has confirmed.
- **No reply.** Ubayd asked MDB for permission on 15 November 2026. No reply was found in Gmail on 22 December 2026. If one arrives, its terms win.
- **The decision.** Ubayd decided on 22 December 2026 that the map may be public with proper credit (L10).

| MDB's term | What the project does |
|---|---|
| No sale, no commercial use | The site is free and non-commercial. `LICENSE-BOUNDARIES.md` passes the condition on. |
| Acknowledge MDB as producer and custodian | Credit in `LICENSE-BOUNDARIES.md`, on the map page and in every public outline file (map task, P25). |
| Do not change the data and pass it on as MDB's product | The outlines are simplified. The licence file, the map page and the outline files say so and say they are not MDB's product. |
| Report errors to MDB | Any error found in the boundaries goes to MDB. The source wards fail a shared-edge check in every province (see "Ward outlines for the map"), which the redrafted follow-up email tells MDB. |

The raw shapefiles are never committed or published. They stay in `data/raw/`.

Parsing rules for the SuperWEB exports, all confirmed on the files:

- Separator is `;`. Decimal mark is a comma (`26434,07345`). Each data line ends with a trailing `;`.
- About ten header lines, then data, then a `Total` row, then a copyright line. Drop the `Total` row.
- The two time-series files have a `Total` column that adds the three census years together. Drop it.
- Ward labels differ: `19100001 : Ward 1` (2016 files), `10101001: Ward 1` (2011 files), code only (2022 files). Take the first 8 digits as text.

**The household discrepancy.** Census 2011 household heads on 2016 wards sum to 15,065,018, which is 4.3% above the published household count of 14,450,161. The dwellings series on 2011 wards matches the published figure exactly. Ubayd checked that collective quarters do not explain the gap. Decision: households come from the 2011-ward dwellings file. The 2016-ward household file is used to test the crosswalk, as shares within a municipality and never as levels.

**Ward codes are not stable across vintages.** 4,349 codes appear in both the 2016 and the 2022 lists, and 3,837 in both the 2011 and 2022 lists. A shared code does not mean a shared polygon: wards are redrawn at each delimitation and numbers are reused. Never join two vintages by code. (This 4,349 happens to equal the technical note's count of wards carrying Census 2022 figures. Nothing links the two.)

## What this means for the project

1. At ward level we compare with Stats SA's ward-level estimates, which for 97.3% of wards are PES-adjusted Census 2022 figures. Stats SA calls them estimates and so do we. Nobody has an error-free count, so "ground truth" stays banned.
2. For 119 unidentified wards the comparison figure is derived from the 2011 distribution. A buildings-based estimate has no reason to agree with those, and any feature built from Census 2011 leaks into the target there.
3. The 287 wards with unresolved collection status are where a second, independent estimate is most useful. We cannot identify them exactly. A proxy (wards whose population fell between 2011 and 2022) becomes available once 2011 figures are carried onto the 2020 wards.
4. Census 2011 at ward level exists on older boundaries. Carrying it to the 2020 wards needs a crosswalk and three sets of ward polygons. See `method.md` section 3b.
5. The 18 age bands give an approximate adult population per ward (ages 20 and over, plus two fifths of the 15 to 19 band). That makes IEC registered voters per ward a possible independent check, if the IEC data are available on usable terms.

## Targets and boundaries

| Source | What | Access | Licence | Status | Caveats |
|---|---|---|---|---|---|
| Stats SA Ward Level Small Area Population Estimates, 2022 | Population per ward by sex, age group and population group | On disk (spreadsheets and SuperWEB exports) | Stats SA reuse condition, see below | VERIFIED | See above. No per-ward method flag. |
| Census 2022 municipal totals | 213 municipal totals | The municipal sheets in the same spreadsheets | Same | VERIFIED | Equal to the sum of wards. PES-adjusted. |
| Census 2011 on 2016 wards | Persons and household heads | On disk | Same | VERIFIED (persons). Households: cross-check only, 4.3% above the published total | Stats SA's own realignment of 2011 data to 2016 boundaries. |
| Census 1996, 2001, 2011 on 2011 wards | Persons and dwellings | On disk | Same | VERIFIED | 234 municipalities, so both ward and municipal boundaries differ from 2020. |
| 2020 ward boundaries (4,468 wards) | Polygons for the target | On disk, from the MDB open data portal | Licence field empty on this item. See "MDB licence position" | VERIFIED (codes match the tables exactly) | Simplified outlines may be public on the site's map (L10). Originals are not republished. Web Mercator, reproject before measuring. |
| 2016 ward boundaries (4,392 wards) | Polygons for the 2011-on-2016 data | On disk, MDB portal | Same | VERIFIED (codes match exactly) | Needed for the crosswalk. |
| 2011 ward boundaries (4,277 wards) | Polygons for the time series | On disk, MDB portal | Same | VERIFIED after dropping duplicates (8,554 records, 4,277 unique, exact copies) | Needed for the crosswalk. |
| 2026 ward boundaries ("MDB Wards 2026") | 4,485 wards. An older layer had 4,488 (see `notes/new-wards-method.md`). | On disk since 25 December 2026, MDB open data portal. Hash in `data/new-wards-manifest.json`. | MDB's text on the item, quoted in `LICENSE-BOUNDARIES.md` | VERIFIED (4,485 unique codes) | Used only for the separate 2026-ward files. Not republished. No official population figure exists on them. |
| IEC registered voters per ward, 2021 elections | Registered adults per 2020 ward | Not found. A search for ward-level 2021 registration tables returned only national and provincial totals (about 26.2 million registered) and a by-election notice. The IEC site returned HTTP 403 to my fetch, so I could not look through it. | Not checked | UNVERIFIED (read 15 Nov 2026) | Candidate independent check against the adult population, never a feature. Ubayd can look on [elections.org.za](https://www.elections.org.za/) in a browser, or ask the IEC for a voters' roll extract by voting district and ward. Task T3.7 stays conditional. The core plan does not depend on it. |

### Census 2022 quality context

The Post-enumeration Survey put the undercount at 31%. Demographers Tom Moultrie and Rob Dorrington argued the results should be used with great care for planning, and Stats SA's position is that the adjusted figures remain valid ([Daily Maverick, July 2024](https://www.dailymaverick.co.za/article/2024-07-10-south-africas-2022-census-unfit-for-purpose-demographers-explain-what-went-wrong/), [Daily Maverick, October 2023](https://www.dailymaverick.co.za/article/2023-10-12-how-much-can-we-rely-on-census-2022/)). We report this as context with both positions and take no side. See `responsible-ai.md`.

### Stats SA reuse condition

Stats SA's [copyright and reuse page](https://www.statssa.gov.za/?page_id=425), as checked by Ubayd on 21 November 2026 (see `LICENSE-DATA.md`): the content is copyright protected, and reuse is allowed if Stats SA is acknowledged as the source of the basic data and the analysis is stated to be the user's own. The no-selling condition does not come from the copyright page. It comes from Stats SA publications, found through search (for example the [2026/27 Work Programme](https://www.statssa.gov.za/strategy_plan/Work_Programme_2026_27.pdf)): users may apply or process the data if Stats SA is credited as the original source and the result is identified as the user's own independent processing, and neither the basic data nor any reprocessed version may be sold without prior written permission.

My reading, which is not legal advice:

- A free, credited, clearly independent estimate is allowed.
- We cannot grant others the right to sell our outputs, so the estimates cannot be released under plain CC BY. Decision: outputs under CC BY-NC 4.0 with a Stats SA attribution line. Code under MIT.
- Raw Stats SA files are not committed to the repo. `data/raw/` is git-ignored. We commit `data/raw-manifest.json` (file name, logical name, source path, download date, SHA-256) and the pipeline rebuilds from the manually placed files.
- No automated requests to statssa.gov.za, ever. Same rule as SA Data Hub.

## Covariates (all processed in Earth Engine)

| Source | Earth Engine asset | Coverage | Licence | Status | Caveats |
|---|---|---|---|---|---|
| Open Buildings 2.5D Temporal v1 | `GOOGLE/Research/open-buildings-temporal/v1` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_Research_open-buildings-temporal_v1)) | Annual, 2016 to 2023. Africa and other regions. | CC BY 4.0 or ODbL, user's choice. We choose CC BY 4.0. | VERIFIED | Built from Sentinel-2, effective resolution 4 m. Bands: `building_presence` (uncalibrated confidence), `building_height` (metres), `building_fractional_count` (sum it to count buildings). Confidence varies by place and year. The page says "Africa" but does not name South Africa: confirm coverage in T0.3. |
| Open Buildings V3 polygons | `GOOGLE/Research/open-buildings/v3/polygons` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_Research_open-buildings_v3_polygons)) | About 1.8 billion detections. | CC BY 4.0 | VERIFIED | Inference run in May 2023. Image capture dates are not given, so a polygon may be older or newer than the census. Only area and confidence (0.65 and up) per polygon. Use for building size distribution, not for dating. |
| VIIRS annual night lights V2.2 | `NOAA/VIIRS/DNB/ANNUAL_V22` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/NOAA_VIIRS_DNB_ANNUAL_V22)) | Annual, 2012 to 2024 per the catalog availability window. | Free for public use per the catalog. | PARTLY | Catalog pages disagree on which years are in V22 versus V21. The `wardpop ee check` command (T0.3) tests that a 2022 image exists. |
| ESA WorldCover v200 (2021) | `ESA/WorldCover/v200` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/ESA_WorldCover_v200)) | Global, 10 m, 2021. | CC BY 4.0 | VERIFIED | One year only. |
| GHSL built-up surface (R2023A) | `JRC/GHSL/P2023A/GHS_BUILT_S` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_BUILT_S)) | Global, 100 m, 5-year epochs 1975 to 2030. | Reuse allowed with acknowledgement (EC JRC). | VERIFIED | Bands `built_surface` and `built_surface_nres` (non-residential). Use epoch 2020. Later epochs are projections. |
| GHSL built-up volume (R2023A) | `JRC/GHSL/P2023A/GHS_BUILT_V` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_BUILT_V)) | Global, 100 m. | Same. | VERIFIED | Bands `built_volume_total` and `built_volume_nres`. |
| Terrain (slope, elevation) | `USGS/SRTMGL1_003` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003)) | Global, about 30 m. | NASA LP DAAC states the dataset is [openly shared without restriction](https://www.earthdata.nasa.gov/data/catalog/lpcloud-srtmgl1-003) under the EOSDIS Data Use and Citation Guidance. Cite: NASA JPL (2013), doi:10.5067/MEASURES/SRTM/SRTMGL1.003. | VERIFIED (read 15 Nov 2026, via search result of the LP DAAC page) | No "public domain" wording, so say "openly shared" and cite it. Minor feature. |
| OpenStreetMap roads and points of interest | Not in Earth Engine. Geofabrik country extract. | South Africa. | ODbL (share-alike on derived databases). | UNVERIFIED, deliberately left open | Not used in version 1, so nothing depends on it. ODbL share-alike could attach to a published feature table, and processing the extract on an 8 GB laptop is a risk. Revisit only if the error analysis shows a need. |

### Temporal alignment

Census 2022 reference night was in February 2022 (from memory, the technical note does not give it, still to confirm). The temporal building layer is stamped mid-year. Decision: use the 2022 layer for levels, rerun with the 2021 layer as a sensitivity check, and use 2016 to 2022 change for growth features. Night lights use the 2022 annual composite, land cover uses 2021.

## Comparison baselines (never training inputs)

| Product | Access | Licence | Status | How it relates to the census |
|---|---|---|---|---|
| WorldPop Global2 R2025A, 100 m, 2015 to 2030 | Earth Engine `WorldPop/GP/100m/R2025A/v1/pop` per the [catalog](https://developers.google.com/earth-engine/datasets/catalog/WorldPop_GP_100m_R2025A_v1_pop) (an earlier draft of this table had `R2025A_v1`; `wardpop ee check` in T0.3 confirms the exact ID) | CC BY 4.0, per the Earth Engine catalog (read 15 Nov 2026). | VERIFIED | Top-down: census counts for administrative units spread to 100 m cells with a random forest. **For South Africa** WorldPop's [census sources sheet](https://data.worldpop.org/repo/prj/Global_2015_2030/R2025A/doc/census/global2_census_data_sources_R2025A_v1.xlsx) lists Census 2011 small-area counts (86,983 units) as the first time point and **Census 2022 at 213 municipal units as the second**, and marks the country as modelled with the second time point only. So WorldPop's South African total comes from Census 2022 municipal figures, the same figures our wards sum to. A comparison with it tests how the two methods spread municipal totals across wards. |
| GHS-POP R2023A, 100 m | Earth Engine `JRC/GHSL/P2023A/GHS_POP` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_POP)) | Free with acknowledgement. | VERIFIED | Disaggregates CIESIN GPW v4.11 using GHSL built-up. 2020 is an epoch, 2025 is a projection. |
| Meta and CIESIN High Resolution Population Density, 30 m | HDX or AWS download, not Earth Engine as far as I found. | CC BY 4.0 per the [AWS Open Data registry](https://registry.opendata.aws/dataforgood-fb-hrsl/) (read 15 Nov 2026). | PARTLY | The registry says CIESIN's GPW is refined with machine learning on Maxar imagery and lists quarterly updates. The South Africa file on HDX carries a 2018 date, and a World Vision page reports no active updates since 2024. The HDX page returned HTTP 403 and Meta's pages gave no usable text, so its census year is unconfirmed. Lowest priority. It is dropped from the baselines unless Ubayd wants it, and T1.5 skips it. |

All three already rest on census inputs. When we compare against them we say so, and we say which census year each used once T0.4 confirms it. A product built from older census projections is not "wrong" for differing from 2022 figures.

## Free tiers

| Service | Limit | Status | Design consequence |
|---|---|---|---|
| Google Earth Engine, noncommercial ([tiers page](https://developers.google.com/earth-engine/guides/noncommercial_tiers)) | Community tier: 150 EECU-hours a month, any verified noncommercial project, described as the tier for undergraduates. Contributor: 1,000, needs an active billing account. Partner: 100,000, by application. In effect since 27 April 2026. Over quota means slower, not blocked. Resets monthly. Annual reverification. | VERIFIED | Plan for 150. Measure the Western Cape pilot's EECU cost before the national run. Cache every export so nothing is computed twice. Do not add a billing account without Ubayd's say-so, because other Google Cloud services on that account can charge. |
| Kaggle Notebooks | About 30 GPU hours a week, 12-hour sessions, weekly reset, idle time counts against the quota. | VERIFIED by Ubayd from his own account, 15 November 2026 | Stretch phase only. Shut sessions down when idle. |
| Vercel Hobby ([limits](https://vercel.com/docs/functions/limitations), [Hobby plan](https://vercel.com/docs/plans/hobby), [WAF rate limiting](https://vercel.com/docs/vercel-firewall/vercel-waf/rate-limiting)) | Python functions supported. 500 MB uncompressed bundle. 300 s max duration. Non-commercial, personal use only. **Rate limiting** is available on Hobby: 1 rate-limit rule per project (within 3 custom rules), fixed window of 10 s to 10 min, counting by IP or JA4, 1,000,000 allowed requests included. Counters are kept per region, so a client hitting several regions can exceed the configured limit. | VERIFIED for rate limiting (docs page opened, last updated 28 Aug 2026), PARTLY for the function limits (search summaries) | Enough for a small read-only API with a bundled data file. One rule means one limit for the whole API, e.g. 100 requests per minute per IP. The in-app limiter in `architecture.md` stays as a second layer. |
| Azure for Students | $100 credit, no card. Sources disagree on validity (12 months on older pages, 90 and 180 days on the current student page). Deployed products are decommissioned when the credit ends. | PARTLY | Rejected as the API host. A portfolio link that dies when a credit expires is a bad trade. |
| GitHub ([Actions billing](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-actions/about-billing-for-github-actions), [Actions limits](https://docs.github.com/en/actions/reference/limits), [releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)) | Free plan, private repo: $12 a month of included Actions compute (about 2,000 Linux 2-core minutes at $0.006 a minute, my arithmetic), 500 MB artifact storage, 10 GB cache. Public repos: standard runners free. Jobs up to 6 hours, 20 concurrent jobs. Release files: each under 2 GiB, no limit on total release size or bandwidth. | VERIFIED (read 15 Nov 2026). GitHub Pages limits not checked. | CI runs take about 15 seconds, so private-repo minutes are not a constraint. The PMTiles and release files fit the per-file limit by a wide margin (to be measured). |

## Ward outlines for the map (G9, 16 December 2026)

`uv run python -m wardpop.ingest.outlines` reads the stored 2020 ward table (`data/interim/wards_2020.parquet`, which `wardpop ingest` made from the MDB 2020 ward shapefile) and writes one simplified outline file per province to `data/public-map/outlines/<PROVINCE>.geojson`, with an `index.json` and this table in `outline-sizes.md`. Each file carries the MDB credit and, per ward, `ward_id`, `boundary_year` and the area measured from MDB's polygon as `area_km2`, which the map divides by. The site build copies these files into `web/out/outlines/` (L10, P25). They are git-ignored and are not in the release files. The same command writes the out-of-fold log errors to `data/private-map/ward_residuals.json`, which is never committed, published or deployed. `data/raw` is not touched.

The table below is the script's own output (the real run on 22 December 2026), not typed by hand. Sizes are in KB of 1,000 bytes. The area change compares each ward's outline, as written, with its stored `area_km2`.

Simplification tolerance 250 m, coordinates rounded to 0.0001 degrees (about 11 m).

| Province | Wards | File (KB) | Gzipped (KB) | Median area change | 95th percentile area change |
|---|---|---|---|---|---|
| WC | 406 | 276 | 58 | 1.5% | 14.9% |
| EC | 710 | 718 | 158 | 0.5% | 7.8% |
| NC | 232 | 212 | 49 | 0.4% | 19.4% |
| FS | 319 | 285 | 63 | 1.6% | 16.9% |
| KZN | 901 | 698 | 147 | 0.8% | 7.1% |
| NW | 403 | 246 | 50 | 0.8% | 9.0% |
| GT | 529 | 219 | 40 | 2.0% | 13.4% |
| MP | 400 | 244 | 50 | 0.9% | 10.5% |
| LIM | 568 | 393 | 82 | 0.6% | 4.6% |
| All nine | 4,468 | 3,290 | 696 | | |

**Why 250 m.** The script refuses any province file above 750 KB, so the largest province (Eastern Cape, 158 KB gzipped) loads in a few seconds on a slow phone connection. Measured on 16 December, before the credit lines and areas added about 3% to each file, on all nine provinces at one coordinate precision: 100 m gives 1.2 MB for the Eastern Cape, 150 m gives 952 KB, 200 m gives 807 KB and 250 m gives 704 KB. 250 m is the smallest of those that meets the budget. A coarser 500 m saves another 28% of the total (2,306 KB) but moves the median Western Cape ward's area by 3.4% and the 95th percentile ward's by 40%, so it was not taken.

**What the outlines are good for.** Finding a ward and seeing roughly where it is. A small urban ward can lose a tenth or more of its area (the 95th percentile column), and neighbours are simplified one by one, so a thin gap or overlap can show along a shared edge. The source wards fail GEOS's coverage check in every province, so a simplifier that keeps shared edges identical cannot be used. They are not a boundary product and nothing should be measured from them.

## Third-party code and assets on the site

Recorded for R3 should change 9 and checklist E.6 (decision W12). Read on 16 December 2026 from the installed package, after `npm ci` in `web/`. Next.js and React were added on 18 December 2026 (R4 should change 6), read the same way.

| Asset | Version | Licence | Where the licence is |
|---|---|---|---|
| `maplibre-gl`, the map library behind the map route | 6.17.0, pinned exactly in `web/package.json` | BSD-3-Clause (the `license` field of the package) | `web/node_modules/maplibre-gl/LICENSE.txt` after `npm ci`; upstream, [`LICENSE.txt` in maplibre/maplibre-gl-js](https://github.com/maplibre/maplibre-gl-js/blob/main/LICENSE.txt); the package page is [npmjs.com/package/maplibre-gl/v/6.17.0](https://www.npmjs.com/package/maplibre-gl/v/6.17.0) |
| `next`, the framework that builds the static site and ships in `web/out` | 16.4.6, read from `web/node_modules/next/package.json` after `npm ci` | MIT (the `license` field of the package) | `web/node_modules/next/license.md` after `npm ci`; the package page is [npmjs.com/package/next/v/16.4.6](https://www.npmjs.com/package/next/v/16.4.6) |
| `react`, the UI library that ships in `web/out` | 19.3.1, read from `web/node_modules/react/package.json` after `npm ci` | MIT (the `license` field of the package) | `web/node_modules/react/LICENSE` after `npm ci`; the package page is [npmjs.com/package/react/v/19.3.1](https://www.npmjs.com/package/react/v/19.3.1) |
| `react-dom`, the React renderer that ships in `web/out` | 19.3.1, read from `web/node_modules/react-dom/package.json` after `npm ci` | MIT (the `license` field of the package) | `web/node_modules/react-dom/LICENSE` after `npm ci`; the package page is [npmjs.com/package/react-dom/v/19.3.1](https://www.npmjs.com/package/react-dom/v/19.3.1) |

- `maplibre-gl` has been in the public build `web/out` since 22 December (L10, P25), so its licence text has to ship with the site. `next`, `react` and `react-dom` are in `web/out`. MIT asks that the copyright notice and permission text travel with copies of the code. Since 22 December the site ships `third-party-notices.txt`, linked from the About page. It holds the full licence text of each library above, of the 18 packages compiled into MapLibre (read from its source maps), of `scheduler`, `@swc/helpers` and `tailwindcss`, and of what Next compiles in (`process`, `react-server-dom-turbopack`, `core-js`, `whatwg-fetch`, `object-assign`). The list was checked against the source maps of a production build. `npm run notices` writes it from `node_modules` and `web/licences/`, and a test fails when it no longer matches the installed versions.
- The licence file holds MapLibre's own notice (copyright 2023, MapLibre contributors) and a second BSD-3-Clause notice for code taken from mapbox-gl-js v1.13 and earlier (copyright 2020, Mapbox).
- BSD-3-Clause lets us use and redistribute the library, source or built, if we keep its copyright notice, the conditions and the disclaimer with any redistribution, and do not use MapLibre's name to endorse the site. The map is served publicly, so its licence text ships with it, in `third-party-notices.txt`.
- The map draws on a plain background. It loads no basemap tiles, no fonts and no sprites, so the map has no other third-party asset to record. Its drawing worker is copied from `node_modules` next to the build, and nothing is fetched from a CDN.
- Since decision W23 every page also loads Vercel's Web Analytics script from `/_vercel/insights/script.js`. Vercel serves it from the site's own address. It is not in `web/out` or in this repository, so no copy of it is redistributed here.

## Still open

Left after T0.4 (Sonnet, done 15 Nov 2026) and for T0.7 (Ubayd):

1. An MDB reply (T0.7). The map no longer waits for it (L10). If it arrives, its terms win.
2. The exact reuse wording on the [Stats SA copyright page](https://www.statssa.gov.za/?page_id=425). Ubayd checked it on 21 November 2026 (see `LICENSE-DATA.md`): copyright protected, reuse allowed if Stats SA is acknowledged as the source of the basic data and the analysis is stated to be the user's own. The no-selling condition comes from Stats SA publications, not from this page. The pipeline never fetches that page.
3. `printedoutput.pdf` (Ubayd).
4. Rows still UNVERIFIED or PARTLY after T0.4 are listed with reasons in the table above: IEC ward data (not found, site blocked my fetch), OpenStreetMap (unused), VIIRS year coverage (tested by T0.3), Meta population (low priority), the Vercel and Azure function and credit details (search summaries only), and GitHub Pages limits (not needed unless Pages is used).
5. Whether IEC ward-level registration figures for 2021 are downloadable, and on what terms.
