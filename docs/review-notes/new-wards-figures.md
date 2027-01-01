# 2026 wards: review of the real figures

1 January 2027. A fresh reviewer who wrote none of the work recomputed the carried figures from the pieces, the counts and the 2022 ward figures. The model estimate was not ready and is not covered here.

**Verdict: GO for the carried figures, for a later publish decision, once the three points below are answered.** Publishing still needs Ubayd's own yes (W24).

## What was recomputed

All 4,485 figures, every range end, every label and all eight pass marks match. The 1,047 unchanged wards equal Stats SA's figure. Piece counts added up per 2020 ward agree with the separate 2022 ward extract for all 3,421 changed wards (ratio 0.993 to 1.004).

## What the marks do and do not show

- N1, N2, N2b and N3 are checks that the code does what the method says. They say nothing about accuracy. N2 cannot fail once boundary noise is dropped.
- N2 leaves out 82 municipalities. Their change from 2020 equals the net flow through the 57 listed transfers, so nothing else is hidden there.
- N4 passes only because two provinces are allowed under 80%, and exactly two are.
- No mark tests by size of figure. See S1.

## Findings

| ID | Finding | State |
|---|---|---|
| S1 | Outside the Northern Cape and the Western Cape, 74.5% of 137 wards with a figure under 5,000 fell inside the range in the test, against 93.4% of larger wards | A note beside the range on every such ward, with the measured share. Post hoc: the size of 5,000 came from this review. No figure, range or flag changed |
| S2 | Some wards carry a Stats SA figure far below the building evidence, for example 21504002 (Port St Johns): 635 people and about 8,500 counted buildings | A general sentence on every ward and in the files. No ward is singled out, because W3 rules out a marker that depends on the size of a difference |
| S3 | The downloaded files lost the warnings on the page | A `README.txt` with the files |
| S4 | N1, N2, N2b and N3 should be called code checks where they are quoted | Done here. To repeat wherever they are quoted later |

After these changes the build was run again. Both CSV files are the same, byte for byte.

## Not checked

The boundaries were not cut again, and the Earth Engine counts were taken as given. Accuracy on the 2026 wards cannot be tested, because no official figure exists for them.
