# Responsible AI

Written 15 November 2026. This file sets the wording rules for all copy and outlines the model card and data card that are written in week 10.

## Position

This is an independent estimate made by a student from open satellite-derived data. It is not affiliated with Statistics South Africa and is not an assessment of the census. It uses only published, aggregated figures. There is no individual-level or household-level data anywhere in the project.

The ward-level comparison figures are Stats SA's Ward Level Small Area Population Estimates for 2022, and the model is trained on them. For 97.3% of wards they are PES-adjusted Census 2022 figures, and for 119 wards they are raked from the Census 2011 distribution. Where our estimate and the official figure differ, the difference shows that two methods disagree. It does not show which is closer to the truth.

## Wording rules

These apply to the site, README, docs, blog post, report, social posts, commit messages that reach a public page, and chart titles.

| Write | Do not write |
|---|---|
| "areas where independent estimates differ" | "census errors", "miscounted", "undercounted wards", "wrong", "inaccurate census" |
| "compared with Stats SA's ward-level estimates" | "validated against the census" (at ward level), "ground truth" |
| "model estimate" with its interval, every time a number appears | A bare number, or "population of ward X is N" |
| "may deserve a closer look" | "should be investigated", "exposes", "reveals", "uncovers" |
| "differs from" | "corrects", "fixes", "improves on", "more accurate than" (about official figures) |
| "independent of", "complementary to" | "alternative to the census", "replacement" |

Other rules:

- Never rank places by how far the estimate is from the official figure under a heading that implies fault.
- When the Census 2022 undercount is mentioned, cite the Post-enumeration Survey figure, give Stats SA's position and the published critique, and add no opinion.
- Stats SA is credited as the source of every official figure shown, with the product name.
- Official figures and model estimates never share a column, a series or a colour without a label. In data files the `kind` field separates them.
- A CI check searches public copy for the phrases in the right-hand column. Public copy means `web/`, `README.md`, `docs/results.md`, the model card, data card, report and blog post (decision W9).
- Western Cape pilot results are published only as a pilot, with this sentence beside every table and on the ward page: "Pilot: Western Cape only, 406 wards in 6 districts. These figures show the pipeline works. They are not the project's accuracy and will change when the other provinces are added." The pilot site is not indexed, not posted about and not linked from SA Data Hub until review R4 (decisions W4 and W5).

## Known limitations

1. **The comparison figures are estimates too.** Stats SA calls its 2022 ward figures small area estimates. 4,349 wards carry PES-adjusted Census 2022 figures, 119 carry values raked from the 2011 distribution, and 287 wards had an unresolved collection status. The files do not identify the 119 or the 287. Our accuracy numbers measure agreement with that product.
1a. **No census-informed estimate is published.** The crosswalk that would have carried Census 2011 figures onto 2020 wards failed its test, fixed in advance, and the result was accepted at review R1 (decision M8 in `docs/decisions.md`). There is no `population_2011` column and no negative-growth flag. The test and its result are reported as a finding.
2. **Buildings are not people.** Open Buildings does not say what a building is used for. Factories, sheds, schools and empty holiday homes are counted the same as homes.
3. **Detection quality varies.** Dense informal settlement, tree cover and cloudy regions have less reliable building detection. Confidence in the temporal layer is uncalibrated and varies by place and year.
4. **Dates do not match exactly.** Census night was in early 2022. Building layers are mid-year or undated.
5. **Intervals cover model error only.** They do not include uncertainty in the official figures, and their coverage is measured, not guaranteed, in districts the model has not seen.
6. **Boundaries are the 2020 wards.** The 2026 elections use different wards. Estimates do not transfer to them.
7. **One year.** This is a 2022 snapshot. It is not a current population figure and does not project forward.
8. **Small wards and unusual wards have the largest percentage errors.**

## How the results could be misused or misread

| Risk | What we do about it |
|---|---|
| Read as proof that the census or the ward estimates are wrong | Wording rules. A plain statement on every ward page that a difference does not show which figure is closer. |
| Used for resource allocation, grants, ward delimitation or legal argument | A "not for" list on the method page and in the model card. Official figures are the ones to use for official purposes. |
| Used in political argument about a specific ward or municipality, especially around the 2026 local elections | No ranking pages. No "biggest gaps" leaderboard. Neutral ward pages that all look the same. |
| Point estimate quoted without its interval | The interval is shown with every number in the UI, the API and the CSV. The citation text includes it. |
| Read as a current population figure | "2022" is in the title of every page and file. |
| Used to target informal settlements or any group | Ward-level aggregates only, no finer grid in version 1, no demographic breakdowns, settlement type is a coarse label from building shapes. |
| Sold or repackaged commercially | CC BY-NC licence. Stats SA's reuse condition is quoted in `LICENSE-DATA.md`. |
| Mistaken for an official or Stats SA product | "Independent model estimate, not an official statistic" in the header of every page and the first line of the README. No Stats SA branding or colours. |

## Model card outline (`docs/model-card.md`)

Following Mitchell et al. 2019, [Model Cards for Model Reporting](https://arxiv.org/abs/1810.03993).

1. **Model details:** author, date, version, model type (LightGBM quantile models with conformal adjustment), licence, contact.
2. **Intended use:** research, journalism leads, teaching, planning context alongside official figures.
3. **Out-of-scope use:** allocation of funds or services, legal or electoral processes, anything needing current or official figures, any use at finer than ward level.
4. **Inputs:** feature groups, with sources and dates.
5. **Training data:** Stats SA ward-level estimates, 2020 wards. What that product is and how it was made.
6. **Evaluation data and procedure:** spatial cross-validation by district, leave-one-province-out, municipal sums.
7. **Metrics:** every metric from `method.md`, overall and by province and settlement type. The random-split result shown next to the spatial one.
8. **Baselines:** results for B0 to B3 on the same folds.
9. **Uncertainty:** method, measured coverage overall and by group, interval widths.
10. **Limitations and where it performs worst.**
11. **Ethical considerations:** the misuse table above.
12. **How to cite, how to report a problem.**

## Data card outline (`docs/data-card.md`)

Following Gebru et al. 2018, [Datasheets for Datasets](https://arxiv.org/abs/1803.09010).

1. **What the dataset is:** one row per 2020 ward, model estimates for 2022 with intervals.
2. **Why it was made, and by whom.**
3. **Composition:** columns, units, row count, missing values.
4. **Sources:** every input with URL, licence, access date and checksum where we hold a file.
5. **Processing:** stages, with the commit that produced the release.
6. **What it must not be confused with:** official statistics.
7. **Licence and attribution lines** for Stats SA, Google Open Buildings, VIIRS, WorldCover, GHSL.
8. **Versioning and change log.**
9. **Maintenance:** who maintains it, what happens if it stops being maintained (files stay on GitHub Releases).

## Before launch

- Review RP (before the pilot site is public) and review R4 (before launch) read every public page against this file. Both are run by Opus at xhigh with `docs/review-checklist.md`.
- Ubayd reads the site as a ward councillor, a journalist and a Stats SA analyst would, and notes any sentence each could reasonably object to.
- Consider sending Stats SA a short courtesy email with the link before posting publicly. Ubayd's decision. It needs his explicit yes.
