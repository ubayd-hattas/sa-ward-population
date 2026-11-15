# Implementation plan

Written 15 November 2026. Twelve weeks at about 40 hours, starting Monday 16 November 2026 and ending Sunday 7 February 2027. Week 6 contains 25 December, so it is planned light.

## How to read this

- **Who:** Opus, Sonnet or Ubayd. **Effort:** the Claude Code effort level for that session (low, medium, high, xhigh). Ubayd tasks have none.
- **Size:** S is one session of under 2 hours, M is one focused session or half a day, L is a full day or two sessions.
- Each task is written to fit one Claude Code session. The task prompt should name only the files listed, plus `CLAUDE.md`, so the model does not re-read the repo.
- Every Opus or Sonnet task ends with tests passing and the NEXT block from `CLAUDE.md`.
- **Fable reviews** happen at four points only: R1 (end of week 3), R2 (end of week 6), R3 (end of week 8), R4 (week 11). Bring the listed material.
- "Ubayd explains" tasks exist because the goal is to understand the work. Do not skip them to save time.

## Week 1: setup and data in hand (16 to 22 Nov)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T0.1 | **Done on 15 November (Ubayd downloaded, Fable checked).** Ward count, columns, ID format, raking inputs and municipal sums are answered in `data-sources.md`. Left over: boundary files, census reference date, reuse wording, one unidentified PDF. Those move to T0.6. | Done | | `docs/data-sources.md`, `data/raw-manifest.json` | Done. | Read section "What the files show" and the technical note pages 3 to 8 yourself. Be able to say what raking with and without replacement means. |
| T0.6 | **Done on 15 November (Ubayd downloaded, code side checked by Sonnet).** Three MDB ward shapefiles are on disk and in the manifest. Codes match the tables exactly for all three. The 2011 file stores every ward twice (exact copies). Reuse wording and census reference night recorded in `data-sources.md`. `uv` installed. Only `printedoutput.pdf` is left, and Ubayd handles it. | Done | | `data/raw-manifest.json`, `docs/data-sources.md` | Done. | Read "Boundary files" in `data-sources.md` and be able to say why the 2011 file doubled and why area must be measured after reprojecting. |
| T0.7 | Email the Municipal Demarcation Board to ask permission to publish ward geometry. The three boundary files say "No License Provided. Request permission to use". Edit and send the draft in `docs/mdb-permission-email.md`, check the contact address on the MDB site, and log the reply in `docs/data-sources.md`. Needed before the map is published (week 9), not before. | Ubayd | S | `docs/mdb-permission-email.md`, `docs/data-sources.md` | Email sent, date noted. Reply, if any, recorded. | Asking permission to use public data, and what "no licence" means. |
| T0.2 | Repo skeleton: uv project, `wardpop` package with a Typer CLI stub, ruff, mypy, pytest, folder layout, `.env.example`, licences, GitHub Actions CI. Extend the existing `.gitignore`, do not replace it. | Sonnet, low | M | `pyproject.toml`, `src/wardpop/{__init__,cli,config}.py`, `tests/test_cli.py`, `.github/workflows/ci.yml`, `LICENSE`, `LICENSE-DATA.md`, `.gitignore` | `uv run wardpop --help` works. `ruff`, `mypy`, `pytest` pass locally and in CI. `git ls-files data` shows only `data/raw-manifest.json`. | How a Python project is laid out and what each tool checks. |
| T0.3 | Earth Engine: register a noncommercial project (Community tier), authenticate, and add `wardpop ee check`, which prints the building count for one hand-drawn rectangle in Cape Town from the 2022 temporal layer and confirms each asset in `config.py` exists and has 2022 data (2016 too for the building layer). | Ubayd (registration), then Sonnet, medium | S | `src/wardpop/ee/{__init__,check}.py`, `src/wardpop/config.py`, `docs/data-sources.md` | Command prints a plausible count. Every Earth Engine asset ID in `data-sources.md` is confirmed or corrected. No billing account added. | How Earth Engine runs code on Google's side and returns only results. |
| T0.4 | Close every UNVERIFIED and PARTLY row in `data-sources.md` and every learning link in `method.md`, with link and read date. Includes IEC ward registration data for 2021 (access and terms) and GitHub limits. No requests to statssa.gov.za. | Sonnet, medium | M | `docs/data-sources.md`, `docs/method.md` | No UNVERIFIED rows left, or each remaining one has a stated reason. A clear yes or no on the IEC check. | Which sources carry which licence, and why it matters for publishing. |
| T0.5 | First notebook: read the ward spreadsheet with pandas (codes as text), plot the distribution of ward population, list the 10 largest and smallest wards, add up wards by 5-digit prefix and confirm they match the municipal sheet. Once T0.6 is done, open the 2020 shapefile with GeoPandas and map Western Cape ward populations and densities. | Ubayd | M | `notebooks/01_wards_first_look.ipynb` | Notebook runs top to bottom. Three written observations at the end. | pandas and GeoPandas basics, coordinate reference systems, why density is the better target. |

