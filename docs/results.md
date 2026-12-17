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

`uv run wardpop train --model baselines --scheme random_5fold`, run on the Western Cape
features table. The random folds are assigned over all 4,468 wards; only the 406 Western Cape
wards had features, so each fold here holds about 81 of them. On the national table the same
command is a national run and writes the national section below.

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

The national model tables below were filled on 7 December 2026 by `uv run wardpop train
--model national --scheme <scheme>` (task T3.2, decision M24), on all 4,468 wards. These are
model estimates scored against Stats SA's ward figures (Ward Level Small Area
Population Estimates 2022) on held-out folds; every figure is a
fold-level error, not an interval for one ward. The model tables already show B0 to B2 on the
same folds.

### Limits of the comparison figures (decision M17)

For 4,349 wards the Stats SA figures are PES-adjusted Census 2022 figures. For 119 wards they
are raked from the Census 2011 distribution, and 287 wards had an unresolved collection
status. Stats SA does not publish which wards are the 119 or the 287, so they cannot be
identified here and no flag for them is built. Every agreement figure on this page measures
agreement with that product, and it includes the 119 raked wards. Where a model estimate and
a comparison figure differ, the two methods disagree; it does not show which is closer.

The national baseline tables are written by `uv run wardpop train --model baselines --scheme
<scheme>` on the national features table (B0 to B2), and `uv run wardpop train --model b3
--scheme <scheme>` rewrites them with B3 added (task T2.3n). B3 is both comparison
products (D8). GHS-POP passed its one-district pilot and then failed a check on the full
Western Cape run, so under C12 the tables below show B3 on WorldPop alone, labelled so (P17). A national run never writes the
pilot tables above (decision P16).

### National baselines, district-grouped 5-fold

<!-- national_baselines:district_5fold:start -->
| Baseline | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 4468 | 94.9% | 3.022 | -1.871 | 3.4% | 7.8% | 16.9% | 213 | 78.7% |
| B0b | 4468 | 35.8% | 0.691 | -0.082 | 16.3% | 36.8% | 64.2% | 213 | 25.5% |
| B1 | 4468 | 31.8% | 0.512 | +0.070 | 17.0% | 40.5% | 72.3% | 213 | 22.0% |
| B2_volume | 4468 | 30.5% | 0.611 | -0.007 | 18.3% | 42.7% | 69.8% | 213 | 24.3% |
| B2_volume_built | 4468 | 31.8% | 0.627 | -0.010 | 17.0% | 40.6% | 68.6% | 213 | 26.6% |
| B3_worldpop_2022 | 4468 | 33.7% | 0.653 | -0.089 | 17.6% | 40.0% | 64.2% | 213 | 0.1% |

B3 (WorldPop only). GHS-POP's ward sums are not available, so B3 here is WorldPop alone. B3 rows are a comparison product summed in each ward. We did not train it and nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It rests on census inputs. Like every row, it is compared with Stats SA's ward-level estimates. Agreement with a product built on census inputs is not evidence of accuracy, and a difference does not show which figure is closer.

B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative units spread to 100 m cells with a random forest. For South Africa, WorldPop's census sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal units, and marks the country as modelled with the 2022 figures only. Its national total comes from the same Census 2022 municipal figures that the ward figures sum to, so its municipal column is not an independent test. Its ward columns show how it spreads municipal totals across wards.
<!-- national_baselines:district_5fold:end -->

### National baselines, leave one province out

<!-- national_baselines:province_lopo:start -->
| Baseline | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 4468 | 94.9% | 3.055 | -1.914 | 3.0% | 7.4% | 16.3% | 213 | 78.3% |
| B0b | 4468 | 34.9% | 0.684 | -0.088 | 17.1% | 37.7% | 65.4% | 213 | 24.0% |
| B1 | 4468 | 32.1% | 0.511 | +0.071 | 16.7% | 40.5% | 72.0% | 213 | 23.0% |
| B2_volume | 4468 | 29.4% | 0.605 | -0.008 | 18.8% | 44.0% | 69.9% | 213 | 24.0% |
| B2_volume_built | 4468 | 31.2% | 0.621 | -0.012 | 16.5% | 41.0% | 69.1% | 213 | 26.3% |
| B3_worldpop_2022 | 4468 | 33.7% | 0.653 | -0.089 | 17.6% | 40.0% | 64.2% | 213 | 0.1% |

B3 (WorldPop only). GHS-POP's ward sums are not available, so B3 here is WorldPop alone. B3 rows are a comparison product summed in each ward. We did not train it and nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It rests on census inputs. Like every row, it is compared with Stats SA's ward-level estimates. Agreement with a product built on census inputs is not evidence of accuracy, and a difference does not show which figure is closer.

B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative units spread to 100 m cells with a random forest. For South Africa, WorldPop's census sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal units, and marks the country as modelled with the 2022 figures only. Its national total comes from the same Census 2022 municipal figures that the ward figures sum to, so its municipal column is not an independent test. Its ward columns show how it spreads municipal totals across wards.
<!-- national_baselines:province_lopo:end -->

### National baselines, random 5-fold (reference only)

<!-- national_baselines:random_5fold:start -->
| Baseline | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| B0 | 4468 | 94.7% | 2.998 | -1.879 | 3.1% | 8.0% | 16.7% | 213 | 78.0% |
| B0b | 4468 | 34.1% | 0.674 | -0.089 | 17.4% | 38.4% | 66.4% | 213 | 22.5% |
| B1 | 4468 | 31.5% | 0.504 | +0.071 | 17.4% | 41.2% | 73.5% | 213 | 21.9% |
| B2_volume | 4468 | 29.2% | 0.591 | +0.000 | 19.2% | 44.0% | 70.7% | 213 | 22.6% |
| B2_volume_built | 4468 | 30.5% | 0.604 | +0.000 | 17.4% | 42.1% | 69.8% | 213 | 24.9% |
| B3_worldpop_2022 | 4468 | 33.7% | 0.653 | -0.089 | 17.6% | 40.0% | 64.2% | 213 | 0.1% |

B3 (WorldPop only). GHS-POP's ward sums are not available, so B3 here is WorldPop alone. B3 rows are a comparison product summed in each ward. We did not train it and nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It rests on census inputs. Like every row, it is compared with Stats SA's ward-level estimates. Agreement with a product built on census inputs is not evidence of accuracy, and a difference does not show which figure is closer.

B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative units spread to 100 m cells with a random forest. For South Africa, WorldPop's census sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal units, and marks the country as modelled with the 2022 figures only. Its national total comes from the same Census 2022 municipal figures that the ward figures sum to, so its municipal column is not an independent test. Its ward columns show how it spreads municipal totals across wards.
<!-- national_baselines:random_5fold:end -->

### National model beside the baselines, district-grouped 5-fold

