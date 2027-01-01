# 2026 wards: review of the model estimates

1 January 2027. A fresh reviewer who wrote none of the work refitted all five folds with a separate loop and compared every model number.

**Verdict: GO for the model columns, for a later publish decision, once the downloaded README explains the interval (S1, fixed).** Publishing still needs Ubayd's own yes (W24).

## What was recomputed

- All 3,388 estimates on changed wards and every interval end match. The 1,047 unchanged wards equal v1.0.0 in all three columns.
- The blank wards are the 50 whose 2020 wards sit in more than one fold, and no others. No leakage was found beyond the sliver rule.
- Features: no gaps or duplicates, and the same 49 columns as in training. Totals for 127 municipalities match the 2020 table to within 0.07%. 58 changed wards are almost the same as one 2020 ward, and their estimates differ by at most 0.5%.
- N7: 4,468 stored estimates reproduced with a difference of 0.

## N8 passes narrowly

121 of 127 municipalities are within 10% (95.3%). 120 would have failed the 95% mark. The median gap is 1.88%. WC043, NW404 and FS183 are inside by less than 0.1 points. Outside are WC052 (+35.9%), NC066 (-19.3%), WC041 (+18.2%), WC047 (+18.1%), LIM361 (+15.7%) and WC014 (+11.6%). Building inputs agree in all of them, so the gaps come from how the model responds to the new ward shapes.

N8 checks that the model is consistent between two sets of wards. It is not evidence of accuracy. Quote it with the count.

## What N8 leaves out (post hoc, no mark)

- The 82 municipalities in a transfer form 28 connected groups. In the 19 groups with no blank ward, all are within 10% and the median gap is 1.85%.
- Over the 127 municipalities together the total moves by +0.12%.
- 58 of 3,388 wards move by more than 1.5 times against their 2020 wards, relative to the carried figure. The largest are 42005007 (2.59 times), 83204007 (2.39) and 10401002 (2.21).

## Against the carried figure

| | Unchanged wards (1,047) | Changed wards (3,388) | The 2020 wards behind the changed ones (3,421) |
|---|---|---|---|
| Median gap | 18.1% | 20.4% | 20.4% |
| More than 2 times apart | 3.8% | 3.7% | 4.1% |
| Carried figure inside the model interval | 92.7% | 92.1% | 90.4% |

The last row is agreement between two figures. It is not coverage on the 2026 wards, which cannot be measured. Most extreme gaps come from the 2020 wards: 21504002 is 13.8 times the carried figure, and was 13.7 times on its 2020 wards.

## Findings

| ID | Finding | State |
|---|---|---|
| S1 | The README did not explain `model_low`, `model_high` or `model_note` | Fixed, with the coverage measured on the 2020 wards |
| S2 | N8 passes by one municipality | Recorded above, and the log now gives the count |
| S3 | The run said nothing about what N8 leaves out | Recorded above |
| Nit | The log made two overlapping groups look separate, and did not give the number of blank wards | Fixed |
| Nit | "Very uncertain" is about the carried figure, but sat in a shared list of notes | Fixed: the notes name the carried figure |
| Nit | 30 of the 50 blanks come from a kept piece under 0.01% of the ward | Correct under the written rule, which was set before the run. Left as it is |
| Nit | `new-wards-model.md` gives 0.11% as the largest dropped share; measured against the 2026 ward it is 0.31% of land and 0.08% of buildings | Recorded here |

57 wards have a model interval whose high end is over 10 times its low end, for example 30605007 (4,338 to 223,057). The 2020 wards show the same tail.

## Not checked

Accuracy on the 2026 wards, because no official figure exists. Earth Engine was not asked again: stored tables were compared.
