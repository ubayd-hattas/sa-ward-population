# Review checklist

For review points RP, R2, R3 and R4 in `implementation-plan.md`. Written at R1 (16 November 2026) so that Opus at xhigh can run each review without Fable.

## How a review runs

1. **Fresh session, Opus, xhigh.** The reviewer must not have written any of the code or copy under review in the same session. A build session never reviews its own work.
2. **Read first:** `CLAUDE.md`, `docs/decisions.md`, this file, the build session's summary in `docs/review-notes/<ID>.md`, and the files this checklist names for that review. Do not re-read the whole repo.
3. **Read-only on code.** The reviewer runs commands, reads code and data, and writes one file: its verdict, appended to `docs/review-notes/<ID>.md` under a heading "Review". It changes no code, test, mark or data. Repairs are separate tasks for a later session.
4. **Trust nothing that was only asserted.** A line in a PR description or a notes file is a claim. Check it against the code, the test or the stored table. Where a check below says "recompute", write separate code in the scratchpad. Do not call the function under review to check itself.
5. **Do not move a mark.** Every pass mark here and in `decisions.md` was fixed before the result. If a result misses its mark, report the miss. Do not argue the mark should have been different.
6. **Do not reopen `decisions.md`** without new evidence. If the review finds evidence that a standing decision on method, licence or framing should change, stop, write the evidence down, and leave the decision to Ubayd.
7. **No Earth Engine call is needed for any review.** Quota figures come from the log file and from the Cloud Monitoring readings Ubayd records. If a live call seems needed, say so in the verdict and do not make it.

**Severity**

- **Blocker:** results invalid, a licence or framing rule broken, or a secret or data file exposed. The milestone does not pass.
- **Should change:** a real weakness that does not invalidate the result. Becomes a task.
- **Note:** worth recording. No action required.

**Verdict format** (in `docs/review-notes/<ID>.md`)

```
## Review (<date>, Opus xhigh)
Verdict: GO | GO WITH CHANGES | NO GO
Checked: <section letters from this file, with one line each on how>
Not checked: <anything skipped, with the reason>
Blockers: <numbered, each with file, line or table, and the evidence>
Should change: <numbered>
Notes: <numbered>
New standing decisions proposed: <for Ubayd, none are made by the reviewer>
```

Every item in "Checked" names the command run or the file read. "Looks fine" is not a check.

## Which sections apply

| Review | When | Sections | Extra |
|---|---|---|---|
| RP, pilot publish | Before the Western Cape pilot site is deployed | A, B, C (pilot intervals), D, E, F, G | RP list below |
| R2, model audit | After the national model, ablations and error analysis | A, B, F, G | R2 list below |
| R3, uncertainty and schema | After national intervals and the release files | A (items 1, 2, 6), C, E, G | R3 list below |
| R4, launch | Before anything is announced | D, E, F, G | R4 list below |

## A. Leakage

The source list is `method.md` section 10. These checks make each line of it concrete.