## Week 2: ingest and Western Cape buildings (23 to 29 Nov)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T1.1a | `ingest` stage, tables: a reader for SuperWEB exports (rules in `data-sources.md`, "Files on disk") and for the ward spreadsheets, locating files through `data/raw-manifest.json` and refusing a file whose SHA-256 differs. Canonical tables for 2022 (total, sex, age bands), municipal 2022, Census 2011 on 2016 wards, and 1996 to 2011 on 2011 wards. Pandera schemas. Values stay fractional. | Opus, high | M | `src/wardpop/ingest/{superweb,spreadsheets,tables}.py`, `src/wardpop/schemas.py`, `tests/ingest/*`, `tests/fixtures/` | `wardpop ingest` writes the four tables. Tests cover the decimal comma, the `Total` row and column, all three label formats, duplicate IDs and ID type. A printed report reproduces every total in the manifest and the exact ward-to-municipality sums. | Why real-world files need a careful reader, and how schema checks catch bad joins. |
| T1.1b | `ingest` stage, geometry: read the three boundary files into `wards_2020`, `wards_2016`, `wards_2011` tables. Drop the exact duplicate records in the 2011 file (keep the first per `WardID`, assert 4,277 rows). Fix invalid geometries, reproject from Web Mercator to an equal-area projection before computing area (never use `Shape__Are`), check each code set matches its population table exactly, and derive municipality, district and province for each 2020 ward. T0.6 is done and the code match is already confirmed in `data-sources.md`, so this task asserts it again as a test. | Opus, high | M | `src/wardpop/ingest/geometry.py`, `tests/ingest/test_geometry.py` | Three geometry tables. A report listing any code that is in a table and not in its boundary file, or the reverse. Zero mismatches for 2020, or the task stops and reports. | Geometry validity, projections, and why area must be computed in an equal-area projection. |
| T1.2 | `ee upload-wards` and `ee extract` for building level features on the Western Cape: count, built area, height statistics and volume per ward from the 2022 temporal layer, exported as a table. Record EECU used. | Opus, high | L | `src/wardpop/ee/{upload,buildings,tasks}.py`, `tests/ee/*` | A CSV with one row per Western Cape ward (406) lands in `data/interim/ee/`. Rerunning skips completed exports. EECU cost is logged. No polygons exported. | Reducers, `scale`, and why raster sums beat polygon joins here. |
| T1.3 | Check the Earth Engine numbers: for five wards of different types, compare the raster-based count with a V3 polygon count, test that sums are stable across scale settings, and compare against a hand count on imagery for two small wards. Write up what the presence threshold does. | Opus, high | M | `src/wardpop/ee/checks.py`, `tests/ee/test_scale_stability.py`, `docs/notes/buildings-check.md` | A short note with a table of the five wards. A decision on the presence threshold with reasons. A regression test for scale stability. | How to distrust a number until it has been checked two ways. |

