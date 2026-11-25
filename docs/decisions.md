# Standing decisions

Every decision made so far, one line each. Started at review R1 on 16 November 2026.

**How to use this file**

- Read it before any task. Where it disagrees with an older doc, this file wins.
- Do not reopen a decision because you would have chosen differently. Reopen one only with new evidence, and then stop and ask Ubayd: a change to method, licence position or framing is his call.
- Pass marks and decision rules are written down before the result they judge. They are never moved afterwards. (P3)
- When a task or review makes a new standing decision, add a line here in the same PR: next free ID, date, decision, reason.

"R1" in the date column means decided at review R1, 16 November 2026 (`docs/review-notes/R1.md`).

## Method

| ID | Date | Decision | Reason |
|---|---|---|---|
| M1 | 15 Nov | One row per 2020 ward. Target is log population density. The point estimate is the median prediction turned back into people. | Populations and areas span orders of magnitude. A log error means the same percentage everywhere. |
| M2 | 15 Nov | Every published ward estimate is out-of-fold: it comes from a model trained without that ward's district. | Otherwise the model partly recites its training target and "independent" is untrue. |
| M3 | 15 Nov | Primary validation is district-grouped 5-fold over 52 groups, assigned once with a fixed seed and read from `data/processed/folds.parquet`. Leave-one-province-out is the harsher check. Random 5-fold is for reference only. | Neighbouring wards look alike, so random splits report errors that are too low. |
| M4 | 15 Nov | Hyperparameters are tuned inside the training folds, with inner folds also grouped by district. | Tuning on test folds leaks. |
| M5 | 15 Nov | Never a feature: any population product (WorldPop, GHS-POP, Meta), anything derived from the 2022 target, province, district or municipality identifiers, coordinates. | Census information through the back door, or regional memorising. |
| M6 | 15 Nov | Baselines B0 to B3 run on the same fold file as the model. Every ratio is fitted on training folds only. | A model is only worth publishing if it beats simple methods under the same test. |
| M7 | R1 | Add baseline B0b: every ward gets the training-fold median ward population. | Log density and log ward area correlate at -0.96, and a constant 9,980 people has a median error of 34%. B0 is too weak a floor. |
| M7b | R1 | Never quote R² on log density. Skill is stated against the best baseline on the same folds. | Ward area alone gives an R² of about 0.92. |
| M8 | R1 | The crosswalk test result (FAIL, run once on 15 Nov) is accepted. Dropped for good: the census-informed model, `estimate_informed` and its interval, `population_2011`, the negative-growth flag, the dwellings history, task T3.2b, and every "with and without negative-growth wards" split. | Item 3b failed by itself (86.7% against 90%). R1 found no fault in the test. The marks were fixed in advance. |
| M9 | R1 | The crosswalk code, weights and test stay in the repo as a tested negative result and are reported as a finding. They feed no model. Any rerun with a changed rule is post hoc and labelled so. | An honest negative result is worth keeping. A tuned rerun is not a test. |
| M10 | 15 Nov | Model: LightGBM, small trees, strong regularisation, about 30 random-search settings. Interpretation by SHAP on out-of-fold models and by ablation. | 4,468 rows is a small table. |
| M11 | 15 Nov | Intervals: conformalized quantile regression, calibration split by district. Coverage is reported as measured, never as guaranteed. Target for the 90% interval: 88 to 92%. | Districts are not exchangeable, so the conformal guarantee does not hold. |
| M12 | R1 | Pilot intervals: grouped split-conformal in log space, one width per held-out district. For held-out district D, the calibration residuals come from an inner leave-one-district-out over the other five: each of them is predicted by a model trained on the remaining four. No model behind a calibration residual has seen D or the ward the residual belongs to. T3.0's out-of-fold residuals are not reused, because those models trained on D. Western Cape pilot only. T4.1 replaces it. | Rule 9 needs an interval on every published number, and the full method is weeks away. |
| M13 | R1 | The Western Cape pilot model uses LightGBM settings written into `config.py` in task T2.2, before the first baseline or model is scored against population, with no tuning, under leave-one-district-out over the 6 Western Cape groups. That scheme is a column in `folds.parquet`. | 406 rows in 6 groups cannot support a search without tuning on the test. |
| M14 | R1 | Feature groups for the national run are chosen by cost and prior reasoning. Western Cape model scores never decide what is extracted or kept. | `method.md` section 10: feature choices tuned on test-fold scores invalidate the results. Six groups are too few to judge anyway. |
| M15 | R1 | Anything about the features or search space changed after seeing Western Cape pilot results is listed in `docs/notes/leakage-check.md`, and national metrics are also reported with the Western Cape left out. | The Western Cape is part of the national test. This keeps the pilot from quietly tuning it. |
| M16 | 15 Nov | `estimate_constrained` is the estimate scaled so each municipality sums to its Census 2022 total. Simple proportional scaling. | For readers who need figures consistent with official municipal totals. |
| M17 | 15 Nov | The 119 raked wards and the 287 unresolved wards cannot be identified. That is stated as a limit. No proxy flag is built. | Stats SA does not publish which wards they are, and the crosswalk proxy is gone (M8). |
| M18 | 15 Nov | Grid output, the 2011 back-test and deep learning are stretch work, only after R4. | Scope. |
| M19 | 16 Nov | Folds are assigned by SHA-256 order from seed 2022, with no library random generator: district groups go greedily to the fold with the fewest wards, random folds deal wards in hash order. `folds.parquet` file SHA-256 `6c4a08d8...4c5a`, content SHA-256 `9e157e7b...e1bc` (full values in `docs/notes/leakage-check.md`). Pilot settings (M13) are in `config.PILOT_LGBM_PARAMS`: L1 objective on log density, 8 leaves, depth 3, 20 wards per leaf, 300 rounds at 0.05, no early stopping. | T2.2. The same folds on any machine, balanced (852 to 943 wards per district fold). L1 gives the median (M1). Settings from M10 and row counts only. |
| M20 | 16 Nov | Baseline definitions, used unchanged by T2.3n: B0 is pooled training density (total people over total area) times ward area. B1 is one pooled training ratio (total people over total buildings) times building count; the per-type variant waits for T3.5. B2 regresses log population on log(volume + 1 m³) and predicts exp of the fitted log. Skill is stated against the best baseline for each metric: on the pilot, B1 at ward level and B0b at municipal level. | T2.3. Pooled is the usual meaning of a mean density or ratio. The + 1 keeps a ward with zero volume defined (method.md says log volume). No single baseline row is best on every metric. |
| M21 | 17 Nov | The shuffled-target check shuffles ward population in SHA-256 order with seed 2022, recomputes density from the true area, and runs the model and B0b on the same folds. Pass: the model's median error is not more than 2 points below B0b's. Training runs log to a local MLflow store (`mlruns/`) with MLflow's telemetry switched off. | T3.0. A reproducible shuffle, and the mark from review item A7. MLflow sends usage data by default. |
| M22 | 18 Nov | Pilot interval rules (T4.0), fixed before the first real run. Score: the inner model's absolute log error, \|ln(actual) - ln(predicted)\|. Width for district D: the k-th smallest of the n pooled ward scores from the other five districts, k = ceil((n + 1) x 0.9), every ward counted once. Interval: the T3.0 estimate divided and multiplied by exp(width). Before any width is computed, the code must reproduce the stored T3.0 estimates (relative difference at most 1e-9). The 88 to 92% target (M11) applies to coverage over all pilot wards. Per-district coverage is reported with its ward count and below and above counts, and has no mark. The plan's risk rule ("if per-district coverage is far off, the ward table stays behind the login") changes nothing for the pilot, because the ward table is behind the login anyway (O2). | M12 asks for one width per district in log space, which a symmetric log score gives. The rank rule is plain split-conformal. Counting wards, not districts, matches how coverage is counted. In a district of 15 wards one ward moves coverage by 6.7 points, too rough for a mark of its own. |
| M23 | 23 Nov | Pilot municipal intervals, fixed before the first real run and kept whatever coverage comes out (P3). Split-conformal on municipal log errors from the stored inner leave-one-district-out predictions in `intervals_pilot_wc_calibration.parquet` (T4.0), with no retraining. For held-out district D: take the calibration rows with `calibrates_fold` = D, group them by municipality, sum the inner predictions (pred_M) and Stats SA's ward figures (actual_M); every municipality must have all its wards and at least 2. Score s_M = \|ln(actual_M) - ln(pred_M)\|, each municipality counted once. With n_D municipalities outside D, the width Q_D is the k-th smallest score, k = ceil((n_D + 1) x 0.9), using `conformal_rank` and `conformal_quantile` unchanged. The estimate est_M is the sum of the unrounded out-of-fold ward estimates (T3.0); the interval is est_M x exp(-Q_D) to est_M x exp(Q_D), rounded outward with `round_interval`. The outer out-of-fold residuals are never used. Coverage has no mark and no target: it is reported as measured, with below and above counts; publicly for the whole province only (W11), per district only in the internal meta file. The run must first reproduce the stored ward widths from the calibration file. | The ward intervals are too wide to say much about a municipal total, and the municipal point error (median 14.4%, `docs/results.md`) was already known when this rule was chosen. Fixing the rule now, with no mark, means the result cannot steer it. With 25 municipalities in 6 districts one municipality moves coverage by about 4 points, too rough for a mark. Reusing the stored inner predictions keeps the M12 guarantee that no model behind a width saw D. |

