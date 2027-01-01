# Data card: 2022 ward population model estimates

Independent model estimate, not an official statistic. Not affiliated with Stats SA.

Written by an AI agent for this project (decision P14) on 17 December 2026 and updated for release 1.0.0 on 23 December 2026. The outline follows `docs/responsible-ai.md`, after Gebru et al. 2018, [Datasheets for Datasets](https://arxiv.org/abs/1803.09010). Accuracy figures are in `docs/model-card.md`, and every number there traces to `docs/results.md`.

## 1. What the dataset is

Release 1.0.0 holds two tables. The pipeline also writes one JSON file per ward:

- `ward_estimates_2022` (CSV and Parquet): one row per 2020 ward, 4,468 rows. Each row is a model estimate of the ward's 2022 population with a 90% interval, beside Stats SA's ward-level figure.
- `municipality_estimates_2022` (CSV and Parquet): one row per municipality, 213 rows. Each row is the sum of the municipality's ward estimates, a 90% interval scored on whole municipalities, and Stats SA's municipal figure.
- `api-static/v1/wards/<ward_id>.json`: 4,468 files, one per ward, with the same figures plus the interval note and a link to the method page. They are not attached to the GitHub release, because they repeat the ward table.
- `schema.json`, `manifest.json` and `LICENSE-DATA.md`.

The files are published on the [release page](https://github.com/ubayd-hattas/sa-ward-population/releases/tag/v1.0.0) and the figures can be read on the [site](https://sa-ward-population.vercel.app). From 1.0.0 the files, columns and types are frozen (decisions P22, P23).

## 2. Why it was made, and by whom

Ubayd Hattas, a first-year BSc student at the University of Cape Town, made it as an independent project to test how far open satellite-derived building data goes towards ward population estimates, with an interval on every figure. It is not affiliated with Stats SA, the University of Cape Town or the Municipal Demarcation Board. It uses free tools and free tiers only.

The estimates are independent of the census in the sense that no census figure goes in as a feature (decision M5). The model is trained on Stats SA's ward figures as its target, so they are not independent of it in that sense.

## 3. Composition

**Ward table.** 16 columns, no missing values in the release files. Codes are strings. Read the CSV with the types in `schema.json`, because default type inference turns `ward_id` and `ward_number` into integers.

| Column | Meaning |
|---|---|
| `ward_id` | 2020 ward code, 8 digits. Digits 1 to 5 name the municipality. |
| `boundary_year` | 2020. Codes are never joined across ward vintages: about half the codes shared between 2016 and 2020 are different polygons. |
| `ward_number`, `municipality_code`, `municipality_name`, `district_code`, `province_code` | Where the ward sits. |
| `estimate_year` | 2022. |
| `estimate` | Model estimate, whole people. Out-of-fold. |
| `interval_low`, `interval_high` | 90% prediction interval, rounded outward. It covers model error only. |
| `reference_population` | Stats SA's ward-level 2022 figure, rounded half up. Not a model output. |
| `difference_pct` | `(estimate - reference_population) / reference_population` from the two rounded figures, as a fraction to 4 decimals (0.12 means 12%), despite the column name. It shows where two estimates differ, not which is closer. |
| `settlement_type` | A coarse label from building shapes and density (decision M25). |
| `model_version`, `kind` | `1.0.0` and `model_estimate`. `kind` keeps these rows apart from official figures. |

**Municipal table.** 10 columns: municipality code, `boundary_year`, name, `estimate_year`, `estimate`, `interval_low`, `interval_high`, `reference_population`, `model_version` and `kind`. `reference_population` is the sum of the wards' Stats SA figures and equals the Census 2022 municipal total.

**Read every estimate with its interval, and read the interval with its width.** Across the 4,468 published 90% intervals (district folds), the median width is 100% of the estimate, 10% of wards are above 185%, 1% above 996%, and the widest is 34.8 times its estimate. For the 33 wards in the pooled small settlement types the median width is 978% and the interval holds Stats SA's figure for 63.6% of them (24.2% leaving one province out). Model card section 10 gives the caveat for those wards, which also applies to their `difference_pct`. There is no ranking and no marker on any ward (decisions W3, W19), and the files are sorted by code.

**Not in the release.** `estimate_constrained` (the estimate rescaled to sum to Census 2022 municipal totals) is kept private, because it has no interval of its own (decision W14). The release holds no ward geometry (decision L2).

## 4. Sources

Web facts were read on 15 November 2026 (task T0.4) unless a row says otherwise. Licence terms are as recorded in `docs/data-sources.md`. Nothing here adds terms.

| Input | Where | Licence | Used for |
|---|---|---|---|
| Stats SA, Ward Level Small Area Population Estimates, 2022 | Spreadsheets and technical note downloaded by Ubayd from the Stats SA product page (https://www.statssa.gov.za/?p=18967, as recorded in `data/raw-manifest.json`) on 15 November 2026. No code requests statssa.gov.za (decision D2). | Stats SA's reuse condition, below | The target and the comparison figure |
| Open Buildings 2.5D Temporal v1 | Earth Engine `GOOGLE/Research/open-buildings-temporal/v1`, Google Research | CC BY 4.0 (the user's choice of two) | Building level and growth features |
| Open Buildings V3 polygons | Earth Engine `GOOGLE/Research/open-buildings/v3/polygons`, Google Research | CC BY 4.0 | Building size features |
| VIIRS annual night lights V2.2 | Earth Engine `NOAA/VIIRS/DNB/ANNUAL_V22`, Earth Observation Group, Colorado School of Mines | Free for public use per the Earth Engine catalog | Night lights features |
| ESA WorldCover v200 (2021) | Earth Engine `ESA/WorldCover/v200` | CC BY 4.0 | Land cover features |
| GHSL built-up surface and volume, R2023A (2020 epoch) | Earth Engine `JRC/GHSL/P2023A/GHS_BUILT_S` and `GHS_BUILT_V`, European Commission JRC | Reuse with acknowledgement | Built-up features |
| SRTM terrain | Earth Engine `USGS/SRTMGL1_003`, NASA JPL (2013), doi:10.5067/MEASURES/SRTM/SRTMGL1.003 | Openly shared without restriction (NASA LP DAAC) | Terrain features |
| MDB ward boundaries, 2020 | Municipal Demarcation Board open data portal (https://dataportal-mdb-sa.opendata.arcgis.com/, dataset page "Wards 2021": https://dataportal-mdb-sa.opendata.arcgis.com/datasets/279fbf82a48f46678ddd498627af3f0a/about), downloaded 15 November 2026 | See below: no licence provided | Ward areas, and the mapping of Earth Engine reductions to wards |
| WorldPop Global2 R2025A, 2022 | Earth Engine `WorldPop/GP/100m/R2025A/v1/pop` | CC BY 4.0 per the Earth Engine catalog | Comparison baseline B3 only, never a feature |

**Stats SA.** The copyright page (https://www.statssa.gov.za/?page_id=425), as Ubayd checked it on 21 November 2026 and again on 8 December 2026, says users may apply the information provided they acknowledge Stats SA as the source of the basic data and say the analysis is their own processing. The ban on selling the data or a reprocessed version without Stats SA's prior written permission comes from Stats SA publications, and is kept as a condition. The figures in the release that stay under Stats SA's terms are `reference_population` and `difference_pct` in the ward file and `reference_population` in the municipal file (decision L9). Stats SA is the source of every official figure shown, with the product name.

**MDB.** The Municipal Demarcation Board is the producer and custodian of the ward boundaries and has not endorsed this project. The release files carry no boundary data. The site's map draws simplified 2020 outlines, one file per province, under MDB's terms and not under this release's licence (decisions L10 and L11, `LICENSE-BOUNDARIES.md`). The portal item for these boundaries has an empty licence field. `docs/data-sources.md` quotes the text MDB attaches to its 2026 wards and says what we rely on. The raw MDB shapefiles are never committed.

**Checksums of held files.** The raw files are not committed. Their names, SHA-256 and sizes are in `data/raw-manifest.json`. The two that carry the target:

| File | SHA-256 |
|---|---|
| `Ward-Product_Locked-spreadsheets.zip` | `d8eae4732557228d08fdf1d2ff2f5077ee55454185d489931213b1896a0a617a` |
| `Ward-statistical-product-technical-note.pdf` | `1af54aa87826af9ffb6348547559777d1d60eb441c0a68eacf2d0b8acaaf527f` |

How the target was made, from Stats SA's technical note: all 133,364 Census 2022 enumeration areas were assigned to the 4,468 wards by centroid. For 4,349 wards the published figure is the Post-enumeration-Survey-adjusted Census 2022 figure. For 119 wards it is a value raked from the Census 2011 distribution. 287 wards had an unresolved collection status. The files do not say which wards are which.

## 5. Processing

Stages, in order (`uv run wardpop all`; details in `docs/reproduce.md`):

1. Ingest the Stats SA and MDB files, with checks that ward totals reproduce (the 4,468 wards sum to 62,027,502.62, and to all 213 municipal totals).
2. Reduce each Earth Engine layer to one row per ward, setting scale and projection on every reduction.
3. Build the features table, with derived per-km2 features computed on the laptop.
4. Assign folds once, by district, with a fixed seed.
5. Run baselines and the model, then intervals and municipal intervals, all out-of-fold.
6. Assign settlement types from fixed rules on building features.
7. Export the release and check it against its schema and its manifest.

The release was written on 17 December 2026 from commit `396dfd0` (`manifest.json`). The manifest records the SHA-256 of every public file, every stored input and the folds, features and population files, so a changed input shows up as a changed hash.

| File | SHA-256 |
|---|---|
| `ward_estimates_2022.csv` | `af5adc5fc5a7e21a6f9ee04fbf8b9f70b040ddc789fc21a02afddb6307d92605` |
| `ward_estimates_2022.parquet` | `895739c95b39332f83f9f6e8fb43da303665810fe65975eee1cfefead892aacf` |
| `municipality_estimates_2022.csv` | `c62c98a1aeb94eac6e820ca4d287ef15d8131ddbc995ae5b4c0ca0aba750be73` |
| `municipality_estimates_2022.parquet` | `8e9fbd209ec32a88d0470ffb10f7ceb4d632b8f122d1d35fb96260f89eeb3c89` |
| `schema.json` | `3e7852ed100079b92a27336484cc4cc0624a3245b4966ee0336d891eb6b66557` |

Earth Engine runs under the free Community tier, within a cap of 120 of its 150 monthly EECU-hours (decision C1).

## 6. What it must not be confused with

It is not an official statistic and not a Stats SA product. It is not a census count, and it is not a current population figure: it is a 2022 snapshot on the 2020 wards, not valid for the 2026 ward boundaries. Where an estimate and Stats SA's figure differ, the two methods disagree. That does not show which is closer. The `kind` column says `model_estimate` on every row so the two kinds of figure stay apart in any join.

## 7. Licence and attribution

- Code: MIT, in `LICENSE`.
- The columns this project computes (estimates, intervals, settlement type, model version): CC BY-NC 4.0.
- Stats SA figures: Stats SA's terms. Credit Stats SA as the source, with the product name Ward Level Small Area Population Estimates, 2022. Say the analysis is your own processing. Get Stats SA's prior written permission before selling the data or a reprocessed version.
- Inputs are credited as sources: Google Open Buildings (CC BY 4.0), ESA WorldCover (CC BY 4.0), VIIRS night lights (Earth Observation Group, Colorado School of Mines), European Commission JRC GHSL, NASA SRTM.

The full text, with the attribution lines, is in `LICENSE-DATA.md`. If Stats SA's terms turn out stricter than read here, the Stats SA columns are dropped from the files and the docs link to the source.

## 8. Versioning and change log

| Version | Date | What |
|---|---|---|
| pilot-0.1.0 | 21 November 2026 | Western Cape pilot, 406 wards, results only, noindex. Replaced by the national site. |
| 0.9.0 | 17 December 2026 | First national release, 4,468 wards and 213 municipalities. Schema frozen for 1.0.0 (decision P23). Never published. |
| 1.0.0 | 23 December 2026 | First published release. Every figure is the same as in 0.9.0. Only the version, the manifest, the file hashes and one note in `schema.json` changed. |

From 1.0.0 a change to any file, column or type is a major version. Description strings, version constants and licence prose are not frozen.

## 9. Maintenance

Ubayd Hattas maintains it, in spare time, around his studies. Contact: uhattas@gmail.com. Corrections and questions about the method are welcome.

The plan is to keep the release files on GitHub Releases, so that they stay available and checksummed if the project stops being maintained. There is no promise of updates: this is a 2022 snapshot, and a new census year or new ward boundaries would need a new project, not a new version of this one. The 2026-ward files in section 10 are kept apart for that reason, with their own version and licence file.

## 10. The 2026-ward files (separate product, version 0.1.0)

**Status: published on 1 January 2027** on the site's [2026 wards page](https://sa-ward-population.vercel.app/new-wards/), which has the downloads. They are not part of release 1.0.0, and its files and figures do not change.

Two figures for each of the 4,485 wards of 2026. Both describe 2022 people on 2026 boundaries, so areas that have grown since will be too low.

| File | Rows | What it holds |
|---|---|---|
| `new_wards_2022.csv` | 4,485 | The carried figure with its range, and the model estimate with its 90% interval |
| `new_wards_sources.csv` | 8,225 | The 2020 wards behind each 2026 ward, the share of each figure that moved, and the people |
| `README.txt` | | Limits, terms and credits for someone who has only the files |
| `manifest.json` | | Version, date and hashes. Kept with the build, not on the site |

Columns are described in `docs/notes/new-wards-files.md`. Codes are text. 2020 and 2026 wards are never joined by code, because codes are reused for different areas.

**The carried figure** is Stats SA's 2022 ward figure, split between the 2026 wards by where the buildings were in 2022 (Open Buildings 2.5D Temporal). 1,047 wards did not change and show Stats SA's own figure. 101 were made with almost no splitting. 3,337 were split and have a range. Where a 2020 figure looks too low or too high for the area, the carried figure will too. The files and the page say this for every ward and single out none (decision W3).

**The range** comes from running the same method on the 2011 to 2016 ward changes, where Stats SA's own realigned figures exist. With each province held out, 90.0% of 3,201 wards fell inside it. It was too narrow in three groups: the Northern Cape (68.7%), the Western Cape (79.5%) and, in the other provinces, wards with a figure under 5,000 (74.5% of 137). The last group was found in review, after the marks were judged. The page says so on the wards concerned. We do not know that 90% of 2026 wards fall inside their range, and it leaves out errors in the 2022 source figures. 553 wards are marked "very uncertain".

**The model estimate** is in section 13 of the model card.

**Sources.** Stats SA's 2022 ward figures, and its 2011 figures for the range test. MDB's 2026 ward boundaries ("MDB Wards 2026", downloaded 25 December 2026, hash in `data/new-wards-manifest.json`), with the 2011, 2016 and 2020 boundaries. Google Open Buildings and the other model inputs in section 4. Prior work: [Daniel de Kadt and Lethokuhle Sikosana](https://ddekadt.com/elections/sa-2026/), who moved the same figures by another method. Terms are in `LICENSE-NEW-WARDS.md`.

**Use.** They can help with planning services, read beside official figures (decision W24). They are not for deciding on their own how funds or services are allocated, and not for ward delimitation, election results or claims about a party.

**Checks.** The pass marks were fixed before the results (`docs/notes/new-wards-method.md`), and two reviewers recomputed the figures (`docs/review-notes/new-wards-figures.md` and `new-wards-estimates.md`). The checks that national and municipal totals are kept, and that the building layer covers the land, are checks of the code. They say nothing about accuracy.
