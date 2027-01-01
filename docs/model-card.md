# Model card: 2022 ward population model estimates

Independent model estimate, not an official statistic. Not affiliated with Stats SA.

Written by an AI agent for this project (decision P14) on 17 December 2026 and updated for release 1.0.0 on 23 December 2026. Every number below is copied from `docs/results.md` and quoted the way that file states it. The outline follows `docs/responsible-ai.md`, after Mitchell et al. 2019, [Model Cards for Model Reporting](https://arxiv.org/abs/1810.03993).

## 1. Model details

| | |
|---|---|
| Author | Ubayd Hattas, first-year BSc student, University of Cape Town. An independent project, not affiliated with Stats SA, the University of Cape Town or the Municipal Demarcation Board. The author's father is a director at Stats SA. He had no part in this project, and it uses only published data. |
| Date | Release 1.0.0, files written 23 December 2026. |
| Version | Release 1.0.0. Source commit `c0d9961` (from `manifest.json`). The figures are the same as in the unpublished 0.9.0. The files, columns and types are frozen (decision P23). |
| Type | LightGBM regression on log population density, one row per 2020 ward, with a 30-setting random search tuned inside the training folds (decision M24). Intervals come from LightGBM quantile models with a conformal adjustment (decision M28). |
| Output | For each of 4,468 wards: a 2022 population estimate and a 90% prediction interval. For each of 213 municipalities: the sum of its wards' estimates and a 90% interval scored on whole municipalities. |
| Licence | Code under MIT. The columns this project computes under CC BY-NC 4.0. Stats SA figures in the files stay under Stats SA's terms. See `LICENSE-DATA.md`. |
| Contact | uhattas@gmail.com |

Every published ward estimate is out-of-fold: it comes from a model trained without that ward's district (decision M2). A model that had seen the ward's own figure would partly recite it, and "independent" would not be true.

## 2. Intended use

- Research on how far open building data goes towards a ward population estimate.
- Leads for journalists, to be checked against official figures before anything is printed.
- Teaching: a worked example of spatial validation and prediction intervals.
- Planning context beside official figures, never in place of them.

## 3. Out-of-scope use: not for

These estimates are not for:

- allocating funds, grants or services;
- legal or electoral processes, including ward delimitation and anything about the 2026 local elections;
- anything that needs a current figure or an official figure (this is a 2022 snapshot on the 2020 wards);
- any use at a finer level than the ward, such as a street, a settlement or a household, or any use that targets a group of people;
- ranking or listing places by how far the estimate is from Stats SA's figure (decision W3);
- sale or commercial repackaging (CC BY-NC 4.0, and Stats SA's reuse condition).

For official purposes use Stats SA's published figures.

## 4. Inputs

The model reads 44 features per ward, all from an explicit allow-list in the feature registry (decision F7). All are reduced to per-ward tables in Earth Engine, so no raw building polygon or raster is downloaded (decision D6).

| Group | What it holds | Source and year |
|---|---|---|
| Buildings, level | Building count, built area, height, volume and per-km2 versions | Google Open Buildings 2.5D Temporal v1, 2022 (CC BY 4.0) |
| Buildings, size distribution | Counts and shares of buildings by footprint size | Open Buildings V3 polygons (CC BY 4.0) |
| Buildings, growth | Change in count and volume, 2016 to 2022 | Open Buildings 2.5D Temporal v1 |
| Night lights | Mean and sum of radiance | VIIRS annual V2.2, 2022 |
| Land cover | Shares of land cover classes | ESA WorldCover v200, 2021 (CC BY 4.0) |
| Built-up (GHSL) | Built surface and volume | European Commission JRC GHSL R2023A, 2020 epoch |
| Terrain | Mean slope and elevation | NASA SRTM |
| Shape and context | Ward area, built share, distance to a dense area | Ward area from the 2020 boundaries, the rest from the building layer |

Never a feature: any population product (WorldPop, GHS-POP, Meta), anything derived from the 2022 target, province, district or municipality identifiers, coordinates, or any census figure of any year (decision M5, rule 6 in `CLAUDE.md`). Sources, licences and dates are in `docs/data-card.md`.

## 5. Training data

The target is Stats SA's Ward Level Small Area Population Estimates, 2022, on the 2020 wards (4,468). Stats SA calls every figure in it an estimate.

- For 4,349 of the 4,468 wards the figure is the Post-enumeration-Survey-adjusted Census 2022 figure for the ward.
- For 119 wards it is a value raked from the Census 2011 distribution.
- 287 wards had an unresolved collection status.
- Stats SA does not say which wards are the 119 or the 287, so this project cannot identify them and builds no flag for them (decision M17).

The model is trained on this product, so every accuracy figure here measures agreement with it, the 119 raked wards included. It does not measure distance from a true count.

## 6. Evaluation data and procedure

- **Primary: district-grouped 5-fold.** The 52 district groups are assigned to five folds once, with a fixed seed, and read from a stored folds file (decisions M3, M19). Every ward is scored by a model that trained on none of its district.
- **Harder: leave one province out.** Nine folds, one per province. Each province is scored by a model that trained on no ward of it.
- **Reference only: random 5-fold.** Neighbouring wards look alike, so random folds give lower errors than a new place would.
- **Municipal sums.** Each municipality's out-of-fold ward estimates are summed and compared with Stats SA's summed ward figures, which equal the Census 2022 municipal total.
- **Leakage checks.** On shuffled ward populations the model's median error is 35.9% against 34.2% for B0b on the same folds, which passes the mark fixed in advance (decision M21). Settings and pass marks were written down before the results they judge (decision P3).

## 7. Metrics

Errors are absolute percentage differences from Stats SA's ward-level estimates. "Within 25%" is the share of wards whose estimate is within 25% of Stats SA's figure.

| Scheme | Median abs. % error | RMSE of log density | Within 10% | Within 25% | Within 50% | Median abs. municipal % error |
|---|---|---|---|---|---|---|
| District-grouped 5-fold (primary) | 18.0% | 0.355 | 29.9% | 64.3% | 89.2% | 11.5% |
| Leave one province out | 20.9% | 0.400 | 25.4% | 58.3% | 87.4% | 15.5% |
| Random 5-fold (reference only) | 15.3% | 0.322 | 34.6% | 70.1% | 91.5% | 8.2% |

Outside the Western Cape (4,062 wards, decision M15), the median is 17.5% on district folds, 20.5% leaving one province out and 15.0% on random folds. All 4,468 wards are scored in every row. Mean signed log error is +0.023 on district folds, so there is little overall lean. No R² is reported (decision M7b).

**By settlement type, district folds.** Types come from fixed rules on building features, set before any error existed (decision M25). A type with fewer than 30 wards is pooled with the others. Types are in the fixed order of `docs/results.md`, not sorted by error. That file has the full per-type table (RMSE, mean signed log error, within 10% and 25%).

| Settlement type | Wards | Median abs. % error | Within 50% |
|---|---|---|---|
| Dense small-structure | 1,090 | 16.5% | 93.6% |
| Suburban | 360 | 25.2% | 82.5% |
| Small town | 460 | 18.8% | 90.0% |
| Rural village | 2,036 | 15.9% | 92.4% |
| Farmland | 489 | 27.8% | 75.5% |
| Types with fewer than 30 wards each, pooled | 33 | 94.1% | 18.2% |

**By province, district folds and leave one province out.** Provinces are in code order. `docs/results.md` has the full per-province tables.

| Province | Wards | Median abs. % error, district folds | Median abs. % error, province held out | Mean signed log error, province held out |
|---|---|---|---|---|
| WC | 406 | 22.5% | 24.3% | -0.170 |
| EC | 710 | 19.1% | 21.9% | +0.108 |
| NC | 232 | 32.4% | 32.0% | +0.401 |
| FS | 319 | 17.3% | 18.2% | +0.116 |
| KZN | 901 | 15.2% | 19.9% | +0.063 |
| NW | 403 | 17.3% | 16.6% | +0.086 |
| GT | 529 | 19.5% | 27.9% | -0.294 |
| MP | 400 | 17.7% | 17.6% | +0.010 |
| LIM | 568 | 13.6% | 16.0% | +0.073 |

With the province held out, model estimates and Stats SA's figures differ most in NC (median 32.0%, mean signed log error +0.401). The difference grows most against district folds in GT, from 19.5% to 27.9% (+8.4 points). On district folds, NC differs most (32.4%, estimates running higher on average) and LIM least (13.6%).

**Spatial pattern.** Moran's I of the log errors is 0.363, p = 0.001 from 999 permutations. Neighbouring wards tend to differ from Stats SA's figures in the same direction. That may point to a regional factor the building features do not carry, such as household size.

**Municipalities.** The median absolute municipal error is 11.5% on district folds and 15.5% leaving one province out.

## 8. Baselines

All baselines run on the same folds as the model (decision M6). Median absolute % error, ward level, with the municipal figure beside it.

| Method | District folds, ward | District folds, municipal | Province held out, ward | Random folds, ward |
|---|---|---|---|---|
| LightGBM (this model) | 18.0% | 11.5% | 20.9% | 15.3% |
| B0: pooled density times ward area | 94.9% | 78.7% | 94.9% | 94.7% |
| B0b: median ward population | 35.8% | 25.5% | 34.9% | 34.1% |
| B1: one people-per-building ratio | 31.8% | 22.0% | 32.1% | 31.5% |
| B2, volume | 30.5% | 24.3% | 29.4% | 29.2% |
| B2, built volume | 31.8% | 26.6% | 31.2% | 30.5% |
| B3 (WorldPop only) | 33.7% | 0.1% | 33.7% | 33.7% |

The closest baseline depends on the metric: B2 (volume) at ward level, B1 on RMSE of log density (0.512 against the model's 0.355) and on municipal error (22.0% against 11.5%). On district folds the model's ward median is 12.5 points below B2 (volume).

B3 here is WorldPop alone, because the GHS-POP sums failed a check (decision C12). WorldPop spreads Census 2022 municipal totals over wards, so its municipal column (0.1%) is not an independent test and is set aside. Agreement with a product built on census inputs is not evidence of accuracy.

**Ablations, district folds.** Removing the 2022 building level group raises the median error by 0.9 points. Removing ward area and the 15 ward totals together (intensive features only, decision F8) gives 18.6% against 18.0%, so the model's edge over B0b (35.8% against 18.0%) is 17.2 points without them (35.8 minus 18.6) against 17.8 with them. Every other group changes the median error by half a point or less. The 2022 building level group carries by far the largest mean absolute contribution (1.562 in log density), about five times the next group. Building count per km2 alone has 1.395.

## 9. Uncertainty

**Method.** Six LightGBM quantile models per training set give a band at 50, 80 and 90%. Each outer fold gets one conformal adjustment per level, calibrated on wards outside the covered fold, each predicted by models trained on neither the covered fold nor the ward's own fold, so no model behind an adjustment saw the fold it adjusts or the scored ward's district (decisions M11, M28). Coverage is measured, never guaranteed, because districts are not exchangeable. The rules and the 88 to 92% target for the 90% interval were fixed before any national interval existed, and the result is published as measured (decision M27).

**Coverage of the 90% interval.** The counts are on unrounded values, and recomputing from the rounded public CSV can move one ward onto an interval end. District folds: 90.9% of all 4,468 wards (232 below, 175 above), inside the target. Leaving one province out: 91.6% (203 below, 174 above). The 50% interval covers 51.9% and the 80% interval 81.0% on district folds.

**Width, which is the first thing to read beside any interval.** These intervals are wide.

| | District folds | Leave one province out |
|---|---|---|
| Median width, as a share of the estimate | 100% | 110% |
| Wards with an interval wider than | 185% (10% of wards) | 207% (10% of wards) |
| Wards with an interval wider than | 996% (1% of wards) | 682% (1% of wards) |
| Widest interval, as a multiple of its estimate | 34.8 times | 23.3 times |

Wherever an interval appears in a release file, on the site or in these documents, read it with that tail: the typical ward's 90% interval is as wide as its own estimate, one ward in ten has an interval wider than 185% of its estimate, and a few are many times wider.

**Groups below the 88% lower end of the target band, as measured.** District folds: NC 84.9% (31 below, 4 above), GT 87.3%, suburban wards 87.5%, the pooled small types 63.6%. Leaving one province out: NC 76.7% (50 below, 4 above), GT 85.1% (15 below, 64 above), the pooled small types 24.2%. Other groups sit between 88% and 98%, a few just under 90% (for example EC 89.9% and MP 89.8% on district folds). LIM (94.9% and 97.2%) and FS (95.6% and 95.9%) are above 90%. These are published as measured, with no mark.

**Municipal intervals.** Stats SA's municipal total falls inside the 90% municipal interval for 199 of 213 municipalities (93.4%) on district folds (10 below, 4 above, median width 68% of the estimate), and 189 of 213 (88.7%) leaving one province out (median width 82%). Municipal intervals are scored on whole municipalities.

**What the interval does not cover.** Model error only. It does not cover uncertainty in Stats SA's ward figures or in the census itself.

## 10. Limitations and where it performs worst

1. **The comparison figures are estimates too.** Every error figure measures agreement with Stats SA's product, which for 119 wards comes from the 2011 distribution, and for 287 wards had an unresolved collection status. A difference shows that two methods disagree. It does not show which figure is closer.
2. **Buildings are not people.** Open Buildings does not say what a building is used for. Factories, sheds, schools and empty holiday homes count the same as homes.
3. **Detection quality varies.** Dense informal settlement, tree cover and cloudy regions have less reliable building detection. The temporal layer's confidence is uncalibrated.
4. **Dates do not match exactly.** Census night was in early 2022. Building layers are mid-year or undated.
5. **Wide intervals.** See section 9. The intervals are honest about a model that is often several tens of percent from Stats SA's figure, and they are wide for that reason.
6. **Boundaries are the 2020 wards.** The 2026 elections use different wards. Estimates do not transfer to them. Section 13 covers the separate 2026-ward figures.
7. **One year.** A 2022 snapshot. Not a current figure, and no projection.
8. **Errors cluster in space.** Moran's I is 0.363. A region where the model is off tends to be off across neighbouring wards.
9. **Where estimates differ most.** Farmland (27.8% median) and suburban wards (25.2%) differ most from Stats SA's figures among the larger types. By province, NC differs most (32.4% on district folds), and its intervals cover 84.9% of wards, 76.7% when the province is held out. GT's differences grow most when the province is held out (19.5% to 27.9%), and its intervals cover 85.1% then.
10. **The pooled small types.** See below.

### The 33 wards in the pooled small settlement types

Some settlement types hold fewer than 30 wards each. They are pooled into one group of 33 wards, and the pooled form is the only form published here (decision M25). The group is not listed ward by ward in this card and no ward in it carries a marker or a rank on the site (decisions W3, W19).

- **Point differences.** These are areas where independent estimates differ most from Stats SA's figures: 94.1% at the median, and only 18.2% of the group are within 50% of Stats SA's figure. The group's mean signed log error is small (+0.083), but that averages large differences in both directions. It does not mean the estimates there are balanced.
- **Intervals.** The median 90% interval is 978% of the estimate wide on district folds (550% leaving one province out), and it holds Stats SA's figure for 63.6% of the group (24.2% leaving one province out). That is the lowest coverage of any group, against a 90% interval elsewhere.
- **Per-ward differences.** Each of these wards has a published `difference_pct`, like every other ward. Building footprints may say little about how many people live in a tall building or in a very empty ward. Read any single estimate, interval or difference for a ward of this kind with that in mind.
- The result describes the estimates. It does not say which figure is closer.

## 11. Ethical considerations

| Risk | What this project does |
|---|---|
| Read as proof that the census or Stats SA's ward estimates are in error | Wording rules in `docs/responsible-ai.md`: "model estimate", "areas where independent estimates differ". Every ward page says a difference does not show which figure is closer. |
| Used for resource allocation, grants, ward delimitation or legal argument | The "not for" list in section 3. Official figures are the ones to use for official purposes. |
| Used in political argument about a ward or municipality, especially around the 2026 local elections | No ranking, no leaderboard, no list sorted by difference. Files are sorted by code and every ward page looks the same. |
| A point estimate quoted without its interval | The interval is in every ward file, in the CSV and on every page. Section 9 gives the width to read beside it. |
| Read as a current figure | "2022" is in the title of every page and file. |
| Used to target informal settlements or any group | Ward-level aggregates only. No finer grid. No demographic breakdown. Settlement type is a coarse label from building shapes. |
| Sold or repackaged | CC BY-NC 4.0, and Stats SA's reuse condition (`LICENSE-DATA.md`). |
| Mistaken for an official product | "Independent model estimate, not an official statistic" on every page and file, and no Stats SA branding. |

The Census 2022 Post-enumeration Survey put the undercount at 31%. Demographers Tom Moultrie and Rob Dorrington argued the results should be used with great care for planning, and Stats SA's position is that the adjusted figures remain valid (Daily Maverick, July 2024; links in `docs/data-sources.md`). This project takes no side.

Only published, aggregated figures are used. There is no individual-level or household-level data anywhere in the project.

## 12. How to cite, how to report a problem

Cite as: Hattas, U. (2026). *Independent model estimates of 2022 population for South African wards, release 1.0.0.* https://github.com/ubayd-hattas/sa-ward-population/releases/tag/v1.0.0. Independent model estimate, not an official statistic. Include the interval with any ward figure you quote, and credit Stats SA, with the product name, for any official figure.

To report a problem, email uhattas@gmail.com with the ward code and what you saw.

## 13. The model on the 2026 wards

The estimates above are for the 2020 wards. A separate product, version 0.1.0, puts 2022 figures on the 2026 wards. `docs/data-card.md` section 10 describes it and gives its status.

- **What it is.** 1,047 wards have the same boundary as in 2020 and keep their 1.0.0 estimate and interval. The other 3,388 estimates come from the same five district-fold models, run on features extracted again on the 2026 shapes. Nothing was tuned again.
- **Blank wards.** 50 of the 4,485 wards have no estimate. They touch 2020 wards from more than one fold, so no fold's model is free of training data from them.
- **No accuracy figure exists.** There is no official 2022 figure on the 2026 wards. How often the 90% interval holds on the changed wards cannot be measured. On the 2020 wards it held Stats SA's figure for 90.9% (section 9).
- **Consistency check, not accuracy.** In 127 municipalities the changed wards cover the same land in both years. The new estimates add up to within 10% of the old ones in 121 of them (95.3%, against a mark of 95%), with a median gap of 1.88%. One fewer would have failed. The gaps in the other six run from -19.3% to +35.9%, and four of the six are in the Western Cape.
- **Use.** They can help with planning services, read beside official figures (decision W24). They are not for deciding on their own how funds or services are allocated, and not for ward delimitation, election results or claims about a party. The rest of section 3 applies.

The method and its pass marks were written first, in `docs/notes/new-wards-method.md`. The review is in `docs/review-notes/new-wards-estimates.md`.
