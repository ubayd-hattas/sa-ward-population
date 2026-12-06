# Results

Independent model estimates of 2022 ward population, compared with Stats SA's ward-level
estimates (Ward Level Small Area Population Estimates 2022, 2020 wards). Every row is computed
from out-of-fold predictions on the folds in `data/processed/folds.parquet` (hashes in
`docs/notes/leakage-check.md`). Metric definitions are in `method.md` section 4 and
`src/wardpop/validation/metrics.py`. The tables between the comment markers are written by
`uv run wardpop train`; do not edit them by hand.

## Pilot

Pilot: Western Cape only, 406 wards in 6 districts. These figures show the pipeline works. They
are not the project's accuracy and will change when the other provinces are added.

### Pilot model beside the baselines, pilot scheme

`uv run wardpop train --model gbm --scheme pilot_wc`. Buildings-only LightGBM with the fixed
pilot settings (decision M13), out-of-fold for every ward, same folds and data hashes as the
baseline rows (checked by the run).

<!-- model:pilot_wc:start -->
| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 406 | 32.0% | 0.611 | -0.135 | 16.5% | 40.1% | 70.4% | 25 | 14.4% |
| B0 | 406 | 99.2% | 4.082 | -2.701 | 2.2% | 5.2% | 8.9% | 25 | 98.9% |
| B0b | 406 | 57.6% | 0.936 | -0.194 | 9.9% | 24.6% | 45.3% | 25 | 23.2% |
| B1 | 406 | 39.5% | 0.563 | +0.027 | 15.3% | 32.5% | 64.3% | 25 | 31.0% |
| B2_volume | 406 | 72.2% | 1.036 | -0.171 | 7.6% | 17.0% | 37.4% | 25 | 53.7% |
| B2_volume_built | 406 | 72.8% | 1.049 | -0.181 | 6.7% | 17.0% | 35.5% | 25 | 46.9% |

Shuffled-target check passes: on shuffled ward populations the model's median error is 55.5% against 46.5% for B0b on the same folds (mark: the model may not be more than 2 points lower).
<!-- model:pilot_wc:end -->

### Pilot model beside the baselines, random 5-fold (reference only)

`uv run wardpop train --model gbm --scheme random_5fold`.

<!-- model:random_5fold:start -->
| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 406 | 22.7% | 0.424 | +0.032 | 22.4% | 54.2% | 82.5% | 25 | 12.5% |
| B0 | 406 | 98.6% | 3.736 | -2.477 | 1.7% | 5.4% | 9.1% | 25 | 97.1% |
| B0b | 406 | 46.5% | 0.835 | -0.212 | 13.5% | 31.5% | 53.4% | 25 | 20.5% |
| B1 | 406 | 39.8% | 0.548 | +0.062 | 11.3% | 31.0% | 66.0% | 25 | 27.9% |
| B2_volume | 406 | 48.6% | 0.742 | +0.002 | 8.9% | 24.9% | 50.7% | 25 | 46.7% |
| B2_volume_built | 406 | 49.1% | 0.743 | +0.002 | 9.4% | 24.4% | 51.2% | 25 | 40.2% |

Shuffled-target check passes: on shuffled ward populations the model's median error is 54.9% against 46.1% for B0b on the same folds (mark: the model may not be more than 2 points lower).
<!-- model:random_5fold:end -->

### Pilot intervals (90%), pilot scheme

`uv run wardpop train --model intervals`. Each ward's 90% interval runs from its model
estimate divided by a factor to the estimate multiplied by the same factor. Each district gets
one factor, set only from the other five districts: each of those five is predicted by a model
trained on the remaining four, and the factor is exp of the log error that about 90% of those
wards stay within (split-conformal rank rule, decision M22). No model behind a district's
factor was trained on that district, and the estimate inside the interval is the out-of-fold
LightGBM estimate above. The rules (decision M22) were fixed on 18 November 2026, before the
first run on real figures. The coverage target, 88 to 92%, is decision M11 from 15 November.