<!-- national:district_5fold:start -->
National model, district-grouped 5-fold (primary). Out-of-fold for all 4468 wards. Each fold's setting was chosen by a nested search over district-grouped inner folds that never held its wards (decision M24).

| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 4468 | 18.0% | 0.355 | +0.023 | 29.9% | 64.3% | 89.2% | 213 | 11.5% |
| B0 | 4468 | 94.9% | 3.022 | -1.871 | 3.4% | 7.8% | 16.9% | 213 | 78.7% |
| B0b | 4468 | 35.8% | 0.691 | -0.082 | 16.3% | 36.8% | 64.2% | 213 | 25.5% |
| B1 | 4468 | 31.8% | 0.512 | +0.070 | 17.0% | 40.5% | 72.3% | 213 | 22.0% |
| B2_volume | 4468 | 30.5% | 0.611 | -0.007 | 18.3% | 42.7% | 69.8% | 213 | 24.3% |
| B2_volume_built | 4468 | 31.8% | 0.627 | -0.010 | 17.0% | 40.6% | 68.6% | 213 | 26.6% |
| B3_worldpop_2022 | 4468 | 33.7% | 0.653 | -0.089 | 17.6% | 40.0% | 64.2% | 213 | 0.1% |

Without the Western Cape (4062 wards, decision M15): the same out-of-fold predictions, scored on the wards outside the pilot province.

| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 4062 | 17.5% | 0.355 | +0.033 | 30.5% | 65.2% | 89.5% | 188 | 11.5% |
| B0 | 4062 | 93.7% | 2.913 | -1.787 | 3.5% | 8.1% | 17.7% | 188 | 76.6% |
| B0b | 4062 | 35.3% | 0.670 | -0.062 | 16.5% | 37.2% | 65.1% | 188 | 27.6% |
| B1 | 4062 | 31.3% | 0.505 | +0.096 | 17.7% | 41.2% | 73.1% | 188 | 23.8% |
| B2_volume | 4062 | 28.8% | 0.591 | +0.003 | 19.3% | 44.9% | 71.7% | 188 | 23.2% |
| B2_volume_built | 4062 | 30.1% | 0.609 | -0.001 | 17.8% | 42.4% | 70.5% | 188 | 25.6% |
| B3_worldpop_2022 | 4062 | 31.0% | 0.626 | -0.082 | 18.6% | 42.0% | 67.2% | 188 | 0.1% |

B3 (WorldPop only). GHS-POP's ward sums are not available, so B3 here is WorldPop alone. B3 rows are a comparison product summed in each ward. We did not train it and nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It rests on census inputs. Like every row, it is compared with Stats SA's ward-level estimates. Agreement with a product built on census inputs is not evidence of accuracy, and a difference does not show which figure is closer.

B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative units spread to 100 m cells with a random forest. For South Africa, WorldPop's census sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal units, and marks the country as modelled with the 2022 figures only. Its national total comes from the same Census 2022 municipal figures that the ward figures sum to, so its municipal column is not an independent test. Its ward columns show how it spreads municipal totals across wards.

Shuffled-target check passes: on shuffled ward populations the model's median error is 35.9% against 34.2% for B0b on the same folds (mark: the model may not be more than 2 points lower).

Settings chosen by the inner folds: fold 0 setting 29, fold 1 setting 2, fold 2 setting 3, fold 3 setting 29, fold 4 setting 14. Search space SHA-256 `d12ba45a556370f6`, the fixed space.
<!-- national:district_5fold:end -->

### National model beside the baselines, leave one province out

<!-- national:province_lopo:start -->
National model, leave one province out. Out-of-fold for all 4468 wards. Each fold's setting was chosen by a nested search over district-grouped inner folds that never held its wards (decision M24).

| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 4468 | 20.9% | 0.400 | +0.027 | 25.4% | 58.3% | 87.4% | 213 | 15.5% |
| B0 | 4468 | 94.9% | 3.055 | -1.914 | 3.0% | 7.4% | 16.3% | 213 | 78.3% |
| B0b | 4468 | 34.9% | 0.684 | -0.088 | 17.1% | 37.7% | 65.4% | 213 | 24.0% |
| B1 | 4468 | 32.1% | 0.511 | +0.071 | 16.7% | 40.5% | 72.0% | 213 | 23.0% |
| B2_volume | 4468 | 29.4% | 0.605 | -0.008 | 18.8% | 44.0% | 69.9% | 213 | 24.0% |
| B2_volume_built | 4468 | 31.2% | 0.621 | -0.012 | 16.5% | 41.0% | 69.1% | 213 | 26.3% |
| B3_worldpop_2022 | 4468 | 33.7% | 0.653 | -0.089 | 17.6% | 40.0% | 64.2% | 213 | 0.1% |

Without the Western Cape (4062 wards, decision M15): the same out-of-fold predictions, scored on the wards outside the pilot province.

| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 4062 | 20.5% | 0.402 | +0.046 | 25.8% | 59.0% | 87.1% | 188 | 14.4% |
| B0 | 4062 | 93.8% | 2.966 | -1.843 | 3.1% | 7.6% | 17.0% | 188 | 77.5% |
| B0b | 4062 | 34.2% | 0.665 | -0.071 | 17.3% | 38.4% | 66.4% | 188 | 24.8% |
| B1 | 4062 | 31.6% | 0.505 | +0.096 | 17.1% | 41.3% | 72.8% | 188 | 24.6% |
| B2_volume | 4062 | 28.0% | 0.589 | -0.002 | 19.6% | 45.8% | 71.8% | 188 | 22.8% |
| B2_volume_built | 4062 | 30.0% | 0.607 | -0.009 | 17.4% | 42.5% | 70.9% | 188 | 24.8% |
| B3_worldpop_2022 | 4062 | 31.0% | 0.626 | -0.082 | 18.6% | 42.0% | 67.2% | 188 | 0.1% |

B3 (WorldPop only). GHS-POP's ward sums are not available, so B3 here is WorldPop alone. B3 rows are a comparison product summed in each ward. We did not train it and nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It rests on census inputs. Like every row, it is compared with Stats SA's ward-level estimates. Agreement with a product built on census inputs is not evidence of accuracy, and a difference does not show which figure is closer.

B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative units spread to 100 m cells with a random forest. For South Africa, WorldPop's census sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal units, and marks the country as modelled with the 2022 figures only. Its national total comes from the same Census 2022 municipal figures that the ward figures sum to, so its municipal column is not an independent test. Its ward columns show how it spreads municipal totals across wards.

Shuffled-target check passes: on shuffled ward populations the model's median error is 35.4% against 34.1% for B0b on the same folds (mark: the model may not be more than 2 points lower).

