# Buildings check (T1.3)

Checked 15 November 2026 with `uv run wardpop ee check-buildings` (results in
`data/interim/ee/buildings-check.json`, git-ignored). Everything is from the 2022 Open Buildings
2.5D Temporal layer (the raster) and the Open Buildings V3 polygons, on 2020 wards, using the
same image definitions as the extract (method version 2, see `docs/ee-setup.md`).

## The five wards

Picked by fixed rules from the Western Cape extract, so the choice can be repeated
(`wardpop.ee.checks.pick_wards`):

- **densest:** highest buildings per km² in the province (19100087, Cape Town).
- **tallest:** highest 90th-percentile height (19100115, central Cape Town).
- **suburban:** the Cape Town ward nearest the metro's median density (19100045).
- **small town:** the non-metro ward under 5 km² nearest that group's median density (10407005).
- **sparsest:** lowest buildings per km² (10501002, 8,570 km² in the Karoo).

| Ward | Type | Area km² | Raster count (8 m) | V3 ≥ 0.65 | V3 ≥ 0.70 | V3 ≥ 0.75 | Raster / V3 ≥ 0.70 | Built area, threshold 0.5 (m²) | V3 footprint ≥ 0.70 (m²) | Built / footprint | Count spread across scales | Volume spread |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 19100087 | densest | 1.0 | 11,505 | 9,762 | 8,261 | 6,206 | 1.39 | 352,810 | 354,197 | 1.00 | 0.12% (2, 4, 8, 16 m) | 0.09% |
| 19100115 | tallest | 12.3 | 18,437 | 12,278 | 10,153 | 7,990 | 1.82 | 2,760,445 | 2,848,876 | 0.97 | 0.03% (2, 4, 8, 16 m) | 0.03% |
| 19100045 | suburban | 6.3 | 20,127 | 17,084 | 14,137 | 10,252 | 1.42 | 994,900 | 997,685 | 1.00 | 0.01% (2, 4, 8, 16 m) | 0.02% |
| 10407005 | small town | 1.5 | 4,461 | 4,411 | 3,940 | 3,313 | 1.13 | 172,854 | 205,063 | 0.84 | 0.08% (2, 4, 8, 16 m) | 0.07% |
| 10501002 | sparsest | 8,569.8 | 6,949 | 5,134 | 4,118 | 3,194 | 1.69 | 216,755 | 309,888 | 0.70 | 0.00% (8, 16 m) | 0.03% |

V3 counts are polygons whose centre point (the V3 `longitude_latitude` property) lies in the
ward, at three confidence cuts. The 2 and 4 m passes were skipped for the 8,570 km² ward
(interactive time limits).

## What this shows

1. **Count and volume do not depend on the reduction scale.** Across 2, 4, 8 and 16 m they
   moved by at most 0.12% (count) and 0.09% (volume) in all five wards. The 8 m choice made
   for cost in T1.2 is safe for these two features. A live regression test
   (`tests/ee/test_scale_stability.py`, run with `WARDPOP_LIVE_EE=1`) fails if count or volume
   on the Cape Town test box moves more than 1% between 2 and 16 m. It passed on 15 November.
2. **The raster counts more buildings than the V3 polygons, by a ratio that depends on the
   kind of place.** Against V3 at confidence 0.70 the raster is 1.13 times higher in the small
   town and 1.82 times higher in central Cape Town; against V3 at 0.65 it is 1.01 to 1.50
   times higher. Two causes are likely but not tested here: the raster's fractional count
   spreads one building across neighbouring pixels and models buildings the polygon detector
   kept below its confidence cut; and large blocks of flats or offices are one polygon but may
   be several "buildings" in the raster. The practical point is that neither number is a census
   of buildings, and the gap between them is itself information about settlement type. The
   model should not treat raster count as a literal building count.
3. **The presence threshold 0.5 makes built area match the V3 footprints in the typical
   ward.** For each threshold, the median over the five wards of |log(raster built area / V3
   footprint area)|:

   | Threshold | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 |
   |---|---|---|---|---|---|---|
   | Median absolute log ratio | 0.412 | 0.243 | 0.032 | 0.717 | 1.175 | 1.788 |

   0.5 is far better than its neighbours (0.032 against 0.243 and 0.717). Built area per
   footprint at 0.5 is 1.00, 0.97, 1.00, 0.84 and 0.70 across the five wards.
4. **Built area is weakest in sparse places.** In the small town (0.84) and the Karoo ward
   (0.70), built area at 8 m falls short of the footprints. Isolated small buildings are
   averaged with empty ground in an 8 m pixel, so their averaged presence drops below 0.5.
   Count and volume do not threshold and do not have this problem. So count and volume are the
   more trustworthy building features in rural wards, and built area is a dense-area feature.

## Decision: presence threshold 0.5

Keep 0.5, the value the Western Cape extract already used, so it does not need rerunning.
Reasons: it is the threshold at which raster built area matches the independent V3 footprint
area best (point 3); the thresholds either side are about 8 and 22 times worse; and the
features most exposed to the threshold's weakness in sparse places (point 4) are not the ones
the model leans on most. The catalog says presence confidence is uncalibrated, so this is a
choice made against V3, not a probability.

What the threshold does, in one sentence: a pixel counts as built when the model's confidence
that it is part of a building (averaged over the 8 m pixel) is at least 0.5, and built area is
the area of those pixels. It changes built area, mean height (volume / built area) and the
90th-percentile height (taken over built pixels). It does not change count or volume.

## Hand count on imagery (low confidence)

Two 126 m by 126 m boxes, one Esri World Imagery tile each at zoom 18 (about 0.5 m per pixel,
imagery date not shown), counted by eye by Claude from screenshots of the tiles:

| Box | Ward | Raster count (0.5 m and 8 m) | V3 ≥ 0.65 / 0.70 / 0.75 | Hand count |
|---|---|---|---|---|
| A, small-town street | 10407005 | 59.9 / 60.0 | 56 / 52 / 44 | about 35 (30 to 45) |
| B, dense informal housing | 10204014 | 181.4 / 180.8 | 177 / 149 / 89 | about 80 to 150, not reliably countable |

The hand counts sit below both products. Small outbuildings and backyard structures are hard to
see at 0.5 m, trees hide roofs, and the imagery date is unknown. In box B, roofs touch and
individual structures cannot be separated at this resolution. This check is weak evidence and
should be redone by a person with a zoomable viewer (Google Earth or the Code Editor) during
T1.7, where Ubayd looks at wards on imagery anyway. It does not change the decision above.

## Cost

The five-ward check ran interactively (about two minutes). Interactive EECU is not reported
per request, so it is not in the EECU log.
