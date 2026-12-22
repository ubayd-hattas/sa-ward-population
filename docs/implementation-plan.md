# Implementation plan

Written 15 November 2026. Re-sequenced at review R1 on 16 November 2026: the Western Cape slice ships first, the census-informed model is gone, and reviews are run by Opus. Standing decisions are in `docs/decisions.md` and that file wins over this one.

Twelve weeks, Monday 16 November 2026 to Sunday 7 February 2027. Week 6 contains 25 December and is planned light.

## How to read this

- **Who:** Opus, Sonnet or Ubayd. **Effort:** the Claude Code effort level for that session (low, medium, high, xhigh). Ubayd tasks have none.
- **Size:** S is one session of under 2 hours, M is one focused session or half a day, L is a full day or two sessions.
- Each task fits one Claude Code session. The task prompt names only the files listed, plus `CLAUDE.md` and `docs/decisions.md`, so the model does not re-read the repo.
- Every Opus or Sonnet task ends with the four checks passing and the NEXT block from `CLAUDE.md`.
- **Reviews** happen at four points: RP (before the pilot site is public), R2, R3 and R4. Each is a fresh Opus session at xhigh that follows `docs/review-checklist.md` and wrote none of the code it reviews.
- "Ubayd explains" tasks exist because the goal is to understand the work. Do not skip them to save time.

## Sized for one person on Claude Pro

- Plan on one Opus task a day. An xhigh or L task gets the day to itself.
- Sonnet tasks and Ubayd tasks fill the rest of the day and any day the Opus allowance has run out.
- If a session hits its limit mid-task: commit what works on the branch, write where it stopped in the PR description, and pick it up in the next session. Do not start the following task.
- A session carries on into the next task only under the autonomy rule in `CLAUDE.md` (same model, effort no higher than the session's, never into a review).

## Fast finish (from 8 December 2026)

Approved by Ubayd on 8 December 2026 (decisions P13 to P15, M27, C12, W12). This section
replaces weeks 4 to 12 below for ordering and for who does what. The week tables still hold
each task's full description. Agents build and verify; reviews R2, R3 and R4 are fresh Opus
sessions at xhigh; Ubayd validates the finished preview. Run with `/conduct`, following
`docs/conduct-run.md`, stage G.

| Step | Task | Model, effort | Done when |
|---|---|---|---|
| G1 | Split pilot and national runs (R2 open question 2): national runs get prediction and results paths of their own, the pilot train stages leave `wardpop all`, and the pilot release files stay as they are. A test fails if a national run can write a pilot path or the pilot section of `results.md`. | Opus, high | `wardpop all` runs end to end on the national table. The trap in R2 open question 5 is gone. |
| G2 | GHS-POP: give the T1.5 run the product's grid explicitly (Mollweide, from the asset's own projection WKT) instead of refusing a row with no EPSG code, then rerun the one-district pilot and all 9 provinces under the guard (C12). Then T2.3n: B3 and the national baseline tables. Real runs in the main checkout. | Opus, medium | Ward sums for both products checked against each product's totals, or B3 on WorldPop alone under C12. National baseline table with B3 in `results.md`. |
| G3 | Small fixes: RMSE column in the ablation table (M26), lowercase labels `v3` and `ghsl` in figures and tables, `method.md` line 185 (M25), the 119 raked wards limit (M17) stated in `results.md`, a caveat line for the 33 pooled small-type wards, and the private residual map from `data/processed/errors/` on the localhost-only build (P11). | Sonnet, medium | Each item done or its reason recorded. No deployed build carries geometry yet (L2). |
| G4 | Agent-written notes replacing T3.4 and T3.6 (P14): `docs/notes/how-the-model-works.md` and `docs/notes/largest-differences.md` (the 20 wards with the largest differences, from the feature table, settlement type and residuals; no imagery claim). Both say at the top that an agent wrote them. Neutral wording from `responsible-ai.md`. | Opus, high | Both notes exist. The copy-check phrases are run over both and none appears. (The top-20 note was deleted on 22 December, P26.) The top-20 note stays internal; R4 says whether it may be public (W3). |
| R2 | Model audit, fresh session. First the build side updates `docs/review-notes/R2.md` with G1 to G4 and notes that C12 answers its open question 1 and P14 its T3.4 and T3.6 items. | Opus, xhigh | `docs/review-notes/R2.md` has a go or a change list. Changes are built and rechecked before G5. |
| G5 | T4.1 national intervals, under M27. | Opus, xhigh | Out-of-fold intervals for every ward, coverage tables, synthetic test passes. |
| G6 | T4.3 municipal aggregation with intervals and the constrained variant. | Opus, medium | As in week 7. |
| G7 | T4.4 national release export, v0.9.0. Ward geometry is written only to a private folder until W12's MDB condition is met. | Opus, medium | Files validate against `schema.json`. |
| G7b | T4.5 kept current: after G1 and G7, `wardpop all` rebuilds the national release from cached exports with stage skipping, and CI runs the fixture pipeline through export. | Sonnet, medium | One command rebuilds `data/release/v0.9.0/`. CI green. |
| R3 | Uncertainty and schema review, fresh session. | Opus, xhigh | Schema frozen. |
| G8 | T5.4n national site: nine provinces, ward lookup, municipality table, downloads page, pilot label removed, still `noindex`. Put the caveat for the 33 pooled-type wards on the method page (R2 item 5). Per-ward `difference_pct` is published for every ward, those 33 included (W19), so the caveat covers their differences as well as their intervals, in neutral wording (`responsible-ai.md`), with no ranking or list sorted by difference (W3). State the width tail beside the intervals (R3 should change 11): across the 4,468 published 90% intervals the median width is 100% of the estimate, 10% of wards are above 185%, 1% above 996% (the R3 verdict read 990% from the rounded public files; `docs/results.md` gives 996% from the stored run), and the widest is about 35 times the estimate; the 33 wards in the pooled small types have a median width of 978% on district folds and are covered 63.6% of the time (24.2% leaving one province out), with the R2 caveat for them. The 100% median, the 978% median width and the 63.6% and 24.2% coverage of the 33 pooled wards are already in `docs/results.md`. The tail figures (10% of wards above 185%, 1% above 996%, the widest about 35 times the estimate) come from the R3 verdict and are not: before any page or card shows them, write them to `docs/results.md` by code from the stored interval runs, with a schema and a test, so every number traces to `results.md`. | Sonnet, medium | Phone and desktop width, keyboard, loading, empty and error states. Every number reachable without a map. |
| G9 | Map (W12): before the map, record the `maplibre-gl` licence and version (6.17.0 in `web/package.json`) in `docs/data-sources.md` (R3 should change 9, E.6). Then measure the size of simplified ward outlines per province, then build a MapLibre route reading one static file per province, with ward search and a ward panel (estimate, interval, Stats SA figure, caveat), and MDB credited in the wording it asked for. Built behind the private-map flag until W12's MDB condition is met. Draw the private residual map for all 4,468 wards (R2 item 6). | Sonnet, high | The map works on localhost at phone and desktop width. The size per province is recorded. |
| G10 | T5.5 accessibility and performance pass, T6.1 model and data cards, T6.2 README (agent drafts, P14). The T5.6 Stats SA line check stays Ubayd's: a "Needs you" item (browse-for-me, about 5 minutes), since no agent loop requests statssa.gov.za. Also the leave one province out per-province table, written by code with a schema and a test (R2 item 1), and the 33-ward caveat in the model card (R2 item 5), covering their published per-ward `difference_pct` as well as their intervals, in neutral wording and with no ranking (W19, W3). In the cards and the README, wherever intervals appear: state the width tail beside the intervals (R3 should change 11): across the 4,468 published 90% intervals the median width is 100% of the estimate, 10% of wards are above 185%, 1% above 996%, and the widest is about 35 times the estimate; the 33 wards in the pooled small types have a median width of 978% on district folds and are covered 63.6% of the time (24.2% leaving one province out), with the R2 caveat for them. | Sonnet, medium | Checklist in the PR. Every number traces to `results.md`. |
| G11 | Preview deploy (P15). The preview URL needs a Vercel login, so the phone and desktop width check, and R4, use the same `web/out` folder served on localhost; Ubayd opens the preview itself at validation. | Sonnet, low | Preview URL recorded. |
| R4 | Launch review of the preview, fresh session, scoped by P14. | Opus, xhigh | Launch go, conditional on the P14 items, or a change list. |
| G12 | Hand Ubayd the validation list: the preview URL, the P14 and "Needs you" items, the production deploy command, and the yes questions for `noindex`, a public repo, T6b.2 (the SA Data Hub link) and T6.5, and Ubayd checks the L9 `LICENSE-DATA.md` wording. | Sonnet, low | Everything in the status file's "Needs you" with links and time estimates. |

