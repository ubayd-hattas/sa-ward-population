# 2026 wards: review of the model code

1 January 2027. A fresh reviewer who wrote none of the code read the sliver rule (`9075f59`) and the model step (`7f576c5`). No Earth Engine task for the model had run, so no estimate on a changed 2026 ward existed.

**Verdict: the method code is sound. One blocker, to fix before the first paid task.**

## What was checked

- N7 on the real data: all 4,468 stored estimates are reproduced with a difference of 0, and every interval end to 0 people.
- The extraction, run on a fake Earth Engine fed with the stored tables of two provinces, gives the columns and values of the 2020 feature table. Two columns (`lights_mean`, `ghsl_built_volume_m3`) were not tested, because the fake inputs did not reproduce them.
- No training row comes from the fold that is predicted. About 640 wards touch another fold through dropped slivers, at most 0.11% of a ward.

## Findings

| ID | Finding | State |
|---|---|---|
| B1 | One ward entering or leaving the list made its whole province count again | Fixed: shapes are uploaded in chunks made from all 4,485 wards, and a district reads only its own. The list is saved at the first start, and another list is refused without `--allow-new-list` |
| S1 | A cut-off run left its hours out of the log the guard reads | Fixed: a dropped connection is tried again, and the cost of a finished task with no row is logged on the next run. A task that failed while nothing was watching is still missed, so Google's counter is read after any interruption |
| S2 | Features made for older shapes could be reused | Fixed: the list and shapes are stored with the table and compared |
| S3 | V3 polygons ran first, against decision C5 | Fixed: last |
| S4 | A failed N7 still published the carried figures, though the method says stop | Fixed: a failed N7 withdraws the files |
| S5 | N7 was judged only after the hours were spent | Fixed: judged before the extraction starts |
| S6 | Buildings lost to the sliver rule were not in the report | Fixed |
| S7 | The sliver rule was not in `docs/decisions.md` | Fixed: M31, marked as not confirmed by Ubayd by name |

The web pages had their own review the same day, with no blockers and seven points, all fixed in `686a96b`.

Commit names in this note are from the working branch. The public history holds the same changes as fewer commits.
