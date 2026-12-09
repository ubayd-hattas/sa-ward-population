# Leakage check

Started in task T2.2 on 16 November 2026 with the folds record. Task T3.0 added the item-by-item
checklist from `method.md` section 10. Anything about the features, search space or folds that
changes after a results table exists is listed here with its reason (decision M15).

## Folds file (T2.2, 16 November 2026)

`data/processed/folds.parquet`, built by `uv run wardpop folds` from
`data/interim/wards_2020.parquet` with seed 2022 (`config.FOLD_SEED`). Not committed (rule 3).

| Hash | Value |
|---|---|
| File SHA-256 | `6c4a08d86861aa4a55a2a895207828055d90f9e04a5cdffc87544520d07a4c5a` |
| Content SHA-256 | `9e157e7b5806411f14aa82ba08379bd0f553e522a66b5f07deb62331ca5ee1bc` |

The file hash is what review item B1 compares. The content hash is over the sorted rows
(`validation.folds.content_sha256`). A newer Parquet writer can lay out the same folds in
different bytes; if the file hash ever differs, the content hash says whether the folds did.
Every training run logs both (`validation.folds.fold_hashes`).

| Scheme | Column | Folds | Wards per fold |
|---|---|---|---|
| District-grouped 5-fold, 52 groups | `district_5fold` | 5 | 852 to 943 |
| Leave one province out | `province_lopo` | 9 | 232 to 901 |
| Random 5-fold (reference only) | `random_5fold` | 5 | 893 or 894 |
| Western Cape pilot, one fold per group | `pilot_wc` | 6 | 15 to 116 (empty outside the Western Cape) |

How they are assigned: groups are visited in the order of SHA-256 of `"2022:<district code>"`,
and each goes to the fold holding the fewest wards so far. Random folds order wards by SHA-256
of `"2022:<ward_id>"` and deal them out in turn. No library random generator is involved, so
the same seed gives the same folds on any machine. Folds read only ward codes and their groups:
no population, no feature. The seed was set once and no other seed was tried.

Checked twice: by the tests in `tests/validation/test_folds.py`, and by separate code in the
scratchpad (pyarrow only) on the stored file: 52 district groups, 9 provinces and 6 pilot groups,
none spanning two folds; largest district fold 1.11 times the smallest (mark: at most 2,
review checklist B2); all 406 Western Cape wards and no other ward in the pilot scheme.

## Pilot model settings (T2.2, decision M13)

Written into `config.PILOT_LGBM_PARAMS` and `config.PILOT_LGBM_ROUNDS` in the same PR as the
folds, before any baseline or model was scored against population. The comment beside them
gives the reasoning: decision M10 and row counts only.

Order of events, on the record: task T1.7 (`docs/notes/pilot-eda.md`, merged earlier the same
day) already put the Stats SA 2022 population beside the building features and looked at the
Western Cape districts. It fitted no model and scored nothing by fold. None of its numbers (the
log-log slopes, the Cape Town ward sizes, the density ranges) informed a setting. The settings
use the ward count per district, which needs no population.

## Checklist for the pilot model (T3.0, 17 November 2026)

Each line of `method.md` section 10, checked for the Western Cape pilot model
(`models/gbm.py`) and the baselines it is compared with (`models/baselines.py`).

