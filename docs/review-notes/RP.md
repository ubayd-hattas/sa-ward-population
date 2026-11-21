# Review RP, build session notes (21 November 2026)

Written by the build session before the review, as `docs/review-checklist.md` asks. The reviewer adds a `## Review` section below this one. This session wrote none of the verdict.

Sections to apply: A, B, C (pilot intervals), D, E, F, G and the RP list.

## What was built

Western Cape pilot only: 406 wards in 6 districts, 2020 boundaries, 2022 estimates.

| Piece | Where | PR |
|---|---|---|
| Features table (49 columns, 44 on the allow-list) | `src/wardpop/features/` | #15 |
| Folds and metrics | `src/wardpop/validation/`, `config.py` | #19 |
| Baselines B0, B0b, B1, B2 | `src/wardpop/models/baselines.py` | #20 |
| Pilot LightGBM and shuffled-target check | `src/wardpop/models/gbm.py` | #23 |
| Pilot intervals (M12, M22) | `src/wardpop/models/conformal.py` | #24, real run #25 |
| Copy check and licence lines | `tests/test_copy.py`, `LICENSE-DATA.md` | #26 |
| Pilot export | `src/wardpop/export/pilot.py` | #27, real run #28 |
| Pilot site | `web/` | #29 (open when this was written) |

Pilot results, from `docs/results.md`:

- Model median absolute error 32.0% against 39.5% for B1, the best baseline at ward level.
- Municipal level 14.4% against 23.2% for B0b.
- RMSE of log density 0.611, worse than B1's 0.563. The site says so.
- 90% intervals cover 82.5% of wards, outside the 88 to 92% target (M11). Cape Town covers 46.6%, DC5 60.0%, the other four districts 95.7 to 100%. Median width is 278% of the estimate.

## What the site shows and does not show

- Three pages: results, method and limits, about. Static export, no server.
- It reads only `results.json` and `manifest.json` from the release folder. The ward table sits under `private/` (P7) and no page, script or test reads it. There is no ward lookup and no per-ward scatter (P8). There is no map and no geometry.
- Every page carries the W7 header line, the W4 sentence read from `results.json` and checked against the exact text, `noindex, nofollow`, and "2022" in the title. `robots.txt` disallows everything.
- The coverage miss is stated on the results and method pages.

## What I verified myself (scratch worktree of `feat/pilot-site`, 21 November)

- `npm ci`, `npm run typecheck` and `npm run lint`: no errors.
- `npm test`: 4 test files, 60 tests passed.
- `PILOT_USE_FIXTURE=1 npm run build`: built. The postbuild check printed "out/ holds no private path, ward key, geometry key or extra data file". `out/data` holds `manifest.json` and `results.json` only.
- `uv run pytest tests/test_copy.py` with `web/out` present: 10 passed.
- CI `python` and `web` jobs green on the earlier commits of #29. The jobs on the last commits were still running when I checked.
- Real export (`wardpop export --pilot`) ran clean on the laptop. 406 wards, every interval holds its estimate, no geometry in the public files.
- Reviewer agents, each in a fresh context, looked at #26, #27, #28 and #29. Blockers found: #27 had no `boundary_year` on ward records (fixed before merge). No blockers on the others. Their should-fix items were applied.

## What I did not verify

- The full Python suite on the final head of #29. The builder reported exit 0 and I did not keep a pass count.
- The site in a browser. The builder viewed the real-data build at 1280 px and the top of the results page at 390 px inside an iframe. Nobody has viewed the method or about pages at phone width, and nobody has tested keyboard use by hand. Contrast ratios were computed from the token colours, not measured on screen.
- Whether a Vercel deploy from `web/` ignores files listed in `.gitignore`. The release folder is outside `web/`.
- The Stats SA line in `LICENSE-DATA.md` against Stats SA's copyright page. That check is Ubayd's. I do not know if he has done it.
- Notebook 02 and notebook 03: Ubayd skipped both. `scripts/pilot_eda.py` and `docs/notes/pilot-eda.md` were produced by the build session instead, with no imagery check. The checklist's RP list names notebook 02's observations as an input, so the reviewer will not find them.

## Open questions for the reviewer