Settings chosen by the inner folds: fold 0 setting 3, fold 1 setting 22, fold 2 setting 23, fold 3 setting 3, fold 4 setting 29, fold 5 setting 22, fold 6 setting 2, fold 7 setting 29, fold 8 setting 2. Search space SHA-256 `d12ba45a556370f6`, the fixed space.

By held-out province, in province code order, from the same out-of-fold predictions. Each province is scored by a model that trained on no ward of it. The last column is the same province's median on the district-grouped folds. Municipal error sums each municipality's estimates and compares the sum with Stats SA's summed ward figures; only the median over a province's municipalities is shown (decision W11).

| Held-out province | Wards | Median abs. % error | Mean signed log error | Municipalities | Median abs. municipal % error | Median abs. % error, district folds |
|---|---|---|---|---|---|---|
| WC | 406 | 24.3% | -0.170 | 25 | 18.2% | 22.5% |
| EC | 710 | 21.9% | +0.108 | 33 | 19.4% | 19.1% |
| NC | 232 | 32.0% | +0.401 | 26 | 48.5% | 32.4% |
| FS | 319 | 18.2% | +0.116 | 19 | 13.8% | 17.3% |
| KZN | 901 | 19.9% | +0.063 | 44 | 15.7% | 15.2% |
| NW | 403 | 16.6% | +0.086 | 18 | 9.8% | 17.3% |
| GT | 529 | 27.9% | -0.294 | 9 | 24.6% | 19.5% |
| MP | 400 | 17.6% | +0.010 | 17 | 8.2% | 17.7% |
| LIM | 568 | 16.0% | +0.073 | 22 | 11.1% | 13.6% |

With the province held out, model estimates and Stats SA's figures differ most in NC (median 32.0%, mean signed log error +0.401). The difference grows most against district folds in GT, from 19.5% to 27.9% (+8.4 points).

A difference between a model estimate and Stats SA's figure shows that two methods disagree. It does not show which is closer.
<!-- national:province_lopo:end -->

### National model beside the baselines, random 5-fold (reference only)

<!-- national:random_5fold:start -->
National model, random 5-fold (reference only). Out-of-fold for all 4468 wards. Each fold's setting was chosen by a nested search over district-grouped inner folds that never held its wards (decision M24).

| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 4468 | 15.3% | 0.322 | +0.016 | 34.6% | 70.1% | 91.5% | 213 | 8.2% |
| B0 | 4468 | 94.7% | 2.998 | -1.879 | 3.1% | 8.0% | 16.7% | 213 | 78.0% |
| B0b | 4468 | 34.1% | 0.674 | -0.089 | 17.4% | 38.4% | 66.4% | 213 | 22.5% |
| B1 | 4468 | 31.5% | 0.504 | +0.071 | 17.4% | 41.2% | 73.5% | 213 | 21.9% |
| B2_volume | 4468 | 29.2% | 0.591 | +0.000 | 19.2% | 44.0% | 70.7% | 213 | 22.6% |
| B2_volume_built | 4468 | 30.5% | 0.604 | +0.000 | 17.4% | 42.1% | 69.8% | 213 | 24.9% |
| B3_worldpop_2022 | 4468 | 33.7% | 0.653 | -0.089 | 17.6% | 40.0% | 64.2% | 213 | 0.1% |

Without the Western Cape (4062 wards, decision M15): the same out-of-fold predictions, scored on the wards outside the pilot province.

| Method | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| LightGBM | 4062 | 15.0% | 0.321 | +0.024 | 35.4% | 71.1% | 91.6% | 188 | 7.9% |
| B0 | 4062 | 93.5% | 2.903 | -1.806 | 3.2% | 8.3% | 17.4% | 188 | 77.3% |
| B0b | 4062 | 33.4% | 0.654 | -0.071 | 17.7% | 39.1% | 67.5% | 188 | 24.3% |
| B1 | 4062 | 30.8% | 0.498 | +0.094 | 17.7% | 41.9% | 74.3% | 188 | 22.9% |
| B2_volume | 4062 | 27.8% | 0.574 | +0.006 | 20.2% | 45.9% | 72.6% | 188 | 21.1% |
| B2_volume_built | 4062 | 29.1% | 0.589 | +0.004 | 18.3% | 43.8% | 71.6% | 188 | 23.3% |
| B3_worldpop_2022 | 4062 | 31.0% | 0.626 | -0.082 | 18.6% | 42.0% | 67.2% | 188 | 0.1% |

B3 (WorldPop only). GHS-POP's ward sums are not available, so B3 here is WorldPop alone. B3 rows are a comparison product summed in each ward. We did not train it and nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It rests on census inputs. Like every row, it is compared with Stats SA's ward-level estimates. Agreement with a product built on census inputs is not evidence of accuracy, and a difference does not show which figure is closer.

B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative units spread to 100 m cells with a random forest. For South Africa, WorldPop's census sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal units, and marks the country as modelled with the 2022 figures only. Its national total comes from the same Census 2022 municipal figures that the ward figures sum to, so its municipal column is not an independent test. Its ward columns show how it spreads municipal totals across wards.

Shuffled-target check passes: on shuffled ward populations the model's median error is 35.5% against 34.0% for B0b on the same folds (mark: the model may not be more than 2 points lower).

Settings chosen by the inner folds: fold 0 setting 29, fold 1 setting 29, fold 2 setting 27, fold 3 setting 2, fold 4 setting 2. Search space SHA-256 `d12ba45a556370f6`, the fixed space.
<!-- national:random_5fold:end -->

### What the national tables show (8 December 2026)

The model is compared with the best baseline on three metrics: ward-level median error, RMSE of
log density and municipal median error. The closest baseline depends on the metric: B2_volume at
ward level, B1 on RMSE of log density and on municipal error. On each scheme the gap is:

| Scheme | Median abs. % error, model against B2_volume | RMSE log density, model against B1 | Median abs. municipal % error, model against B1 |
|---|---|---|---|
| District-grouped 5-fold (primary) | 18.0% against 30.5% (12.5 points) | 0.355 against 0.512 (0.157) | 11.5% against 22.0% (10.5 points) |
| Leave one province out | 20.9% against 29.4% (8.5 points) | 0.400 against 0.511 (0.111) | 15.5% against 23.0% (7.5 points) |
| Random 5-fold (reference only) | 15.3% against 29.2% (13.9 points) | 0.322 against 0.504 (0.182) | 8.2% against 21.9% (13.7 points) |

Each gap subtracts the printed figures in the tables above. Gaps from the unrounded values can
differ in the last digit.

On mean signed log error the model is not the closest to zero. On the district folds it is
+0.023 against -0.007 for B2_volume; both are small.

