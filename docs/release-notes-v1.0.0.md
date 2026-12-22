Independent model estimate, not an official statistic. Not affiliated with Stats SA.

This release holds a model estimate of the 2022 population of each of South Africa's 4,468 wards (2020 boundaries), with a 90% interval, beside Stats SA's ward-level figure. The model uses open satellite-derived building data. It is trained on Stats SA's 2022 ward figures as its target and uses no census figure as a feature.

The figures are the same as in the unpublished 0.9.0. From this version the file names, columns and types are fixed.

## Files

| File | What it holds |
|---|---|
| `ward_estimates_2022.csv`, `.parquet` | 4,468 wards: estimate, 90% interval, Stats SA figure, difference, settlement type |
| `municipality_estimates_2022.csv`, `.parquet` | 213 municipalities: sum of ward estimates, 90% interval, Stats SA figure |
| `schema.json` | Every column with its type, unit and meaning, and what the release leaves out |
| `manifest.json` | Version, date, source commit and the SHA-256 of each file |
| `LICENSE-DATA.md` | Terms for each column |

The manifest and the schema also describe 4,468 per-ward JSON files. The pipeline writes them, but they are not attached here because they repeat the ward table.

Read the CSV with the types in `schema.json`. Ward codes are text, not numbers.

## How close it is to Stats SA's figures

Every published estimate comes from a model that did not train on that ward's district.

- The median ward estimate differs from Stats SA's figure by 18.0%.
- The 90% interval holds Stats SA's figure for 90.9% of wards. That was measured, not guaranteed.
- The intervals are wide: the median one is as wide as the estimate itself, and 10% are wider than 185% of it.

A difference shows that two methods disagree. It does not show which figure is closer. The intervals cover model error only.

## Do not use it for

Allocating funds, legal or electoral decisions, a current population figure, or the 2026 ward boundaries. The [model card](https://github.com/ubayd-hattas/sa-ward-population/blob/main/docs/model-card.md) has the full list and the limits.

## Licence

Columns this project computes are under CC BY-NC 4.0. `reference_population` and `difference_pct` stay under Stats SA's terms: credit Statistics South Africa, and do not sell the data without its written permission. The code is MIT. These files hold no ward boundaries.

Site: https://sa-ward-population.vercel.app