1. **Interval coverage (item C).** 82.5% overall is a should-change under checklist C2. Is the wording on the site enough for a quiet pilot, or should the pilot hold until T4.1 replaces these intervals? Cape Town's 116 wards are the cause: its intervals come from the other five districts, whose wards are about four times smaller in people.
2. **Summary metrics have no interval.** The results tables show medians and RMSE without one. The page says so and points to the measured coverage. Rule 9 says every number is shown with its interval. Does a table of summary metrics count?
3. **Public hashes.** The public `manifest.json` lists SHA-256 hashes of the inputs, including `wards_2020.parquet`. They identify a file and carry no geometry. Confirm that is acceptable under L2.
4. **Ward table (O2).** It is not public. If Ubayd later wants a ward lookup behind the Vercel login, that is a new build flag and a new review.
5. **Typed figures.** A few numbers on the pages come from docs, not from `results.json` (Cape Town ward sizes, 97.3%, 119 and 287 wards). The PR body lists each with its source line.
6. **About page.** It has no author name or contact address. Ubayd decides.

## Deploy plan (checklist RP item 5)

Not started. `docs/deploy.md` does not exist. Ubayd runs the Vercel project creation, the deploy and the DNS record himself, and each needs his yes. Vercel's current Hobby terms for a custom domain and for Deployment Protection have not been checked yet. They go in `docs/deploy.md` with links.

## Process notes

- `claude --bg` hung on this machine, so builds ran as subagents in isolated worktrees.
- Two scratch worktrees under `.claude/worktrees/` are still registered.
- Decisions added this stretch: M21, M22, P7, P8.

## Review (21 November 2026, Opus xhigh)

Reviewer: Opus at xhigh, in a fresh session that wrote none of the code or copy under review. Worktree at `main` 24c9e1c. Real data was read from the main checkout's `data/` folder, read only: the public release files, the stored predictions, folds, features and population tables. `data/release/pilot-0.1.0/private/` was listed to confirm it exists (it holds `ward_estimates.json`) and was not opened. No code, test, mark, data or decision was changed.

### Verdict

**GO WITH CHANGES.** No blocker. Every number on the site recomputes from the stored tables with separate code, and the public build holds no geometry, no ward table and no private file.

The pilot may be deployed quietly once task T5.2p has done what RP item 5 and the plan already ask:

1. `docs/deploy.md` records Ubayd's yes to the deploy and to the DNS record. Neither exists yet.
2. The deploy uploads only the built `web/out/`, or T5.2p shows from Vercel's own docs that nothing under `data/` is uploaded. I do not know which files a Vercel CLI deploy from this repo sends, and the release folder's `private/` sits next to the public files on the laptop.

Should-change items 1 to 5 are small edits to public copy and config. I recommend them before the first deploy. The rest can follow as tasks.

### Should change

Before the first deploy:

1. **The method page says nothing about the ward goes into the model, and leaves ward area out of the inputs.** `web/src/app/method/page.tsx` lines 34 to 39 ("nothing about the ward itself, such as its name or its coordinates") and 48 to 53 (the input list). `ward_area_km2` is an allowed feature (decision F8, data dictionary), measured on the MDB 2020 polygons, and R1 Finding 3 found log density and log ward area correlate at -0.96. GHSL built surface and volume and the distance to a dense cell are also inputs the list does not name. Name ward area and GHSL among the inputs and drop the "nothing about the ward itself" clause.
2. **Stats SA figures without the product name.** The results page quotes "a median of 36,410, against 6,014 to 10,012" and both pages say Cape Town wards hold "about 3.6 to 6 times the people". These are medians of Stats SA ward figures (recomputed below). Checklist D2 asks for the product name wherever a Stats SA figure appears. Add "by Stats SA's Ward Level Small Area Population Estimates 2022" to those sentences.
3. **"lower is closer" on the error chart.** `web/src/app/page.tsx` line 155. It leaves open what the model is closer to, on a page that says a difference "does not show which is closer". Suggested: "lower means closer agreement with Stats SA's figures".
4. **`robots.txt` hides the `noindex` tag.** `web/public/robots.txt` disallows every path. Google's page [Block Search indexing with noindex](https://developers.google.com/search/docs/crawling-indexing/block-indexing) (read 21 November 2026, no date on the page) says `noindex` works only if robots.txt does not block the page, and a blocked page can still appear in results when another page links to it. Let crawlers fetch the pages so they read the tag. T5.2p can also send an `X-Robots-Tag` header. The about page's "It is not indexed by search engines" depends on this.
5. **The Stats SA line in `LICENSE-DATA.md` still waits for Ubayd's hand check** against the Stats SA copyright page (the Ubayd step of T5.6). The file says so itself.

