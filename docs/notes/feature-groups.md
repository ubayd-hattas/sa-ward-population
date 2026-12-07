# Feature groups (T1.4)

Run 15 to 16 November 2026 for all 406 Western Cape wards (2020 boundaries) with
`uv run wardpop ee group --group <key> --province WC` and `uv run wardpop ee local-features
--province WC`. Each group writes `data/interim/ee/<key>_WC.csv` and a `.meta.json` with the
group settings, CRS and EECU per batch (git-ignored). Every feature has a unit and a one-line
definition in code (`wardpop.ee.feature_groups.all_features()`). Each CSV holds `ward_id`,
`boundary_year` (2020) and its features, and passes a strict pandera schema before it is
written: no other column, finite values, shares between 0 and 1, empty values only where the
feature's definition allows them.

Every CSV has 406 rows, one per ward, with no empty values. Each group except V3 and context
also checks that its valid data covers 98% to 102% of every ward's area; all passed. The
constants each group's Earth Engine side depends on (bands, classes, bins, thresholds) are
recorded in its meta file and pinned to its version by a test, so changing one without a version
bump fails instead of quietly reusing old exports.

## The groups

| Group | Source | Read at | Features | What it measures | What it cannot see |
|---|---|---|---|---|---|
| `lights_2022` | VIIRS annual 2022, `average_masked` | 100 m (pixels about 464 m) | `lights_mean`, `lights_sum` | Night-time light, a proxy for electrified, lit settlement and economic activity. | Unlit or poorly lit settlements (many informal and rural areas), so light understates people where poverty is highest. Pixels are larger than small wards, so light spills across ward edges. Bright industry, ports and roads with few residents. |
| `landcover_2021` | ESA WorldCover 2021 | 10 m (native) | 9 class shares (tree, shrub, grass, crop, built, bare, water, wetland, other), summing to 1 | What covers the ground in 2021. | How many people live under a "built" pixel, or the difference between homes and warehouses. A 10 m class is one label per pixel, so small structures in a field are often missed. One year (2021), a year before the target. |
| `ghsl_2020` | JRC GHSL R2023A, 2020 epoch | 100 m (native) | built surface, non-residential surface, built volume, non-residential volume (sums) and the non-residential share | A second, independent model of built surface and volume from a different sensor and method, with a residential split. | Detail below 100 m. The residential split is itself modelled. 2020, two years before the target. |
| `terrain_srtm` | SRTM 30 m | 30 m (native) | `elevation_mean_m`, `slope_mean_deg` | Shape of the land; steep and high land holds fewer people. | Anything about buildings. Mean slope hides a flat town beside a mountain in the same ward. |
| `v3_sizes` | Open Buildings V3 polygons, confidence 0.70 or more | vector, by centre point | `v3_count`, five size-bin shares (under 20, 20 to 60, 60 to 150, 150 to 400, 400 m² or more), median footprint | How big the buildings are. Many small footprints suggest backyard or informal housing; large ones suggest industry, retail or institutions. | Building use and storeys. Imagery dates are not given (inference ran May 2023). Bin edges are a first guess from `method.md`, not tuned. |
| `context_dense_2022` (version 2) | 2022 building layer, counted on a 1 km grid | 1 km | `dense_distance_km` | Distance from a point inside the ward to the nearest 1 km cell with at least 1,000 buildings, a proxy for remoteness. Searches 512 km; a ward with no dense cell in reach comes back empty and stops the run. | The 1,000 threshold is a first guess, not tuned. A large ward is described by one point. |
| local (no Earth Engine) | ward table and the 2022 building extract | n/a | `ward_area_km2`, `built_share` | Ward size and how much of it is built. | `built_share` inherits the built-area underestimate at 8 m (T1.3: as low as 0.35 of V3 footprints in a small-town ward). |
| `growth_2016_2022` (local) | the 2016 and 2022 building extracts | 8 m (both runs) | 2016 count and volume, change, ratio | Building growth over six years. Only count and volume are used because T1.3 showed both are stable across scales. | Demolition and rebuilding inside a ward. Growth that the 2016 layer missed because imagery was poorer. The two runs must share method version, threshold, scale and source, or the code refuses. |

