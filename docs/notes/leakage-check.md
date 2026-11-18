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

## Changes after results existed

The first results table (pilot baselines, task T2.3) was written on 16 November 2026, after the
folds and the pilot settings were merged (PR #19). From here, any change to the features, the
search space, the pilot settings or the folds is listed below with its reason.

None yet.
