# Pilot exploration, Western Cape (T1.7, automated)

Written 16 November 2026. Ubayd chose to skip the hands-on notebook for T1.7. This is a short
automated version of the parts that need no imagery. The imagery parts (looking at wards on
satellite images, the two hand recounts, a first guess at settlement-type thresholds) were not
done.

Nothing here changes the method. The trend line below is fitted on all 406 wards only to
describe the scatter. It is not a baseline, it feeds no model, fold, threshold or feature
choice (decisions M14, M15), and its numbers are not results.

**Rerun:** `uv run python scripts/pilot_eda.py`

**Inputs:** `data/processed/features.parquet` (T1.6, 406 Western Cape wards, buildings extract
version 3, built 16 Nov 2026) and `data/interim/ward_population_2022.parquet` (Stats SA Ward
Level Small Area Population Estimates 2022 on the 2020 wards, from the files Ubayd downloaded
on 15 Nov 2026, see `data/raw-manifest.json`). Joined on `ward_id` and `boundary_year`; every
ward matched.

**Figures:**

- `figures/pilot-population-vs-building_volume_m3.png`: population against unmasked volume.
- `figures/pilot-population-vs-building_volume_built_m3.png`: population against volume over
  built pixels.

Both are log-log scatters with the least-squares line on log10 of both axes. The numbered
orange points are the ten wards furthest from the line, ranked as in the table below.

## The line explains little of the spread

| Volume column | Slope (log10 on log10) | Residual SD (log10) |
|---|---|---|
| `building_volume_m3` (unmasked) | 0.32 | 0.32 |
| `building_volume_built_m3` | 0.29 | 0.32 |

The standard deviation of log10 ward population itself is 0.35. A straight line on either
volume column brings it down only to 0.32. The slopes are far below 1: ten times the volume goes
with about twice the people.

This is the same fact that made R1 add baseline B0b (decision M7). Wards are drawn to hold
similar numbers of people (median 10,538 here), while building volume per ward ranges over
nearly three orders of magnitude. So ward population on its own carries little signal for
volume to explain. The model target is log density (M1), where ward area does most of the
work, and M7b already bans quoting R² there. Read together: the pilot model has to beat "every
ward has the training median" and the gap may be small.

People per building (Stats SA 2022 population over the fractional building count) across the
406 wards: 10th percentile 0.79, quartiles 1.09, 1.54 and 2.41, 90th percentile 3.22. The count
includes outbuildings and sheds, so this is not household size.

## The ten wards furthest from the line

Nine of the ten are the same for both columns. Factor is population over the line's value at
that ward's volume: below 1 means fewer people than the line, above 1 more.

| Rank (unmasked, built) | Ward | Municipality | Population | Factor (unmasked, built) | Buildings | People per building | Area (km²) | Mean height (m) |
|---|---|---|---|---|---|---|---|---|
| 1, 1 | 10204008 | WC024 | 340 | 0.037, 0.033 | 610 | 0.56 | 0.8 | 9.9 |
| 2, 2 | 10204009 | WC024 | 1,325 | 0.106, 0.097 | 1,326 | 1.00 | 0.8 | 12.5 |
| 3, 3 | 10405001 | WC045 | 1,732 | 0.154, 0.145 | 2,889 | 0.60 | 9.7 | 5.7 |
| 4, 4 | 19100114 | CPT | 95,827 | 6.11, 6.62 | 40,766 | 2.35 | 13.4 | 3.8 |
| 5, 5 | 19100095 | CPT | 81,243 | 5.89, 6.46 | 30,584 | 2.66 | 8.1 | 3.3 |
| 6, 6 | 19100104 | CPT | 81,656 | 5.60, 5.54 | 20,437 | 4.00 | 5.0 | 5.4 |
| 7, 8 | 19100101 | CPT | 83,235 | 5.50, 5.46 | 27,460 | 3.03 | 4.7 | 4.8 |
| 8, 9 | 19100108 | CPT | 82,424 | 5.28, 5.21 | 27,537 | 2.99 | 6.4 | 4.1 |
| 9, none | 10501002 | WC051 | 2,523 | 0.19, not in top ten | 6,949 | 0.36 | 8,569.8 | 5.2 |
| 10, 10 | 19100085 | CPT | 93,829 | 5.21, 5.20 | 27,280 | 3.44 | 5.6 | 5.7 |
| none, 7 | 19100099 | CPT | 68,825 | not in top ten, 5.53 | 33,524 | 2.05 | 6.6 | 3.8 |