<!-- intervals:pilot_wc:start -->
| District | Fold | Wards | Calibration wards | Interval, times the estimate | Coverage of the 90% interval | Below the interval | Above the interval | Median width, % of the estimate |
|---|---|---|---|---|---|---|---|---|
| CPT | 0 | 116 | 290 | 0.52 to 1.92 | 46.6% | 0 | 62 | 140% |
| DC1 | 1 | 47 | 359 | 0.33 to 3.02 | 95.7% | 2 | 0 | 269% |
| DC2 | 2 | 101 | 305 | 0.32 to 3.13 | 99.0% | 1 | 0 | 281% |
| DC3 | 3 | 40 | 366 | 0.32 to 3.10 | 100.0% | 0 | 0 | 278% |
| DC4 | 4 | 87 | 319 | 0.28 to 3.54 | 100.0% | 0 | 0 | 326% |
| DC5 | 5 | 15 | 391 | 0.36 to 2.74 | 60.0% | 6 | 0 | 238% |
| All |  | 406 |  |  | 82.5% | 9 | 62 | 278% |

Coverage of the 90% interval over all 406 wards is 82.5%, outside the 88 to 92% target (decision M11). It was measured in held-out districts: each district's width comes only from the other five, through models that never saw it. Per-district coverage has no mark of its own (decision M22).

With 6 districts these coverage figures are rough. Any two districts share 4 of their 5 calibration districts, and in the smallest district (15 wards) one ward moves coverage by 6.7 points.

The interval covers model error only. It does not cover uncertainty in Stats SA's ward figures or in the census itself.
<!-- intervals:pilot_wc:end -->

### Pilot municipal intervals (90%), summary only

`uv run wardpop train --model municipal`. Each municipality's model estimate is the sum of its
out-of-fold ward estimates. Its 90% interval runs from that sum divided by a factor to the sum
multiplied by the same factor, one factor per held-out district. The factor comes from the
municipalities outside the district, scored on the stored predictions of models that never saw
the district (the ward interval run above), with the same rank rule. The rule (decision M23)
was fixed on 23 November 2026, before the first run, when the median municipal error of 14.4%
was already known. It has no coverage target, so it is kept whatever coverage comes out. Only
overall counts for the whole province are shown: no district or municipality outcome, and no
municipal estimate, interval or difference, is published (decision W11).

<!-- municipal:pilot_wc:start -->
| Municipalities | Stats SA total inside the 90% interval | Below the interval | Above the interval | Median width, % of the estimate | Median municipal error |
|---|---|---|---|---|---|
| 25 | 22 | 3 | 0 | 469% | 14.4% |

Stats SA's municipal total falls inside the 90% interval for 22 of 25 municipalities (88.0%). This was measured in held-out districts, not guaranteed, and has no target (decision M23).

Results are given for the whole province only. No district or municipality is listed (decision W11). With 25 municipalities, one municipality moves coverage by about 4 points.

The interval covers model error only. It does not cover uncertainty in Stats SA's figures or in the census itself. A difference between a model estimate and a Stats SA total shows that two methods disagree. It does not show which is closer.
<!-- municipal:pilot_wc:end -->

What the municipal summary shows (23 November 2026, first and only run on real figures):

- The intervals are wider than the ward intervals above (median 469% of the estimate against
  278%), although the median municipal error (14.4%) is far below the median ward error
  (32.0%). With 18 to 24 calibration municipalities the rank rule picks the largest or second
  largest score, and a few municipalities score above 1 on the log scale when predicted by the
  inner models, which train on four districts. The width reflects those few, not the typical
  municipality.
- The three totals outside their interval are all below it, so the model estimates there run
  high. Which municipalities or districts they are is not published (decision W11).
- The run first rebuilt every stored ward width from the calibration file, and its median
  municipal error matches the model table above to within 1e-9.