1. **Feature list against the allow-list.** Print the features the model actually used (from the saved run or its logged feature list, not from the registry) and compare with the registry's allow-list. Any column in the first and not the second is a blocker.
2. **Forbidden content.** In the used feature list there is no population product, no census figure of any year, nothing computed from the 2022 target (age, sex or population-group breakdowns included), no `ward_id`, municipality, district or province code, no coordinate. Run `rg -n -i "worldpop|ghs_pop|persons_|dwellings_|household|population|muni_code|district_code|province" src/wardpop/features src/wardpop/models` and account for every hit.
3. **Nothing fitted on all rows.** Read `models/baselines.py`, `models/gbm.py`, `models/tuning.py`, the interval code and `evaluate/typology.py`. Every ratio, median, scaler, threshold, imputation value and settlement-type cut is either computed inside a fold from training rows only, or is a constant that does not depend on the target. Check each constant's git date: the pilot model settings are committed before the first results table (T2.2, before T2.3); the national search space is committed before T3.2's first run; settlement-type cuts use building features only and are committed before any per-type error table exists. A constant changed after the table it affects existed is a blocker unless `leakage-check.md` lists it.
4. **Nested tuning.** The search sees training-fold rows only. Inner folds are grouped by district. The test fold's rows and scores never reach the search. Confirm by reading the loop and by the test that covers it.
5. **Selection after the fact.** Compare the git history of the feature registry, `config.py` search space and fold code with the dates in `docs/results.md` and `docs/notes/leakage-check.md`. Any change to features, search space or folds made after a results table existed must be listed in `leakage-check.md` with its reason (decision M15). An unlisted one is a blocker.
6. **Out-of-fold, proven.** For every ward, the fold of its published prediction equals its fold in `folds.parquet`, and the model that made it was trained on no ward from that district. Check the code path and the test, then recompute one fold: retrain it from the saved settings and confirm the predictions match the stored ones.
7. **Shuffled-target test.** A test shuffles ward population across wards, recomputes density from the shuffled population and the true area, trains the model, and asserts that its median absolute percentage error is not more than 2 points below B0b's on the same folds. (Shuffling log density instead would land near B0, which proves nothing.) If the shuffled model beats B0b by more than that, something other than the features is carrying the answer. If the test is missing, that is a should-change at RP and a blocker at R2.
8. **Vintages.** No join between ward tables of different `boundary_year`. `rg -n "join" src/wardpop` and check each join's keys. The crosswalk tables feed no model (decision M9).
9. **The Western Cape pilot did not tune the national model.** National metrics are also reported with the Western Cape left out (M15). A large gap between the two is a note, with the numbers.

## B. Spatial cross-validation integrity

1. **The fold file is the one recorded.** The SHA-256 of `data/processed/folds.parquet` equals the hash recorded when T2.2 merged, and every run logged the same hash. A different hash anywhere is a blocker.
2. **Group integrity, recomputed.** With separate code: every ward appears once per scheme. In the district scheme no district has more than one fold value, there are 52 groups, and the largest fold is at most twice the smallest. In the province scheme no province has more than one fold. In the Western Cape pilot scheme each of the 6 groups is its own fold and wards outside the Western Cape are empty.
3. **Same folds for everything.** Every baseline and every model row in `results.md` comes from the same scheme and the same file hash.
4. **Metrics.** Each metric function is tested against a hand-computed value. Metrics are computed on out-of-fold predictions only. Recompute the headline median absolute percentage error from the stored predictions with separate code and compare.
5. **Random against spatial.** Both are in the table. Spatial error is expected to be higher. If the two are about equal or random is higher, look for a fault before believing it, and say what you checked.
6. **The floor is B0b.** B0b is in the table (M7). No R² on log density appears anywhere (M7b). Every claim that the model "beats the baselines" is checked against the best baseline row on the same folds, with the size of the gap stated.
7. **Municipal error** is computed by summing out-of-fold ward predictions per municipality, not by a separate model.
8. **Earth Engine inputs.** Every `reduceRegions` or `reduceRegion` call in `src/wardpop/ee` sets `scale` and `crs` (`rg -n "reduceRegion" src/wardpop/ee`). The live scale-stability test has a recorded pass date after the last change to the extract.

## C. Calibration

For the pilot intervals at RP and the full intervals at R3.

1. **No shared district.** The rows used to calibrate an interval share no district with the wards it covers. The residuals used for calibration are out-of-fold, and no model that produced one was trained on the covered district. For the pilot that means an inner leave-one-district-out over the other five districts (decision M12); reusing the outer out-of-fold residuals fails this check. Read the code and its test. Recompute on the synthetic fixture where true coverage is known.
2. **Coverage, recomputed.** With separate code, from the stored predictions: coverage of the 90% interval overall, by fold, by province and by settlement type, plus the 50% and 80% intervals where they exist. The 90% target is 88 to 92% overall. Outside that range is a should-change. Uneven coverage across groups is reported with its numbers, never averaged away.
3. **Coverage is measured on rows that did not calibrate it.**
4. **Width.** Median interval width as a percentage of the estimate is reported. A very wide interval is a finding to state, not to hide.
5. **Shape.** For every ward: low is at most the estimate, the estimate is at most high, low is above 0. Rounding to whole people never narrows an interval (low rounds down, high rounds up).
6. **Wording.** Copy says coverage was measured in held-out districts. It never says guaranteed. The sentence that the interval covers model error only, and not uncertainty in the official figures, is on every page that shows an interval.
7. **Pilot only (RP):** with 6 groups the coverage estimate is itself rough. The page says so beside the coverage figure.
8. **R3 only:** the constrained estimates sum to each municipal total exactly. The municipal interval method is written down and is not a sum of ward interval ends.