B3's municipal column (0.1%) is set aside in this comparison. B3 here is WorldPop alone, and
WorldPop's totals come from the same Census 2022 municipal figures that the ward figures sum
to, so that column is not an independent test. These figures compare model estimates with
Stats SA's ward figures, so they show how closely each method agrees with that product, and
they do not show which figure is closer to the true count. No R² is reported (decision M7b).

### Error analysis, district-grouped 5-fold

Run on 8 December 2026 by `uv run wardpop evaluate` (task T3.5, decision M25): the model's ward
metrics per settlement type and per province, the median municipal error per province, and
Moran's I on the log errors. Settlement types come from fixed rules on building features only,
written down on 26 November 2026 before any per-type table existed. Coverage per type waits for
the national intervals (T4.1).

<!-- errors:district_5fold:start -->
District-grouped 5-fold, out-of-fold for all 4468 wards. Settlement types come from fixed rules on building features only, set before this table existed (decision M25). A type with fewer than 30 wards is pooled with the other small types.

| Settlement type | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% |
|---|---|---|---|---|---|---|---|
| Dense small-structure | 1090 | 16.5% | 0.270 | -0.013 | 32.8% | 68.2% | 93.6% |
| Suburban | 360 | 25.2% | 0.391 | +0.031 | 18.6% | 49.4% | 82.5% |
| Small town | 460 | 18.8% | 0.313 | +0.004 | 27.6% | 65.0% | 90.0% |
| Rural village | 2036 | 15.9% | 0.305 | +0.031 | 33.6% | 69.7% | 92.4% |
| Farmland | 489 | 27.8% | 0.469 | +0.074 | 20.7% | 46.8% | 75.5% |
| Types with fewer than 30 wards each, pooled | 33 | 94.1% | 1.611 | +0.083 | 0.0% | 12.1% | 18.2% |

By province, in province code order. Municipal error sums each municipality's out-of-fold ward estimates and compares the sum with the summed Stats SA ward figures. Only the median over each province's municipalities is shown; no municipality is listed (decision W11).

| Province | Wards | Median abs. % error | RMSE log density | Mean signed log error | Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |
|---|---|---|---|---|---|---|---|---|---|
| WC | 406 | 22.5% | 0.354 | -0.077 | 24.1% | 54.9% | 86.9% | 25 | 11.2% |
| EC | 710 | 19.1% | 0.350 | +0.062 | 26.9% | 64.2% | 90.3% | 33 | 10.5% |
| NC | 232 | 32.4% | 0.663 | +0.212 | 15.5% | 39.2% | 69.8% | 26 | 22.0% |
| FS | 319 | 17.3% | 0.289 | +0.087 | 30.7% | 64.6% | 87.8% | 19 | 10.8% |
| KZN | 901 | 15.2% | 0.268 | -0.006 | 34.3% | 70.8% | 93.2% | 44 | 8.5% |
| NW | 403 | 17.3% | 0.317 | +0.083 | 31.5% | 64.0% | 87.6% | 18 | 10.9% |
| GT | 529 | 19.5% | 0.466 | -0.110 | 27.4% | 61.2% | 89.0% | 9 | 10.8% |
| MP | 400 | 17.7% | 0.307 | +0.027 | 31.0% | 66.2% | 87.2% | 17 | 11.5% |
| LIM | 568 | 13.6% | 0.257 | +0.056 | 36.8% | 72.5% | 94.7% | 22 | 12.3% |

Moran's I of the log errors is 0.363 (about -0.0002 expected with no clustering), p = 0.001 from 999 permutations. 4468 wards have at least one neighbour, with 5.8 on average; 0 have none and are left out. Neighbours are wards whose 2020 polygons lie within 10 m of each other, and each ward's neighbours share a weight of 1 (decision M25). The log errors cluster in space: neighbouring wards tend to differ from Stats SA's figures in the same direction. That may point to a regional factor the building features do not carry, such as household size.

A difference between a model estimate and Stats SA's figure shows that two methods disagree. It does not show which is closer.
<!-- errors:district_5fold:end -->

### What the T3.5 tables show (8 December 2026)

- Model estimates and Stats SA's figures differ least in rural villages (15.9% median) and dense
  small-structure wards (16.5%), and most in farmland (27.8%) and suburban wards (25.2%).
- The 33 wards in the pooled small types differ by 94.1% at the median, and only 18.2% are
  within 50%. The pooled mean signed error averages large differences in both directions, so
  its small value does not mean the estimates there are balanced. Building footprints may say
  little about how many people live in a tall building or in a very empty ward. These wards may
  need their own caveat on the site; R2 decides.
- By province, the Northern Cape differs most (32.4%) and the model estimates there run higher
  than Stats SA's figures on average (mean signed log error +0.21). In Gauteng and the Western
  Cape they run lower (-0.11 and -0.08). Limpopo (13.6%) and KwaZulu-Natal (15.2%) differ least.
- Summed to municipalities, the median difference is 8.5% to 12.3% in every province except the
  Northern Cape (22.0%).
- Moran's I is 0.36 (p = 0.001, the smallest possible with 999 permutations): neighbouring
  wards tend to differ from Stats SA's figures in the same direction, so the differences are not
  spread at random across wards. Per-ward errors stay private in
  `data/processed/errors/`. No map of them is public: a residual map exists only on the
  private localhost build (decision P11).
- Caveat for the 33 wards in the pooled small settlement types: these are areas where
  independent estimates differ most from Stats SA's figures (94.1% at the median). Read any
  single estimate in a ward of this kind with that in mind. The result describes the
  estimates and does not say which figure is closer.

### Ablations, district-grouped 5-fold

Run on 8 December 2026 by `uv run wardpop evaluate --step ablation` (task T3.3, decision M26):
the error of the national model retrained without each feature group, and with intensive
features only (no ward area, no ward totals, decision F8), against the full model on the same
wards. Each row reruns the whole nested search on the features it keeps.

<!-- ablation:district_5fold:start -->
Out-of-fold on the district-grouped folds, 4468 wards. Each row reruns the whole nested search on the features it keeps (decision M26). A positive change means the error is higher without that group, or for the intensive-only row, higher without ward area and the ward totals.