### What the pilot model table shows (17 November 2026)

- On the pilot scheme the model's median error is 32.0%, against 39.5% for B1, the best
  baseline at ward level: 7.5 points lower. At municipal level it is 14.4%, against 23.2% for
  B0b, the best baseline there: 8.8 points lower (decision M20).
- On RMSE of log density B1 is lower: 0.563 against the model's 0.611. The model's typical
  ward is closer, but it has more large misses on the log scale. That is reported, not
  explained away.
- The model runs low overall: mean signed log error -0.135 on the pilot scheme, against +0.032
  on random folds.
- Random folds give 22.7% against 32.0% on the pilot scheme. Holding out a whole district costs
  the model 9.3 points, B0b 11.1 and the two B2 rows about 24, while B1 barely moves (39.8%
  against 39.5%). Neighbouring wards in the training folds make a random score look better
  than the method does on a district it has not seen (method.md section 4).
- The shuffled-target check passes on both schemes: with populations shuffled across wards the
  model does worse than B0b. That rules out the target reaching the model; it does not prove
  there is no other leak (see `docs/notes/leakage-check.md`).
- These are pilot figures from 6 districts (decision W4). The model's pilot intervals and their
  coverage are in the interval section above.

### Baselines, pilot scheme (leave one Western Cape district out)

`uv run wardpop train --model baselines --scheme pilot_wc`

<!-- baselines:pilot_wc:start -->
| Baseline | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 406 | 99.2% | 4.082 | -2.701 | 2.2% | 5.2% | 8.9% | 25 | 98.9% |
| B0b | 406 | 57.6% | 0.936 | -0.194 | 9.9% | 24.6% | 45.3% | 25 | 23.2% |
| B1 | 406 | 39.5% | 0.563 | +0.027 | 15.3% | 32.5% | 64.3% | 25 | 31.0% |
| B2_volume | 406 | 72.2% | 1.036 | -0.171 | 7.6% | 17.0% | 37.4% | 25 | 53.7% |
| B2_volume_built | 406 | 72.8% | 1.049 | -0.181 | 6.7% | 17.0% | 35.5% | 25 | 46.9% |
<!-- baselines:pilot_wc:end -->

### Baselines, random 5-fold (Western Cape wards only, reference only)

`uv run wardpop train --model baselines --scheme random_5fold`. The random folds are assigned
over all 4,468 wards; only the 406 Western Cape wards have features, so each fold here holds
about 81 of them.

<!-- baselines:random_5fold:start -->
| Baseline | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 406 | 98.6% | 3.736 | -2.477 | 1.7% | 5.4% | 9.1% | 25 | 97.1% |
| B0b | 406 | 46.5% | 0.835 | -0.212 | 13.5% | 31.5% | 53.4% | 25 | 20.5% |
| B1 | 406 | 39.8% | 0.548 | +0.062 | 11.3% | 31.0% | 66.0% | 25 | 27.9% |
| B2_volume | 406 | 48.6% | 0.742 | +0.002 | 8.9% | 24.9% | 50.7% | 25 | 46.7% |
| B2_volume_built | 406 | 49.1% | 0.743 | +0.002 | 9.4% | 24.4% | 51.2% | 25 | 40.2% |
<!-- baselines:random_5fold:end -->

### What the pilot baseline tables show (16 November 2026)

- The best baseline depends on the level. At ward level B1 (one people-per-building ratio)
  has the lowest median error on the pilot scheme, 39.5%, against 57.6% for B0b. At municipal
  level B0b is lowest, 23.2% against 31.0% for B1 (random folds: 20.5% against 27.9%). The
  model is compared with the best baseline for each metric (decision M7b): B1 for ward-level
  error, B0b for municipal error. B0b stays the floor (decision M7).
- Both B2 rows do worse than B0b on the pilot scheme (72.2% and 72.8%) but close to it on
  random folds (48.6% and 49.1%). A line fitted on log volume carries over poorly to a held-out
  district. `docs/notes/pilot-eda.md` flagged why the Cape Town fold is hard: its wards hold
  about four times the people of wards elsewhere in the province.
