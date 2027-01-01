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
| November 2026 | 70.23 (full month, last task 16 Nov) | 58.85 (about 211,869.8 EECU-seconds, full month, Metrics Explorer) | 5 Dec 2026 |
| December 2026 | 0.00 (no tasks by 5 Dec) | 0.0003 (1 of 540,000 EECU-seconds, quota row) | 5 Dec 2026 |
| December 2026 | 69.65 (after V3, 6 Dec) | 69.70 (250,902 of 540,000 EECU-seconds, 46.46%, quota row) | 7 Dec 2026 |
| December 2026 | 105.87 (full month) | 105.92 (70.61% of 540,000 EECU-seconds, quota row, before the reset) | 1 Jan 2027 |
| January 2027 | 0.00 (no tasks by 1 Jan) | 0.11 (0.07% of 540,000 EECU-seconds, quota row) | 1 Jan 2027 |
| January 2027 | 116.85 (after the 2026-ward count and seven of eight feature jobs) | 117.21 (78.14% of 540,000 EECU-seconds, quota row) | 1 Jan 2027 |

The second December reading (C11) was taken after V3 finished for all 8 provinces, by an agent in Ubayd's Chrome on 7 December 2026, read only, from the same quota row. Google's 69.70 h is close to our log of 69.65 h plus about 0.03 h of finished tasks the log missed, so the V3 polygon tasks cost very little (their wall-clock time was about 10 hours in total). C11 check for land cover: 69.70 + 30.20 h projected = 99.90 h, at most 120 h, so all 8 provinces fit at the projected rates. The rule is still rechecked before each province (step 9); even if every province logged up to its stop mark (39.24 h in total), the sum would be 108.94 h.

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

The two rows read on 5 December 2026 were taken by Ubayd in project `sa-ward-population`.
November's full month from Metrics Explorer (a PromQL increase over the month, so
approximate) is 58.85 h, slightly below the 60.64 h the quota row showed on 16 November.
A monthly total cannot fall, so the likely reason is the approximation in the Metrics
Explorer figure. Not checked.
Google's November figure is 11.38 h below our log, not above it, so the T0.9 stop rule (more
than 5 h above the log) does not apply. December use was 1 of 540,000 EECU-seconds. Other
facts read the same day: the daily EECU limit is unlimited, the read limit is 6,000 requests
per minute, the project is on the Community noncommercial tier with eligibility to 15 May
2028, and no export tasks ran in the 10 days before.

This is the first reading decision C8 asked for. With O1 answered (no national extraction
in November), C8 is met, and the national 2022 extract starts on 1 December (T2.1b).

## Earlier interactive checks

- Three live wards (two in Cape Town, one west of 18 degrees east) gave the same results in
  UTM 34S and 33S to within 0.01%, and valid-pixel area equal to ward area.
- Earth Engine's area for those wards was 3e-4 to 5e-4 above the stored `area_km2`. Upload
  verification allows 0.2% per ward around the chunk's median gap, and the median must lie
  between -0.05% and +0.4% (each ward's own gap, in a chunk of fewer than three wards). Earth Engine measures area on a sphere, so wards read high by about 0.02% at 34.5 S
  and 0.26% at 22 S (Gauteng: 0.15% to 0.22%, 5 Dec 2026).

Asset paths in logs, reports and the metadata JSON are relative to the asset root, so the
project ID does not appear in them.

## T2.1b run order for 1 December 2026

Written on 23 November 2026 from `uv run wardpop ee plan-national --month 2026-12`, run against
the real `data/interim` (Western Cape done for every group, December log at 0 hours). Projections
use the measured rates that command prints with their sources: buildings 2022 at 0.178
EECU-seconds per km² (line 92 above), 2016 at 16 m at 6,489 seconds over the Western Cape (line
110), land cover and the four small groups from R1's compute table (`review-notes/R1.md` lines
108, 114 and 115). "Stop at" is 1.3 times the projection, the mark T1.9 used.

### What Ubayd does first

1. Read November's full-month use in Cloud Console (IAM & Admin, Quotas, row "Noncommercial
   EECU-seconds per month", or Monitoring, Metrics Explorer, "Completed EECU-seconds"). Add a
   row to the monthly readings table above with Google's figure in hours and "1 Dec 2026" in
   the Read on column. Every extract and group command refuses to start until a row read in
   December is there (decision C8, enforced in `wardpop.ee.budget.check_reading`).
2. Compare it with the log's November total (70.23 h). If Google's figure is more than 5 hours
   above the log, stop and tell the next Opus session before anything runs (T0.9).
3. Sign in to Earth Engine in your browser: `uv run earthengine authenticate`. An agent cannot
   do this step.
4. Run `uv run wardpop ee plan-national` and check that it says the T0.9 reading is recorded,
   December's log starts at 0.00 h, and the projected total is about 103 h of 110.

### Commands, in order

Run them one at a time. After each province, open its `.meta.json` and add up the
`eecu_seconds` of its batches (the command also prints the total). Divide by 3,600 and compare
with the projection.

5. Upload the ward polygons for the eight provinces (about 0.004 EECU-seconds per chunk):
   `uv run wardpop ee upload-wards --province EC --province FS --province GT --province KZN --province LIM --province MP --province NC --province NW`
