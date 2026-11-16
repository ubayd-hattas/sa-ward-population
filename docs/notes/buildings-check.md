# Buildings check (T1.3)

Checked 15 November 2026 with `uv run wardpop ee check-buildings` (results in
`data/interim/ee/buildings-check.json`, git-ignored). Everything comes from the 2022 Open
Buildings 2.5D Temporal layer (the raster) and the Open Buildings V3 polygons, on 2020 wards,
using the same image definitions as the extract (method version 2, see `docs/ee-setup.md`).
Both are Google Open Buildings products, so V3 is a second reading, not an independent one. V3
inference ran in May 2023 on imagery whose capture dates are not given (`docs/data-sources.md`),
so a polygon may be older or newer than the 2022 raster.

## The five wards

Picked by fixed rules from the Western Cape extract (`wardpop.ee.checks.pick_wards`; ties go
to the lower ward code, so the choice repeats exactly):

- **densest:** highest buildings per km² (19100087, Cape Town).
- **tallest:** highest 90th-percentile height (19100115, central Cape Town).
- **suburban:** the Cape Town ward nearest the metro's median density (19100045).
- **small town:** the non-metro ward under 5 km² nearest that group's median density (10104009).
- **sparsest:** lowest buildings per km² (10501002, 8,570 km² in the Karoo).

| Ward | Type | Area km² | Raster count (8 m) | V3 ≥ 0.65 | V3 ≥ 0.70 | V3 ≥ 0.75 | Raster / V3 ≥ 0.70 | Built area, threshold 0.5, 8 m (m²) | V3 footprint ≥ 0.70 (m²) | Built / footprint | Count spread | Volume spread | Scales |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 19100087 | densest | 1.0 | 11,505 | 9,762 | 8,261 | 6,206 | 1.39 | 352,810 | 354,197 | 1.00 | 0.12% | 0.09% | 2, 4, 8, 16 m |
| 19100115 | tallest | 12.3 | 18,437 | 12,278 | 10,153 | 7,990 | 1.82 | 2,760,445 | 2,848,876 | 0.97 | 0.03% | 0.03% | 2, 4, 8, 16 m |
| 19100045 | suburban | 6.3 | 20,127 | 17,084 | 14,137 | 10,252 | 1.42 | 994,900 | 997,685 | 1.00 | 0.01% | 0.02% | 2, 4, 8, 16 m |
| 10104009 | small town | 2.3 | 6,740 | 7,906 | 6,639 | 4,330 | 1.02 | 68,979 | 199,901 | 0.35 | 0.04% | 0.05% | 2, 4, 8, 16 m |
| 10501002 | sparsest | 8,569.8 | 6,949 | 5,134 | 4,118 | 3,194 | 1.69 | 216,755 | 309,888 | 0.70 | 0.00% | 0.03% | 8, 16 m |

V3 counts are polygons whose centre point (the V3 `longitude_latitude` property) lies in the
ward, at three confidence cuts. Spreads are the largest gap from the finest scale run. The 2
and 4 m passes were skipped for the 8,570 km² ward (interactive time limits).

## What this shows

1. **Count and volume do not depend on the reduction scale.** Across the scales run (2 to
   16 m for four wards, 8 and 16 m for the Karoo ward) they moved by at most 0.12% (count) and
   0.09% (volume). The 8 m choice made for cost in T1.2 is safe for these two features. A live
   regression test (`tests/ee/test_scale_stability.py`, run with `WARDPOP_LIVE_EE=1`) fails if
   count or volume on the Cape Town test box moves more than 1% between 2 and 16 m. It passed
   on 15 November.
2. **Built area does depend on scale, a lot where buildings are small or scattered.** Built
   area at threshold 0.5 (m²):

   | Ward | Type | 2 m | 4 m | 8 m | 16 m | 8 m against 2 m |
   |---|---|---|---|---|---|---|
   | 19100087 | densest | 374,619 | 368,550 | 352,810 | 281,201 | -5.8% |
   | 19100115 | tallest | 2,799,460 | 2,790,855 | 2,760,445 | 2,581,509 | -1.4% |
   | 19100045 | suburban | 1,012,825 | 1,011,806 | 994,900 | 852,909 | -1.8% |
   | 10104009 | small town | 117,054 | 106,138 | 68,979 | 16,622 | -41.1% |
   | 10501002 | sparsest | not run | not run | 216,755 | 97,583 | |

   The threshold is applied to presence averaged over the pixel, so a small building surrounded
   by open ground falls below 0.5 once the pixel is large enough. The extract's built area is
   therefore an 8 m quantity, and in small-town and rural wards it undercounts built-up land
   (0.35 and 0.70 of the V3 footprints here). The same effect shows in the hand-count boxes
   below, including the dense informal box (8 m is 0.84 and 0.87 of 0.5 m). Count and volume
   are averages times area and do not have this problem, so they are the more trustworthy
   building features wherever buildings are small or scattered.