## Week 3: crosswalk, remaining features, pilot table (30 Nov to 6 Dec)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T1.8 | Building-weighted ward crosswalk, as specified in `method.md` section 3b. Cut old and new wards against each other on the laptop, get 2016 building counts per piece from Earth Engine, build the weight tables for 2011 to 2016 (test), 2016 to 2020 and 2011 to 2020. Run the test against Stats SA's own Census 2011 on 2016 wards. The pass marks are fixed in `method.md` and must not be changed after seeing the result. | Opus, xhigh | L | `src/wardpop/crosswalk/*.py`, `src/wardpop/ee/pieces.py`, `tests/crosswalk/*`, `docs/notes/crosswalk-test.md` | Weights for each old ward sum to 1. National and municipal totals conserved within 0.1%. A report with the test metrics, pass or fail, and the 20 worst wards. If it passes, `census_history_on_2020wards.parquet` is written with 2011 population, 1996 to 2011 dwellings and the negative-growth flag. | Areal interpolation, and how to test a method against a published answer before trusting it. |
| T1.4 | Remaining feature groups for the Western Cape: building size distribution (V3), growth 2016 to 2022, night lights, land cover shares, GHSL, terrain, context features. | Opus, medium | L | `src/wardpop/ee/{polygons,lights,landcover,ghsl,terrain}.py`, `tests/ee/*` | One CSV per group, cached. Each feature has a unit and a one-line definition in code. | What each layer measures and what it cannot see. |
| T1.6 | `features` stage: join groups into one table, validate with pandera, generate the data dictionary. Census-history columns are tagged so the buildings-only model cannot select them. | Sonnet, low | S | `src/wardpop/features/build.py`, `tests/features/*`, `docs/data-dictionary.md` | `wardpop features` writes `features.parquet`. Dictionary lists every column with unit, source and which model may use it. A test fails if a census-history column reaches the buildings-only feature list. | Why a single validated table is the contract between data and model. |
| T1.7 | Exploration notebook: people per building by ward, scatter of log population against log built volume, which wards sit far off the line. Look at 10 of them on satellite imagery and write what you see. If the crosswalk passed, also plot 2011 against 2022 population per ward. | Ubayd | M | `notebooks/02_pilot_eda.ipynb` | Notebook with plots and a written list of 10 wards and observations. First guess at settlement type thresholds. | Reading scatter plots on log axes. What the hard cases look like on the ground. |
| **R1** | **Fable review.** Bring: `data-sources.md` after T0.4 and T0.6, the buildings check note, the crosswalk test report, the EECU log, the data dictionary, notebook 02 observations. Questions: does the national run fit the quota, is the crosswalk sound enough for the census-informed model, are any features leaking. | Fable, high | S | | Written go or change list before national extraction. | |

## Week 4: national features and the evaluation harness (7 to 13 Dec)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T2.1 | National extraction: run all feature groups for the other eight provinces in batches, with a quota guard that stops before a set EECU limit. | Opus, medium | M | `src/wardpop/ee/tasks.py`, `src/wardpop/cli.py` | Feature table has a row for each of the 4,468 wards. Missing values are counted and explained. Total EECU logged. | Running long jobs in resumable batches. |
| T1.5 | Comparison products, national: sum WorldPop, GHS-POP (and Meta if T0.4 found usable access) within each ward. | Opus, medium | S | `src/wardpop/ee/gridded.py`, `tests/ee/*` | A table of ward sums per product. A check that provincial sums are close to each product's own published totals. | How top-down gridded products are built. |
| T2.2 | Folds and metrics: district-grouped 5-fold assignment over the 52 groups with a fixed seed saved to file, leave-one-province-out, random folds for reference. Metric functions, each able to report with and without the negative-growth wards. Tests that no district spans folds and that fold sizes are balanced. | Opus, xhigh | M | `src/wardpop/validation/{folds,metrics}.py`, `tests/validation/*`, `data/processed/folds.parquet` | Folds file written and its hash recorded. Tests prove group integrity. Metrics are tested against hand-computed values. | Why the split is the most important design decision in the project. |
| T2.3 | Baselines B0 to B3 run through the fold file, with every ratio computed from training folds only. Results table, including municipal-level error. | Opus, high | M | `src/wardpop/models/baselines.py`, `tests/models/test_baselines.py`, `docs/results.md` | `wardpop train --model baselines` writes out-of-fold predictions and a results table. A test fails if a ratio is fitted on test rows. | What a baseline is for, and what leakage looks like in a simple case. |