6. Buildings 2022, 8 m, version 3, one province at a time:
   `uv run wardpop ee extract --province <P>`

   | Province | Projected h | Stop at h | Month total after |
   |---|---|---|---|
   | EC | 8.35 | 10.86 | 8.35 |
   | FS | 6.42 | 8.34 | 14.77 |
   | GT | 0.90 | 1.17 | 15.67 |
   | KZN | 4.67 | 6.07 | 20.34 |
   | LIM | 6.22 | 8.08 | 26.56 |
   | MP | 3.78 | 4.92 | 30.34 |
   | NC | 18.44 | 23.97 | 48.78 |
   | NW | 5.19 | 6.74 | 53.96 |

7. Buildings 2016 at 16 m, count and volume (decisions F9 and F19):
   `uv run wardpop ee extract --province <P> --year 2016 --scale 16`

   | Province | Projected h | Stop at h | Month total after |
   |---|---|---|---|
   | EC | 2.35 | 3.06 | 56.31 |
   | FS | 1.81 | 2.35 | 58.12 |
   | GT | 0.25 | 0.33 | 58.37 |
   | KZN | 1.31 | 1.71 | 59.69 |
   | LIM | 1.75 | 2.28 | 61.44 |
   | MP | 1.07 | 1.38 | 62.50 |
   | NC | 5.19 | 6.75 | 67.70 |
   | NW | 1.46 | 1.90 | 69.16 |

8. Terrain, lights, GHSL and dense distance, in that order for each province:
   `uv run wardpop ee group --group terrain_srtm --province <P>`, then the same with
   `lights_2022`, `ghsl_2020` and `context_dense_2022`. R1 records one rate for the four
   together, so the projection covers all four for a province.

   | Province | Projected h (four groups) | Stop at h | Month total after |
   |---|---|---|---|
   | EC | 0.60 | 0.78 | 69.76 |
   | FS | 0.46 | 0.60 | 70.22 |
   | GT | 0.06 | 0.08 | 70.29 |
   | KZN | 0.34 | 0.44 | 70.63 |
   | LIM | 0.45 | 0.58 | 71.08 |
   | MP | 0.27 | 0.36 | 71.35 |
   | NC | 1.33 | 1.73 | 72.68 |
   | NW | 0.37 | 0.49 | 73.06 |

9. V3 polygons, before land cover (decision C11, changed on 25 November):
   `uv run wardpop ee group --group v3_sizes --province <P>`. These tasks log about 0 EECU, so
   there is no measured projection and the month total stays at about 73 h. The guard inside
   the command projects V3 at 0.1 EECU-seconds per km² (`polygons.py`) before it starts. The
   largest, the Northern Cape, is about 10.4 h by the guard, so all eight provinces can start.
   Note each province's wall-clock time.

   **Then Ubayd reads Google's counter again** and adds a second December row to the monthly
   readings table. Keep the "Read on" cell a bare date, such as "3 Dec 2026", because any
   other text there stops every command. This rule was set on 25 November, before any national
   V3 run: a land cover province starts only if the latest Google figure, plus the land cover
   hours logged since that reading, plus this province's projected hours, is at most 120 h
   (our own cap, decision C1). Read the counter again if V3 tasks finished after the last
   reading. A province that does not meet the rule waits for January. `plan-national` and the
   guard do not check this rule, so check it by hand before each province.

10. Land cover 2021, 10 m:
    `uv run wardpop ee group --group landcover_2021 --province <P>`. Run
    `uv run wardpop ee plan-national` before each province. The guard inside the command projects
    land cover at 0.10 EECU-seconds per km², just above the measured 0.0997
    (`docs/notes/feature-groups.md`). It was 0.05 until 23 November; changing it does not make
    the cached Western Cape land cover look stale.

    | Province | Projected h | Stop at h | Month total after |
    |---|---|---|---|
    | EC | 4.68 | 6.08 | 77.73 |
    | FS | 3.59 | 4.67 | 81.32 |
    | GT | 0.50 | 0.65 | 81.83 |
    | KZN | 2.61 | 3.39 | 84.44 |
    | LIM | 3.48 | 4.52 | 87.92 |
    | MP | 2.12 | 2.75 | 90.04 |
    | NC | 10.32 | 13.41 | 100.35 |
    | NW | 2.90 | 3.77 | 103.26 |

### Stop and report if

- A province's logged EECU is above its "Stop at" figure.
- A command stops with "would pass the 110 h guard" or "no T0.9 reading".
- A task ends FAILED or CANCELLED, or a check inside the command fails (ward codes, coverage,
  schema). Rerunning the same command skips finished batches, so nothing is paid twice, but
  find the cause first.
- `plan-national` shows a step as "waits for next month". It moves to January, after the
  January reading.

### Growth features from the 16 m files

`wardpop ee local-features --province <P>` reads `buildings_2016_<P>.csv` (8 m) where it
exists, and `buildings_2016_<P>_s16.csv` (step 7) otherwise. Only the Western Cape has an 8 m
2016 file, so the other eight provinces read 16 m. The growth guard accepts 2016 at 16 m
against 2022 at 8 m for count and unmasked volume, the pair the T2.1a check passed (decision
F19), and still refuses any other scale pair, source or count and volume definition. The growth
meta file records the scale of each input under `scale_m`. With neither 2016 file, the command
stops and names `uv run wardpop ee extract --province <P> --year 2016 --scale 16`.

The Western Cape growth table keeps reading the 8 m 2016 file. Ubayd decided on 23 November not
to rebuild it at 16 m (decision F20), so the 8 m file wins even though
`buildings_2016_WC_s16.csv` from T2.1a sits beside it.