3. **The raster counts more buildings than the V3 polygons, by a ratio that depends on the
   place.** Against V3 at confidence 0.70 the raster is 1.02 times higher in the small town and
   1.82 times higher in central Cape Town; against V3 at 0.65 it runs from 0.85 (the small town,
   where V3 counts more) to 1.50. The causes are not tested here. Possible ones: the fractional
   count models buildings the polygon detector kept below its confidence cut, and a large block
   is one polygon but may count as several buildings in the raster. Neither number is a literal
   building count, and the gap between them varies with settlement type.
4. **Threshold 0.5 makes built area closest to the V3 footprints, at every scale and every V3
   cut tested.** Median over the wards of |log(raster built area / V3 footprint area)|, best
   per row in bold:

   | Scale | V3 cut | Wards | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 |
   |---|---|---|---|---|---|---|---|---|
   | 2 m | 0.65 | 4 | 0.258 | 0.153 | **0.057** | 0.570 | 1.303 | 2.054 |
   | 2 m | 0.70 | 4 | 0.346 | 0.171 | **0.037** | 0.496 | 1.229 | 1.980 |
   | 2 m | 0.75 | 4 | 0.556 | 0.308 | **0.177** | 0.355 | 1.087 | 1.839 |
   | 4 m | 0.65 | 4 | 0.276 | 0.165 | **0.059** | 0.644 | 1.485 | 2.250 |
   | 4 m | 0.70 | 4 | 0.365 | 0.182 | **0.030** | 0.570 | 1.411 | 2.176 |
   | 4 m | 0.75 | 4 | 0.574 | 0.309 | **0.168** | 0.429 | 1.270 | 2.035 |
   | 8 m | 0.65 | 5 | 0.278 | 0.183 | **0.082** | 0.789 | 1.244 | 1.858 |
   | 8 m | 0.70 | 5 | 0.386 | 0.137 | **0.032** | 0.717 | 1.175 | 1.788 |
   | 8 m | 0.75 | 5 | 0.540 | 0.199 | **0.150** | 0.626 | 1.047 | 1.661 |

   The match is a median over few wards. Per ward at 8 m (V3 cut 0.70), built area over
   footprint at 0.5 is 1.00, 0.97, 1.00, 0.35 and 0.70: it matches in the three Cape Town
   wards and falls short in the small-town and Karoo wards, where 0.4 would fit better (0.88 and
   0.99). That is the scale effect of point 2, not a better threshold for those places.

## Decision: presence threshold 0.5

Keep 0.5, the value the Western Cape extract already used, so it needs no rerun. It gives the
closest match to the V3 footprint area in all nine scale and cut combinations, and the
thresholds either side are clearly worse (at 8 m and cut 0.70: 0.032 against 0.137 and
0.717). The catalog says presence confidence is uncalibrated, so this is a choice made against
V3, not a probability.

What the threshold does: a pixel counts as built when the model's confidence that it is part of
a building, averaged over the 8 m pixel, is at least 0.5; built area is the area of those
pixels. It changes built area, mean height (volume / built area in version 2, built volume /
built area from version 3) and the 90th-percentile height
(taken over built pixels). It does not change count or volume.

**Open question for R1.** Built area at 8 m is unreliable in small-town and rural wards (point
2). A threshold-free alternative, presence times area summed over the ward, would be scale-free
like count and volume; it is not a footprint area, but it could replace or sit beside built
area. Adding it means rerunning the extract (about 5 EECU-hours for the Western Cape).

## Hand count on imagery (low confidence)

Two 126 m by 126 m boxes, one Esri World Imagery tile each at zoom 18 (about 0.5 m per pixel,
imagery date not shown), counted by eye by Claude from screenshots. They are sample boxes, not
whole wards: the smallest Western Cape wards hold about 1,800 to 2,900 buildings each. Box B is
in a ward outside the five. `wardpop ee check-buildings` recomputes the product numbers for both
boxes (`hand_count_boxes` in the JSON).

| Box | Ward | Raster count (0.5 m / 8 m) | V3 ≥ 0.65 / 0.70 / 0.75 | Hand count |
|---|---|---|---|---|
| A, small-town street | 10407005 | 59.9 / 60.0 | 56 / 52 / 44 | about 35 (30 to 45) |
| B, dense informal housing | 10204014 | 181.4 / 180.8 | 177 / 149 / 89 | about 80 to 150, not reliably countable |

The hand-count point estimates are below the raster and below V3 at 0.65; the ranges overlap V3
at 0.75 (and at 0.70 in box B). Small outbuildings are hard to see at 0.5 m, trees hide roofs,
and the imagery date is unknown. In box B roofs touch and individual structures cannot be
separated at this resolution. This is weak evidence. A person should redo it with a zoomable
viewer (Google Earth or the Code Editor) during T1.7, where Ubayd looks at wards on imagery
anyway. It does not change the decision above.