## Week 5: first model (14 to 20 Dec)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T3.1 | By hand in a notebook: fit linear regression of log population on log built volume with scikit-learn, score it with random 5-fold and with the district folds, and explain the gap in your own words. | Ubayd | M | `notebooks/03_random_vs_spatial_cv.ipynb` | Both scores computed. A written paragraph explaining the difference. | Cross-validation, by doing it, before a model does it for you. |
| T3.2 | LightGBM point model, buildings-only (the headline `estimate`): log density target, nested grouped cross-validation for a 30-setting random search, out-of-fold predictions, MLflow logging of parameters, data hashes and metrics. Run the leakage checklist from `method.md` section 10 and record the result. | Opus, xhigh | L | `src/wardpop/models/{gbm,tuning}.py`, `src/wardpop/models/tracking.py`, `tests/models/*`, `docs/results.md` | Out-of-fold predictions for every ward. Results table shows the model next to every baseline on the same folds, spatial and random. Checklist signed off item by item in `docs/notes/leakage-check.md`. | Gradient boosting, regularisation, nested cross-validation. |
| T3.2b | Census-informed model, only if the crosswalk passed at R1: the same code, folds and search as T3.2 with the census-history features added. Results side by side with the buildings-only model, with and without negative-growth wards, and the leakage caveat from `method.md` section 3b written next to the table. | Opus, high | S | `src/wardpop/models/gbm.py` (feature-set switch only), `docs/results.md`, `docs/notes/leakage-check.md` | A second set of out-of-fold predictions in its own column. No change to the buildings-only numbers. | What prior information is worth, and why a better score can be a less honest one. |
| T3.3 | Ablations and SHAP: retrain with each feature group removed, SHAP summary on out-of-fold models. | Opus, high | M | `src/wardpop/evaluate/{ablation,shap}.py`, `docs/results.md` | A table of error change per removed group. Two figures. | Which signals carry the model, and how to tell. |
| T3.4 | Read the model code and write `docs/notes/how-the-model-works.md` in your own words: what the target is, what happens in one boosting round, what the folds do. Ask Opus to quiz you on it. | Ubayd | M | `docs/notes/how-the-model-works.md` | One page, written by you, that you could say aloud in an interview. | The model, properly. |

## Week 6: error analysis (21 to 27 Dec, light week)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T3.5 | Settlement typing rules and error analysis: metrics per type and province, residual map, Moran's I on residuals, sensitivity run with 2021 buildings. | Opus, high | M | `src/wardpop/evaluate/{typology,errors}.py`, `tests/evaluate/*`, `docs/results.md` | Tables and figures in `results.md`. Typology rules documented and tested. | Spatial autocorrelation, and reading a residual map. |
| T3.6 | Look at the 20 wards with the largest differences on satellite imagery. For each, write what is there and a guess at why the figures differ, in the neutral wording from `responsible-ai.md`. | Ubayd | M | `docs/notes/largest-differences.md` | Twenty short entries. | Where the method breaks and why. This is the material for the write-up. |
| T3.7 | IEC check, only if T0.4 found the 2021 ward registration data on usable terms: registered voters per ward against the adult population from the age bands, and against our estimates. Rank correlation and a scatter. Registration is not population, so no accuracy claim. | Opus, medium | S | `src/wardpop/evaluate/iec.py`, `tests/evaluate/test_iec.py`, `docs/results.md` | One table and one figure, with the approximation for ages 18 and 19 stated. | Using an independent administrative signal, and its limits. |
| **R2** | **Fable review, the important one.** Bring: `results.md`, `leakage-check.md`, the folds code and tests, the crosswalk test report, `how-the-model-works.md`. Audit of leakage, split integrity and whether the model has earned its place over the baselines. | Fable, xhigh | M | | Written sign-off, or a list of fixes, before any uncertainty work. | |

