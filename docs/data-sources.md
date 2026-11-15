# Data sources

Read date for every link below: 15 November 2026. Status is one of:

- **VERIFIED**: I opened the page, or a search returned the fact from the primary source.
- **PARTLY**: confirmed through search summaries only, or one detail is missing.
- **UNVERIFIED**: not confirmed. Do not rely on it until task T0.4 closes it.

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

- **Boundaries.** There is no shapefile in `data/raw/`. The two map zips hold JPG images (50 district maps, 18 provincial maps). So I could not check that any boundary file matches the 4,468 codes. Ward boundary files are still needed. See task T0.6.
- The census reference date and the exact reuse wording on the Stats SA site.
- `printedoutput.pdf` (122 pages, images, no text layer). I could not tell what it is.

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
| `printedoutput.pdf` | unidentified | Image-only PDF | | | |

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
| Census 2011 on 2016 wards | Persons and household heads | On disk | Same | VERIFIED (persons), PARTLY (households: 4.3% discrepancy) | Stats SA's own realignment of 2011 data to 2016 boundaries. |
| Census 1996, 2001, 2011 on 2011 wards | Persons and dwellings | On disk | Same | VERIFIED | 234 municipalities, so both ward and municipal boundaries differ from 2020. |
| 2020 ward boundaries (4,468 wards) | Polygons for the target | Not on disk. Stats SA's product page was reported to offer ward shapefiles. MDB is the other source. | Not checked | UNVERIFIED | Manual download by Ubayd (T0.6). Must contain exactly the 4,468 codes. |
| 2016 ward boundaries (4,392 wards) | Polygons for the 2011-on-2016 data | Not on disk. MDB or Stats SA. | Not checked | UNVERIFIED | Needed for the crosswalk. |
| 2011 ward boundaries (4,277 wards) | Polygons for the time series | Not on disk. MDB or Stats SA. | Not checked | UNVERIFIED | Needed for the crosswalk. |
| 2026 ward boundaries | 4,488 wards, handed to the IEC in December 2025 ([SA News](https://www.sanews.gov.za/node/78743)) | MDB | Not checked | VERIFIED that they exist | Out of scope. No population figures exist on them. |
| IEC registered voters per ward, 2021 elections | Registered adults per 2020 ward | IEC results downloads | Not checked | UNVERIFIED | Candidate independent check against the adult population. Never a feature. T0.4 checks access and terms. |

### Census 2022 quality context

The Post-enumeration Survey put the undercount at 31%. Demographers Tom Moultrie and Rob Dorrington argued the results should be used with great care for planning, and Stats SA's position is that the adjusted figures remain valid ([Daily Maverick, July 2024](https://www.dailymaverick.co.za/article/2024-07-10-south-africas-2022-census-unfit-for-purpose-demographers-explain-what-went-wrong/), [Daily Maverick, October 2023](https://www.dailymaverick.co.za/article/2023-10-12-how-much-can-we-rely-on-census-2022/)). We report this as context with both positions and take no side. See `responsible-ai.md`.

### Stats SA reuse condition

Wording found in Stats SA publications through search (for example the [2026/27 Work Programme](https://www.statssa.gov.za/strategy_plan/Work_Programme_2026_27.pdf)): users may apply or process the data if Stats SA is credited as the original source and the result is identified as the user's own independent processing, and neither the basic data nor any reprocessed version may be sold without prior written permission.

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
| VIIRS annual night lights V2.2 | `NOAA/VIIRS/DNB/ANNUAL_V22` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/NOAA_VIIRS_DNB_ANNUAL_V22)) | Annual, 2012 onwards. | Free for public use per the catalog. | PARTLY | Catalog versions disagree on which years are in V22 versus V21. Confirm 2022 is present in T0.3. |
| ESA WorldCover v200 (2021) | `ESA/WorldCover/v200` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/ESA_WorldCover_v200)) | Global, 10 m, 2021. | CC BY 4.0 | VERIFIED | One year only. |
| GHSL built-up surface (R2023A) | `JRC/GHSL/P2023A/GHS_BUILT_S` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_BUILT_S)) | Global, 100 m, 5-year epochs 1975 to 2030. | Reuse allowed with acknowledgement (EC JRC). | VERIFIED | Bands `built_surface` and `built_surface_nres` (non-residential). Use epoch 2020. Later epochs are projections. |
| GHSL built-up volume (R2023A) | `JRC/GHSL/P2023A/GHS_BUILT_V` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_BUILT_V)) | Global, 100 m. | Same. | VERIFIED | Bands `built_volume_total` and `built_volume_nres`. |
| Terrain (slope, elevation) | `USGS/SRTMGL1_003` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003)) | Global, about 30 m. | The catalog page gives no explicit licence and points to JPL's use policy. | PARTLY | Confirm terms in T0.4. Low risk: it is a minor feature. |
| OpenStreetMap roads and points of interest | Not in Earth Engine. Geofabrik country extract. | South Africa. | ODbL (share-alike on derived databases). | UNVERIFIED | Decision: not in version 1. ODbL share-alike could attach to a published feature table, and processing the extract on an 8 GB laptop is a risk. Add as a labelled experiment in week 6 only if the error analysis shows a need. |