## Cost

The five-ward check and the two boxes ran interactively (about two minutes per run). Interactive
EECU is not reported per request, so it is not in the EECU log. The JSON output is a diagnostic
file, not a pipeline table, so it has no pandera schema.

# Version 3 band check (T1.9)

Decisions F4 and F5. Version 3 of the buildings extract adds two bands to the same reduction:

- `building_volume_built_m3`: modelled height times pixel area, summed over built pixels only
  (presence averaged to 8 m at least 0.5). The masked partner of `building_volume_m3`.
- `presence_area_m2`: presence confidence times pixel area, summed over the ward with no
  threshold. A weighted area, not a footprint area.

`height_mean_m` becomes built volume over built area, the mean height of built pixels. The band
list is frozen from version 3.

## Marks, written before the run

`uv run wardpop ee check-bands` reads every extract column at 2, 4, 8 and 16 m on eight wards:
the five T1.3 wards above, plus 10502004, 10102006 and 10405011 (the three highest ratios of
unmasked volume to GHSL volume in R1 Finding 2). Wards over 500 km² run at 8 and 16 m only. It
uses the extract's own image and reducer (`band_sums` in `wardpop.ee.client`).

- `presence_area_m2` is an average times area, like count and volume, so it is held to the same
  mark: at most 1% from the finest scale run, in every ward. If it fails, it is described as an
  8 m quantity, like built area.
- `building_volume_built_m3` and `height_p90_m` use the 0.5 threshold on averaged presence, so
  they are expected to move with scale, as built area does. Their spreads are recorded, not
  judged. They are 8 m quantities.
- No mark is set for the share of unmasked volume outside built pixels. It is reported as
  measured.

## Results (16 November 2026)

`data/interim/ee/buildings-band-check.json`, git-ignored. Change from the finest scale run, in
percent. The Cape Town and small-town wards ran at 2, 4, 8 and 16 m, so their finest scale is
2 m. The four wards over 500 km² ran at 8 and 16 m only, so their 16 m column is measured from
8 m and their other columns are empty.

| Ward | Type | Band | 4 m | 8 m | 16 m |
|---|---|---|---|---|---|
| 19100087 | densest | count / volume / presence area | -0.01 / -0.01 / -0.01 | -0.04 / -0.03 / -0.04 | -0.12 / -0.09 / -0.11 |
| | | built area / built volume / p90 height | -1.6 / -2.4 / -2.3 | -5.8 / -8.9 / -7.4 | -24.9 / -29.6 / -12.7 |
| 19100115 | tallest | count / volume / presence area | 0.00 / 0.00 / 0.00 | 0.01 / -0.01 / 0.00 | 0.03 / -0.03 / -0.02 |
| | | built area / built volume / p90 height | -0.3 / -1.2 / -1.2 | -1.4 / -4.8 / -3.5 | -7.8 / -14.5 / -7.2 |
| 19100045 | suburban | count / volume / presence area | 0.00 / 0.00 / 0.00 | -0.01 / 0.01 / 0.00 | -0.01 / 0.02 / -0.01 |
| | | built area / built volume / p90 height | -0.1 / -1.6 / -2.5 | -1.8 / -6.7 / -5.5 | -15.8 / -23.9 / -13.3 |
| 10104009 | small town | count / volume / presence area | -0.02 / -0.03 / -0.02 | -0.01 / -0.04 / -0.03 | -0.04 / -0.05 / -0.05 |
| | | built area / built volume / p90 height | -9.3 / -10.5 / -1.2 | -41.1 / -43.1 / -7.6 | -85.8 / -86.3 / -15.9 |
| 10501002 | sparsest | count / volume / presence area | | | 0.00 / -0.03 / 0.00 |
| | | built area / built volume / p90 height | | | -55.0 / -58.0 / -5.1 |
| 10502004 | high volume ratio | count / volume / presence area | | | 0.04 / -0.08 / 0.01 |
| | | built area / built volume / p90 height | | | -70.5 / -69.8 / -0.8 |
| 10102006 | high volume ratio | count / volume / presence area | | | 0.00 / 0.00 / 0.01 |
| | | built area / built volume / p90 height | | | -33.3 / -33.9 / -0.4 |
| 10405011 | high volume ratio | count / volume / presence area | | | -0.01 / 0.00 / 0.00 |
| | | built area / built volume / p90 height | | | -46.0 / -52.7 / -11.2 |

Against the marks:

1. **`presence_area_m2` passes.** Its largest move is 0.11% (densest ward, 2 to 16 m), inside
   the 1% mark in all eight wards. It is scale-stable like count and volume. Count and volume
   repeat the T1.3 spreads exactly (0.12% and 0.09% at most).