## Week 7: uncertainty (28 Dec to 3 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T4.1 | Quantile LightGBM models and conformal adjustment with district-grouped calibration. Coverage at 50, 80 and 90% overall and by fold, province and type. Interval widths. | Opus, xhigh | L | `src/wardpop/models/{quantile,conformal}.py`, `tests/models/test_conformal.py`, `docs/results.md` | Out-of-fold intervals for every ward. Coverage tables. A test on synthetic data where true coverage is known. No calibration row shares a district with the rows it calibrates. | Quantile loss, conformal prediction, what "calibrated" means. |
| T4.2 | Notebook: plot coverage by settlement type and interval width against ward size. Write what the intervals do and do not include. | Ubayd | S | `notebooks/04_intervals.ipynb` | Plots and one paragraph. | Reading a calibration result. |
| T4.3 | Constrained variant (scale to municipal totals) and municipal aggregation with intervals. | Opus, medium | S | `src/wardpop/models/constrain.py`, `tests/models/test_constrain.py` | Constrained wards sum to municipal totals exactly. Municipal intervals have a stated, defensible method. | Why sums of intervals are not intervals of sums. |

## Week 8: release and one-command rebuild (4 to 10 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T4.4 | `export` stage: release files exactly as specified in `architecture.md`, with `schema.json` and `manifest.json`. Static JSON per ward. | Opus, medium | M | `src/wardpop/export/*.py`, `tests/export/*` | `data/release/v0.9.0/` matches the spec. A test validates the files against `schema.json`. | Treating data as a versioned product. |
| T4.5 | `wardpop all` with hash-based stage skipping, and the full pipeline run in CI on the synthetic fixture. README section on reproducing. | Sonnet, medium | M | `src/wardpop/cli.py`, `src/wardpop/pipeline.py`, `tests/test_pipeline.py`, `.github/workflows/ci.yml`, `README.md` | From a clean `data/` plus the manual files and cached Earth Engine exports, one command rebuilds the release. CI runs the fixture pipeline. | Reproducibility as something you test. |
| **R3** | **Fable review.** Bring: coverage tables, the conformal code and test, the release folder, `schema.json`. Sign-off on uncertainty and a freeze of the release schema. | Fable, xhigh | M | | Schema frozen. v1.0.0 can be cut. | |

## Week 9: API and map (11 to 17 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T5.1 | FastAPI app with the endpoints in `architecture.md`, response models, cache headers, pagination, tests, OpenAPI descriptions. | Sonnet, medium | M | `api/*`, `tests/api/*` | Tests pass. Every response carries `kind`, the interval and the model version. | A typed read-only API (close to what you know from TypeScript). |
| T5.2 | Deploy the API to Vercel after checking current Hobby limits and rate-limiting options. Document limits. Confirm the static JSON fallback works. | Sonnet, low | S | `api/vercel.json`, `docs/api.md` | Public URL answers. Limits documented with links. Ubayd approves the deploy. | Serverless limits and why caching does most of the work. |
| T5.3 | Tile build workflow: tippecanoe in GitHub Actions turns the release GeoJSON into `wards.pmtiles` and attaches it to the release. | Sonnet, medium | S | `.github/workflows/tiles.yml` | A PMTiles file on the release. Its size is recorded. | Vector tiles and why a single static file can replace a tile server. |
| T5.4 | Map app: MapLibre choropleth, ward search, ward panel with estimate, interval, comparison figure and caveat, municipality table, method and downloads pages. Tokens file copied from SA Data Hub with commit hash. | Sonnet, medium | L | `web/*` | Works at phone and desktop width. Every number is reachable without the map. Lighthouse run recorded. | MapLibre and PMTiles in a stack you already know. |

## Week 10: polish and documentation (18 to 24 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T5.5 | Accessibility and performance pass: keyboard use, contrast, colour-blind-safe scale, loading, empty and error states. | Sonnet, medium | M | `web/*` | Checklist in the pull request with results. | Accessible data visualisation. |
| T5.6 | Copy check: a CI test for the banned phrases, and a read of every page against `responsible-ai.md`. | Opus, medium | S | `tests/test_copy.py`, `.github/workflows/ci.yml`, `web/*` | Test in CI. A list of every sentence changed. | Why wording is part of the method here. |
| T6.1 | Model card and data card from the outlines, filled with real numbers from `results.md`. | Opus, medium (draft), Ubayd (edit) | M | `docs/model-card.md`, `docs/data-card.md` | Every number traces to `results.md`. Ubayd has edited both. | What a model card is for. |
| T6.2 | README a recruiter can read in two minutes: what it is, one map image, headline results with baselines, how to reproduce, limits. | Sonnet, low (draft), Ubayd (edit) | S | `README.md` | Passes the writing-style check. No number that is not in `results.md`. | Presenting results without overselling. |