## Features and Earth Engine

| ID | Date | Decision | Reason |
|---|---|---|---|
| F1 | 15 Nov | Building presence threshold 0.5. | Closest to V3 footprint area in all nine scale and cut combinations tested (T1.3). |
| F2 | 15 Nov | Buildings are read from the layer's stored coarser levels at 8 m, in the UTM zone of each batch. | Native 0.5 m pixels cost about 20 EECU-seconds per km², 8 m about 0.14. |
| F3 | 15 Nov | Count and volume are treated as scale-stable (at most 0.12% between 2 and 16 m). Built area is an 8 m quantity and is described that way. | T1.3. |
| F4 | R1 | Buildings extract version 3 freezes the band list before any national run: version 2's bands plus `building_volume_built_m3` (height times area over built pixels) and `presence_area_m2` (presence times area, no threshold). New bands and `height_p90_m` go through the T1.3 scale check. No band is added after the national run starts. | Unmasked volume is up to 4.3 times GHSL volume in large sparse wards. A band added later costs a second national run (about 47 EECU-hours). |
| F5 | R1 | `height_mean_m` is `building_volume_built_m3 / built_area_m2`, the mean height over built pixels. The version 2 column (unmasked volume over thresholded area) is not a feature. | The old value exceeded the 90th percentile height in 284 of 406 wards. |
| F6 | R1 | `lc_other_share` stays in the land cover table and is never a model feature. | Nine shares sum to 1, so one is the reference class. This one measures snow, moss and lichen. |
| F7 | R1 | The model's features are an explicit allow-list in the feature registry. A test fails if any other column reaches a model. | One place to audit for leakage. |
| F8 | R1 | `ward_area_km2` stays an allowed feature. T3.3 includes one ablation with intensive features only (no ward area, no ward totals). | Area is listed in `method.md`. The ablation shows how much comes from buildings and how much from how wards are drawn (M7). |
| F9 | R1 | Growth uses count and volume only. The national 2016 run reads at 16 m, count and volume only, if a Western Cape check passes: median difference from the stored 8 m values at most 0.1% and every ward within 1%. If not, 8 m. The growth guard compares the definitions of the two columns it uses, not the whole extract version. | Saves about 22 to 32 EECU-hours. T1.3 and the T1.8 pilot showed both columns stable to 16 m. |
| F10 | 15 Nov | V3 polygons at confidence 0.70 or more. Size bins under 20, 20 to 60, 60 to 150, 150 to 400, 400 m² or more. Dense cell means 1,000 buildings per km². These are fixed first guesses and are never tuned against population. | Set before any population was joined. Tuning them later would be feature choice on the test. |
| F11 | 16 Nov | Dense-distance version 2 masks cells beyond the 512 km search radius. | Earth Engine returns about 46,341 km there instead of an empty value. |
| F12 | 15 Nov | Read scales: land cover 10 m, GHSL 100 m, terrain 30 m, lights 100 m, dense distance 1 km. | Each was tried at two scales (T1.4). Coarser changed the answer. |
| F13 | 15 Nov | Layer years: buildings 2022 for levels and 2016 for growth, lights 2022, land cover 2021, GHSL 2020 epoch. | Closest available to census night, February 2022. |
| F14 | R1 | The 2021-buildings sensitivity run covers the Western Cape only. | A national rerun costs about 47 EECU-hours for one sensitivity row. |
| F15 | R1 | Baseline B2 is run once with `building_volume_m3` and once with `building_volume_built_m3`. Both rows are reported. | Each volume is weak in different places. Reporting both avoids picking one after seeing scores. |
| F16 | R1 | Derived features (per km² versions, volume per building) are computed on the laptop in the features stage from scale-stable columns. | No Earth Engine cost, and trees do not learn ratios easily. |
| F17 | 16 Nov | `presence_area_m2` is scale-stable (at most 0.11% between 2 and 16 m on eight wards, mark 1%). `building_volume_built_m3` and `height_p90_m` move with scale and are 8 m quantities, like built area. The buildings band list is frozen at version 3. | T1.9 scale check, `docs/notes/buildings-check.md`. Marks written before the run. |
| F18 | 16 Nov | The Western Cape features table holds `ward_id`, `boundary_year`, every column of the buildings (version 3), growth, local context and group CSVs, then four derived features: building count, unmasked volume and presence area per km2, and unmasked volume per building (empty where the count is 0). `imagery_year` is not a column; the meta file records it. The stage refuses inputs from another buildings method version, from another group version, or built from a different buildings run. | Derived features use only the scale-stable columns (F3, F17). A stale input would join numbers that describe different runs. |
| F19 | 16 Nov | The 16 m check passed: 2016 count and volume at 16 m against the stored 8 m values on the Western Cape differ by a median of 0.026% (count) and 0.020% (volume), at most 0.49% in any ward. The national 2016 run reads count and volume at 16 m (F9). | T2.1a, `docs/notes/scale-check-16m.md`. Marks fixed at R1. |
| F20 | 23 Nov | The Western Cape growth table is not rebuilt at 16 m. It keeps reading the 8 m 2016 run. Growth reads a province's 8 m 2016 file where one exists and its 16 m file otherwise, so only the other eight provinces read 16 m. | Ubayd's decision on 23 Nov. F19 found the two scales differ by a median of about 0.02%, and the built Western Cape tables stay as they are. |