2. **Built volume and the 90th percentile height move with scale**, as expected. Built volume
   at 8 m is 4.8% to 8.9% below 2 m in the Cape Town wards and 43% below in the small town,
   slightly more than built area, because edge pixels that drop below the threshold still carry
   height. The 90th percentile at 8 m is 3.5% to 7.6% below 2 m. Both are 8 m quantities and are
   described that way, like built area (decision F3).

Share of unmasked volume outside built pixels at 8 m (1 minus built volume over volume):

| Ward | Type | Outside built pixels | Mean height, version 2 (m) | Mean height, version 3 (m) |
|---|---|---|---|---|
| 19100087 | densest | 40% | 6.2 | 3.7 |
| 19100115 | tallest | 24% | 23.0 | 17.5 |
| 19100045 | suburban | 28% | 7.3 | 5.2 |
| 10104009 | small town | 76% | 13.0 | 3.2 |
| 10501002 | sparsest | 74% | 19.6 | 5.2 |
| 10502004 | high volume ratio | 88% | 54.6 | 6.4 |
| 10102006 | high volume ratio | 74% | 22.4 | 5.8 |
| 10405011 | high volume ratio | 80% | 34.4 | 7.0 |

Mean height version 2 is unmasked volume over built area; version 3 is built volume over built
area (decision F5). The version 2 value of 54.6 m in a Karoo ward with 2.8 buildings per km² was
the fault R1 found. The version 3 mean is below the ward's 90th percentile height in seven of
the eight wards. In 10502004 it is just above (6.4 m against 6.2 m at 8 m), which happens when a
few built pixels are much taller than the rest. The percentile comes from a histogram reducer
and is approximate. Whether anything tall stands in that ward is one of the questions for T1.7.

Even in the densest Cape Town ward 40% of unmasked volume lies outside built pixels. Some of
that is probably building volume at roof edges, in 8 m pixels that average below 0.5 presence;
this was not tested. The rest is height over open ground (`docs/ee-setup.md`: on the test box,
pixels with height above zero covered 533,000 m² against 300,000 m² of built area). So neither
column is simply right: built volume misses edges, and unmasked volume adds open ground. Both columns are kept
and baseline B2 is run with each (decision F15).

An observation, not a decision: presence area is close to the V3 footprint area (confidence
0.70, table above) in the T1.3 wards: 359,129 against 354,197 m² (densest), 2,899,860 against
2,848,876 (tallest), 1,014,906 against 997,685 (suburban), 176,131 against 199,901 (small
town) and 471,867 against 309,888 (sparsest). Built area at 8 m fell to 0.35 of the footprint in
the small town; presence area is 0.88.

### Across the Western Cape

From the version 3 extract, all 406 wards, grouped into octiles of buildings per km² (the
grouping R1 used for volume against GHSL). Share of unmasked volume outside built pixels:

| Octile (sparsest first) | Wards | Buildings per km² | Median share | 10th to 90th percentile | Pooled share |
|---|---|---|---|---|---|
| 1 | 51 | 0.8 to 14.9 | 47% | 39% to 61% | 51% |
| 2 | 51 | 15.2 to 52.9 | 40% | 32% to 54% | 41% |
| 3 | 51 | 53.1 to 342 | 37% | 30% to 51% | 36% |
| 4 | 50 | 348 to 1,013 | 37% | 30% to 48% | 36% |
| 5 | 51 | 1,050 to 1,968 | 34% | 22% to 46% | 28% |
| 6 | 51 | 2,003 to 3,328 | 36% | 28% to 56% | 32% |
| 7 | 51 | 3,379 to 4,889 | 40% | 30% to 53% | 35% |
| 8 | 50 | 4,966 to 11,038 | 39% | 33% to 61% | 39% |

Pooled share is outside volume over total volume within the octile. Over the province it is
36%. The share is highest in the sparsest octile, but it is 28% to 41% everywhere else, and the
third highest single ward is the small-town ward 10104009 (76%), where buildings are small and
few 8 m pixels reach 0.5 presence. So the gap between the two volume columns comes from both
open ground in large wards and the 8 m threshold in towns of small buildings.

After the change, the mean height is above the 90th percentile in 1 of 406 wards (10502004,
discussed above). Under version 2 it was 284 of 406 (R1).

## Version 3 extract checks

- 406 rows, coverage within 2% for every ward, no empty values. Built volume is at most unmasked
  volume in every ward, a check `assemble` now makes on every run.
- The columns version 3 did not change (count, built area, unmasked volume, valid area, 90th
  percentile height) match the version 2 file to within a relative 1.1e-10.
- `wardpop ee local-features --province WC` accepts the 2022 file (version 3) with the stored
  2016 file (version 2). The rebuilt growth and local context tables match the earlier ones to
  within 2.4e-10.