What the numbers suggest. These are guesses from the table, not from imagery:

- **Below the line.** Two small central wards in WC024 (0.8 km² each, mean building height
  10 to 12 m, at most one person per building) look like a commercial or institutional centre
  with few residents. 10405001 has fewer people than buildings, which would fit many outbuildings
  per home or many homes standing empty in February 2022 (holiday houses, for example). 10501002 is an 8,570 km² Karoo ward where most
  buildings are probably farm structures.
- **Above the line.** Seven Cape Town wards with 69,000 to 96,000 people in 5 to 13 km², low
  mean heights (3.3 to 5.7 m) and 2 to 4 people per building. Dense single-storey housing,
  possibly with informal or backyard dwellings, holds more people per cubic metre than the
  provincial line expects. These are areas where a buildings-only estimate and Stats SA's
  figure can be expected to differ.

## Ward 10502004: mean height above the 90th percentile

The question from the buildings note: in this ward `height_mean_m` (6.40 m, built volume over
built area) is above `height_p90_m` (6.21 m). It is the only one of 406 wards where that
happens.

| Quantity | Value |
|---|---|
| Population (Stats SA 2022) | 7,021 |
| Area | 776 km² |
| Mean slope | 16.3° |
| Fractional building count (raster) | 2,169 |
| V3 polygons at confidence 0.70 or more | 1,616 |
| Built area at 8 m | 78,897 m², about 1,233 pixels of 64 m² |
| Unmasked volume over built volume | 8.5 |
| GHSL 2020 mean height (volume over surface) | 3.95 m |

A mean above the 90th percentile is possible. If the bottom 90% of built pixels were all at the
90th percentile (the most they can be), the top 10% would still have to average at least
(6.40 - 0.9 × 6.21) / 0.1 = 8.1 m. With a more usual spread below the percentile, about 120
pixels averaging 15 to 30 m would do it. Two things make that plausible here: the percentile
comes from Earth Engine's histogram reducer and is approximate, and the ward is steep, where
modelled height can pick up terrain. GHSL's mean height for the same ward is 3.95 m, which
points the same way: the tall pixels are more likely an artefact than tall buildings. Whether
anything tall stands there can only be settled on imagery, which this task did not look at.

No action follows. It is one ward, `height_mean_m` and `height_p90_m` are both 8 m quantities
(F17), and the feature list is fixed.

## Flags for the next review (RP)

Recorded for the reviewer. None of these changes a decision.

1. **Ward 10204008 has 340 people.** That is the smallest Western Cape ward by a factor of
   about four (the next is its neighbour 10204009 at 1,325). With 610 buildings and a 9.9 m mean
   height it will sit far from any buildings-based estimate. Worth looking at on imagery before
   the pilot site shows it, and the site copy for it must use the wording in
   `responsible-ai.md` ("areas where independent estimates differ").
2. **Cape Town wards are about four times the size of the rest.** Median ward population is
   36,410 in Cape Town and 6,014 to 10,012 in the five other districts; the largest ward outside
   Cape Town has 19,590 people. Under the pilot scheme (leave one district out), B0b predicts
   every Cape Town ward from the other districts' median, so the pilot B0b row will be weak on
   that fold and any "model beats B0b" margin will come mostly from Cape Town. The model itself
   is less exposed: on log density, every held-out district's wards fall inside the range of
   the other five, except one DC2 ward just above it (45,515 against 40,974 people per km²)
   and two DC5 wards below it.
3. **The volume line explains little of the spread** in ward population (residual SD 0.32
   against 0.35, above). This is the risk the plan already lists ("the pilot model does not
   beat B0b"). Nothing to change; worth having in mind when reading the T2.3 and T3.0 tables.
4. **Ward 10502004** is explained above as most likely a few tall pixels on steep ground. No
   imagery check was made.

Not done from the original T1.7 row: imagery for ten wards and for 10102006 and 10405011, the
two hand recounts in a zoomable viewer, the plot of population against area, and a first guess
at settlement-type thresholds. T3.5 sets the thresholds later, from building features only.
