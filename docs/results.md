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

### Baselines, pilot scheme (leave one Western Cape district out)

`uv run wardpop train --model baselines --scheme pilot_wc`

<!-- baselines:pilot_wc:start -->
<!-- baselines:pilot_wc:end -->

### Baselines, random 5-fold (Western Cape wards only, reference only)

`uv run wardpop train --model baselines --scheme random_5fold`. The random folds are assigned
over all 4,468 wards; only the 406 Western Cape wards have features, so each fold here holds
about 81 of them.

<!-- baselines:random_5fold:start -->
<!-- baselines:random_5fold:end -->

### How to read the baseline tables

- **B0**: training-fold mean density (total people over total area) times ward area.
- **B0b**: every ward gets the training-fold median ward population (decision M7).
- **B1**: building count times training-fold people per building (one ratio; the
  per-settlement-type variant waits for T3.5).
- **B2**: least squares of log population on log(volume + 1 m³), once with unmasked volume
  (`B2_volume`) and once with volume over built pixels (`B2_volume_built`), decision F15.
- Error percentages compare the out-of-fold prediction with Stats SA's ward figure. A
  difference shows the two disagree; it does not show which is closer.
- Municipal error sums each municipality's out-of-fold ward predictions and compares the sum
  with the summed Stats SA ward figures, which equal the Census 2022 municipal totals.
- No R² is reported (decision M7b).