## Data

| ID | Date | Decision | Reason |
|---|---|---|---|
| D1 | 15 Nov | The comparison figure is Stats SA's Ward Level Small Area Population Estimates 2022 on the 2020 wards (4,468). | The only ward-level 2022 figure. |
| D2 | 15 Nov | No request is ever made to statssa.gov.za. Stats SA files are placed by hand in `data/raw/`, kept with their downloaded names, and listed with SHA-256 in `data/raw-manifest.json`. | Same rule as SA Data Hub. |
| D3 | 15 Nov | IDs are strings. Every ward table carries `boundary_year`. Ward vintages are never joined by code. | About half the codes shared between 2016 and 2020 are different polygons. |
| D4 | 15 Nov | Area is measured in an equal-area projection. `Shape__Are` is never read. Exact duplicates in the 2011 file are dropped. | The files are in Web Mercator, and the 2011 file stores every ward twice. |
| D5 | 15 Nov | Values stay fractional until publication. | The source figures are weighted. |
| D6 | 15 Nov | Raw building polygons and rasters are never downloaded. Earth Engine reduces to per-ward tables. Every reduction sets `scale` and `crs`. | 8 GB laptop, and reproducible sums. |
| D7 | 15 Nov | No data file is committed. `data/` is git-ignored except manifests. | Licences and repo size. |
| D8 | 15 Nov | Comparison products (B3) are WorldPop R2025A and GHS-POP. Meta's product is left out. | Meta's census year could not be confirmed. |
| D9 | 15 Nov | OpenStreetMap is not used in version 1. | Share-alike terms and laptop memory. |
| D10 | 15 Nov | The IEC check (T3.7) stays conditional on Ubayd finding 2021 ward registration data on usable terms. | Not found by search, and the IEC site blocked the fetch. |
| D11 | 25 Nov | T1.5 reads WorldPop R2025A for 2022 (the `ZAF` image) and the GHS-POP R2023A 2020 epoch, not the 2025 projection. Each is summed on its own grid: the image's own projection at its nominal scale. Before any export, a preflight reads the selection's image count (must be exactly 1) and the image's CRS and scale. Refused, in the preflight and again on the exported rows: a scale more than 1% off the documented native scale (92.77 m, 100 m), a WorldPop CRS other than EPSG:4326, rows in more than one CRS or with none. Refused after the export: a province where the count sum and the density sum differ by more than 0.5%, and for GHS-POP a ward whose unmasked cells cover less than 98% or more than 102% of its area (WorldPop is masked outside settlements by design, so not checked). The CSVs go to `data/interim/ee/comparison/`, which the features stage never reads; only the B3 baseline code may import the module. | A sum of people counts read off the native grid changes the totals without any error. 1% allows Earth Engine's rounding of the 3 arc-second size (92.766 m) while a wrong pyramid level is at least 2 times off. 0.5% is far below the 75% shortfall of one pyramid level, and both sums share the same pixel weights, so on the native grid they should agree to rounding. 98 to 102% is the coverage band the feature groups use (`groups.py`). 2022 is census year; GHS-POP's nearest estimate is 2020 (D8, M5). |