## D. Framing language

1. **The CI copy check is green** and its scope matches decision W9. Open the test and confirm the phrase list equals the right-hand column of the wording table in `responsible-ai.md`.
2. **Read every public page and file by eye**, start to finish: each page of the site at phone and desktop width, `README.md`, and whichever of the model card, data card, report and blog post exist. For each:
   - every estimate has its interval beside it;
   - the header says "Independent model estimate, not an official statistic";
   - "2022" is in the page title;
   - Stats SA is credited by product name wherever one of its figures appears;
   - official figures and model estimates are never in one column, series or colour without a label;
   - no page ranks places by the size of the difference;
   - no sentence says or implies which figure is closer to the truth.
3. **Every number traces to a table.** Pick each figure quoted in copy and find it in `docs/results.md` or the release files. A number with no source is a blocker.
4. **Pilot only (RP):** the pilot sentence from decision W4 is beside every results table and on the ward page. The site sends `noindex`. Nothing links to it from SA Data Hub.
5. **R4 only:** Ubayd has read the site as a ward councillor, a journalist and a Stats SA analyst would, and his notes are in `docs/review-notes/R4.md`. The "not for" list is on the method page and in the model card.

## E. Licence

1. **The only public MDB geometry is the map's outline files** (L10): `outlines/<PROVINCE>.geojson` for nine provinces and `outlines/index.json` in the built site. Check the site's output folder and the release folder for any other `.geojson`, `.pmtiles`, `.shp`, `.fgb` and for coordinate arrays inside JSON. Check that the held-out log error view is not in the build (P25). Check figures and notebooks in the repo for drawn ward boundaries. One dot per ward counts as geometry (decision L2).
2. **The credit** under the map is the wording of W20, with the link to MDB's portal and the line that MDB has not endorsed the project. `LICENSE-BOUNDARIES.md` quotes MDB's text. If an MDB reply has been filed, its terms win over L10.
3. **Nothing is committed that should not be.** `git ls-files data` shows only manifests. `git ls-files | rg -i "\.(csv|parquet|geojson|pmtiles|shp|xlsx|zip)$"` shows only test fixtures made from synthetic data. `.env` is not tracked. `rg -n "EE_PROJECT" .` shows the variable name only, never a project ID.
4. **`LICENSE-DATA.md` has no TODO.** Attribution lines for Stats SA, Google Open Buildings, VIIRS, WorldCover, GHSL and SRTM are in the file and on the site's method or about page.
5. **Stats SA figures** are credited, marked as the source for our own analysis, rounded to whole people, and not offered for sale. No code path requests anything from statssa.gov.za: `rg -n -i "statssa" src api web` shows links and credits only.
6. **R3 and R4:** the basemap, fonts and any other third-party asset on the site have a licence that allows this use, recorded in `data-sources.md`.

## F. Earth Engine quota

1. **Month totals.** From `data/interim/ee/eecu-log.csv`, total EECU-hours per calendar month. Each is under 110 logged (decision C2). Beside each, the Cloud Monitoring reading Ubayd recorded in `ee-setup.md`. If a month has no reading, say so.
2. **Nothing was computed twice** without a version bump that explains it.
3. **Projection.** For any extraction still to run, the projected cost and the month it lands in, from the measured rates. No month is planned above 110.
4. **No billing account** has been added to the project. Ask Ubayd to confirm, and record his answer.
5. **Band freeze held** (decision F4): the buildings extract version and band list are the same for every province.
6. **The gate held** (decision C8): no province outside the Western Cape was extracted before Ubayd's answer to O1 and the first Cloud Monitoring reading were written down. Compare the dates in the EECU log with the dates in `decisions.md` and `ee-setup.md`.

## G. Repo and pipeline hygiene