| Model | Features | Median abs. % error | Change (points) | Mean abs. log error | Change | RMSE log density | Change | Median abs. municipal % error | Change (points) |
|---|---|---|---|---|---|---|---|---|---|
| Full model (T3.2) | 44 | 18.0% | +0.0 | 0.243 | +0.000 | 0.355 | +0.000 | 11.5% | +0.0 |
| Without buildings, level (2022) | 33 | 18.9% | +0.9 | 0.254 | +0.012 | 0.367 | +0.013 | 12.2% | +0.7 |
| Without buildings, size distribution (v3 polygons) | 37 | 18.5% | +0.4 | 0.252 | +0.009 | 0.363 | +0.009 | 11.3% | -0.2 |
| Without buildings, growth 2016 to 2022 | 38 | 18.1% | +0.1 | 0.243 | +0.000 | 0.354 | -0.000 | 11.2% | -0.4 |
| Without night lights | 42 | 17.6% | -0.4 | 0.241 | -0.001 | 0.353 | -0.001 | 11.5% | -0.1 |
| Without land cover | 36 | 18.0% | +0.0 | 0.243 | +0.000 | 0.354 | -0.000 | 11.9% | +0.4 |
| Without built-up (ghsl) | 39 | 17.9% | -0.1 | 0.243 | +0.000 | 0.354 | -0.000 | 12.0% | +0.5 |
| Without terrain | 42 | 18.1% | +0.1 | 0.245 | +0.003 | 0.354 | -0.000 | 11.3% | -0.3 |
| Without shape and context | 41 | 17.7% | -0.3 | 0.241 | -0.002 | 0.353 | -0.002 | 11.7% | +0.2 |
| Intensive features only (no ward area, no ward totals) | 28 | 18.6% | +0.6 | 0.254 | +0.012 | 0.368 | +0.014 | 12.1% | +0.6 |

Without the Western Cape (4062 wards, decision M15): the same out-of-fold predictions, scored on the wards outside the pilot province.

| Model | Features | Median abs. % error | Change (points) | Mean abs. log error | Change | RMSE log density | Change | Median abs. municipal % error | Change (points) |
|---|---|---|---|---|---|---|---|---|---|
| Full model (T3.2) | 44 | 17.5% | +0.0 | 0.239 | +0.000 | 0.355 | +0.000 | 11.5% | +0.0 |
| Without buildings, level (2022) | 33 | 18.7% | +1.2 | 0.253 | +0.014 | 0.370 | +0.015 | 12.3% | +0.8 |
| Without buildings, size distribution (v3 polygons) | 37 | 18.0% | +0.5 | 0.247 | +0.009 | 0.361 | +0.007 | 11.4% | -0.2 |
| Without buildings, growth 2016 to 2022 | 38 | 17.6% | +0.1 | 0.239 | -0.000 | 0.354 | -0.001 | 11.0% | -0.5 |
| Without night lights | 42 | 17.1% | -0.4 | 0.237 | -0.002 | 0.353 | -0.002 | 11.4% | -0.1 |
| Without land cover | 36 | 17.6% | +0.1 | 0.240 | +0.001 | 0.355 | +0.000 | 11.6% | +0.0 |
| Without built-up (ghsl) | 39 | 17.5% | -0.1 | 0.239 | +0.000 | 0.354 | -0.001 | 11.5% | -0.1 |
| Without terrain | 42 | 17.6% | +0.0 | 0.240 | +0.001 | 0.353 | -0.001 | 10.7% | -0.9 |
| Without shape and context | 41 | 17.4% | -0.2 | 0.236 | -0.003 | 0.352 | -0.003 | 11.7% | +0.1 |
| Intensive features only (no ward area, no ward totals) | 28 | 18.3% | +0.8 | 0.250 | +0.011 | 0.367 | +0.012 | 12.0% | +0.5 |

Procedure SHA-256 `30ccf8300010936c`.
<!-- ablation:district_5fold:end -->

### Feature contributions, district-grouped 5-fold

Run on 8 December 2026 by `uv run wardpop evaluate --step contributions` (task T3.3): tree SHAP
values of the national model, each ward explained by the fold model that did not train on its
district. Mean absolute contribution per group, pooled and per fold, and the ten largest
features. The two figures below are drawn from the same stored figure data by
`uv run wardpop evaluate --step figures`.

<!-- contributions:district_5fold:start -->
Tree SHAP values of the national model, out-of-fold on the district-grouped folds, 4468 wards: each ward is explained by the fold model that did not train on its district. Values are mean absolute contributions to the predicted log density; 0.1 is about a 10% change in a ward's estimate.

| Group | All folds | Fold 0 | Fold 1 | Fold 2 | Fold 3 | Fold 4 |
|---|---|---|---|---|---|---|
| Buildings, level (2022) | 1.562 | 1.516 | 1.307 | 1.647 | 1.495 | 1.847 |
| Shape and context | 0.323 | 0.202 | 0.365 | 0.403 | 0.372 | 0.268 |
| Buildings, size distribution (v3 polygons) | 0.137 | 0.120 | 0.128 | 0.148 | 0.116 | 0.172 |
| Land cover | 0.068 | 0.077 | 0.045 | 0.083 | 0.060 | 0.074 |
| Night lights | 0.043 | 0.041 | 0.031 | 0.043 | 0.035 | 0.064 |
| Built-up (ghsl) | 0.033 | 0.030 | 0.034 | 0.028 | 0.039 | 0.035 |
| Terrain | 0.033 | 0.035 | 0.036 | 0.025 | 0.025 | 0.046 |
| Buildings, growth 2016 to 2022 | 0.017 | 0.011 | 0.021 | 0.017 | 0.023 | 0.012 |

| Feature | Group | Mean abs. contribution |
|---|---|---|
| `building_count_per_km2` | Buildings, level (2022) | 1.395 |
| `ward_area_km2` | Shape and context | 0.288 |
| `presence_area_m2_per_km2` | Buildings, level (2022) | 0.144 |
| `lc_built_share` | Land cover | 0.064 |
| `v3_share_150_400` | Buildings, size distribution (v3 polygons) | 0.057 |
| `v3_share_ge400` | Buildings, size distribution (v3 polygons) | 0.050 |
| `building_volume_m3_per_km2` | Buildings, level (2022) | 0.040 |
| `ghsl_built_surface_m2` | Built-up (ghsl) | 0.037 |
| `lights_mean` | Night lights | 0.034 |
| `v3_share_20_60` | Buildings, size distribution (v3 polygons) | 0.033 |
<!-- contributions:district_5fold:end -->

<!-- contributions-figures:district_5fold:start -->
![Bar chart: mean absolute contribution per feature group, all folds pooled.](figures/t33_contributions_by_group.svg)

![Dot plot: mean absolute contribution per feature group for each of the five folds.](figures/t33_contributions_by_fold.svg)

The tables above hold the same numbers as the figures. Figures from `uv run wardpop evaluate --step figures`, which reads the stored summary only.
<!-- contributions-figures:district_5fold:end -->

### What the T3.3 tables show (8 December 2026)

- The 2022 building level has by far the largest contribution (1.56 in log density, about five
  times the next group), and removing it raises the median error the most (+0.9 points, +1.2
  outside the Western Cape). That cost is small next to its contribution: building signal also
  sits in the V3 size group and GHSL, which probably stand in for it when it is removed.
  Building count per km2 alone has a mean absolute contribution of 1.40.
