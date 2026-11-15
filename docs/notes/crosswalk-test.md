# Crosswalk test (T1.8)

## Definitions fixed before counting

Written and committed on 15 November 2026, before any building count per piece existed. The
pass marks come from `docs/method.md` section 3b and are not changed here; this section only
pins down the terms that section leaves open. The test runs once. If it fails, `method.md`
already says what happens: no census-history table, and the census-informed model is dropped.
Any later rerun with a changed rule, scale or weight year is post hoc and will be labelled so.

**Pieces.** Wards of two vintages are cut against each other in EPSG:4326, from the stored
`wards_<year>.parquet` tables. Only polygonal parts are kept. To count buildings once, all three
vintages are cut together into atoms (each atom lies in exactly one 2011, one 2016 and one 2020
ward). A pair's piece is the union of the atoms with the same two ward codes, and its building
count is the sum of their counts. Areas are measured in `config.EQUAL_AREA_CRS`.

**Building count.** The 2016 Open Buildings 2.5D Temporal layer, `building_fractional_count`
summed per atom, read from the stored coarser levels at 8 m (method version 2, as in the
extract), in the UTM zone of each batch. Coverage (pixels where the layer has data) is reported
per batch and must be at least 98% of the counted area.

**Amendment, 15 November 2026, after the Cape Town pilot and before any national count or
test statistic: count at 16 m, not 8 m.** The pilot (1,603 Cape Town atoms, 2,441 km²) cost
0.402 EECU-seconds per km² at 8 m, which projects to about 128 EECU-hours for the 1.15 million
km² to count and would take the month past its 120-hour cap. Dropping slivers barely changed
the cost (0.389), so cost follows area. At 16 m the same atoms (slivers left out for the
comparison) cost 0.094 EECU-seconds per km², a quarter, and their total changed by 0.02%
(2,062,059 against 2,062,428) with a median per-atom difference of 0.07%. T1.3 had already
shown ward building counts move under 0.12% between 2 and 16 m. The pilot also showed the atoms
add up: summed per 2020 ward they match a direct count of the whole ward to a median 0.003%
(largest 0.17%, 116 wards), and slivers under 1 ha hold 0.02% of the buildings. Nothing else in
this section changes, and the pass marks are untouched.

**Amendment, 15 November 2026, after a pre-test code review and before the test runs: drop
atoms that lie outside their labelled wards.** One atom (`a27988`, 580,835 m² in KwaZulu-Natal)
came out of the geometry library labelled with a 2016 ward it does not touch (a faulty
intersection; the same area is already covered by its correct neighbour `a27995`). A national
scan of every atom of 100 m² or more found no other material case: the next largest area outside
a labelled ward was 3,168 m² on a 1,066 km² atom. Rule: an atom with more than 1% of its area
outside any of its three labelled wards is dropped before weights are built, and the dropped
atoms are listed in the report. It affects at most 2 of the changed 2016 wards in the test and
cannot change a national or municipal total.

**Unchanged ward.** For a pair (old vintage to new vintage), an old ward is unchanged when one
new ward differs from it by less than 10,000 m² (1 ha) of symmetric difference. Its whole value
goes to that new ward with weight 1, and its pieces are not counted. Why 1 ha: the number of
best-matching pairs under a threshold barely grows between 1,000 and 10,000 m² (2011 to 2016:
1,125 to 1,146 of 4,277; 2016 to 2020: 1,590 to 1,610 of 4,392), so that range separates
re-digitised boundaries from real changes. An absolute rule, because a share of area would hide
whole towns in large rural wards (0.1% of an 8,570 km² ward is 8.6 km²).

**Weights for a changed ward.** Each piece gets its building count divided by the sum over the
old ward's pieces. If those pieces hold fewer than 1 building in total, area weights are used
instead (and the number of such wards is reported). An atom under 1 ha for which Earth Engine
returns no value counts as 0; a larger atom with no value stops the run. Every old ward's
weights sum to 1.

**The test (2011 wards to 2016 wards).** Census 2011 persons on the 2011 wards
(`persons_2011` in `census_1996_2011_on_2011wards`) are carried to the 2016 wards and compared
with Stats SA's own Census 2011 persons on the 2016 wards (`persons_2011` in
`census2011_on_2016wards`). Errors are relative to Stats SA's figure.

1. National total: within 0.1%.
2. Municipal totals: every 2016 municipality (`wards_2016.muni_code`) within 0.1%.
3. Changed 2016 wards: those with no 2011 ward within 1 ha (the unchanged rule above, from the
   2016 side). Median absolute error under 5%, and at least 90% of them within 15%. Wards where
   Stats SA's figure is 0 are left out of relative errors and counted separately.