### Temporal alignment

Census 2022 reference night was in February 2022 (from memory, the technical note does not give it, still to confirm). The temporal building layer is stamped mid-year. Decision: use the 2022 layer for levels, rerun with the 2021 layer as a sensitivity check, and use 2016 to 2022 change for growth features. Night lights use the 2022 annual composite, land cover uses 2021.

## Comparison baselines (never training inputs)

| Product | Access | Licence | Status | How it relates to the census |
|---|---|---|---|---|
| WorldPop Global2 R2025A, 100 m, 2015 to 2030 | Earth Engine `WorldPop/GP/100m/R2025A_v1/pop` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/WorldPop_GP_100m_R2025A_v1_pop), [release statement](https://data.worldpop.org/repo/prj/Global_2015_2030/R2025A/doc/Global2_Release_Statement_R2025A_v1.pdf)) | Not confirmed. | PARTLY | Top-down: census-based projections for administrative units, spread to cells with a random forest. Which South African census it used is in a [spreadsheet](https://data.worldpop.org/repo/prj/Global_2015_2030/R2025A/doc/census/global2_census_data_sources_R2025A_v1.xlsx) I did not open. |
| GHS-POP R2023A, 100 m | Earth Engine `JRC/GHSL/P2023A/GHS_POP` ([catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GHSL_P2023A_GHS_POP)) | Free with acknowledgement. | VERIFIED | Disaggregates CIESIN GPW v4.11 using GHSL built-up. 2020 is an epoch, 2025 is a projection. |
| Meta and CIESIN High Resolution Population Density, 30 m | HDX or AWS download, not Earth Engine as far as I found. | Not confirmed. | UNVERIFIED | South Africa file found in search is dated 2018. Reported as no longer updated since 2024. The HDX page returned HTTP 403 to my fetch, so the licence is still open. Lowest priority. Drop it if access is awkward. |

All three already rest on census inputs. When we compare against them we say so, and we say which census year each used once T0.4 confirms it. A product built from older census projections is not "wrong" for differing from 2022 figures.

## Free tiers

| Service | Limit | Status | Design consequence |
|---|---|---|---|
| Google Earth Engine, noncommercial ([tiers page](https://developers.google.com/earth-engine/guides/noncommercial_tiers)) | Community tier: 150 EECU-hours a month, any verified noncommercial project, described as the tier for undergraduates. Contributor: 1,000, needs an active billing account. Partner: 100,000, by application. In effect since 27 April 2026. Over quota means slower, not blocked. Resets monthly. Annual reverification. | VERIFIED | Plan for 150. Measure the Western Cape pilot's EECU cost before the national run. Cache every export so nothing is computed twice. Do not add a billing account without Ubayd's say-so, because other Google Cloud services on that account can charge. |
| Kaggle Notebooks | About 30 GPU hours a week, 12-hour sessions, weekly reset, idle time counts against the quota. | VERIFIED by Ubayd from his own account, 15 November 2026 | Stretch phase only. Shut sessions down when idle. |
| Vercel Hobby ([limits](https://vercel.com/docs/functions/limitations), [Hobby plan](https://vercel.com/docs/plans/hobby)) | Python functions supported. 500 MB uncompressed bundle. 300 s max duration. Non-commercial, personal use only. | PARTLY (search summaries of the official docs) | Enough for a small read-only API with a bundled data file. |
| Azure for Students | $100 credit, no card. Sources disagree on validity (12 months on older pages, 90 and 180 days on the current student page). Deployed products are decommissioned when the credit ends. | PARTLY | Rejected as the API host. A portfolio link that dies when a credit expires is a bad trade. |
| GitHub (Actions, Releases, Pages) | Not checked this session. | UNVERIFIED | Used for CI, tile builds and versioned release files. Confirm limits in T0.4. |

## Still open

For T0.4 (Sonnet) and T0.6 (Ubayd):

1. Ward boundary files for 2020, 2016 and 2011, with source, licence and a code check against the tables on disk.
2. The census reference date and the exact reuse wording on the Stats SA site. Ubayd reads these by hand.
3. What `printedoutput.pdf` is.
4. Every row above still marked UNVERIFIED or PARTLY.
5. Whether IEC ward-level registration figures for 2021 are downloadable, and on what terms.