- Every other group changes the median error by half a point or less. Removing night lights
  (-0.4) or shape and context (-0.3) lowers it slightly. Each row is one run of the search, with
  no repeat to measure how much a rerun moves the figure, so changes this small are not read as
  a finding here; R2 decides what they mean.
- Shape and context has the second largest contribution (0.32, mostly ward area) yet removing it
  does not raise the error. The model probably recovers the same information from other columns,
  so a large contribution does not by itself mean a group is needed. This is why both checks are
  run.
- Intensive features only (no ward area, no ward totals, F8) raises the median error by 0.6
  points and the mean log error by about as much as removing the building level group. The row
  removes ward area and 15 building and other totals together, so it does not separate the two.
- The five fold models agree on the top three groups (building level, shape and context, size
  distribution, second figure). Below those the order changes from fold to fold. Relative to its
  size, the spread is widest for night lights (0.031 to 0.064) and growth (0.011 to 0.023);
  shape and context ranges from 0.20 to 0.40.

### National intervals, district-grouped 5-fold

Run on 9 December 2026 (`wardpop all`) by `uv run wardpop train --model national-intervals --scheme
district_5fold` (task T4.1, decision M28). Six quantile LightGBM models per training set (the
5, 10, 25, 75, 90 and 95% quantiles of log density) give each ward a band at 50, 80 and 90%.
Each outer fold then gets one adjustment per level by conformalized quantile regression
(decision M11): every ward outside the fold is predicted by quantile models trained on the
folds other than the covered fold and its own, scored by how far its log density lies outside
its band, and the adjustment is the score at the split-conformal rank. No model behind a fold's
adjustment was trained on that fold or on the scored ward's district. The estimate inside each
interval is the out-of-fold national estimate above, which the same code reproduces before it
builds any interval. The quantile levels, the LightGBM settings (the pilot settings of decision
M13, values in decision M19, with the quantile objective, 300 rounds, no search), the score,
the rank rule, the grouping and the rule for which breakdowns are shown were fixed on 8
December 2026, before the first run on real figures (decision M28). The coverage target at 90%
is 88 to 92% (decision M11), and the result is published as measured (decision M27). If any
group in a breakdown would hold fewer than 30 wards, nothing from the run is added here and the
command stops (decision M25).

<!-- national_intervals:district_5fold:start -->
National intervals, district-grouped 5-fold (primary). Out-of-fold 50%, 80% and 90% intervals for all 4468 wards, around the national model estimates above, by conformalized quantile regression (decision M28). Coverage counts a ward when Stats SA's figure lies inside its interval, ends included. It was measured in held-out districts: no model behind a ward's interval or its fold's adjustment trained on the ward's fold.

| Scope | Wards | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|
| All wards | 4468 | 51.9% (1146, 1003) | 81.0% (467, 383) | 90.9% (232, 175) | 51.6% / 81.0% / 90.9% | 37% / 73% / 100% |
| Outside the Western Cape | 4062 | 51.7% (1091, 870) | 81.2% (452, 312) | 90.9% (225, 144) | 51.4% / 81.2% / 90.9% | 36% / 72% / 98% |

| Fold | Wards | Calibration wards | Adjustment, log (50% / 80% / 90%) | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|---|---|
| 0 | 913 | 3555 | +0.031 / +0.073 / +0.115 | 46.7% (333, 154) | 77.4% (162, 44) | 88.6% (87, 17) | 46.3% / 77.4% / 88.6% | 34% / 73% / 99% |
| 1 | 856 | 3612 | +0.041 / +0.078 / +0.106 | 57.1% (146, 221) | 86.7% (40, 74) | 94.9% (11, 33) | 56.4% / 86.7% / 94.9% | 38% / 73% / 98% |
| 2 | 943 | 3525 | +0.041 / +0.089 / +0.124 | 53.3% (264, 176) | 82.1% (105, 64) | 92.3% (47, 26) | 53.3% / 82.0% / 92.3% | 39% / 74% / 104% |
| 3 | 904 | 3564 | +0.037 / +0.084 / +0.104 | 51.9% (280, 155) | 81.6% (113, 53) | 90.2% (60, 29) | 51.4% / 81.6% / 90.2% | 37% / 75% / 99% |
| 4 | 852 | 3616 | +0.034 / +0.061 / +0.093 | 50.7% (123, 297) | 77.1% (47, 148) | 88.6% (27, 70) | 50.6% / 77.1% / 88.6% | 39% / 72% / 100% |

| Province | Wards | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|
| WC | 406 | 53.7% (55, 133) | 78.8% (15, 71) | 90.6% (7, 31) | 53.4% / 78.8% / 90.6% | 47% / 91% / 124% |
| EC | 710 | 48.2% (221, 147) | 79.4% (100, 46) | 89.9% (48, 24) | 47.6% / 79.4% / 89.9% | 35% / 69% / 95% |
| NC | 232 | 41.8% (95, 40) | 75.0% (47, 11) | 84.9% (31, 4) | 41.8% / 75.0% / 84.9% | 56% / 116% / 169% |
| FS | 319 | 56.7% (97, 41) | 85.0% (35, 13) | 95.6% (12, 2) | 56.4% / 85.0% / 95.6% | 41% / 81% / 109% |
| KZN | 901 | 55.0% (200, 205) | 83.2% (72, 79) | 92.1% (31, 40) | 54.5% / 83.2% / 92.1% | 34% / 67% / 89% |
| NW | 403 | 47.1% (143, 70) | 77.9% (67, 22) | 90.1% (32, 8) | 47.1% / 77.9% / 90.1% | 36% / 80% / 107% |
| GT | 529 | 49.0% (77, 193) | 77.7% (36, 82) | 87.3% (22, 45) | 49.0% / 77.7% / 87.3% | 40% / 80% / 109% |
| MP | 400 | 48.5% (109, 97) | 80.2% (43, 36) | 89.8% (24, 17) | 48.5% / 80.0% / 89.8% | 35% / 69% / 94% |
| LIM | 568 | 60.2% (149, 77) | 86.8% (52, 23) | 94.9% (25, 4) | 59.7% / 86.8% / 94.9% | 34% / 68% / 92% |

| Settlement type | Wards | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|
| Dense small-structure | 1090 | 50.7% (245, 292) | 81.4% (76, 127) | 92.2% (18, 67) | 50.3% / 81.4% / 92.2% | 34% / 67% / 92% |
| Suburban | 360 | 50.0% (94, 86) | 78.1% (47, 32) | 87.5% (30, 15) | 49.4% / 78.1% / 87.5% | 50% / 100% / 134% |
| Small town | 460 | 53.0% (115, 101) | 80.0% (56, 36) | 88.3% (37, 17) | 53.0% / 79.8% / 88.3% | 42% / 76% / 101% |
| Rural village | 2036 | 53.5% (530, 417) | 82.3% (208, 153) | 92.0% (96, 67) | 53.1% / 82.3% / 92.0% | 35% / 69% / 93% |
| Farmland | 489 | 50.5% (144, 98) | 80.4% (70, 26) | 90.2% (45, 3) | 50.5% / 80.4% / 90.2% | 56% / 114% / 189% |
| Types with fewer than 30 wards each, pooled | 33 | 18.2% (18, 9) | 42.4% (10, 9) | 63.6% (6, 6) | 18.2% / 42.4% / 63.6% | 117% / 313% / 978% |

