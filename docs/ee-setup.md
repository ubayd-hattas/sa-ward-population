# Earth Engine setup, limits and measured cost

`wardpop ee upload-wards` and `wardpop ee extract` write assets into the Cloud project set in
`EE_PROJECT` (see `.env.example`). Reading public datasets (`wardpop ee check`) works without
this; writing assets needs the project's asset folder.

## Asset folder (resolved 15 November 2026)

At first the project, though registered for noncommercial use, had no usable asset root:
Earth Engine answered "does not exist or doesn't allow this operation" to `createFolder`,
`listAssets` and `getAsset` on `projects/<project>/assets`. Ubayd created the `wardpop` folder
by hand in the Code Editor, after which uploads and exports worked. If a new project shows the
same error, the [access control guide](https://developers.google.com/earth-engine/guides/access_control)
says creating assets needs the Earth Engine Resource Writer or Admin role and the Earth Engine
API enabled on the project.

## Limits measured while building T1.2

- Earth Engine refuses a request larger than 10,485,760 bytes. 4.9 MB of ward GeoJSON went
  through, 9 MB did not, so uploads go in chunks of at most 3 MB (`EE_UPLOAD_CHUNK_BYTES`).
  Western Cape is 11.3 MB as GeoJSON (4 chunks); Eastern Cape and KwaZulu-Natal are about four
  times that.
- A finished task's status carries `batch_eecu_usage_seconds`. The EECU log
  (`data/interim/ee/eecu-log.csv`, one row per task) records it.
- A table export to an asset fails with "Unable to export features with null geometry". The
  extract therefore gives each row its ward's centroid point. The polygon never leaves, and the
  local CSV has no geometry.
- Uploading the 406 Western Cape wards cost almost nothing (0.004 EECU-seconds per chunk).

## How the building reduction was chosen (cost)

| Method | Where measured | EECU-seconds per km2 | Western Cape projection |
|---|---|---|---|
| Every 0.5 m pixel, presence thresholded natively, averaged to 4 m (`reduceResolution`) | Cape Town, 2,441 km2 (failed only at the final write) | 20 | about 720 h |
| Stored coarser levels, read at 4 m | 3 Cape Town wards, 33 km2 | 0.90 | 32.5 h |
| Stored coarser levels, read at 8 m (chosen) | 3 Cape Town wards, 33 km2 | 0.31 | 11.3 h |
| Same, 8 m, as run | Cape Town pilot, 2,441 km2 | 0.18 | |
| Same, 8 m, as run | the other five Western Cape districts, 124,581 km2 | 0.14 | |

The Earth Engine layer stores averaged versions of the 0.5 m pixels at coarser resolutions.
Evaluating the image at 8 m reads those instead of every 0.5 m pixel. On the Cape Town test box
(about 1 km2), building count and threshold-free volume read from those levels at 2 to 8 m
came within 0.1% and 0.04% of the full 0.5 m sum. Built area, which thresholds the averaged
presence, read about 1.5% lower than thresholding 0.5 m pixels, consistently across scales.
Between 4 m and 8 m on three wards, count and volume differed by under 0.02% and built area
by 0.5% to 3%. T1.3 checks scale stability properly and decides the presence threshold.

Volume is the modelled building height times area, summed over the ward without a presence
threshold (the height band is not zero outside buildings: on the test box, pixels with height
above zero covered 533,000 m2 against 300,000 m2 of built area). In version 2 the mean height
was this volume divided by built area. Version 3 divides built volume instead (decision F5).

## Western Cape run, 15 November 2026 (method version 2, threshold 0.5, 8 m)

| Batch | Wards | EECU-seconds |
|---|---|---|
| CPT (pilot) | 116 | 447 |
| DC1 | 47 | 4,535 |
| DC2 | 101 | 3,006 |
| DC3 | 40 | 1,703 |
| DC4 | 87 | 3,014 |
| DC5 | 15 | 5,451 |
| Total | 406 | 18,157 (5.04 h) |

Result: `data/interim/ee/buildings_2022_WC.csv`, 406 rows, coverage 1.00 for every ward, no
empty values; 4.44 million fractional buildings and 278 km2 of built area in total.
Projection for all 4,468 wards at the Western Cape rate: about 47 EECU-hours for this one
feature group.

EECU used this month (November 2026), from the log: 18.65 h, of which 13.6 h was the failed
first run with the 0.5 m method.

## Western Cape run, 16 November 2026 (method version 3, threshold 0.5, 8 m)

Task T1.9 (decision F4). Same image and reducer as version 2, with two more bands
(`building_volume_built_m3`, `presence_area_m2`). Cape Town ran alone first, against a stop
mark of 581 EECU-seconds (1.3 times its version 2 cost).

| Batch | Wards | EECU-seconds | Version 2 | Ratio |
|---|---|---|---|---|
| CPT (run first) | 116 | 545 | 447 | 1.22 |
| DC1 | 47 | 5,908 | 4,535 | 1.30 |
| DC2 | 101 | 3,839 | 3,006 | 1.28 |
| DC3 | 40 | 2,190 | 1,703 | 1.29 |
| DC4 | 87 | 3,573 | 3,014 | 1.19 |
| DC5 | 15 | 6,951 | 5,451 | 1.28 |
| Total | 406 | 23,006 (6.39 h) | 18,157 (5.04 h) | 1.27 |

Result: `data/interim/ee/buildings_2022_WC.csv` at version 3, 406 rows, no empty values. The
version 2 file is kept beside it as `buildings_2022_WC.v2.csv` (git-ignored).

At the Western Cape version 3 rate (0.178 EECU-seconds per km²), the 2022 buildings extract for
all 4,468 wards projects to about 60 EECU-hours, against about 47 at version 2. The plan's 42 to
55 hours for the other eight provinces scales to about 53 to 70.

EECU logged this month after this run: 68.43 h (62.04 before it).

The interactive band check (`wardpop ee check-bands`, eight wards, 2 to 16 m) is not in the log.

## Western Cape 2016 at 16 m, 16 November 2026 (T2.1a, decision F9)

| Batch | Wards | EECU-seconds |
|---|---|---|
| CPT | 116 | 129 |
| DC1 | 47 | 1,616 |
| DC2 | 101 | 966 |
| DC3 | 40 | 590 |
| DC4 | 87 | 1,071 |
| DC5 | 15 | 2,119 |
| Total | 406 | 6,489 (1.80 h) |

Result: `buildings_2016_WC_s16.csv`, used only for the 16 m check, which passed
(`docs/notes/scale-check-16m.md`). National projection at this rate: about 17 EECU-hours.

EECU logged this month after this run: 70.23 h. No national extraction in November (O1).

## What the quota counts (read 16 November 2026)

The [noncommercial tiers page](https://developers.google.com/earth-engine/guides/noncommercial_tiers) says the monthly quota covers batch and online use together. Over the limit, work still runs but slower and with fewer workers. Our EECU log records batch tasks only, so its total is a floor. Interactive checks and live tests are not in it, and V3 polygon tasks report about 0 while running for 5 to 90 minutes.

So the guard stops at 110 logged hours, 10 below our own cap of 120 (decision C2). The real figure is in Cloud Console under Monitoring, Metrics Explorer, resource "Earth Engine Cloud Project", metric "Completed EECU-seconds", which can be grouped by `compute_type` (`online`, `batch`, `highvolume`). See the [monitoring guide](https://developers.google.com/earth-engine/guides/monitoring_usage). Google marks these metrics as preview.

Monthly readings (task T0.9, Ubayd, on the first of each month):

| Month | Log, batch (h) | Google's count, all use (h) | Read on |
|---|---|---|---|
| November 2026 | 70.23 on 16 Nov (after T2.1a) | 60.64 (218,294 of 540,000 EECU-seconds, 40.42%) | 16 Nov 2026 |

The November reading came from Cloud Console, IAM & Admin, Quotas, row "Noncommercial
EECU-seconds per month", read by Ubayd on 16 November 2026. That row gives one total, not
a split by `compute_type`, so the batch and online columns of the original table are merged
into one. The quota itself is 540,000 EECU-seconds, which is the 150 hours of decision C1.

Our log runs about 9.6 hours above Google's count (70.23 against 60.64). The log is the
higher figure, so it is the conservative one: the 110-hour guard stays on our own log
(decision C9). We do not know why the two differ. Possible reasons, none checked: the quota
counter may lag behind finished tasks, or it may not charge the 13.6 hours of the failed
first run on 15 November in the same way. Next month's reading on 1 December shows whether
the gap persists.

This is the first reading decision C8 asked for. With O1 answered (no national extraction
in November), C8 is met, and the national 2022 extract starts on 1 December (T2.1b).

## Earlier interactive checks

- Three live wards (two in Cape Town, one west of 18 degrees east) gave the same results in
  UTM 34S and 33S to within 0.01%, and valid-pixel area equal to ward area.
- Earth Engine's area for those wards was 3e-4 to 5e-4 above the stored `area_km2`. Upload
  verification allows 0.2%.

Asset paths in logs, reports and the metadata JSON are relative to the asset root, so the
project ID does not appear in them.