- Random folds give lower errors than the pilot scheme for B0b and both B2 rows, as expected
  when neighbours share a fold (method.md section 4). B1 is about the same under both.
- B0 is far below every other row (median error 99.2%, mean signed log error -2.70): one
  density for a province of large empty wards and small dense ones predicts almost nothing in
  towns. It stays as the weak floor the method lists.
- Six districts are too few for any of these numbers to be read as accuracy (decision W4).

### How to read the baseline tables

- **B0**: training-fold mean density (total people over total area) times ward area.
- **B0b**: every ward gets the training-fold median ward population (decision M7).
- **B1**: building count times training-fold people per building (one ratio). The
  per-settlement-type variant in `method.md` section 5 is not built yet; the settlement types
  it needs now exist (T3.5, decision M25).
- **B2**: least squares of log population on log(volume + 1 m³), once with unmasked volume
  (`B2_volume`) and once with volume over built pixels (`B2_volume_built`), decision F15.
- Error percentages compare the out-of-fold prediction with Stats SA's ward figure. A
  difference shows the two disagree; it does not show which is closer.
- Municipal error sums each municipality's out-of-fold ward predictions and compares the sum
  with the summed Stats SA ward figures, which equal the Census 2022 municipal totals.
- No R² is reported (decision M7b).

## National

Not run yet. The sections below are filled by `uv run wardpop train --model national --scheme
<scheme>` (task T3.2, decision M24).

The national baseline tables (B0 to B3) are filled by `uv run wardpop train --model b3 --scheme
<scheme>`, after `--model baselines` for the same scheme (task T2.3n).

### National baselines, district-grouped 5-fold

<!-- national_baselines:district_5fold:start -->
<!-- national_baselines:district_5fold:end -->

### National baselines, leave one province out

<!-- national_baselines:province_lopo:start -->
<!-- national_baselines:province_lopo:end -->

### National baselines, random 5-fold (reference only)

<!-- national_baselines:random_5fold:start -->
<!-- national_baselines:random_5fold:end -->

### National model beside the baselines, district-grouped 5-fold

<!-- national:district_5fold:start -->
<!-- national:district_5fold:end -->

### National model beside the baselines, leave one province out

<!-- national:province_lopo:start -->
<!-- national:province_lopo:end -->

### National model beside the baselines, random 5-fold (reference only)

<!-- national:random_5fold:start -->
<!-- national:random_5fold:end -->

### Error analysis, district-grouped 5-fold

Not run yet. Filled by `uv run wardpop evaluate` (task T3.5, decision M25): the model's ward
metrics per settlement type and per province, the median municipal error per province, and
Moran's I on the log errors. Settlement types come from fixed rules on building features only,
written down on 26 November 2026 before any per-type table existed. Coverage per type waits for
the national intervals (T4.1).

<!-- errors:district_5fold:start -->
<!-- errors:district_5fold:end -->

### Ablations, district-grouped 5-fold

Not run yet. Filled by `uv run wardpop evaluate --step ablation` (task T3.3, decision M26):
the error of the national model retrained without each feature group, and with intensive
features only (no ward area, no ward totals, decision F8), against the full model on the same
wards. Each row reruns the whole nested search on the features it keeps.

<!-- ablation:district_5fold:start -->
<!-- ablation:district_5fold:end -->

### Feature contributions, district-grouped 5-fold

Not run yet. Filled by `uv run wardpop evaluate --step contributions` (task T3.3): tree SHAP
values of the national model, each ward explained by the fold model that did not train on its
district. Mean absolute contribution per group, pooled and per fold, and the ten largest
features. The two figures are drawn from the written figure data in a later step; T3.3 is not
done without them.

<!-- contributions:district_5fold:start -->
<!-- contributions:district_5fold:end -->