Coverage of the 90% interval over all 4468 wards is 90.9%, inside the 88 to 92% target (decision M11). It is published as measured (decision M27). The 50% and 80% intervals and every breakdown have no mark.

Each level has its own quantile models and its own adjustment, so a ward's narrower interval need not lie inside its wider one. Adjustments are in log density; above 0 widens the quantile band, below 0 narrows it.

Wards whose band a negative adjustment emptied, set to its midpoint (50% / 80% / 90%): 0 / 0 / 0. Wards with an end moved out to the estimate (50% / 80% / 90%): 277 / 9 / 2. Coverage before widening counts a ward inside the adjusted band alone, before either step, with an emptied band covering no ward. Both steps only widen an interval, so the published coverage is never below it.

Width of the 90% intervals, as a share of the model estimate, over all 4468 wards: median 100%. For 10% of wards the interval is wider than 185% of the estimate, and for 1% wider than 996%. The widest interval is 34.8 times as wide as its estimate. The percentiles are interpolated between wards.

The interval covers model error only. It does not cover uncertainty in Stats SA's ward figures or in the census itself. A difference between a model estimate and Stats SA's figure shows that two methods disagree. It does not show which is closer.
<!-- national_intervals:district_5fold:end -->

### National intervals, leave one province out

Run on 9 December 2026 (`wardpop all`) by `uv run wardpop train --model national-intervals --scheme
province_lopo`. The same method with provinces as folds: a province's adjustments come from the
wards of the other eight provinces, each predicted by models trained on the seven provinces
left. This shows how the intervals hold in a province the models never saw. The random 5-fold
scheme gets no intervals, because its folds split districts, so calibration wards would share a
district with the wards they calibrate (decision M28).

<!-- national_intervals:province_lopo:start -->
National intervals, leave one province out. Out-of-fold 50%, 80% and 90% intervals for all 4468 wards, around the national model estimates above, by conformalized quantile regression (decision M28). Coverage counts a ward when Stats SA's figure lies inside its interval, ends included. It was measured in held-out provinces: no model behind a ward's interval or its fold's adjustment trained on the ward's fold.

| Scope | Wards | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|
| All wards | 4468 | 52.6% (1109, 1011) | 82.5% (422, 361) | 91.6% (203, 174) | 52.3% / 82.5% / 91.6% | 42% / 82% / 110% |
| Outside the Western Cape | 4062 | 52.7% (1073, 850) | 82.8% (407, 292) | 91.7% (201, 138) | 52.4% / 82.8% / 91.7% | 41% / 81% / 108% |

| Fold | Wards | Calibration wards | Adjustment, log (50% / 80% / 90%) | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|---|---|
| 0 | 406 | 4062 | +0.052 / +0.102 / +0.158 | 51.5% (36, 161) | 79.3% (15, 69) | 90.6% (2, 36) | 51.5% / 79.3% / 90.6% | 53% / 102% / 145% |
| 1 | 710 | 3758 | +0.062 / +0.117 / +0.149 | 47.0% (250, 126) | 79.6% (108, 37) | 92.0% (41, 16) | 47.0% / 79.6% / 92.0% | 39% / 74% / 99% |
| 2 | 232 | 4236 | +0.045 / +0.094 / +0.116 | 44.0% (101, 29) | 65.9% (70, 9) | 76.7% (50, 4) | 44.0% / 65.9% / 76.7% | 54% / 107% / 163% |
| 3 | 319 | 4149 | +0.048 / +0.093 / +0.133 | 58.3% (103, 30) | 85.9% (40, 5) | 95.9% (10, 3) | 58.3% / 85.9% / 95.9% | 43% / 83% / 110% |
| 4 | 901 | 3567 | +0.073 / +0.157 / +0.203 | 55.7% (240, 159) | 87.1% (67, 49) | 94.9% (20, 26) | 55.3% / 87.1% / 94.9% | 40% / 80% / 109% |
| 5 | 403 | 4065 | +0.055 / +0.103 / +0.127 | 53.3% (124, 64) | 84.6% (38, 24) | 92.6% (25, 5) | 52.6% / 84.6% / 92.6% | 42% / 80% / 110% |
| 6 | 529 | 3939 | +0.044 / +0.099 / +0.145 | 38.6% (41, 284) | 71.8% (26, 123) | 85.1% (15, 64) | 38.4% / 71.8% / 85.1% | 46% / 93% / 128% |
| 7 | 400 | 4068 | +0.051 / +0.107 / +0.126 | 53.5% (88, 98) | 82.0% (36, 36) | 89.0% (25, 19) | 53.2% / 82.0% / 89.0% | 38% / 77% / 100% |
| 8 | 568 | 3900 | +0.058 / +0.109 / +0.140 | 67.3% (126, 60) | 94.5% (22, 9) | 97.2% (15, 1) | 66.9% / 94.5% / 97.2% | 42% / 82% / 108% |

| Province | Wards | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|
| WC | 406 | 51.5% (36, 161) | 79.3% (15, 69) | 90.6% (2, 36) | 51.5% / 79.3% / 90.6% | 53% / 102% / 145% |
| EC | 710 | 47.0% (250, 126) | 79.6% (108, 37) | 92.0% (41, 16) | 47.0% / 79.6% / 92.0% | 39% / 74% / 99% |
| NC | 232 | 44.0% (101, 29) | 65.9% (70, 9) | 76.7% (50, 4) | 44.0% / 65.9% / 76.7% | 54% / 107% / 163% |
| FS | 319 | 58.3% (103, 30) | 85.9% (40, 5) | 95.9% (10, 3) | 58.3% / 85.9% / 95.9% | 43% / 83% / 110% |
| KZN | 901 | 55.7% (240, 159) | 87.1% (67, 49) | 94.9% (20, 26) | 55.3% / 87.1% / 94.9% | 40% / 80% / 109% |
| NW | 403 | 53.3% (124, 64) | 84.6% (38, 24) | 92.6% (25, 5) | 52.6% / 84.6% / 92.6% | 42% / 80% / 110% |
| GT | 529 | 38.6% (41, 284) | 71.8% (26, 123) | 85.1% (15, 64) | 38.4% / 71.8% / 85.1% | 46% / 93% / 128% |
| MP | 400 | 53.5% (88, 98) | 82.0% (36, 36) | 89.0% (25, 19) | 53.2% / 82.0% / 89.0% | 38% / 77% / 100% |
| LIM | 568 | 67.3% (126, 60) | 94.5% (22, 9) | 97.2% (15, 1) | 66.9% / 94.5% / 97.2% | 42% / 82% / 108% |