Moved to v2: T3.5b (Western Cape 2021 sensitivity), T3.7 (IEC check), T5.1 and T5.2 (API),
T6.4 (report), T7.x (stretch). T5.3 (tiles) is replaced by G9's static files. T6.3 (blog
post) and posting stay with Ubayd, after launch. T6b.2 and T6.5 stay as written, Ubayd's, after R4.

## Done (15 and 16 November)

| ID | Task | Result |
|---|---|---|
| T0.1 | Stats SA files checked | Answers in `data-sources.md`. |
| T0.2 | Repo skeleton | PR #2. |
| T0.3 | `wardpop ee check` | PR #6. All 9 assets confirmed. |
| T0.4 | Open source rows closed | PR #5. IEC ward data not found. |
| T0.6 | Boundary files | PR #4. All three match their tables. |
| T1.1a | Ingest, tables | PR #7. |
| T1.1b | Ingest, geometry | PR #8. |
| T1.2 | Western Cape building extract | PR #9. 406 wards. Superseded by version 3 in T1.9. |
| T1.3 | Buildings check | PR #10. Threshold 0.5. Count and volume scale-stable. |
| T1.8 | Ward crosswalk and its test | PR #11. Test failed. Result accepted at R1 (decision M8). |
| T1.4 | Other feature groups, Western Cape | PR #12. |
| R1 | Review, early | `docs/review-notes/R1.md`. Go for the slice. National run waits for T1.9. |