## Week 11: write-up, review, integration (25 to 31 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T6.3 | Blog post, written by Ubayd from his notes. Opus edits for accuracy against `results.md` and wording rules only. | Ubayd, then Opus, medium | L | `docs/blog-post.md` | A post Ubayd wrote and can defend line by line. | Explaining ML work to a general reader. |
| T6.4 | Short paper-style report: method, results, limitations, 4 to 6 pages. | Opus, high (draft), Ubayd (edit) | M | `docs/report.md` | Every claim has a table or figure behind it. | The shape of a methods paper. |
| **R4** | **Fable review before launch.** Bring: the live site URL, README, model card, blog post, report. Check against `responsible-ai.md` and for any claim the results do not support. | Fable, high | M | | Launch go, or a fix list. | |
| T6b.1 | Labs subdomain: add `labs.sadatahub.tech` to the map project in Vercel, then Ubayd adds the CNAME record at the registrar (DNS is on orderbox nameservers, not Vercel). Check the Hobby plan allows it first. Token drift check script. | Sonnet, low, with Ubayd for DNS | S | `web/next.config.*`, `scripts/check-tokens.mjs`, `docs/sa-data-hub-integration.md` | The map answers at `labs.sadatahub.tech`, or a note says why not. | DNS records, and hosting one product across two repos. |
| T6b.2 | In the SA Data Hub repo: one link to the Labs site, placed and worded so it cannot be read as an official figure. Nothing else: no import, no new category, no new data type. | Sonnet, low | S | SA Data Hub: one component or page, its test | Pull request open, SA Data Hub CI green. Ubayd merges. | Keeping a live site stable while linking new work to it. |

## Week 12: launch and buffer (1 to 7 Feb)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T6.5 | Cut v1.0.0, make the repo public if it is not already, post. Each needs Ubayd's explicit yes. | Ubayd | S | | Release published. | |
| T7.1 | Stretch, first choice: Census 2011 back-test, the buildings idea trained and tested on Census 2011 ward figures with 2011-era covariates. | Opus, xhigh | L | `src/wardpop/backtest/*` | A results section comparing the method with real counts. | The strongest evidence the project can produce. |
| T7.3 | Stretch: 100 m grid by built volume. | Opus, high | M | `src/wardpop/export/grid.py` | A raster layer on the map, labelled as a visual aid. | Dasymetric mapping. |
| T7.4 | Stretch, last: small convolutional network on Sentinel-2 patches on Kaggle, same folds. | Opus, high, with Ubayd running the notebooks | L | `notebooks/kaggle/*` | A row in the results table, whether or not it beats LightGBM. | Deep learning on imagery, with a fair comparison. |

The buffer in week 12 is for whatever slipped. Something will.

## Model and usage budget

- Fable: four reviews, nothing else.
- Opus at xhigh: five tasks only (T1.8, T2.2, T3.2, T4.1, and T7.1 if reached). These are the ones where a quiet mistake invalidates the results.
- The crosswalk added one L task and two S tasks. Week 3 is now the fullest week. If it overruns, T1.4 slips into week 4 and T1.5 into week 5. Nothing downstream of the buildings-only model waits on the crosswalk.
- Sonnet does scaffolding, the API, the frontend, CI and doc formatting.
- If a week's usage runs short, do the Ubayd tasks. They are scheduled every week for that reason and they are the learning.

## Risks and fallbacks