1. `uv run ruff check . && uv run ruff format --check .`, `uv run mypy src` and `uv run pytest` all pass on `main`. Paste the output.
2. Every stage output written since the last review has a pandera schema and a test.
3. Every ward table carries `ward_id` as a string and `boundary_year`.
4. `docs/progress-log.md` has a line for every merged task, and `docs/decisions.md` has a line for every standing decision made since the last review.
5. No stage loads more than the feature table. GeoPandas is imported only under `src/wardpop/ingest`: `rg -n "geopandas" src`.

## RP: pilot publish review

Bring: `docs/data-dictionary.md`, `docs/notes/leakage-check.md`, `docs/results.md` (pilot section), notebook 02's written observations, the buildings scale check from T1.9, the pilot release folder, the built site.

Beyond the sections above:

1. **Items R1 could not see.** The data dictionary lists every column with unit, source and whether a model may use it. The version 2 `height_mean_m` and `lc_other_share` are not model features (F5, F6).
2. **T1.9 did what F4 says.** The band list matches. The scale check covers the new bands and `height_p90_m` on the five T1.3 wards and the three wards named in `review-notes/R1.md`. Its numbers are in a note.
3. **The pilot model was not tuned.** Its settings are in `config.py` from task T2.2, at a commit dated before the first results table, and have not changed since (M13).
4. **The ward table is public only if intervals exist** for every row shown and `decisions.md` records Ubayd's yes to open question O2.
5. **Deploy plan.** The public build has no geometry but the map's outline files (L10) and no per-ward log errors. Ubayd's yes to deploy and to the DNS record is recorded.

Go means: the pilot site may be deployed, quietly.

## R2: model audit

The most important review. Bring: `docs/results.md`, `docs/notes/leakage-check.md`, the folds code and tests, the model and tuning code, the ablation table, `docs/notes/how-the-model-works.md`.

Beyond sections A, B, F and G:

1. **Has the model earned its place?** State the model's median absolute percentage error beside B0b, B1, both B2 rows and B3, on the district folds. If the gap to the best baseline is small, the honest headline is the baseline, and the verdict says so.
2. **The intensive-only ablation** (F8) is in the table. Report how much of the model's edge over B0b survives without ward area and ward totals.
3. **Both volume columns** appear as B2 rows (F15).
4. **Leave-one-province-out** is reported. Name the province where the model travels worst.
5. **Residuals.** Moran's I and the residual map exist. Clustered residuals are named as a missing regional factor, in neutral wording.
6. **The 119 raked wards** are stated as a limit that cannot be measured (M17). No table claims to separate them.

Go means: uncertainty work may start.

## R3: uncertainty and schema freeze

Bring: coverage tables, the interval code and its synthetic test, the release folder, `schema.json`, `manifest.json`.

Beyond sections A (items 1, 2, 6), C, E and G:

1. **Release files match `architecture.md`**, less the columns dropped by decision M8. A test validates them against `schema.json`.
2. **Every row** has `kind` equal to `model_estimate`, a `model_version`, and both interval ends.
3. **The manifest** records the git commit, input hashes, fold file hash and model run.
4. **`wardpop all` rebuilds the release** from the manual files and cached exports, and CI runs the fixture pipeline.
5. **Stats SA columns** are present only under decision L7, with the source named in `schema.json`.

Go means: the schema is frozen and v1.0.0 can be cut.

## R4: launch review

Bring: the live site URL, `README.md`, the model card, the data card, the blog post, the report, MDB's reply if any.

Beyond sections D, E, F and G:

1. **Every claim in every public text** has a table or figure behind it. List each claim checked.
2. **The map** is public under L10, credited as W20 says, with no geometry download.
3. **The "Before launch" list** in `responsible-ai.md` is done, including Ubayd's decision on a courtesy email to Stats SA.
4. **Making the repo public, cutting v1.0.0 and posting** each need Ubayd's explicit yes. The review confirms none has happened yet.
5. **Secrets scan** of the full git history before the repo goes public: `git log -p | rg -n -i "api[_-]?key|token|secret|password|private_key"`, with every hit explained.

Go means: Ubayd may launch.