## Why each scale

The scale is the pixel size Earth Engine reads at. A coarser scale is cheaper but can change
the answer. Each group was tried at two scales on a Cape Town test box before the full run
(numbers also in each module's docstring):

- **Land cover**: categorical, so coarser stored levels are not averages. Small classes moved
  by up to 13% (relative) between 10 and 30 m. Kept at 10 m, the most expensive group.
- **GHSL**: non-residential surface moved 17% between 100 and 200 m. Kept at the native 100 m.
- **Terrain**: slope computed on a coarser grid comes out different (9.2 against 8.5 degrees
  between 30 and 90 m). Kept at 30 m.
- **Lights**: native pixels are about 464 m, larger than the smallest ward (0.21 km²). Read at
  100 m so each ward gets the area-weighted share of the pixels it overlaps; the smallest ward
  gets a value.
- **Context**: 1 km by definition (buildings per km²).
- **V3**: vector polygons, no scale. The sparsest ward (10501002) gave 4,119 polygons against
  4,118 in the T1.3 check, which used the same rule.

## EECU

EECU-seconds per km² from the Cape Town pilot (2,441 km²) and from the rest of the province
(127,021 km², the Cape Town batch being skipped as already done). Context version 2 ran all six
batches (129,462 km²); its version 1 run cost 102 EECU-s and is in the log too. The national projection
scales the full-run rate to all 4,468 wards (1,220,813 km²).

| Group | Pilot (s per km²) | Full run (EECU-s) | Full run (s per km²) | National projection (EECU-h) |
|---|---|---|---|---|
| `lights_2022` | 0.0014 | 95 | 0.00075 | 0.3 |
| `ghsl_2020` | 0.0018 | 134 | 0.00105 | 0.4 |
| `terrain_srtm` | 0.0123 | 1,282 | 0.0101 | 3.4 |
| `context_dense_2022` (version 2, all 6 batches) | 0.0092 | 114 | 0.0009 | 0.3 |
| `landcover_2021` | 0.1168 | 12,665 | 0.0997 | 33.8 |
| `v3_sizes` | about 0 reported | 0.08 | about 0 reported | unknown |
| **Total** | | **14,290 (3.97 h)** | | **about 38 plus V3** |

The run log printed rates over the whole province (129,462 km²), which understates them by
about 2% because the skipped Cape Town batch was counted in the area. This is fixed in the same
PR: the rate line now uses only the batches that ran, and it prints a national projection.

Context was rerun as version 2 after review (114 EECU-s, the same values: 195 wards at 0 km,
furthest 60.9 km). Version 1 let a ward beyond the 512 km search radius through with a distance
of about 46,341 km: out of reach, Earth Engine's distance transform returns the square root of
the largest 32-bit integer (in pixels), not an empty pixel. A live test found this; no Western
Cape ward was affected. Version 2 masks it.

V3 tasks report almost no EECU (0.008 to 0.028 s per batch) yet ran for 5 to 90 minutes each. I
do not know whether vector work is counted in `batch_eecu_usage_seconds`. Treat the V3 cost as
unknown, not free.

Month to date (batch tasks in `data/interim/ee/eecu-log.csv`, November, including the context
rerun): **62.04 EECU-hours** of the 120-hour cap set for this project. Interactive requests
(checks, live tests) are not logged.

## What the run showed

- **Land cover "other" is 0 in every Western Cape ward.** Snow, moss and lichen do not occur
  there. The column carries no information for this province; it may elsewhere.
- **Wetland is non-zero in 131 of 406 wards**, up to 5.7% of a ward.
- **195 wards are inside a dense cell** (distance 0) and 20 are more than 20 km from one
  (furthest 60.9 km).
- **Growth**: median building count ratio 1.21 from 2016 to 2022 (range 0.89 to 5.37). One
  ward lost buildings by count and six by volume. The largest ratios are new developments or
  better 2022 imagery; the layer cannot tell which.
- **GHSL against the 8 m built area**: GHSL surface is 1.05 to 4.5 times the 8 m built area
  (median 1.77). Two models with different definitions; the size of the gap is itself a signal
  of the 8 m underestimate in small-building wards.
- **Raster count against V3 count**: 0.90 to 1.97 (median 1.42), matching the T1.3 range on
  five wards.

## Live checks

`WARDPOP_LIVE_EE=1 uv run pytest tests/ee/test_groups.py -k live` (6 passed, 16 November):

- On a 1 km² box in central Cape Town, each raster group's valid area is within 2% of the box,
  land cover classes add up to the valid area, GHSL non-residential surface is at most the
  surface and the surface at most the box, and the finished features pass their schema.
- V3 on a box at sea gives a count of 0 and an empty median through the same export call, so an
  empty ward does not fail a batch.
- Dense distance is 0 in central Cape Town and empty about 800 km out in the Atlantic.

## Open questions for R1

1. **`height_mean_m` is not a mean height.** It is threshold-free volume divided by thresholded
   built area (T1.2), and built area is underestimated at 8 m (T1.3). It comes out above the
   90th-percentile height in 284 of 406 wards in 2022 (276 in 2016), and in ward 10502004
   (776 km², DC5) it is 54.6 m against a p90 of 6.2 m. Options: drop it from the feature table,
   or redefine it as volume over V3 footprint area. Not changed here because it belongs to the
   T1.2 extract and the change affects the method.
2. **National quota.** Buildings 2022 (about 47 h), buildings 2016 for growth (about 48 h at
   the same rate), these groups (about 38 h) and V3 (unknown) add up to well over the 120-hour
   monthly cap. The plan's fallback is spreading the national run over December and January.
3. **Constant columns.** `lc_other_share` is constant in the Western Cape. T1.6 should decide
   whether a column that is constant in training is dropped.
4. **First-guess settings** (V3 bin edges, the 1,000 buildings per km² dense threshold) are
   untuned. They are not fitted on population, so they do not leak, but they could be compared
   at R1.

## National table (T2.1c, 7 December 2026)

`uv run wardpop features` (province `ZA`, now the default) joins each province's tables on
their own, with every stale-input check, then stacks the nine provinces and validates the whole
table again. The ward codes must equal the 2020 ward table.

- 4,468 rows and 49 columns, the same columns as the Western Cape table. Rows per province:
  EC 710, FS 319, GT 529, KZN 901, LIM 568, MP 400, NC 232, NW 403, WC 406.
- The ward codes equal those in `data/processed/folds.parquet`.
- The Western Cape rows equal the earlier Western Cape table exactly, so nothing the pilot
  results were based on changed (M15).
- Growth reads the 16 m 2016 run in the eight new provinces and the 8 m run in the Western
  Cape (decisions F19, F20).

Missing values:

| Column | Empty values | Why |
|---|---|---|
| every column | 0 | No ward has zero buildings in 2022 or 2016, so `volume_per_building_m3` and the growth ratio are never empty. Every dense-distance search found a dense cell (largest distance 238 km). |

`lc_other_share` is constant nationally, as it was in the Western Cape (question 3 above).

The pilot pipeline (`wardpop all`) still builds the Western Cape table. Its pilot schemes
include `random_5fold`, which covers every ward, so a national table under the pilot stages
would put national scores into the Western Cape pilot results and release. A one-province run
therefore refuses to replace a stored national table, and `wardpop all` stops at the features
stage until the pilot and national runs are separated. The pilot train stages refuse a
national table too, because `--from` and `--only` skip the features stage. Separating the
runs is a decision for Ubayd.
