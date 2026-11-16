# Leakage check

Started in task T2.2 on 16 November 2026 with the folds record. Task T3.0 adds the item-by-item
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

## Changes after results existed

The first results table (pilot baselines, task T2.3) was written on 16 November 2026, after the
folds and the pilot settings were merged (PR #19). From here, any change to the features, the
search space, the pilot settings or the folds is listed below with its reason.

None yet.