4. Households, as shares: Census 2011 dwellings on the 2011 wards (`dwellings_2011`, counted
   in households) are carried to the 2016 wards. Each changed 2016 ward's share of its 2016
   municipality's total is compared with its share of Stats SA's household heads on the 2016
   wards (`household_heads_2011`), with the same two thresholds as item 3 on the relative error
   of the share.

The crosswalk passes when items 1 to 3 pass. That decides whether 2011 population is carried to
the 2020 wards and whether the census-informed model goes ahead. Item 4 decides, on its own,
whether the dwellings columns are carried. The report lists the 20 changed wards with the
largest absolute errors.

**If it passes.** `processed/census_history_on_2020wards.parquet` gets 2011 persons (from the
2016 wards, 2016 to 2020 weights), persons 1996 and 2001 and, if item 4 passes, dwellings 1996,
2001 and 2011 (from the 2011 wards, 2011 to 2020 weights). It also gets the negative-growth
flag (2022 population below carried 2011 population). The flag is computed from the target, so
it is named as reporting-only and a test keeps it out of every feature list.

## Result (run once, 15 November 2026)

**The crosswalk fails the test.** Items 2 and 3 miss their pass marks, so under `method.md`
section 3b no census history is carried to the 2020 wards and the census-informed model is
dropped. The buildings-only model is the whole project. Item 4 also fails, so dwellings would
not have been carried either.

Run with `uv run wardpop crosswalk build` at commit `998b6c8`, after the two amendments above.
The full report and figures are in `data/interim/crosswalk-test-report.txt` and
`crosswalk-test-figures.json` (git-ignored).

| Item | Result | Pass mark | Outcome |
|---|---|---|---|
| 1. National total | carried total equals Stats SA's, gap 0.0000% | within 0.1% | PASS |
| 2. Municipal totals | 50 of 213 municipalities over 0.1%; worst 5.1% (EC123), median gap 0.007%, 90th percentile 0.28% | every municipality within 0.1% | FAIL |
| 3a. Changed 2016 wards: median absolute error | 4.37% over 3,246 wards | under 5% | PASS |
| 3b. Changed 2016 wards: share within 15% | 86.7% | at least 90% | FAIL |
| 4a. Household shares: median absolute error | 5.46% | under 5% | FAIL |
| 4b. Household shares: share within 15% | 82.0% | at least 90% | FAIL |

Inputs and housekeeping: 55,415 atoms counted (2016 layer coverage 1.0001 over them); 12,170
atoms dropped by the containment rule, 583,614 m² outside their wards in total, almost all of
it the one faulty atom; no old ward fell back to area weights; every 2016 ward had a Stats SA
figure above 0. All 50 municipalities over 0.1% contain at least one changed ward.

The 20 changed 2016 wards with the largest absolute errors (carried against Stats SA's own
figure; 19 of the 20 are overestimates):

| Ward | Municipality | Error | | Ward | Municipality | Error |
|---|---|---|---|---|---|---|
| 34503007 | NC453 | +188.5% | | 21001007 | EC101 | +82.1% |
| 74202009 | GT422 | +178.7% | | 93608005 | LIM368 | +78.0% |
| 30904006 | NC094 | +135.1% | | 10405001 | WC045 | +76.6% |
| 21008012 | EC108 | +134.1% | | 10408009 | WC048 | +74.3% |
| 41801002 | FS181 | +110.2% | | 10103007 | WC013 | +66.4% |
| 10204009 | WC024 | +102.6% | | 79700001 | EKU | +63.3% |
| 64005028 | NW405 | +97.5% | | 10502002 | WC052 | +62.5% |
| 10501002 | WC051 | +92.2% | | 10404026 | WC044 | +62.3% |
| 83102012 | MP312 | +88.5% | | 64005034 | NW405 | +61.2% |
| 30708004 | NC078 | +86.5% | | 42001020 | FS201 | -60.0% |

What this does and does not say. The method moves most people to the right place (median
error 4.4%, national total exact), but its tail is too long for the marks fixed in advance,
and municipal totals drift because the building split puts people on the wrong side of
municipal boundaries in some changed wards. Possible reasons, none tested here: the weights use
2016 buildings for 2011 people, so growth between 2011 and 2016 pulls people towards new
building; buildings are not people where an area has many non-residential or empty structures;
and Stats SA's own realignment was built from enumeration-area data, finer than any building
split. The pass marks are not revisited here; whether they were the right marks is a question
for R1, and any rerun would be post hoc and labelled so.

Kept for reference, not for modelling: the weights tables `interim/crosswalk_<old>_to_<new>.parquet`.