## Licence

| ID | Date | Decision | Reason |
|---|---|---|---|
| L1 | 15 Nov | Code is MIT. Columns this project produces are CC BY-NC 4.0. Stats SA figures stay under Stats SA's terms. | Stats SA's reuse condition forbids selling reprocessed data without permission. |
| L2 | 15 Nov, sharpened at R1 | Until MDB gives permission, nothing that draws or redistributes MDB ward geometry is public. That covers simplified polygons, tiles, figures with boundaries, one dot per ward, and unlisted public URLs. | The portal says "No License Provided. Request permission to use". |
| L3 | R1 | Public without MDB permission: tables keyed by ward code, and charts that draw no boundary. | A ward code is an identifier. It carries no geometry. |
| L4 | R1 | A map with polygons may run on localhost, or on a Vercel preview deployment behind Vercel Authentication. Never on a production domain. | Access-controlled, so nothing is redistributed. Vercel's docs (15 Sep 2026) put Standard Protection on all plans. |
| L5 | R1 | If MDB has not agreed by 11 January 2027, the launch site is tables and charts with no map. A follow-up goes two weeks after the first email. | Week 9 is when the full site is built. |
| L6 | 15 Nov | Open Buildings is used under CC BY 4.0 (the user's choice of two). | No share-alike. |
| L7 | 15 Nov | Stats SA ward figures may be shown, credited to Stats SA with the product name and marked as the source for our own analysis. If the terms turn out stricter, those columns are dropped and the docs link to the source. | Stats SA reuse condition as read by Ubayd on 15 Nov. |
| L8 | 15 Nov | The repo stays private until Ubayd says otherwise. | Rule 10. |

## Framing and wording

IDs start with W so they cannot be confused with review points R1 to R4.

| ID | Date | Decision | Reason |
|---|---|---|---|
| W1 | 15 Nov | Wording follows `responsible-ai.md`: "model estimate", "areas where independent estimates differ", "compared with Stats SA's ward-level estimates". The phrases in that file's right-hand column are never used in public copy. | A difference shows two methods disagree. It does not show which is closer. |
| W2 | 15 Nov | Every published estimate is shown with its interval. Official figures and model estimates never share a column, series or colour without a label. | Rule 9. |
| W3 | 15 Nov | No ranking of places by size of difference. No leaderboard. Ward pages all look the same. | Political misuse. |
| W4 | R1 | Western Cape pilot results may be published only as a pilot, with this sentence beside them: "Pilot: Western Cape only, 406 wards in 6 districts. These figures show the pipeline works. They are not the project's accuracy and will change when the other provinces are added." | Six groups are too few for an accuracy claim, and Ubayd wants it live early. |
| W5 | R1 | The pilot site is public but quiet until R4: `noindex`, no posts, no link from SA Data Hub. | It is a preview. The launch comes after R4. |
| W6 | 15 Nov | The site is a SA Data Hub Labs project at `labs.sadatahub.tech`. SA Data Hub gets one link at launch and nothing else during the break. | Keeps modelled figures apart from sourced official ones. |
| W7 | 15 Nov | Every page header says "Independent model estimate, not an official statistic". "2022" is in the title of every page and file. | So it cannot pass for a Stats SA product or a current figure. |
| W8 | 15 Nov | A courtesy email to Stats SA before posting is Ubayd's decision. | Needs his explicit yes. |
| W9 | R1 | The banned-phrase CI check covers public copy: `web/`, `README.md`, `docs/results.md`, the model card, data card, report and blog post. Internal engineering docs are out of scope. | `responsible-ai.md` has to list the phrases in order to ban them. |
| W10 | 21 Nov | The pilot is hosted at a free `*.vercel.app` address, not at `labs.sadatahub.tech`. This replaces the address in W6. No DNS record is added and `sadatahub.tech` is not touched. The Labs project itself, and the single SA Data Hub link at launch, stay as W6 says. Whether to move to a custom domain at launch is decided later. | Ubayd plans to change the `.tech` domain next year, and a `*.vercel.app` address needs no registrar change. Asked by Ubayd on 21 Nov. |
| W11 | 23 Nov | The pilot publishes municipal results for the whole province only: the number of municipalities, how many Stats SA municipal totals fall inside their interval, below it and above it, the median interval width as a percent of the estimate, and the median municipal error already in `docs/results.md`. No per-district or per-municipality outcome, and no municipal estimate, interval or difference, in public copy or in `results.json`. Per-district counts stay in the internal meta file and parquet. O2 and W3 stand. | Summary only decided by Ubayd on 23 Nov; overall only chosen by the conductor on 23 Nov under Ubayd's delegation, after review of PR #43. A named row such as Cape Town next to its official total is the misuse case W3 guards against, and per-district counts of 1 to 7 municipalities identify places by subtraction (all minus the listed districts) or by a uniform outcome (a row where every member misses, or every member is inside). |

## Compute and money

| ID | Date | Decision | Reason |
|---|---|---|---|
| C1 | 15 Nov | Earth Engine Community tier, 150 EECU-hours a month. Our own cap is 120. No billing account. | Free, with headroom. |
| C2 | R1 | The quota covers batch and online use, and our log records batch tasks only. So the guard stops at 110 logged hours, holding 10 for unlogged use. Ubayd reads "Completed EECU-seconds" in Cloud Monitoring once a month and the figure goes in `ee-setup.md`. | The tiers page, read 16 Nov 2026. |
| C3 | R1 | The national run is spread over November, December and January. No feature group is dropped. | About 120 EECU-hours remain at full specification, which equals one month's cap. |
| C4 | 15 Nov | Work runs in province or district batches, every export is cached, and nothing is computed twice. | A failed task loses little. |
| C5 | R1 | V3 polygon tasks are planned by wall-clock time. Their EECU is taken from the Cloud Monitoring reading (C2), not guessed. They run last in a month. | Tasks report about 0 EECU yet run 5 to 90 minutes. |
| C11 | 25 Nov | In December 2026, V3 runs before land cover. This replaces "last in a month" in C5 for that month. After V3, Ubayd reads Google's counter again. A land cover province starts only if the latest Google figure, plus the land cover hours logged since that reading, plus its projected hours, is at most 120 h (C1). Checked by hand: no code enforces it. The 110-hour guard on our log is unchanged. | With V3 last, the guard holds NC and NW V3 until January (log about 103 h, NC guard projection 10.4 h). The feature table needs every group, so the model and R2 would wait too. V3's real cost is unknown, hence the second reading. Ubayd's yes on 25 Nov. |
| C6 | 15 Nov | Nothing that costs money. Laptop rules: Polars or DuckDB, GeoPandas only in `ingest/`, no stage holds more than the feature table. | R0 budget, 8 GB. |
| C8 | R1 | No province outside the Western Cape is extracted until two things are written down: Ubayd's answer to open question O1 below, and the first Cloud Monitoring reading in `ee-setup.md` (task T0.9). | The November decision is his, and C2 and C5 mean nothing until the real meter has been read once. |
| C7 | 15 Nov | Hosting is Vercel Hobby. The Python API is optional and is the first thing cut. Static files are the product. | A free tier can change. Static files survive. |
| C9 | 16 Nov | The T0.9 reading is Google's quota counter: 60.64 EECU-hours (218,294 of 540,000 EECU-seconds) on 16 Nov, against 70.23 in our log. The 110-hour guard stays on our log. National extraction starts on 1 December (O1). | The log reads 9.6 hours higher, so guarding on it is the conservative choice. C8 is met. |
| C10 | 23 Nov | Every Earth Engine extract and group task is refused until the T0.9 reading for the current calendar month is recorded in `docs/ee-setup.md`, with a 'Read on' date that is not after today. The 110 logged-hour guard stays on our own log (C9). Do not start before 02:00 SAST on the 1st, because the gate uses the UTC month. | C8 asked for a reading each month, and the log is only a floor. South Africa is UTC+2, so between 00:00 and 02:00 SAST on the 1st it is still the previous month in UTC. |

## Process

| ID | Date | Decision | Reason |
|---|---|---|---|
| P1 | R1 | Review points RP, R2, R3 and R4 are run by Opus at xhigh, in a fresh session that wrote none of the code, using `docs/review-checklist.md`. The verdict goes in `docs/review-notes/`. | Fable access ended on 16 Nov. A reviewer who has not seen the code being written catches more. |
| P2 | R1 | An autonomous session continues into the next task only if it has the same model and an effort tag no higher than the session's. It always stops before a review point and before an Ubayd task. | Fewer restarts, without running a task below its effort or reviewing its own work. |
| P3 | 15 Nov | Pass marks and decision rules are fixed before results and never moved after. | The crosswalk test is the model for this. |
| P4 | R1 | Site data reaches the build without being committed. Ubayd runs every deploy from the laptop. | Rules 3 and 10. |
| P5 | 15 Nov | One task per branch, conventional commits, never push to `main`. Every pipeline step ships with tests and a pandera schema. | CLAUDE.md. |
| P6 | 15 Nov | Integration with SA Data Hub is by static versioned exports, reviewed by hand. No scheduled ingestion. | A bad run must not reach a live site. |
| P7 | 20 Nov | The pilot export writes the ward table to `private/ward_estimates.json` inside the release folder. Public files (`results.json`, `manifest.json`, `schema.json`) stay at the top level, and the manifest lists the ward file under `private_files`. | O2 keeps the ward table behind the preview login, so a plain copy of the release folder into `web/public` must not publish it. |
| P8 | 21 Nov | The pilot site has no per-ward scatter, ward lookup or ward table. T5.4p shows tables and charts built from `results.json` only. | Ward data is private (O2, P7), and one dot per ward is geometry-free but is still the ward table in another form. |
| P9 | 22 Nov | `wardpop all` never runs Earth Engine. It needs the cached exports in `data/interim`, and stops with the command to run by hand when one is missing. The exports are not a committed release asset. The crosswalk is not part of `all`. | Quota (C2), hard rule 1, and M8 and M9 (the crosswalk feeds no model). |
| P10 | 22 Nov | The static build may carry exactly one root `vercel.json` (`web/public/vercel.json`, copied to `out/`) holding only response headers: `X-Robots-Tag: noindex, nofollow`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: strict-origin-when-cross-origin`. The build check requires it and refuses any other `vercel.json` or JSON file outside `out/data`. | Belt and braces for the W5 quiet pilot: the meta tag stays, the header backs it up. |
| P11 | 23 Nov | The private ward map (T5.4m) is a separate build target. `NEXT_PUBLIC_PRIVATE_MAP=1` adds a `/map` route (MapLibre, no basemap tiles, no network requests) and writes to `web/out-private/`, never `web/out/`. Its geometry is simplified outlines written by `wardpop export --pilot --with-private-map` to `private/` in the release folder, outside the manifest. The plain export and the normal build carry no geometry, no map route and no mention of the flag, and tests check that. `web/out-private` is never deployed. Details in `docs/private-map.md`. | L2 and L4: nothing that draws MDB geometry is public. Localhost only. |
| P12 | 25 Nov | During the `/conduct` run, the rules in `docs/conduct-run.md` apply. A change of model or effort between tasks does not stop the loop, because each builder runs at its own task's settings. This replaces P2 and the matching stop rule in `CLAUDE.md` for that run only. Reviews and Ubayd tasks still stop it. | Ubayd approved the run plan on 25 Nov. |

## Answered questions

Ubayd accepted the default answer for every open question on 16 November 2026. The defaults
now stand as decisions.

| ID | Question | Decision |
|---|---|---|
| O1 | Start the national buildings 2022 extract in November, while the Western Cape slice is built? | 16 Nov: no. No national extraction in November. The national 2022 extract starts on 1 December (T2.1b). Decision C8 is settled for November. |
| O2 | May the Western Cape per-ward table be public before the launch review R4, labelled as a pilot and not indexed? | 16 Nov: no. The public pilot shows results and charts only. The ward table sits behind the preview login. |

## Open, waiting on Ubayd

None at the moment. A new question goes in a table here with its default, and the default
applies until Ubayd answers.