Finished 16 to 24 November (see `docs/progress-log.md` and the merged PRs): T0.7 (email sent, follow-up
due 30 November), T0.9 (November reading), T1.9, T1.6, T2.1a, T2.2, T2.3 (pilot), T3.0, T4.0,
T4.4p, T5.6, T5.4p, T5.4m, RP, T5.2p, T4.5. Ubayd skipped the T1.7 and T3.1 notebooks. The
national extraction code for T2.1b is prepared (PRs #42 and #45). The run itself starts on
1 December. The current run is described in `docs/conduct-run.md`.

## Week 1: Western Cape features and the evaluation harness (16 to 22 Nov)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T0.7 | **First thing.** Send the MDB permission email. The draft now also asks whether one dot per ward may be shown. Edit anything that is not true or not how you would say it, and check the contact address on the MDB site. Log the date sent, and set a reminder to follow up on 30 November. | Ubayd | S | `docs/mdb-permission-email.md`, `docs/data-sources.md` | Email sent, date noted. | Asking permission to use public data, and what "no licence" means. |
| T0.9 | Read November's Earth Engine use in Cloud Console: Monitoring, Metrics Explorer, resource "Earth Engine Cloud Project", metric "Completed EECU-seconds", grouped by `compute_type`, summed over the month. Write the batch and online figures, in hours, into `docs/ee-setup.md` beside the log's total. Repeat on the first of each month. | Ubayd | S | `docs/ee-setup.md` | Two numbers recorded. If the batch figure is more than 5 hours above the log, tell the next Opus session before any extraction. | What the quota really counts, and how to read a cloud usage meter. |
| T1.9 | Buildings extract version 3 (decisions F4, F5, F9). Add `building_volume_built_m3` and `presence_area_m2` to the reduction. Derive `height_mean_m` as built volume over built area. Extend the T1.3 scale check to the new bands and `height_p90_m` on the five T1.3 wards plus 10502004, 10102006 and 10405011, and write the numbers and the share of unmasked volume outside built pixels into the buildings note. Make the growth guard compare the two columns it uses. Rerun the Western Cape for 2022, Cape Town batch first: if that batch costs more than 1.3 times its version 2 cost (447 EECU-seconds), stop and report. | Opus, high | M | `src/wardpop/ee/{client,buildings,checks,growth}.py`, `src/wardpop/schemas.py`, `tests/ee/*`, `docs/notes/buildings-check.md`, `docs/ee-setup.md` | `buildings_2022_WC.csv` at version 3, 406 rows. Scale table for every band in the note. EECU logged (expect 5 to 6.6 hours). The band list is frozen from here. | Why a sum over a whole ward can pick up things that are not buildings, and why bands are cheap to add before a big run and dear after. |
| T1.6 | `features` stage for the Western Cape: join the groups into one table, add the derived features (per km² versions, volume per building), validate with pandera, generate the data dictionary. The model feature list is an explicit allow-list in the registry (F7). The version 2 `height_mean_m` and `lc_other_share` are not on it. | Sonnet, medium | S | `src/wardpop/features/build.py`, `src/wardpop/ee/feature_groups.py`, `tests/features/*`, `docs/data-dictionary.md` | `wardpop features` writes `features.parquet` (406 rows). The dictionary lists every column with unit, source and whether a model may use it. A test fails if a column outside the allow-list, an ID or a population column reaches the feature list. | Why a single validated table is the contract between data and model. |
| T2.1a | National buildings, part 1. First the 16 m check: run 2016 count and volume for the Western Cape at 16 m and compare with the stored 8 m values, against the marks in decision F9. Then, **only if `docs/decisions.md` records Ubayd's yes to open question O1 and `docs/ee-setup.md` holds the T0.9 reading** (decision C8), upload the other eight provinces' wards and start the 2022 version 3 extract province by province under the guard at 110 logged hours. Provinces that do not fit wait for 1 December. | Opus, medium | M | `src/wardpop/ee/{buildings,growth,tasks}.py`, `src/wardpop/cli.py`, `tests/ee/*`, `docs/ee-setup.md` | The 16 m decision is written down with its numbers. If started: exports running or cached, EECU per province logged, month total under 110. | Running long jobs in resumable batches, and deciding a rule before seeing its result. |
| T1.7 | Exploration notebook: people per building by ward, scatter of log population against log built volume (both volume columns), which wards sit far off the line. Look at 10 of them on satellite imagery and write what you see. Also look at 10502004, 10102006 and 10405011: is anything tall there? Redo the two hand counts from the buildings note in a zoomable viewer. Plot ward population against ward area and say why B0b exists. | Ubayd | M | `notebooks/02_pilot_eda.ipynb` | Notebook with plots, a written list of 10 wards with observations, the two recounts, and a first guess at settlement type thresholds made from building features only. | Reading scatter plots on log axes. What the hard cases look like on the ground. |
| T2.2 | Folds and metrics. `folds.parquet` holds four schemes for all 4,468 wards: district-grouped 5-fold over the 52 groups (fixed seed), leave-one-province-out, random 5-fold, and the Western Cape pilot scheme (each of its 6 groups is a fold, empty elsewhere). Metric functions as in `method.md` section 4, with no negative-growth split. Also write the pilot model's fixed LightGBM settings into `config.py` here (M13), so they exist before anything is scored against population. Tests that no district spans folds and fold sizes are balanced. Needs only `wards_2020`. | Opus, xhigh | M | `src/wardpop/validation/{folds,metrics}.py`, `src/wardpop/config.py`, `tests/validation/*` | Folds file written and its SHA-256 recorded in `docs/notes/leakage-check.md`. Tests prove group integrity. Metrics tested against hand-computed values. | Why the split is the most important design decision in the project. |
| T2.3 | Baselines B0, B0b, B1 and B2 (both volume columns) through the fold file, any scheme, with every ratio and median computed from training folds only. Run on the Western Cape pilot scheme. Results table with municipal-level error. | Opus, high | M | `src/wardpop/models/baselines.py`, `tests/models/test_baselines.py`, `docs/results.md` | `wardpop train --model baselines --scheme pilot_wc` writes out-of-fold predictions and a results table under a "Pilot" heading. A test fails if a ratio is fitted on test rows. | What a baseline is for, and why "every ward has about 10,000 people" is the one to beat. |

## Week 2: pilot model, pilot intervals, pilot site (23 to 29 Nov)

Target: the pilot site is live by 29 November. Week 3 is the slack.

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T3.1 | By hand in a notebook: fit linear regression of log population on log built volume with scikit-learn on the Western Cape, score it with random 5-fold and with the pilot district folds, and explain the gap in your own words. | Ubayd | M | `notebooks/03_random_vs_spatial_cv.ipynb` | Both scores computed. A written paragraph explaining the difference. | Cross-validation, by doing it, before a model does it for you. |
| T3.0 | Pilot model. Buildings-only LightGBM on the Western Cape with the fixed settings T2.2 wrote into `config.py` (M13). They are not changed here. Log density target, pilot fold scheme, out-of-fold predictions, MLflow logging of settings, data hashes and metrics. A shuffled-target test: shuffle ward population across wards, recompute density, train, and assert the median absolute percentage error is not more than 2 points below B0b's on the same folds. Start `docs/notes/leakage-check.md` with the checklist from `method.md` section 10, item by item. | Opus, high | M | `src/wardpop/models/{gbm,tracking}.py`, `src/wardpop/config.py`, `tests/models/*`, `docs/results.md`, `docs/notes/leakage-check.md` | Out-of-fold predictions for all 406 wards. The pilot table shows the model beside every baseline on the same folds, spatial and random. Leakage checklist filled in. | Gradient boosting and regularisation on a small table. |
| T4.0 | Pilot intervals (M12). Grouped split-conformal in log space. For each held-out district D, the width comes from an inner leave-one-district-out over the other five districts: each is predicted by a model trained on the remaining four, so no model behind a calibration residual has seen D. T3.0's out-of-fold residuals are not reused (those models trained on D). Coverage at 90% overall and per district, and median width. A test on synthetic data where true coverage is known. | Opus, xhigh | M | `src/wardpop/models/conformal.py`, `tests/models/test_conformal.py`, `docs/results.md` | Every pilot ward has `interval_low` and `interval_high`. Coverage table in `results.md` with the note that 6 groups make it rough. The synthetic test passes. | What a prediction interval is, and what "calibrated" means. |
| T5.6 | Copy check and licence lines, pulled forward. A CI test for the phrases in the right-hand column of the wording table in `responsible-ai.md`, scoped by decision W9. Fill the attribution lines in `LICENSE-DATA.md`. Ubayd checks the Stats SA line against the copyright page by hand. | Sonnet, low, then Ubayd | S | `tests/test_copy.py`, `LICENSE-DATA.md` | Test runs in CI. No TODO left in `LICENSE-DATA.md`. | Why wording is part of the method here. |
| T4.4p | Pilot export. `wardpop export --pilot` writes `data/release/pilot-0.1.0/`: `ward_estimates.json` (ward code, names, estimate, interval, Stats SA figure, difference, `kind`, `model_version`, `pilot: true`), `results.json` (the pilot tables), `manifest.json`, `schema.json`. No geometry. Rounding never narrows an interval. | Sonnet, medium | S | `src/wardpop/export/pilot.py`, `tests/export/*` | Files written and validated against `schema.json` by a test. | Treating data as a versioned product. |
| T5.4p | Pilot site. Next.js in `web/`, static, reading the pilot JSON from `web/public/data/` (git-ignored, copied in by a prebuild script; CI builds from a synthetic fixture). Pages: results (baselines, model, random against spatial, a scatter with intervals, coverage), ward lookup (search by ward code or municipality, table view), method and limits, about. Header line, pilot sentence (decision W4), `noindex`, "2022" in every title. No map and no geometry in the public build. The ward lookup is in the public build only if `decisions.md` records a yes to open question O2. Otherwise it sits behind the same build flag as the private map. Tokens file copied from SA Data Hub with its commit hash. | Sonnet, medium | L | `web/*`, `.github/workflows/ci.yml` | Works at phone and desktop width. Keyboard use, labels and contrast checked. Loading, empty and error states exist. CI typechecks, lints and builds `web/`. | A static data site in a stack you already know. |
| T5.4m | Private map. A `/map` route that draws a Western Cape choropleth with MapLibre from a simplified GeoJSON written by the export stage. It exists only when a build flag is set, and that flag is never set for production. | Sonnet, medium | S | `web/*`, `src/wardpop/export/pilot.py` | The map runs on localhost. The production build contains no route, no flag and no geometry file, and a test checks that. | MapLibre, and keeping licensed data out of a public build. |
| RP | **Pilot publish review.** Fresh session. Sections A, B, C, D, E, F, G and the RP list in `docs/review-checklist.md`. The build session first writes `docs/review-notes/RP.md`: what was built, what was verified, open questions. | Opus, xhigh | M | `docs/review-notes/RP.md` | Written go, or a change list, before anything is public. | |
| T5.2p | Deploy, after a go from RP. Check Vercel's current Hobby terms for the `*.vercel.app` address and for Deployment Protection, with links (decision W10: no custom domain for the pilot). Create the project with Standard Protection and Vercel Authentication on. Write the exact build and deploy commands into `docs/deploy.md`. **Ubayd runs them** and chooses the project name, which sets the `*.vercel.app` address. Each of those needs his yes. No DNS record. | Sonnet, low, with Ubayd | S | `docs/deploy.md`, `web/next.config.*` | The pilot answers at its `*.vercel.app` address, or a note says why not. A preview deployment asks for a login. | DNS records, and what a deploy protection setting does. |

## Week 3: national extraction and features (30 Nov to 6 Dec)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T2.1b | National extraction, part 2, from 1 December. In this order: the rest of buildings 2022, buildings 2016 (at the scale T2.1a decided), terrain, lights, GHSL, dense distance, V3, then land cover (decision C11). Guard at 110 logged hours. | Opus, medium | M | `src/wardpop/ee/tasks.py`, `src/wardpop/cli.py`, `docs/ee-setup.md` | One cached CSV per group per province. EECU per group logged against the projection in `review-notes/R1.md`. | Budgeting a metered resource across a month. |
| T1.5 | Comparison products, national: sum WorldPop R2025A and GHS-POP within each ward. | Opus, medium | S | `src/wardpop/ee/gridded.py`, `tests/ee/*` | A table of ward sums per product. Provincial sums are close to each product's own published totals. | How top-down gridded products are built. |
| T2.1c | National feature table: run `wardpop features` for all 4,468 wards, count and explain every missing value, regenerate the data dictionary. | Sonnet, low | S | `docs/data-dictionary.md`, `docs/notes/feature-groups.md` | `features.parquet` has 4,468 rows. A short missing-values table in the note. | |
| T3.4 | Read the pilot model code and write `docs/notes/how-the-model-works.md` in your own words: what the target is, what happens in one boosting round, what the folds do, where the interval comes from. Ask Opus to quiz you on it. | Ubayd | M | `docs/notes/how-the-model-works.md` | One page, written by you, that you could say aloud in an interview. | The model, properly. |

## Week 4: national baselines and model (7 to 13 Dec)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T2.3n | National baselines: run B0, B0b, B1, both B2 rows and B3 on the district folds, the province folds and the random folds. No new model code. | Sonnet, medium | S | `docs/results.md` | National baseline table, with municipal-level error. | |
| T3.2 | National LightGBM, buildings-only (the headline `estimate`): nested grouped cross-validation for a 30-setting random search, out-of-fold predictions for every ward, MLflow logging. Update `leakage-check.md`: list anything changed since the pilot results were seen (M15) and report national metrics with the Western Cape left out. | Opus, xhigh | L | `src/wardpop/models/{gbm,tuning}.py`, `tests/models/*`, `docs/results.md`, `docs/notes/leakage-check.md` | Out-of-fold predictions for 4,468 wards. Results table shows the model beside every baseline on the same folds, spatial and random. Checklist signed off item by item. | Nested cross-validation, and why the search may never see the test fold. |
| T3.3 | Ablations and SHAP: retrain with each feature group removed, plus the intensive-only row (F8). SHAP summary on out-of-fold models. | Opus, high | M | `src/wardpop/evaluate/{ablation,shap}.py`, `docs/results.md` | A table of error change per removed group. Two figures. | Which signals carry the model, and how to tell. |

## Week 5: error analysis and the model audit (14 to 20 Dec)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T3.5 | Settlement typing rules (from building features only, thresholds committed before any per-type error table exists) and error analysis: metrics per type and province, residual map kept private (it draws boundaries), Moran's I on residuals. | Opus, high | M | `src/wardpop/evaluate/{typology,errors}.py`, `tests/evaluate/*`, `docs/results.md` | Tables in `results.md`. Typology rules documented and tested. | Spatial autocorrelation, and reading a residual map. |
| T3.6 | Look at the 20 wards with the largest differences on satellite imagery. For each, write what is there and a guess at why the figures differ, in the neutral wording from `responsible-ai.md`. | Ubayd | M | `docs/notes/largest-differences.md` | Twenty short entries. | Where the method breaks and why. This is the material for the write-up. |
| T3.7 | IEC check, only if Ubayd has found 2021 ward registration data on usable terms (D10): registered voters per ward against the adult population from the age bands, and against our estimates. Rank correlation and a scatter. Registration is not population, so no accuracy claim. | Opus, medium | S | `src/wardpop/evaluate/iec.py`, `tests/evaluate/test_iec.py`, `docs/results.md` | One table and one figure, with the approximation for ages 18 and 19 stated. | Using an independent administrative signal, and its limits. |
| R2 | **Model audit, the important one.** Fresh session. Sections A, B, F, G and the R2 list in `docs/review-checklist.md`. The build session first writes `docs/review-notes/R2.md`. | Opus, xhigh | M | `docs/review-notes/R2.md` | Written go, or a change list, before any uncertainty work. | |

## Week 6: light week (21 to 27 Dec)

Changes from R2, anything that slipped, and Ubayd's reading. No new Opus task is planned.

## Week 7: uncertainty (28 Dec to 3 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T4.1 | Quantile LightGBM models and conformal adjustment with district-grouped calibration. Coverage at 50, 80 and 90% overall and by fold, province and type. Interval widths. Replaces the pilot intervals. | Opus, xhigh | L | `src/wardpop/models/{quantile,conformal}.py`, `tests/models/test_conformal.py`, `docs/results.md` | Out-of-fold intervals for every ward. Coverage tables. The synthetic test still passes. No calibration row shares a district with the rows it calibrates. | Quantile loss, conformal prediction, what "calibrated" means. |
| T4.2 | Notebook: plot coverage by settlement type and interval width against ward size. Write what the intervals do and do not include. | Ubayd | S | `notebooks/04_intervals.ipynb` | Plots and one paragraph. | Reading a calibration result. |
| T4.3 | Constrained variant (scale to municipal totals) and municipal aggregation with intervals. | Opus, medium | S | `src/wardpop/models/constrain.py`, `tests/models/test_constrain.py` | Constrained wards sum to municipal totals exactly. Municipal intervals have a stated method. | Why sums of intervals are not intervals of sums. |
| T3.5b | Sensitivity, Western Cape only (F14): extract 2021 buildings for the Western Cape, predict with the fitted models, report the change. About 5 to 6.6 EECU-hours, in January. | Opus, medium | S | `src/wardpop/evaluate/errors.py`, `docs/results.md` | One table. | How much one input year matters. |

## Week 8: release and one-command rebuild (4 to 10 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T4.4 | `export` stage, full: release files as specified in `architecture.md` less the columns dropped by decision M8, with `schema.json` and `manifest.json`. Static JSON per ward. Geometry files are written only to a folder that is never published without MDB's permission. | Opus, medium | M | `src/wardpop/export/*.py`, `tests/export/*` | `data/release/v0.9.0/` matches the spec. A test validates the files against `schema.json`. | Versioning a data product. |
| T4.5 | `wardpop all` with hash-based stage skipping, and the full pipeline run in CI on the synthetic fixture. README section on reproducing. | Sonnet, medium | M | `src/wardpop/cli.py`, `src/wardpop/pipeline.py`, `tests/test_pipeline.py`, `.github/workflows/ci.yml`, `README.md` | From a clean `data/` plus the manual files and cached Earth Engine exports, one command rebuilds the release. CI runs the fixture pipeline. | Reproducibility as something you test. |
| R3 | **Uncertainty and schema review.** Fresh session. Sections A (items 1, 2, 6), C, E, G and the R3 list. The build session first writes `docs/review-notes/R3.md`. | Opus, xhigh | M | `docs/review-notes/R3.md` | Schema frozen. v1.0.0 can be cut. | |

## Week 9: national site (11 to 17 Jan)

11 January is the MDB cut-off (decision L5). If no permission is on file, T5.3 and T5.4 are skipped and the site launches as tables and charts. (Replaced on 22 December by L10: the map is public with credit to MDB.)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T5.4n | Site moves from the pilot to the national release: all nine provinces, the full intervals, a municipality table, a downloads page, the pilot label removed. Still `noindex` until launch. | Sonnet, medium | M | `web/*` | Works at phone and desktop width. Every number is reachable without a map. Lighthouse run recorded. | |
| T5.3 | Only with MDB permission (replaced by L10 on 22 December). Tile build workflow: tippecanoe in GitHub Actions turns the release GeoJSON into `wards.pmtiles` and attaches it to the release. Read the workflow's third-party steps before adding them. | Sonnet, medium | S | `.github/workflows/tiles.yml` | A PMTiles file on the release. Its size is recorded. | Vector tiles and why a single static file can replace a tile server. |
| T5.4 | Only with MDB permission (replaced by L10 on 22 December). Public map: MapLibre choropleth from the PMTiles file, ward search, ward panel with estimate, interval, comparison figure and caveat. MDB credited in the wording it asked for. | Sonnet, medium | M | `web/*` | The map is one route to the numbers, never the only one. Basemap licence recorded. | MapLibre and PMTiles. |
| T5.1 | Optional, first thing cut. FastAPI app with the endpoints in `architecture.md`. Do it only if weeks 1 to 8 finished on time. | Sonnet, medium | M | `api/*`, `tests/api/*` | Tests pass. Every response carries `kind`, the interval and the model version. | A typed read-only API. |
| T5.2 | Optional, with T5.1. Deploy the API after checking current Hobby limits. Ubayd approves and runs the deploy. | Sonnet, low | S | `api/vercel.json`, `docs/api.md` | Public URL answers. Limits documented with links. | Serverless limits and why caching does most of the work. |

## Week 10: polish and documentation (18 to 24 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T5.5 | Accessibility and performance pass: keyboard use, contrast, colour-blind-safe scale, loading, empty and error states. Token drift check script against SA Data Hub. | Sonnet, medium | M | `web/*`, `scripts/check-tokens.mjs` | Checklist in the pull request with results. | Accessible data visualisation. |
| T6.1 | Model card and data card from the outlines in `responsible-ai.md`, filled with real numbers from `results.md`. | Opus, medium (draft), Ubayd (edit) | M | `docs/model-card.md`, `docs/data-card.md` | Every number traces to `results.md`. Ubayd has edited both. | What a model card is for. |
| T6.2 | README a recruiter can read in two minutes: what it is, one chart, headline results with baselines, how to reproduce, limits. | Sonnet, low (draft), Ubayd (edit) | S | `README.md` | Passes the writing-style check. No number that is not in `results.md`. | Presenting results without overselling. |

## Week 11: write-up, launch review, link (25 to 31 Jan)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T6.3 | Blog post, written by Ubayd from his notes. Opus edits for accuracy against `results.md` and wording rules only. | Ubayd, then Opus, medium | L | `docs/blog-post.md` | A post Ubayd wrote and can defend line by line. | Explaining ML work to a general reader. |
| T6.4 | Short paper-style report: method, results, limitations, the crosswalk test as a negative result, 4 to 6 pages. | Opus, high (draft), Ubayd (edit) | M | `docs/report.md` | Every claim has a table or figure behind it. | The shape of a methods paper. |
| R4 | **Launch review.** Fresh session. Sections D, E, F, G and the R4 list. The build session first writes `docs/review-notes/R4.md`, including Ubayd's three-reader notes. | Opus, xhigh | M | `docs/review-notes/R4.md` | Launch go, or a change list. | |
| T6b.2 | In the SA Data Hub repo: one link to the Labs site, placed and worded so it cannot be read as an official figure. Nothing else. | Sonnet, low | S | SA Data Hub: one component or page, its test | Pull request open, SA Data Hub CI green. Ubayd merges. | Keeping a live site stable while linking new work to it. |

## Week 12: launch and buffer (1 to 7 Feb)

| ID | Task | Who, effort | Size | Files | Done when | Ubayd learns |
|---|---|---|---|---|---|---|
| T6.5 | Remove `noindex`, cut v1.0.0, make the repo public if it is not already, post. Each needs Ubayd's explicit yes. | Ubayd | S | | Release published. | |
| T7.1 | Stretch, first choice: Census 2011 back-test, the buildings idea trained and tested on Census 2011 ward figures on the 2011 wards with 2011-era covariates. Needs no crosswalk. | Opus, xhigh | L | `src/wardpop/backtest/*` | A results section comparing the method with census counts from a second year. | The strongest evidence the project can produce. |
| T7.3 | Stretch: 100 m grid by built volume. | Opus, high | M | `src/wardpop/export/grid.py` | A raster layer, labelled as a visual aid. | Dasymetric mapping. |
| T7.4 | Stretch, last: small convolutional network on Sentinel-2 patches on Kaggle, same folds. | Opus, high, with Ubayd running the notebooks | L | `notebooks/kaggle/*` | A row in the results table, whether or not it beats LightGBM. | Deep learning on imagery, with a fair comparison. |

The buffer in week 12 is for whatever slipped. Something will.

## Earth Engine budget

Rates are from the Western Cape runs. The cap is 110 logged hours a month (decision C2). Full reasoning in `docs/review-notes/R1.md`.

| Month | Planned | EECU-hours |
|---|---|---|
| November | Used so far | 62.0 |
| | T1.9 Western Cape rerun at version 3 | 5 to 6.6 |
| | T2.1a 16 m check | 1.3 to 2.6 |
| | T2.1a buildings 2022, other eight provinces (42 to 55 in all), as many as fit | up to the 110 guard |
| December | Rest of buildings 2022 | 0 to 17 |
| | Buildings 2016: at 16 m, or at 8 m if the check fails | 11 to 21, or 43 |
| | Land cover | 30.2 |
| | Terrain, lights, GHSL, dense distance | 3.9 |
| | Comparison products (estimate) | 1 |
| | V3 polygons | about 0 logged, unknown real |
| | **December total** | **46 to 73, or 78 to 95** |
| January | Western Cape 2021 sensitivity, reruns after R2 | under 20 planned |

If nothing national runs in November, December carries all of buildings 2022 (42 to 55) as well: 88 to 111 hours with 2016 at 16 m, and 120 to 133 at 8 m, against a guard of 110.

## Model and usage budget

- Opus at xhigh: T2.2, T4.0, T3.2, T4.1, the four reviews, and T7.1 if reached. These are the ones where a quiet mistake invalidates the results.
- Opus at high: T1.9, T2.3, T3.0, T3.3, T3.5, T6.4. Opus at medium: extraction runs and drafts.
- Sonnet does the features join, exports, the site, CI, deploys and doc formatting.
- If a week's usage runs short, do the Ubayd tasks. They are scheduled most weeks for that reason and they are the learning.
- Week 2 is the fullest week. If it overruns, the pilot ships in week 3 and national extraction (T2.1b) still starts on 1 December, because it runs on Google's side.

## Risks and fallbacks

| Risk | Likelihood | Fallback |
|---|---|---|
| MDB does not permit publishing ward geometry, or does not answer | Medium | Decision L5: tables and charts, no map, and users join to MDB's own download. The private map stays private. (Replaced on 22 December by L10.) Ask today (T0.7), follow up on 30 November. |
| The version 3 extract costs much more than version 2 | Low | T1.9 stops if the Cape Town batch costs more than 1.3 times its old cost. Then drop `presence_area_m2` first, keep built volume. |
| Unmasked volume turns out badly contaminated in rural provinces | Medium | Both volume columns are extracted and both B2 rows are reported. The model sees both. |
| The 16 m check for 2016 fails | Low | 2016 runs at 8 m. December still fits (78 to 95 hours) if buildings 2022 started in November. If not, 2016 moves to January. |
| Cloud Monitoring shows much more use than the log | Unknown | Lower the guard by the gap. Land cover moves to January (C11). |
| Earth Engine quota exceeded anyway | Low | Over quota is slower, not blocked. Wait for the next month. Never add a billing account. |
| The pilot model does not beat B0b or the simple baselines | Real possibility | Publish that, as a pilot. It is an honest result and the site still works. |
| The national model does not beat the baselines | Real possibility | Publish that. "Building volume alone gets within X%, and extra features add little" uses the same pipeline, intervals and site. |
| Pilot intervals have poor coverage with 6 groups | Likely to be rough | Report the measured coverage and the caveat. If per-district coverage is far off, the ward table stays behind the login until T4.1. |
| The 119 raked wards distort results and cannot be identified | Certain, small | State the limit plainly (M17). |
| The reuse terms on the Stats SA site are stricter than the wording found in its publications | Low | Publish estimates and intervals without the Stats SA ward figures, and link to the source file. |
| Laptop memory | Medium | Rules in `architecture.md`. Kaggle CPU notebooks as a second machine. |
| Claude usage limits | Medium | Task sizing above. Ubayd tasks fill gaps. |
| A free tier changes | Medium over a year | Static release files mean the site and data survive without any API host. |
| Scope creep (grid, deep learning, API) | High | Stretch items are only in week 12 and only after R4. The API is optional. |
| Results are read as a claim about the census | Medium | `responsible-ai.md`, the CI copy check from week 2, reviews RP and R4, a quiet pilot. |

## Minimum version that is still worth showing

If time runs short, finish this and stop:

1. The Western Cape pilot site, live.
2. Pipeline from manual files and cached exports to release files, one command, tested in CI (through T4.5).
3. Out-of-fold ward estimates for the whole country with spatial cross-validation, baselines on the same folds, and the random-versus-spatial comparison.
4. Calibrated 90% intervals with measured coverage.
5. The national site as tables and charts, reading static JSON. No Python API, and a map only if MDB agrees (replaced by L10 on 22 December).
6. README, model card and one blog post.

Cut first: the FastAPI deployment, the IEC check, the report, every stretch item.

## Prompt for the next task (T1.9)

```
Read CLAUDE.md, docs/decisions.md (sections "Features and Earth Engine" and "Compute and
money"), the T1.9 row in docs/implementation-plan.md, Finding 2 in docs/review-notes/R1.md,
and docs/notes/buildings-check.md.
Task T1.9: buildings extract version 3, decisions F4, F5 and F9. In
src/wardpop/ee/client.py add two bands to the building image and its reducer outputs:
building_volume_built_m3 (height times pixel area over pixels where presence is at least the
threshold) and presence_area_m2 (presence times pixel area, no threshold). Bump the method
version to 3. In buildings.py derive height_mean_m as building_volume_built_m3 /
built_area_m2 (empty where built area is 0). Update the pandera schema, the feature registry
entries (unit and one-line definition each) and the tests. Make the growth guard compare the
definitions of the two columns growth uses (count and unmasked volume, same source), not the
whole extract version, so the stored 2016 Western Cape file stays valid; keep a test for it.
Extend the T1.3 scale check to the two new bands and to height_p90_m on the five T1.3 wards
plus 10502004, 10102006 and 10405011 (8 and 16 m only for wards over 500 km2), and add the
table to docs/notes/buildings-check.md together with, per Western Cape ward type, the share
of unmasked volume that lies outside built pixels. Then rerun the Western Cape for 2022,
Cape Town batch first: if that batch costs more than 581 EECU-seconds (1.3 times its
version 2 cost), stop and report. Lower the monthly guard to 110 logged hours (decision C2).
Record EECU in docs/ee-setup.md. Do not add any other band, do not touch the 2016 extract,
do not join population anywhere, and do not start any other province.
Branch feat/buildings-v3. State a short plan in the PR description and proceed under the
autonomy rules. Done means the four checks pass with pasted output, buildings_2022_WC.csv has 406 rows at
version 3 with no empty values outside the documented ones, and the note has the scale
table. End with the NEXT block.
```
