# 2022 population on the 2026 wards: method and pass marks

Written 25 December 2026, before any 2022 building count per piece existed and before any range was fitted. Revised the same day after an independent review, still before any count or range (10 points, all adopted; the limit of two weak provinces in N4 is ours). Nothing below moves after a result is seen. A later change is labelled post hoc.

**Already known when this was written.** The November test (`crosswalk-test.md`, 2011 to 2016 wards): median error 4.37% and 86.7% within 15% on 3,246 changed wards, and its list of the 20 worst. A post hoc run on 25 December that split by land area on the same test: median 13.8%, 52.9% within 15%. From the geometry alone: 1,047 of 4,468 old wards are unchanged, 3,421 are changed, and 846,772 km2 needs counting. No range method had been tried.

## What is made

One row per 2026 ward (4,485) with two separate figures:

- **A, carried figure.** Stats SA's 2022 ward figure on the 2020 wards, split between the 2026 wards by where the buildings are. Never a model input (M8 as amended by M30).
- **B, model estimate.** The project's own model on the 2026 wards. It does not use A.

They never share a column. A inherits whatever is wrong with the source figures.

## Boundaries

`MDB_Wards_2026.zip` from the Municipal Demarcation Board, listed in `data/new-wards-manifest.json`: 4,485 wards, 213 municipalities. An older MDB layer has 4,488: it splits Kopanong (FS162) in two, which the later layer does not. The IEC declared [4,485 ward seats](https://www.gov.za/news/speeches/chairperson-mosotho-moepya-official-declaration-2026-local-government-elections).

Municipal boundaries moved too, so digits 1 to 5 of a ward code do not mean the same area in both years. 2020 and 2026 wards are never joined by code.

## A: the carried figure

1. Cut the old and new wards against each other, as in `crosswalk-test.md`: polygonal parts only, areas in the equal-area projection, a piece dropped when over 1% of it lies outside either labelled ward.
2. **Unchanged ward:** under 1 ha of difference. Its figure moves whole. *Post hoc, 1 January 2027, after the range test and before any 2026 figure:* pieces of other old wards that touch an unchanged ward are dropped before weights are made, so it holds exactly its own ward's figure. Before this, 128 of 1,146 unchanged wards in the test gained or lost up to 131 people. The range test is rerun with the rule, and both results are in `review-notes/new-wards-ranges.md`.
3. **Boundary noise between municipalities.** Each old municipality's main partner is the new municipality it shares most land with. Pieces of changed wards that go to any other municipality are judged per pair of municipalities, after counting. A piece's width is 2 x area / perimeter. The pair is a real transfer if any piece at least 20 m wide holds at least 10 buildings, or if its pieces at least 20 m wide add up to 1 km2 or more. All pieces of a real transfer are kept. Otherwise the pair is redrawn lines and its pieces are dropped before weights are made. The report lists every dropped pair with its area and buildings, and every old ward that loses over 1% of its buildings this way.
4. **Changed ward:** split by the 2022 building count in each piece (Open Buildings 2.5D Temporal, `building_fractional_count`, 16 m, UTM zone of the batch). By area if the pieces hold fewer than 1 building in total.
5. The 2022 figure and the 2022 buildings are the same year. In the November test the people were from 2011 and the buildings from 2016. This may make the 2022 split better than that test, but that is not tested.

## A: the range

The range is based on how far this method was from Stats SA's own realigned 2011 figures on the 2016 wards. That includes splitting error, five years of building change and differences in Stats SA's realignment. It leaves out errors in the 2022 source figures. We do not know that 90% of 2026 wards fall inside it.

**Same procedure.** Steps 1 to 4 are first rerun on the 2011 to 2016 wards, step 3 included, with the stored 2016 counts and digits 1 to 5 of the ward code as the municipality. Scores come from that rerun. It is post hoc and labelled so. The November result stands unchanged.

**Share at stake.** For a new ward, over its pieces: the sum of `P * min(w, 1 - w)` divided by the sum of `P * w`, where `P` is the old ward's figure and `w` the share of it that moves here. The land version is `sum(a * min(v, 1 - v)) / sum(a)`, where `a` is the piece's area and `v` its share of the old ward's area.

**Almost all moved whole.** A share at stake under 0.001 and a land version under 0.01. Such a ward shows the carried figure and the words "almost no splitting", with no range.

**Who is fitted.** Changed 2016 wards that are not almost all moved whole. The score is the absolute log ratio of the carried figure to Stats SA's figure. A carried figure of 0 against a Stats SA figure above 0 counts as not covered and ranks as the largest score. A Stats SA figure of 0 is left out and counted. A 2026 ward with a carried figure of 0 gets no range and is listed.

**Bins.** Wards with a share at stake of 0.999 or more form the top bin. The other `m` wards, sorted, are cut at the `ceil(m/3)`-th and `ceil(2m/3)`-th values, and a ward equal to an edge goes in the lower bin. A bin with under 200 wards is merged with the bin below it, or above it if it is the lowest, until none is under 200. The same is done in every hold-out refit.

**Limit.** Each bin's 90% limit is the conformal quantile, the `ceil((n + 1) * 0.9)`-th smallest score. The range is the carried figure divided and multiplied by `exp(limit)`.

**"Very uncertain"** marks a ward whose range has a high end of 2 or more times its low end, a ward outside the tested conditions (N6), or a ward in a weak province (N4). It describes the ward's group, not the ward alone, and the page says so.

## Pass marks

"Stop" means nothing is published. A coding error may be fixed and rerun, and the rerun is logged. Any change to a rule or mark is post hoc and labelled so.

| ID | Check | Mark | If it fails |
|---|---|---|---|
| N1 | National total of A against the 2020 wards. A code check, not evidence of accuracy. | within 0.001% | Stop |
| N2 | Municipal totals of A, for municipalities with no real transfer. A code check too. | every one within 0.1% | Stop |
| N2b | In the 2011 to 2016 rerun, 2016 municipalities with no real transfer against Stats SA's own 2016 total | at least 95% of them within 0.1% | Stop |
| N3 | The 2022 layer covers the counted pieces | at least 98% per chunk | Stop |
| N4 | Coverage of the 90% range with each 2016 province held out in turn, bin edges and limits refitted on the other eight | 85% to 95% over all wards, and no more than two provinces under 80% | Stop |
| N5 | Same held-out ranges, by bin and by third of density (carried figure over ward area) | at least 85% in every bin and every third | Stop |
| N6 | 2026 wards outside the tested conditions: largest `w` below the 1st percentile of the fitted wards, or density outside their 1st to 99th percentile | under 6% of wards with a range | Stop |
| N9 | Changed 2016 wards that are almost all moved whole | at least 95% within 2% of Stats SA's figure | The label is not used, and those wards join the lowest bin in both periods |

A province under 80% in N4 is named wherever the range is shown, and its wards are marked "very uncertain". Also reported, with no mark: coverage with districts held out, and how many wards fall below and above the range, overall and per group.

**What this cannot show.** There is no official 2022 figure on the 2026 wards, so A cannot be tested directly. The range assumes the 2020 to 2026 redraw behaves like the 2011 to 2016 one.

## B: the model estimate

1. A ward unchanged since 2020 keeps its published v1.0.0 estimate and interval.
2. A changed ward gets every feature extracted again on its 2026 shape, with the same definitions, versions and scales.
3. Each changed 2026 ward is linked to every 2020 ward it shares a kept piece with. If all of them are in one `district_5fold` fold, that fold's point model and quantile models predict the ward (stored settings and seeds, refitted), and that fold's stored adjustment is applied by the rule in M28. If they fall in more than one fold, B is left blank with the note "no model estimate: this ward spans areas the models trained on". The number left blank is reported. 2026 district codes are not used.
   *Settled on 1 January 2027, before any feature or estimate on a 2026 ward existed:* 2016 buildings are read at 16 m everywhere. The stored Western Cape table used 8 m; the two differ by at most 1% in every ward (decision F19). Wards that end up blank are not extracted. N7 compares interval ends after the release's own rounding.
4. Earth Engine cost is projected first. The run does not start if the month would pass 110 logged hours (C2).

| ID | Check | Mark | If it fails |
|---|---|---|---|
| N7 | The refitted models reproduce every stored 2020 estimate, and every published 90% interval end | to a relative 1e-9, and to 1 person | Stop |
| N8 | For each municipality with no real transfer and at least one changed ward: the sum of B over its changed 2026 wards against the sum of the v1.0.0 estimates over its changed 2020 wards. Municipalities with a blank B are left out and counted. | median absolute gap under 3%, 95% of municipalities within 10% | B is not published |

Interval coverage on the new wards cannot be measured, and the page says so.

B does not use A or any Stats SA figure from the ward's own district. It was trained on Stats SA's figures for other districts and uses related building data, so agreement between A and B is not independent confirmation.

## Prior work

[Daniel de Kadt and Lethokuhle Sikosana](https://ddekadt.com/elections/sa-2026/) (updated 4 December 2026) moved the Stats SA 2022 figures onto the 2026 wards using where population groups lived in 2011. They publish shares and density. Credit them wherever A is described. After the pass marks are judged, A may be compared with their density as an outside check. It has no mark.

## Use

For planning services. Never for ward delimitation, election results or claims about a party. No ranking of places (W3, W24).