Later, as tasks:

6. **`check-out` passes geometry and table files outside `data/`.** Probe in the scratchpad: a top-level `wards.geojson` holding a `"geometry"` key, `tiles/wards.pmtiles`, `wards.fgb`, `wards.csv` and an SVG path all passed `checkOut` with no error. `.geojson` is not in `TEXT_FILE`, so its content is never scanned. The current build holds none of these (my scan below). T5.4m plans a GeoJSON for the localhost map, and this check is the net it will rely on. Refuse those extensions anywhere in `out/`, or allow-list the file types `out/` may hold, with a test. Do it before T5.4m starts.
7. **The method page states 82.5% coverage without the six-district caveat beside it** (checklist C7). The results page has it. Add one sentence.
8. **The about page scrolls sideways on narrow phones.** The SRTM DOI is one unbreakable string that ends at 379 px. At 375 px and 360 px of usable width the page scrolls sideways by 4 and 19 px. Let it wrap, as the hash on the same page does.
9. **Stale sentence in `docs/results.md`** lines 97 and 98: "The model has no intervals yet; the pilot intervals come with T4.0." `results.md` is public copy (W9).
10. **`docs/progress-log.md` has no line for T5.6 (PR #26) or T5.4p (PR #29)**, and the lines for PRs #21, #22, #23, #25, #27 and #28 carry no PR link (checklist G4).
11. **Coverage of the 90% interval is 82.5%, outside 88 to 92%** (checklist C2). No new task: T4.1 already replaces these intervals. See open question 1.

### The build session's open questions

1. **Coverage (C2): should-change, not a blocker. The pilot does not need to wait for T4.1.** C2 sets the severity. No per-ward interval is public (O2, P8). Both pages state the miss and Cape Town's 46.6% beside the target, with below and above counts. The rules were merged in PR #24 on 18 November and the first real run is dated 20 November, so the mark was fixed first. Holding the site would change nothing it shows. One caution for T4.1: a design change made because of the Cape Town miss is a choice made after seeing Western Cape test results, so decision M15 asks for it to be listed in `docs/notes/leakage-check.md`.
2. **Summary metrics without an interval: not a blocker.** W2 and the wording table are about population figures ("population of ward X is N"). The site shows no population estimate. The results page says the metrics come from one run and have no interval of their own, and shows the ward counts. A standing decision would settle this for later reviews (proposed below).
3. **Public input hashes: acceptable under L2.** A SHA-256 draws nothing and cannot be turned back into the file. The public `manifest.json` built into `out/data/` has no `private_files` key: `prepare-data` drops it and keeps `files` and `inputs`.
4. **A ward lookup behind a login later: agreed**, a new build flag and a new review. Decision L4 allows access-controlled pages only on a preview deployment behind Vercel Authentication, never on the production domain, and `check-out` would need a separate mode for that build.
5. **Typed figures: all trace.** From `ward_population_2022.parquet` with separate code, median ward population is 36,409.6 in CPT, 6,013.7 in DC5 and 10,011.8 in DC1, which round to the page's 36,410, 6,014 and 10,012. 36,409.6 over 10,011.8 is 3.64 and over 6,013.7 is 6.05, so "about 3.6 to 6 times" holds. 97.3% is 4,349 of 4,468 wards, and 119 and 287 come from `responsible-ai.md` Known limitations item 1. They are typed into page source and will go stale when T5.4n changes the data. They also need the Stats SA credit (item 2).
6. **No contact on the about page: Ubayd's decision.** It is not needed for a quiet pilot. The model card outline asks for "how to report a problem", so a contact route is needed by R4.

### What was checked, and how

Commands I ran on this worktree:

- `uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -p no:warnings`: "All checks passed!", "107 files already formatted", "Success: no issues found in 48 source files", "411 passed, 16 skipped in 281.58s". A second run with `-rs`: 14 skips need `WARDPOP_LIVE_EE`, one has no feature group CSVs and one has no folds file (no data in the worktree).
- In `web/`: `npm ci` (412 packages, 0 vulnerabilities), `npm run typecheck` exit 0, `npm run lint` exit 0, `npm test` 4 files and 60 tests passed, `PILOT_USE_FIXTURE=1 npm run build` built `/`, `/about`, `/method` and the not-found page, and the postbuild check passed. I also built with `PILOT_RELEASE_DIR` set to the real release folder: same routes, check passed, and the served `results.json` has the same SHA-256 as the release file and the about page (`088e641f...2a65`).
- CI: `gh run list --branch main` shows run 44928073850 on 24c9e1c green; PR #29's `python` and `web` jobs green.

Separate code in the scratchpad (`recompute.py`, Polars and LightGBM only, no `wardpop.models` or `wardpop.validation` call) on the stored tables:

**A. Leakage**

- A1: `features_used` in `gbm_pilot_wc.meta.json` (44 columns) equals the registry's `MODEL_FEATURES` in order. No name on it refers to population, a region or a coordinate.
- A2: the checklist's `rg` gives 64 hits. `district_code` appears only in coverage reporting in `conformal.py`, `muni_code` only in municipal scoring in `baselines.py`, `province` only in choosing which CSVs the features stage reads. None reaches a feature list, and `run_model` and `run_intervals` stop if the boosters' list differs from the allow-list.
- A3 and RP item 3 (M13): `PILOT_LGBM_PARAMS` were committed in 15890a3 on 16 November at 16:55 (+0200) and merged with PR #19 at 17:12. The first numbers in `results.md` are in c43f862 at 17:14; the earlier 6d2a26a (17:05) holds no number. The only later commit to `config.py`, b12aafb at 17:08, edits a comment: `git diff 15890a3 HEAD -- src/wardpop/config.py` changes no value. `LEVEL` and `COVERAGE_TARGET` in `conformal.py` date from be9186c (18 November); the first real interval run is recorded in cc064aa (20 November). The T1.7 look at population before the settings is disclosed in `leakage-check.md`, and the settings use row counts only.
- A4: no search runs in the pilot (M13). Does not apply.
- A5: no commit to `ee/feature_groups.py`, `validation/folds.py`, `config.py` or `features/build.py` since 16 November 17:14. This matches "None yet" in `leakage-check.md`.
- A6: every stored fold equals the ward's `pilot_wc` fold in `folds.parquet` (406 of 406). I retrained all six folds from the settings in the meta file: largest relative difference from the stored predictions 0.
- A7: shuffled check recomputed with my own shuffle (SHA-256 order, seed 2022, M21): model 55.52%, B0b 46.54%, passes. Same as `results.md`.
- A8: every `.join(` in `src/wardpop` outside the crosswalk joins 2020 tables only, on `ward_id` (with `boundary_year` in the export).
- A9: national only. Does not apply.

**B. Spatial cross-validation**

- B1 and B3: `folds.parquet` SHA-256 is `6c4a08d8...4c5a`, as in `leakage-check.md`. All five meta files carry that hash and the same features (`70feed49733d...`) and population (`a2c46a9a06a6...`) hashes, which match the files now.
- B2: 4,468 wards, each once. 52 districts, each in one fold; fold sizes 852 to 943 (largest over smallest 1.107). 9 provinces, each in one fold. `pilot_wc`: 6 districts in 6 folds, one to one, 406 Western Cape wards, no other ward with a pilot fold.
- B4: model median absolute error 32.0228%, RMSE of log density 0.6110, mean signed log error -0.1347, within 10%, 25% and 50%: 16.50%, 40.15%, 70.44%. Baselines: B0 99.24%, B0b 57.64%, B1 39.47%, B2 72.21% and 72.84%. All equal `results.md` and the site.
- B5: both schemes are shown. The model is 22.7% on random folds against 32.0% held out. B1 barely moves (39.8% against 39.5%): it is one pooled ratio and has little to gain from neighbours, so I suspect no fault.
- B6: B0b is in every table. `rg` finds no R² except the two sentences saying there is none.
- B7: municipal error recomputed as 14.42% over 25 municipalities from summed out-of-fold ward predictions.
- B8: every `reduceRegion` and `reduceRegions` call in `src/wardpop/ee` sets `scale` and `crs` (`client.py` lines 125, 262, 323, 368, 383, 446; `context.py` line 94). The last change to the reduction is 9eb6d97 (version 3, 16 November 14:38). The band check in `buildings-check.md` ran on version 3. The later 396918d only renames output files.

**C. Calibration (pilot intervals)**

- C1: `conformal.py` lines 107 to 136 train each inner model on every fold except the covered one and the predicted one. I recomputed all six widths with my own 30 inner models: each equals the stored width to 0.00e+00 (CPT 0.6524, DC1 1.1057, DC2 1.1394, DC3 1.1323, DC4 1.2642, DC5 1.0086). The calibration file has no row where a ward calibrates its own fold, and each fold's calibration set is exactly the wards outside it (290, 359, 305, 366, 319, 391).
- C2: coverage recomputed from the stored intervals: all wards 82.51% (9 below, 62 above), CPT 46.55%, DC1 95.74%, DC2 99.01%, DC3 100%, DC4 100%, DC5 60.00%. Same as `results.md` and the site. Outside the target (item 11). There are no settlement types yet (T3.5), one province, and no 50% or 80% intervals.
- C3: a district's coverage counts its own wards; its width comes only from the others (C1).
- C4: median width 278.0% of the estimate overall, from 139.9% (CPT) to 325.8% (DC4). The site states it.
- C5: all 406 rows have low above 0 and low at most the estimate at most high, and each interval equals the estimate times and divided by exp of its fold's width. Rounding: `round_interval` floors the low end and ceils the high end (`export/pilot.py` lines 107 to 114), tested in `test_rounding_never_narrows_the_interval`.
- C6: the results and method pages say coverage is measured, not guaranteed, and both carry the "covers model error only" sentence. No page shows a per-ward interval.
- C7: on the results page, not on the method page (item 7).

**D. Framing**

- D1: `tests/test_copy.py` reads its phrases from the right-hand column of the wording table (leaving out the "ward X" pattern), and its scope is W9's list. It passes locally and in CI.
- D2: I read the visible text of every built page (real-data build) start to finish, and viewed the results page at 1280 px in Chrome. Phone width: Chrome's window resize did not change the viewport, so I loaded each page in a 390 px same-origin frame and measured it with a script. Results and method: no sideways scroll, no text under 12 px, charts 343 px wide. About: item 8. Banned phrases in visible text: none, by my own scan. The header line is on all 6 HTML files and "2022" is in every title. No ranking of places: the only sorted chart orders methods by error, and districts are listed by code. No column, series or colour mixes official figures with model estimates: the site shows no per-ward figure, and the Stats SA medians appear in prose only. Wording findings: items 1, 2 and 3.
- D3: every figure on the results page equals `results.md`: the three tables, the comparison sentences (7.5 points, 0.048, 8.8 points) and the gaps (+9.3, +0.7, +11.1, -0.3, +23.6, +23.8). Typed figures: open question 5.
- D4: the W4 sentence is on all 6 HTML files, beside all three tables and in both chart captions. `noindex, nofollow` is on every page (item 4 for robots.txt). `gh search code` for "labs.sadatahub" and "ward-population" in `ubayd-hattas/SA_DataHub`: no hit.

**E. Licence**

- E1: my scan of the real-data `out/`: 37 files, all `.html`, `.txt`, `.js`, `.css` or `.json`. `out/data` holds `manifest.json` and `results.json` only. The only coordinate-like numbers are in a Next.js icon path, the only 8-digit run is a React version string, and "private" appears only in Next.js module names. No `statssa.gov.za`. The release folder's top level holds `results.json`, `manifest.json` and `schema.json`; the schema mentions geometry only in "No geometry." No map route exists. The two tracked PNGs in `docs/notes/figures/` are scatter plots of Stats SA population against building volume, with no boundary.
- E3: `git ls-files data` lists `data/raw-manifest.json` only. The tracked CSVs are three files in `tests/fixtures/superweb/` with invented numbers. `.env` is not tracked. `EE_PROJECT` appears as a variable name only.
- E4: `LICENSE-DATA.md` has no TODO and has lines for Stats SA, Open Buildings, VIIRS, WorldCover, GHSL and SRTM. All six are on the about page. The Stats SA check is item 5.
- E5: `statssa` in `src` and `web` appears only as field and file names; there is no `api/` folder. No code requests anything from statssa.gov.za.

**F. Earth Engine quota**

- F1: `eecu-log.csv` holds 436 rows, all on 15 and 16 November: 70.23 logged EECU-hours, under 110. `ee-setup.md` records Google's reading, 60.64 hours, on 16 November.
- F2: no completed task description appears twice.
- F3: nothing national has run. With no national run in November (O1) and 2016 at 16 m (F19), R1's compute plan puts December at 88 to 111 hours. The top end passes 110, and the guard stops tasks there, so what does not fit moves to January.
- F4: not confirmed. Ubayd needs to say whether a billing account exists.
- F5: only the Western Cape has been extracted, at version 3.
- F6: no log row names a province other than the Western Cape. C8's conditions were written on 16 November.

**G. Hygiene**

- G1: above.
- G2: pandera schemas exist for folds, baseline and model predictions, intervals, calibration scores and the ward export frame. `results.json` and `manifest.json` are checked against `schema.json` before they are written.
- G3: `ward_id` is a string and `boundary_year` is present in folds, features, predictions, intervals and calibration scores (column lists read with pyarrow).
- G4: item 10. `decisions.md` has M21, M22, P7 and P8.
- G5: GeoPandas is imported only in `ingest/geometry.py` and `ingest/report.py`.

**RP list**

1. The data dictionary lists all 49 columns with unit, source and whether a model may use them. `height_mean_m` is the version 3 definition (F5) and `lc_other_share` is marked No (F6).
2. `buildings-check.md`, "Version 3 band check (T1.9)": the five T1.3 wards plus 10502004, 10102006 and 10405011, both new bands and the 90th percentile height at 2, 4, 8 and 16 m, marks written before the run.
3. Settings: see A3.
4. The ward table is not public. O2 is answered no, and P7 and P8 keep it out.
5. No geometry and no map in the public build. Ubayd's yes to the deploy and the DNS record is not recorded yet: the two deploy conditions above.

### Notes

1. `prepare-data` lets some ward-level content through. Probe: a list with numeric ward codes, a per-ward list with no codes, a `POINT` WKT string and `lat`, `lon` or `bbox` keys all passed. The risk is low because the export checks `results.json` against a schema with `additionalProperties: false` at every level. But `results.json` is copied whole into `out/data/`, so any extra field would be published. Worth tightening with item 6.
2. The build reads `../docs/decisions.md` and `../data/release/`. A remote build from `web/` alone therefore fails instead of publishing. T5.2p should plan around that.
3. Notebook 02 does not exist. `pilot-eda.md` was automated and nobody has looked at imagery for the ten wards furthest from the line or for the three high-volume-ratio wards from R1 Finding 2. That is still Ubayd's T1.7 work.
4. Small wording points: the results page opens "Every figure here is a model estimate" while it also shows baselines and Stats SA medians; the first table row says "(model estimate)" twice; the about page prints the disclaimer twice and points readers to `LICENSE-DATA.md` in a repository that is private (L8).
5. The about page does not name the MDB as the source of the 2020 ward boundaries, though ward area from those polygons is a model input. L3 allows the use. A credit line while the permission request is open is Ubayd's call.
6. The two PNGs in `docs/notes/figures/` plot one Stats SA figure per ward. Fine in a private repo; R4 should look at them before the repo goes public.

### Not checked

- A real phone with overlay scrollbars and touch. My phone check was a 390 px frame in desktop Chrome. Keyboard use was not tested by hand (the skip link and focus styles exist in code). Contrast was not measured on screen.
- The private ward file, by instruction. Interval rounding was checked by code and test only.
- A synthetic known-coverage case written with my own code. I relied on the three known-coverage tests in `tests/models/test_conformal.py` (passing) and on the exact recompute on real data.
- The live scale-stability tests, which need Earth Engine.
- Whether a billing account exists (F4): Ubayd to confirm.
- Which files a Vercel CLI deploy uploads, and Vercel's current Hobby terms. Not read.
- GitHub code search covers the default branch and may lag behind recent pushes.
- The Stats SA copyright page against `LICENSE-DATA.md`: Ubayd's check.

### New standing decisions proposed (for Ubayd; none made here)

1. Rule 9 and W2 cover population figures. Evaluation metrics are shown with their ward and district counts and a sentence that they carry no interval.
2. A public manifest may list SHA-256 hashes of inputs, including files built from MDB polygons and Stats SA tables. A hash is not geometry under L2.
3. W5 is carried out by the `noindex` tag and a response header. `robots.txt` does not block crawling, so the tag can be read.
4. The pilot's coverage miss does not hold the quiet pilot. T4.1 replaces these intervals, and any T4.1 choice made because of the Cape Town miss is listed in `docs/notes/leakage-check.md` (M15).
