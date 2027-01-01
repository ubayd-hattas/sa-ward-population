# 2026 wards: review of the range test and code

25 December 2026. A fresh reviewer who wrote none of the code read the branch at `cd02589`. No 2022 count was complete, so no 2026-ward figure existed.

**Verdict: do not run the 2022 build yet.** Three blockers. The range test's figures were recomputed independently and match exactly.

## Range test, 2011 to 2016

Provinces held out in turn, 3,202 wards, target 90%.

| Group | Inside the range |
|---|---|
| All wards | 90.0% |
| Northern Cape | 68.7% (103 of 150) |
| Western Cape | 79.5% (248 of 312) |
| The other seven together | 92.4% |
| Districts held out instead, no mark | 89.9% |

N2b, N4, N5 and N9 pass. Two of those passes need context:

- **N4** allows two provinces under 80%, and exactly two are. The author of the method added that allowance, before the result. Without it N4 fails.
- **N2b** leaves out 115 of 213 municipalities, and all 50 that miss 0.1% are among them. Its "100%" is a code check and says nothing about accuracy.

The rules in force are those of commit `19125ac`, which replaced the first version (`c0bc5f3`) after an earlier review. Nothing in them has moved since. The surviving test files were made after that commit.

## Findings

| ID | Finding | State |
|---|---|---|
| B1 | Two test files shared names with others, so the full `pytest` run could not start | Fixed: renamed |
| B2 | `build` accepted partial counts, or counts made for other pieces | Fixed: schema, one count per piece, matching area, layer year |
| B3 | An unchanged ward can gain a few people from slivers of its neighbours. On 2011 to 2016, 128 of 1,146 differ from their source figure, by up to 131 people | Fixed on 1 January 2027 by dropping those slivers, see below |
| S1 | Reruns left no record | Fixed: `data/interim/new_wards_runs.jsonl`, one line per run. The first run, at 21:34 SAST, came before it |
| S2 | Figures from an earlier pass stayed after a later fail | Fixed: withdrawn |
| S3 | In a weak province, only wards with a range were marked "very uncertain" | Fixed: every changed ward there is marked. Unchanged wards are not, since nothing is estimated for them |
| S4 | A figure that rounds to 0 kept a range | Fixed |
| S5, S6 | Wording in the contract and the plan | Fixed |

## The sliver rule, 1 January 2027

Ubayd asked for the work to be finished without waiting for answers, so both recommendations were adopted. The sliver rule is post hoc: it was added after the range test and before any 2026-ward figure.

| | Before | After |
|---|---|---|
| Changed wards tested | 3,202 | 3,201 |
| Inside the range | 90.0% | 90.0% |
| Northern Cape, Western Cape | 68.7%, 79.5% | 68.7%, 79.5% |
| Lowest bin or density third | 87.8% | 87.8% |
| Limits | 1.088, 1.166, 1.292, 1.441 | the same |
| N9 | 97.7% of 44 | 97.8% of 45 |

The Northern Cape and the Western Cape keep their ranges, with the measured coverage beside them and every changed ward marked "very uncertain".

The method, W24 and M30 are otherwise unchanged.

Commit names in this note are from the working branch. The public history holds the same changes as fewer commits.