| Settlement type | Wards | 50% interval: coverage (below, above) | 80% interval: coverage (below, above) | 90% interval: coverage (below, above) | Coverage before widening (50% / 80% / 90%) | Median width, % of the estimate (50% / 80% / 90%) |
|---|---|---|---|---|---|---|
| Dense small-structure | 1090 | 46.1% (224, 363) | 81.6% (53, 148) | 91.7% (15, 76) | 45.8% / 81.6% / 91.7% | 39% / 77% / 103% |
| Suburban | 360 | 52.5% (67, 104) | 80.8% (39, 30) | 91.4% (22, 9) | 52.2% / 80.8% / 91.4% | 56% / 111% / 162% |
| Small town | 460 | 58.9% (96, 93) | 86.7% (30, 31) | 91.3% (22, 18) | 58.0% / 86.7% / 91.3% | 46% / 84% / 114% |
| Rural village | 2036 | 55.2% (565, 347) | 84.1% (202, 122) | 93.3% (81, 55) | 55.1% / 84.1% / 93.3% | 39% / 78% / 103% |
| Farmland | 489 | 52.8% (137, 94) | 79.6% (79, 21) | 89.0% (47, 7) | 52.8% / 79.6% / 89.0% | 61% / 123% / 207% |
| Types with fewer than 30 wards each, pooled | 33 | 9.1% (20, 10) | 15.2% (19, 9) | 24.2% (16, 9) | 9.1% / 15.2% / 24.2% | 73% / 229% / 550% |

Coverage of the 90% interval over all 4468 wards is 91.6%, inside the 88 to 92% target (decision M11). It is published as measured (decision M27). The 50% and 80% intervals and every breakdown have no mark.

Each level has its own quantile models and its own adjustment, so a ward's narrower interval need not lie inside its wider one. Adjustments are in log density; above 0 widens the quantile band, below 0 narrows it.

Wards whose band a negative adjustment emptied, set to its midpoint (50% / 80% / 90%): 0 / 0 / 0. Wards with an end moved out to the estimate (50% / 80% / 90%): 223 / 18 / 2. Coverage before widening counts a ward inside the adjusted band alone, before either step, with an emptied band covering no ward. Both steps only widen an interval, so the published coverage is never below it.

Each fold here is one province, so the fold rows repeat the province rows.

Width of the 90% intervals, as a share of the model estimate, over all 4468 wards: median 110%. For 10% of wards the interval is wider than 207% of the estimate, and for 1% wider than 682%. The widest interval is 23.3 times as wide as its estimate. The percentiles are interpolated between wards.

The interval covers model error only. It does not cover uncertainty in Stats SA's ward figures or in the census itself. A difference between a model estimate and Stats SA's figure shows that two methods disagree. It does not show which is closer.
<!-- national_intervals:province_lopo:end -->

### National municipal intervals (90%), summary only, district-grouped 5-fold

Run on 9 December 2026 (`wardpop all`) by `uv run wardpop train --model national-municipal --scheme
district_5fold` (task T4.3, decision M29). Each municipality's model estimate is the sum of its
out-of-fold ward estimates. Its 90% interval runs from that sum divided by a factor to the sum
multiplied by the same factor, one factor per outer fold. The factor comes from the
municipalities outside the fold: their wards are predicted by models trained on neither the
fold nor the ward's own fold (the pilot model with its fixed settings), each municipality's
predictions are summed, and the factor is the log error at the split-conformal rank. This is
the pilot rule of decision M23 on the national folds. The rule was fixed on 9 December 2026,
before the first run. It has no coverage target. This section shows overall counts for the
whole country only, with no fold or province row and no ranking (decisions W11, W3). Each
municipality's model estimate, its 90% interval and Stats SA's figure are published in
`municipality_estimates_2022`, sorted by municipality code (decisions W13, W16). Under 30
municipalities, or if every total falls below its interval or every one above, this section
says the summary is withheld and gives no count, and the release leaves out the municipal
files (decisions M25, W17). The ward files are still released: an M29 stop does not fail the
command, so `wardpop all` carries on to the export. An M28 stop on the ward intervals still
fails its stage.

The same run writes `estimate_constrained`: each ward's model estimate scaled so the wards of a
municipality add up to its Census 2022 total (decision M16). It is computed and kept private, not
published: it has no interval of its own (decision W14). No model sees it.

<!-- national_municipal:district_5fold:start -->
| Municipalities | Stats SA total inside the 90% interval | Below the interval | Above the interval | Median width, % of the estimate |
|---|---|---|---|---|
| 213 | 199 | 10 | 4 | 68% |

Stats SA's municipal total falls inside the 90% interval for 199 of 213 municipalities (93.4%). This was measured in held-out districts, not guaranteed, and has no target (decision M29).

These counts are for the whole country only, with no fold or province row and no ranking (decisions W11, W3). With 213 municipalities, one municipality moves coverage by about 0.5 points.

Each municipality's model estimate, its 90% interval and Stats SA's figure are published in `municipality_estimates_2022`, sorted by municipality code (decisions W13, W16).

The constrained ward figures add up to the Census 2022 total, rounded to whole people, in every one of the 213 municipalities (checked by the run).

The interval covers model error only. It does not cover uncertainty in Stats SA's figures or in the census itself. A difference between a model estimate and a Stats SA total shows that two methods disagree. It does not show which is closer.
<!-- national_municipal:district_5fold:end -->

### National municipal intervals (90%), summary only, leave one province out

Run on 9 December 2026 (`wardpop all`) by `uv run wardpop train --model national-municipal --scheme
province_lopo`. The same rule with provinces as folds, so a municipality's interval comes from
the municipalities of the other eight provinces.

<!-- national_municipal:province_lopo:start -->
| Municipalities | Stats SA total inside the 90% interval | Below the interval | Above the interval | Median width, % of the estimate |
|---|---|---|---|---|
| 213 | 189 | 18 | 6 | 82% |

Stats SA's municipal total falls inside the 90% interval for 189 of 213 municipalities (88.7%). This was measured in held-out provinces, not guaranteed, and has no target (decision M29).

These counts are for the whole country only, with no fold or province row and no ranking (decisions W11, W3). With 213 municipalities, one municipality moves coverage by about 0.5 points.

The interval covers model error only. It does not cover uncertainty in Stats SA's figures or in the census itself. A difference between a model estimate and a Stats SA total shows that two methods disagree. It does not show which is closer.
<!-- national_municipal:province_lopo:end -->