| Risk | Likelihood | Fallback |
|---|---|---|
| MDB does not permit publishing ward geometry (the boundary files carry no licence) | Medium. Analysis can proceed regardless. | Publish tables without geometry and let users join to MDB's own download. A public ward map is not possible without ward polygons, so the map becomes a chart-and-table site. Ask early (T0.7). |
| Boundary files for 2020, 2016 or 2011 do not match the tables | Closed on 15 November: all three match exactly, after dropping duplicates in the 2011 file. | Re-asserted as a test in T1.1b. |
| The crosswalk fails its test | Medium | Drop the census-informed model, `population_2011` and the negative-growth flag. Report the test result as a finding. Do not loosen the pass marks. |
| The 119 raked wards distort results and cannot be identified | Certain, small | Report metrics with and without negative-growth wards (if the crosswalk passed). State the limit plainly either way. |
| The reuse terms on the Stats SA site are stricter than the wording found in its publications | Low | Publish estimates and differences without republishing the Stats SA ward figures, and link to the source file instead. |
| Earth Engine quota: national extraction exceeds 150 EECU-hours a month | Medium. Known at R1 from the pilot's log. | Spread the run over two calendar months (December and January both fall in the plan). Drop the V3 polygon features, the most expensive group. Over quota is slower, not blocked. |
| Earth Engine registration is refused or delayed | Low | Start T0.3 on day 1. Features from GHSL and WorldCover can be downloaded as country-sized files if needed, at the cost of the building height features. |
| The model does not beat the simple baselines | Real possibility | Publish that. "Building volume alone gets within X%, and extra features add little" is an honest result with the same pipeline, intervals and map. |
| Laptop memory | Medium | Rules in `architecture.md`. Kaggle CPU notebooks as a second machine. |
| Claude usage limits | Medium | Task sizing above. Ubayd tasks fill gaps. |
| A free tier changes | Medium over a year | Static release files and static JSON fallback mean the map and data survive without the API host. |
| Scope creep (grid, deep learning, 2011 change) | High | Stretch items are only in week 12 and only after R4. |
| Results are read as a claim about the census | Medium | `responsible-ai.md`, the CI copy check, review R4. |

## Minimum version that is still worth showing

If time runs short, finish this and stop:

1. Pipeline from manual files and cached exports to release files, one command, tested in CI (through T4.5).
2. Out-of-fold ward estimates for the whole country with spatial cross-validation, baselines on the same folds, and the random-versus-spatial comparison.
3. Calibrated 90% intervals with measured coverage.
4. A static map with ward search, reading the static JSON files. No Python API.
5. README, model card and one blog post.

This is the buildings-only project. It needs the 2020 boundary file and none of the Census 2011 work.

Cut first: the census-informed model and crosswalk, the IEC check, the FastAPI deployment, the Labs subdomain, the report, every stretch item.

## Prompt for the first Claude Code task (T0.2)

`uv` is installed and T0.2 is done.

```
Read CLAUDE.md and docs/architecture.md (sections "Repo layout", "Tooling", "CI" only).
Task T0.2: create the repo skeleton. uv project named sa-ward-population with a src-layout
package `wardpop`; a Typer CLI in src/wardpop/cli.py with stub commands for each pipeline
stage (ingest, crosswalk, ee, features, folds, train, evaluate, export, all) that print
"not implemented" and exit 0; src/wardpop/config.py holding paths and a version string;
ruff, mypy (strict on src/) and pytest configured in pyproject.toml; one test that
`wardpop --help` lists every stage; .env.example with EE_PROJECT; LICENSE (MIT) and
LICENSE-DATA.md (CC BY-NC 4.0 for columns this project produces, a statement that Stats SA
figures stay under Stats SA's terms, and a TODO for attribution lines);
.github/workflows/ci.yml running uv sync --frozen, ruff check, ruff format --check, mypy
src, pytest. A .gitignore already exists: extend it, do not replace it, and keep data/
ignored except data/raw-manifest.json. Do not touch anything in data/raw/. Do not add any
pipeline logic, Earth Engine code, API or web code.
main is protected: work on a branch named chore/repo-skeleton and open a pull request only
when I ask. Show me the plan first since this touches more than three files. Done means
all four checks pass locally and you paste their output, and `git ls-files data` shows
only data/raw-manifest.json. End with the NEXT block.
```