| Item | Pilot status | Evidence |
|---|---|---|
| Any feature with census or population-product information | None | The boosters' own feature list (logged in `gbm_<scheme>.meta.json` and MLflow) equals `MODEL_FEATURES`, 44 columns from Earth Engine layers and laptop ratios of them; no WorldPop, GHS-POP or census column is on it. `run_model` stops if the two lists differ. Tests: `test_the_boosters_saw_exactly_the_allow_list`, `test_extra_columns_never_reach_the_model`. |
| A statistic computed on all rows before splitting | None | Every baseline number and every LightGBM model is fitted inside the fold loop on training rows. There is no scaler or imputation: LightGBM handles empty values itself, per tree. The derived features (F16) are per-ward ratios, not fitted values. Tests: multiplying one fold's population by 100 leaves that fold's own predictions unchanged, for every baseline and for the model. |
| One district on both sides of a split | None | Folds come only from `folds.parquet` (hashes above), checked by `check_folds` on every read. Each run records the folds hashes; baselines and model share them, and the model run refuses baselines from other data. |
| Settings or feature choices tuned on test-fold scores | None | Pilot settings committed in 15890a3 (16 Nov 16:55), before the first baseline table (T2.3, about 17:12 the same day), and unchanged since. No search was run. The allow-list was fixed in abf2bd3 (T1.6, 16 Nov 15:32). The T1.7 look at population is disclosed above. |
| Calibration data from the covered district | None (T4.0) | Each district's width comes from an inner leave-one-district-out over the other five, and every inner model trains on four districts: neither the covered one nor the one it predicts. T3.0's out-of-fold residuals are never read. Tests: `test_calibration_never_trains_on_the_covered_or_the_predicted_district` (a stand-in model records every training set), `test_a_districts_own_population_never_moves_its_width` (the real pilot model; multiplying a district's population by 100 leaves its width and every score behind it unchanged), and the calibration file's schema refuses a ward that calibrates its own fold. See the T4.0 section below. |
| Published estimates in-sample | None | Every prediction is out-of-fold, and its stored fold equals its fold in `folds.parquet`. Separate code in the scratchpad (pyarrow and LightGBM only) retrained fold 0 of the pilot scheme from the settings in the meta file and matched all 116 stored predictions exactly; it also recomputed the headline median error (32.0228%). |
| Wrong ID or boundary year in a join | None | Features, population and folds join on `ward_id` and `boundary_year`; the municipality code comes from the 2020 ward table on `ward_id` (every table here is 2020). Every join is validated one-to-one, and a missing population or municipality stops the run. |
| Ward vintages joined by code | None | Every table here is on the 2020 wards. |
| A census figure among the features | None | As in the first row. |
| Negative-growth flag or anything from the 2022 target as a feature | None | Dropped at R1 (M8). Nothing derived from population is on the allow-list. |
| A crosswalk tuned after its test | Not used | The crosswalk feeds no model (M9). |
| Earth Engine reductions at the wrong scale | Checked earlier | T1.3, T1.9 (F17) and T2.1a (F19). Not rechecked in T3.0. |

**Shuffled-target check** (review item A7). Ward populations were shuffled across wards in
SHA-256 order with seed 2022, density recomputed from the true areas, and the model and B0b
run on the same folds. Mark, fixed before the run: the model may not be more than 2 points of
median error below B0b.

| Scheme | Model on shuffled target | B0b on shuffled target | Result |
|---|---|---|---|
| Pilot scheme | 55.5% | 46.5% | pass |
| Random 5-fold | 54.9% | 46.1% | pass |

A test plants the shuffled population in a feature column and checks that the same function
then fails, so the check can fail. Passing is necessary, not proof: the check catches a target that
reaches the model, not every form of leakage.

**How the first real fit happened.** The first real pilot fit was not started on purpose. An
older test (`test_train_refuses_a_model_that_does_not_exist_yet`) called `wardpop train --model
gbm` to mean "a model that does not exist". Once gbm existed, that test ran the real pilot model
during the full test run on 17 November 2026 and wrote the pilot-scheme table. The code it ran
was the code committed in this PR, with the settings unchanged. Those numbers are the ones
reported, and no fit was repeated. The test now uses a model name that will never exist.

After review, `train --model gbm` exits non-zero when the shuffled check fails, the baseline meta
records a hash of `baselines.py` that the model run compares (so the stored baselines must be
rerun once before the next model run), and predictions are written only after tracking. None of
this changes a prediction or a setting; no fit was repeated.

MLflow runs: `212c39d85d9b4471b81d013338f996d1` (pilot scheme) and
`b62298b6c62247f7b049dc96a5ead1c5` (random 5-fold), LightGBM 4.7.0.

## Pilot intervals (T4.0, 18 November 2026)

Grouped split-conformal in log space, decision M12, with the rules in decision M22. Code:
`models/conformal.py`, run by `uv run wardpop train --model intervals`.

**Order of events.** The rules, the 90% level and the 88 to 92% target were written into
`conformal.py` and decision M22 and merged in PR #24 before any run on real figures. The
first real run must not start before that merge. The session that
wrote them ran in a cloud container with no data at all (`data/` held only the manifest), so
every debugging run was on synthetic wards. The first real run happens on the laptop after the
merge and is recorded as it comes out, whatever the coverage.

**What the run checks before it computes a width.**

- The stored T3.0 estimates (`gbm_pilot_wc.parquet`) must come from the same folds, features
  and population files (hashes in their meta file), and the code must reproduce every one of
  them, to a relative difference of 1e-9, with `config.PILOT_LGBM_PARAMS` unchanged. Otherwise
  it stops and writes nothing.
- 30 inner models (6 covered districts times 5 predicted districts), each trained on 4
  districts. The calibration file `intervals_pilot_wc_calibration.parquet` keeps every score
  with the ward's own fold and the fold it calibrates, so a reviewer can recompute each width.

**Tests where the true coverage is known** (`tests/models/test_conformal.py`, synthetic only):

- With exchangeable scores, coverage is exactly k / (n + 1). A 20,000-draw simulation
  matches it for n = 19 (0.90) and n = 24 (0.92; the rule without the + 1 would give 0.88).
- With a model that predicts the true median, scores are the noise itself, so each width's
  true coverage is known in closed form. All six synthetic districts land between 88.9% and
  91.4%, and each width is within 12% of the ideal 1.645 standard deviations.
- With the real pilot model on six alike synthetic districts, measured coverage is 92.1%,
  slightly wide, as expected from inner models trained on four districts instead of five.
- Positive control: one synthetic district given three times the people its buildings
  suggest drops to 20% coverage, with all 72 of its misses above the interval, and the other
  five get wider intervals because its large scores enter their calibration.

Each test was checked against a deliberate fault: dropping the + 1 from the rank rule,
training inner models on the covered district, a level of 80%, and an exclusive boundary at
either end each make at least one of them fail. The PR's reviewer agent repeated these and
found the lower boundary untested at first; that test was added before the merge.

The meta file also records the SHA-256 of the T3.0 estimates file and of `conformal.py`, so
a later stage can tell when the intervals are older than the estimates they surround.

## National model and its search (T3.2 code, 25 November 2026)

Code: `models/tuning.py`, run by `uv run wardpop train --model national --scheme <scheme>` for
`district_5fold`, `province_lopo` and `random_5fold`. Rules: decision M24. Values: `config.py`.

**Order of events.** The search space, its draw, the selection rule and the handling of rounds
were written into `config.py` and decision M24 in the code-only PR on 25 November 2026. On
that date no national feature table existed (national extraction starts on 1 December, O1), so
no national baseline or model had been scored. Every run in that PR used synthetic wards. The
first real run starts only after the PR is merged, and its result is recorded as it comes out.

**The 30 settings and the rules.** One SHA-256 covers the 30 settings, the parameters they
share, the inner fold column, the selection metric and the tie-break rule:
`d12ba45a556370f676408ba9e434848d67dcd52b5321df19356f527ccf19c086`. `run_national` stops if
`config.py` no longer gives this hash, or if it names a selection metric or tie-break rule other
than the ones the code implements. The tests pin the hash twice (in `config.py` and in
`tests/models/test_tuning.py`), so editing both the space and one pin still fails. The meta
file and the MLflow run of every national run record the hash.

The first pin, `ff99db93...67bb`, covered only the settings and the shared parameters. At the
review of PR #55 on 25 November 2026 the inner fold column, the metric and the tie-break rule
were added to the hashed document and the hash was re-pinned. That happened before any
national run: no national feature table existed. No setting and no rule changed.

**How the search is kept away from the held-out wards.**

- Outer folds come from `folds.parquet`. Inner folds are its `district_5fold` column restricted
  to the outer training wards: whole districts, never re-split. With a district fold held out,
  the other four are the inner folds; with a province or a random fold held out, all five are,
  minus the held-out wards.
- For outer fold k, each inner model trains on all inner folds but one and predicts the one
  left out. A setting's score uses only those predictions. The winner is refitted on every
  outer training ward and predicts the held-out wards of k once.
- A guard checks every split while it runs: no held-out ward, and in the district and province
  schemes no held-out district, in any training or scoring set; and an inner training set never
  shares a district with the wards it is scored on.
- Ratios, scalers, thresholds: there are none. LightGBM's bin edges are computed in each fit
  from that fit's training rows, because its `Dataset` is built from them alone. No imputation:
  LightGBM handles empty values per split.
- Early stopping: none. Rounds are a searched value, chosen by the inner score like the rest.
- Features: every booster's own feature list must equal `MODEL_FEATURES`, or the run stops with
  an error and writes nothing. When it passes, the list the boosters used is written to the
  meta file and the MLflow run (review item A1).

**Tests** (`tests/models/test_tuning.py`, synthetic only):

- `test_the_search_never_sees_the_held_out_districts`, for all three schemes. A stand-in model
  logs the wards of every training set it receives and of every set it predicts. A spy logs the
  wards behind every selection score, and the true held-out wards of each outer fold. An audit
  then checks the log: no fit, prediction or score made for outer fold k touches a district of
  k (in the random scheme, a ward of k); every inner model predicts only districts it did not
  train on; each score covers every outer training ward once; the refit trains on all of them
  with the winning setting and predicts exactly the held-out wards. The test also counts the
  logged events, so an empty log cannot pass.
- `test_the_audit_catches_a_planted_leak`. With the guard switched off, each of three faults
  makes the audit report a violation: an outer split that keeps the held-out wards, plain
  cross-validation that picks settings on the held-out fold, and inner folds read from the
  random column instead of the district column.
- `test_the_guard_stops_a_leaky_split`. With the guard on, the first and third faults stop the
  run. (The second replaces the search itself, so only the watching test can see it.)
- With the real LightGBM: changing the population and every feature of one district fold leaves
  that outer fold's search scores and winner the same to the last bit, while the scores of a
  fold that trains on it change (`test_a_held_out_folds_rows_never_move_its_search` and its
  positive control). Multiplying a fold's population by 100 leaves its predictions unchanged.
- The shuffled-target check runs the whole nested procedure, search included. It passes on
  synthetic wards and fails when the shuffled target is planted in a feature.

**A one-off manual check against the source.** On 25 November 2026 the builder edited
`tuning.py` four ways with a throwaway script that is not in the repo and does not rerun, ran
the leakage tests against each edit and restored the file: an outer split that keeps the
held-out wards, inner scores taken on the held-out fold, inner folds read from the random
column (all three with the guard off), and a refit on every ward. Each edit made at least three
tests fail: the watching test, in all three schemes, every time, and the real-model tests for
the first, second and fourth. For the second, the run stopped first on the check that every
outer training ward is scored exactly once.

The committed tests that cover the same faults are `test_the_audit_catches_a_planted_leak` and
`test_the_guard_stops_a_leaky_split` for the first three (planted by replacing functions in the
test, not by editing the source), and `test_a_held_out_population_never_reaches_its_predictions`
for the refit: a refit on held-out wards would change the held-out predictions it compares.

**Cost of the real run.** Measured on synthetic data only: 4,468 synthetic wards in 52
synthetic districts with noise features, on this laptop (8 logical CPUs, LightGBM on 4
threads). The district scheme took 605 fits (5 outer folds, each 30 settings times 4 inner
folds plus 1 refit) in 408 seconds, 0.67 seconds a fit. One province fold took 150 inner fits
in 106 seconds on 3,952 training wards. Peak memory was 273 MB. The shuffled-target check
repeats every fit, so the three schemes need 1,210 (district), 2,718 (province) and 1,510
(random) fits: 5,438 in all, about an hour. Real features may grow trees differently, so the
real time can differ.

**Without the Western Cape (M15).** The Western Cape wards were seen in the pilot before this
search was written. Each national results section therefore has a second table: the same
out-of-fold predictions, scored on the 4,062 wards outside the Western Cape, for the model and
every baseline. Nothing is retrained for it. A large gap between the two tables is a note for
R2, with the numbers (review item A9).

**Checklist for the national model (real run, 7 December 2026).** Each line of `method.md`
section 10, checked on the three national runs. Runs: district-grouped 5-fold (605 model fits,
584 s, MLflow `c04e40c55fa7433f9abfb34a1ff4a42c`), leave one province out (1,359 fits, 1,306 s,
`059ce9b85e36418690b9d0429276d25a`) and random 5-fold (755 fits, 694 s,
`b17d3e803e8040b6b4e9874f69b77cef`), LightGBM 4.7.0. All three record features SHA-256
`9a559274...f164dd`, folds file `6c4a08d8...4c5a`, population `a2c46a9a...a463` and the fixed
search space `d12ba45a556370f6`.

| Item | National status | Evidence |
|---|---|---|
| Any feature with census or population-product information | None | Each meta file's `features_used` equals `MODEL_FEATURES` (44 columns), checked after the run. WorldPop sums (and GHS-POP sums when they exist) are in `data/interim/ee/comparison/`, which the features stage never reads. |
| A statistic computed on all rows before splitting | None | Every fit, inner and outer, is inside the fold loops. No scaler or imputation. |
| One district on both sides of a split | None on the district and province folds. Random 5-fold mixes districts by design and is reference only; no published estimate comes from it. | Folds come from `folds.parquet`; every stored fold equals its fold there, checked after the run for all 4,468 wards in each scheme. Inner folds use the stored district column (M24). |
| Settings or feature choices tuned on test-fold scores | None | The search space is the fixed one (hash above, M24, written 25 Nov before any national score). Settings were chosen per outer fold by the inner folds only; the meta files list each choice. No setting or feature changed after these scores were seen. |
| Calibration data from the covered district | None (checked on the real run, 9 Dec 2026) | The T4.1 code (decision M28) gives each outer fold its adjustment from an inner leave-one-fold-out over the scheme's other folds; every inner quantile model trains on neither the covered fold nor the scored ward's fold, and the run refuses a district on both sides of a split. Tests: `test_no_score_comes_from_a_model_that_saw_the_covered_fold_or_the_ward` (a stand-in records every training set, on both schemes), `test_a_folds_own_population_never_moves_its_adjustment` (real LightGBM; multiplying a fold's population by 100 leaves its adjustment unchanged), `test_no_outer_band_comes_from_a_model_that_saw_the_held_out_fold` (a stand-in records the training set behind every band; it fails if `outer_bands` loses both its fold filter and its split check), and the calibration file's schema refuses a ward that calibrates its own fold. Real run, 9 Dec 2026, from merged code (#83): the run reproduced the stored national estimates (largest relative difference 0.0) before any interval was fitted, every fold reports its calibration count as all wards outside it (3,525 to 3,616 on district folds, 3,567 to 4,236 by province), the folds file hash is unchanged, and no stage stopped. The T4.3 municipal widths (decision M29) follow the same rule with point models: `test_no_inner_model_saw_the_covered_fold_or_the_fold_it_predicts` (a spy records every training set and its columns, on both schemes), `test_a_folds_own_population_never_moves_its_width` (real LightGBM) and `test_the_outer_estimates_never_move_a_width` (the whole run twice, the stored out-of-fold estimates times 10 on the second). The constrained variant uses census municipal totals after the models have run, and `test_no_training_or_feature_module_imports_the_constrained_variant` keeps them out of every model, feature and fold module. Real run, 9 Dec 2026, from merged code (#85, #86): 213 municipalities on both schemes, the folds file hash and the G5 interval coverage tables unchanged, the constrained figures add up to the rounded census total in all 213 municipalities, and no stage stopped. |
| Published estimates in-sample | None | One out-of-fold prediction per ward per scheme, 4,468 rows each, all above 0. |
| Wrong ID or boundary year in a join | None | All tables are on the 2020 wards and join on `ward_id` and `boundary_year`, validated one-to-one. |
| Ward vintages joined by code | None | Every table here is on the 2020 wards. |
| A census figure among the features | None | As in the first row. |
| Negative-growth flag or anything from the 2022 target as a feature | None | Dropped at R1 (M8). |
| A crosswalk tuned after its test | Not used | The crosswalk feeds no model (M9). |
| Earth Engine reductions at the wrong scale | Checked earlier | T1.3, T1.9, T2.1a (F17, F19, F20). |

**Shuffled-target check, national.** The same check as the pilot (seed 2022, mark fixed before
the run: the model may not be more than 2 points of median error below B0b).

| Scheme | Model on shuffled target | B0b on shuffled target | Result |
|---|---|---|---|
| District-grouped 5-fold | 35.9% | 34.2% | pass |
| Leave one province out | 35.4% | 34.1% | pass |
| Random 5-fold | 35.5% | 34.0% | pass |

**Without the Western Cape.** The model's median error moves from 18.0% (all wards) to 17.5%
(outside the Western Cape) on district folds, 20.9% to 20.5% on province folds and 15.3% to
15.0% on random folds. The gap is small (0.3 to 0.5 points). Tables in `docs/results.md`.

**B3 in the national tables.** B3 runs on WorldPop alone (decision C12, marker P17), because the GHS-POP
province run failed a check (a ward summing to -3,811.9 people). Its rows are the raw WorldPop ward sums, a
comparison product that nothing is fitted for and that the features stage never reads. Every national table
labels it "B3 (WorldPop only)".

**Rerun on 8 December 2026.** The three national runs were rerun after the pilot and national files were
split (G1). The stored meta files point to these MLflow runs: district-grouped 5-fold
`b5300c5ae11c4a01b79679ca3011e73a`, leave one province out `ca10af85073f4144899bcd1adff7c855`, random
5-fold `fd59a7c77d584474a50111f478ec86b8`. Their metrics and chosen settings equal those of the 7 December
runs listed above (review item A5).

## Changes after results existed

The first results table (pilot baselines, task T2.3) was written on 16 November 2026, after the
folds and the pilot settings were merged (PR #19). From here, any change to the features, the
search space, the pilot settings or the folds is listed below with its reason. Checked on 25
November 2026 with `git log --since="2026-11-16 17:00"` over the feature registry, the
features stage, the Earth Engine feature groups, the folds code and the model code.

| Date | What changed | Why, and what decided it |
|---|---|---|
| 9 Dec | The national municipal interval method and the constrained variant, new (T4.3, decision M29): inner point models with the pilot settings, M23's score and rank rule per outer fold, largest-remainder rounding to the census total, publication rule, method hash `e531ddf3...88089` (code from inner predictions to counts included, after the review of PR #85 and its follow-up). | Needed for municipal intervals and `estimate_constrained` (M16). No feature, search space, fold or point-model setting changed. The inner models use the pilot settings of M13 (values in M19), not the T3.2 winners, so no national score chose them. The census municipal totals enter only after the models, to score municipalities and to scale the constrained column. No national municipal interval existed when it was written. |
| 8 Dec | The national interval method, new (T4.1, decision M28): quantile levels, LightGBM settings, score, rank rule (with the source of `conformal_rank`), grouping, interval rule and publication rule (M25's stop), method hash `a67f559a...500e`. | Needed for the national intervals (M11). Written after the pilot intervals and the national point results existed, which is why it is listed. No feature, search space, fold or point-model setting changed. The quantile models use the pilot settings of M13 (values in M19, from M10 and row counts) with the quantile objective, not the T3.2 winners, so no national score chose them. No national interval or coverage figure existed when it was written. |
| 8 Dec | Commits e51f5cd, a274434 and 138c579. | No feature, search space or fold change. e51f5cd: `wardpop all` runs the national stages (pipeline and a refusal message in the features stage). a274434: national baselines get files and results sections of their own (file paths and which table a run writes to). 138c579: a pilot scheme refuses the national features table (a run-scope guard). The features SHA-256 is the same before and after. |
| 7 Dec | The features stage can build one table for all 4,468 wards (T2.1c, PR #66). | Needed for the national runs. It stacks each province's own table, so no feature definition changed; the Western Cape rows of the national table equal the pilot table exactly (checked against a copy of the pilot file). No national score existed when it was written. |
| 26 Nov | Settlement-type rules, new (T3.5, decision M25): seven types from five building columns, rules hash `a6319ac4...9a37`. | Needed for the per-type error tables (method.md section 8). Written after the pilot results existed, which is why it is listed. The values come from F10's fixed marks and prior reasoning (M25). No population, error, pilot score or real feature distribution was looked at, and no per-type table had been made. No model or baseline uses the types yet. The B1 per-settlement-type baseline (`method.md` section 5) will, when built: as fixed labels from building features, with one people-per-building ratio per type fitted on training folds only. |
| 25 Nov | The national search space, new (T3.2, decision M24): 30 settings, inner folds, selection rule, rounds. | Needed for the national model (M4, M10). Written after the pilot results existed, which is why it is listed. Its values come from M1, M10, M19 and row counts. No pilot score was used, the pilot setting is not a candidate, and nothing national had been scored. |
| 23 Nov | Growth reads the 2016 buildings at 16 m for the eight provinces outside the Western Cape (commits aacb832, b0571f6, 808efd7; decisions F9, F19, F20). `count_2016`, `volume_2016_m3` and the four growth columns built from them keep their definitions; only the read scale changes outside the Western Cape, which stays at 8 m. | Earth Engine cost. Decided by the T2.1a scale check against stored 8 m values (median difference 0.026% for count and 0.020% for volume, marks fixed at R1), not by any model score. |

Not changed since the first results table: the allow-list `MODEL_FEATURES` (last changed in
abf2bd3, 16 November 15:32), the feature definitions (the features stage itself changed on 7 December, listed above), the folds code (last changed in b12aafb, 16 November 17:08) and the pilot settings
(15890a3, pinned by `test_the_pilot_settings_are_unchanged`). Two later changes are not
features: the T1.5 comparison products (D11) feed baseline B3 only and the features stage never
reads them, and c6665d4 changed the land cover quota projection, not what is extracted.
