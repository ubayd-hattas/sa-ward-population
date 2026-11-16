# 16 m check for the 2016 building run (T2.1a, decision F9)

Run 16 November 2026. Result: **pass.** The national 2016 buildings run may read count and
unmasked volume at 16 m.

## The marks

Fixed at review R1 (decision F9), before this run: compared with the stored 8 m values, the
16 m values must differ by a median of at most 0.1% and by at most 1% in every ward. Applied to
`building_count` and `building_volume_m3`, the two columns growth uses. A difference is the
absolute gap divided by the 8 m value. A ward with 0 at 8 m passes only if it is 0 at 16 m too
(no ward was 0).

## How it ran

- `uv run wardpop ee extract --province WC --year 2016 --scale 16` wrote
  `data/interim/ee/buildings_2016_WC_s16.csv`. A run at a scale other than 8 m now gets the
  scale in its file name, so the stored 8 m file was not touched (checked byte for byte).
- `uv run wardpop ee check-scale --province WC --year 2016 --scale 16` compared the two and
  wrote `data/interim/ee/scale-check-2016_WC_s16.json`. The comparison code was committed before
  the run finished.
- The 8 m file is method version 2 and the 16 m file version 3. Count and volume are defined
  the same way in both (`COUNT_VOLUME_DEFINITION` in `wardpop.ee.growth`).

## Numbers (406 wards)

| Column | Median difference | Largest difference | Ward | Wards over 1% | Province total, 16 m against 8 m |
|---|---|---|---|---|---|
| `building_count` | 0.026% | 0.48% | 10203032 | 0 | -0.002% |
| `building_volume_m3` | 0.020% | 0.49% | 10203032 | 0 | -0.004% |

Both medians are about a quarter of the 0.1% mark, and the worst ward is about half of the 1%
mark. The two columns are worst in the same ward.

## Cost

1.80 EECU-hours for the Western Cape at 16 m (0.050 EECU-seconds per km²), against 5.04 at 8 m
for version 2. This run read every version 3 band. Projected for all 4,468 wards at this rate:
about 17 EECU-hours. The plan's range for the national 2016 run at 16 m was 11 to 21.

## What follows

- T2.1b runs buildings 2016 for the other eight provinces at 16 m.
- The growth guard still requires both runs at the same scale. Before growth is computed from a
  16 m 2016 file and an 8 m 2022 file, the guard has to accept that pair, and only for count and
  volume. That change belongs with T2.1b, which first produces such a pair.
- The Western Cape keeps its stored 8 m 2016 file. Growth for it is unchanged.
