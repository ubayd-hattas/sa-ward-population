# Method

Written 15 November 2026. Read `data-sources.md` first. Every learning link below was checked on 15 November 2026 (task T0.4): each page or paper loaded and matches the description given. I read titles, authors and abstracts, not full texts.

**Amended at review R1, 16 November 2026.** `docs/decisions.md` lists every standing decision and wins where the two disagree. What changed here: the crosswalk failed its test, so there is no census-informed model and no census history on 2020 wards (M8); baseline B0b was added (M7); the building features changed (F4, F5); pilot results may be shown as a pilot (W4).

## The question, stated honestly

Can open satellite-derived layers, mainly building footprints and heights, estimate how many people live in each South African ward, and how sure can we be?

The comparison figure at ward level is Stats SA's Ward Level Small Area Population Estimates for 2022. The technical note shows that for 4,349 of 4,468 wards (97.3%) this is the PES-adjusted Census 2022 figure for the ward, and for 119 wards it is a value raked from the Census 2011 distribution. The files do not say which wards are which. Details in `data-sources.md`.

So the claim this project can support is:

> A model that has never seen a district's figures can estimate its wards' populations from building data to within X%, compared with Stats SA's ward-level estimates, which are Census 2022 based for 97% of wards.

It cannot support "our number is more accurate than the official one". The census figures are adjusted for a 31% undercount, 287 wards had an unresolved collection status, and nobody has an error-free count at ward level.

## 1. Approach

**Core: a top-down, ward-level regression.** One row per ward (about 4,468). Inputs are covariates summarised over the ward polygon. The output is the ward's population.

**What WorldPop does, and how this differs.** WorldPop's main global product takes official population totals for administrative units and spreads each total across 100 m cells, using a random forest trained on covariates to decide the weights (Stevens et al. 2015). The unit totals are preserved exactly, so the product cannot disagree with its census input at the unit level. Its "bottom-up" work instead predicts population from covariates using small survey counts, for countries with no recent census (Wardrop et al. 2018 is a review of those approaches, not a method paper). For South Africa, WorldPop's Global2 release lists Census 2022 at the 213 municipal units as its input and models the country from that time point only, so its totals match the same municipal figures our wards sum to (`data-sources.md`).

This project sits between the two. Like bottom-up work, the estimate for a ward comes only from covariates, with no total forced onto it, so it can differ from the official figure. Like top-down work, it trains on official figures for other areas. It is narrower than WorldPop: one country, one year, ward resolution, and it publishes its uncertainty and where it differs.

**Status after R1: one model.** The crosswalk failed its test (section 3b), so the census-informed model below was dropped and `estimate_informed` is not published. The buildings-only model is the whole project. The text is kept as the record of what was planned.

**Two models, trained on the same folds:**

- **Buildings-only model.** Features come from satellite-derived layers and nothing else. No census figure of any year goes in. This fills the `estimate` column and is the headline product, because it is the only one that can honestly be called independent of the census.
- **Census-informed model.** The same features plus Census 2011 population and households carried onto the 2020 wards (section 3b). It answers a different question: how much does knowing the last census help? It is published in its own column, `estimate_informed`, and exists only if the crosswalk passes its test.

**One derived variant:** `estimate_constrained` is the buildings-only estimate rescaled so each municipality sums to its Census 2022 total. Simple proportional scaling, for people who need figures consistent with official municipal totals.

**Every published ward estimate is out-of-fold.** The number shown for a ward comes from a model trained without that ward's district. Otherwise the model would partly be reciting its own training target, and "independent estimate" would be untrue. This is the most important rule in the project.

**Grid disaggregation (100 m) is a stretch goal.** The map works at ward polygons. A grid adds a second modelling problem with no validation data.

Learn: [Stevens et al. 2015, PLOS ONE](https://doi.org/10.1371/journal.pone.0107042), [Wardrop et al. 2018, PNAS](https://doi.org/10.1073/pnas.1715305115).

## 2. Target

`log(population / ward area in km²)`, that is, log population density. Why:

- Ward populations and areas span several orders of magnitude. A model fitted on raw counts spends its effort on the biggest wards.
- On a log scale, an error of 0.1 means about 10% whether the ward has 2,000 people or 60,000. That is the error people care about.
- Predicting density and multiplying back by area stops the model from learning "big polygon, many people".

Converting a log prediction back to people introduces a small downward bias (the mean of a log is not the log of a mean). We measure it on out-of-fold predictions and report it. We use the median prediction as the point estimate, which transforms back without that problem.

## 3. Features

All features are computed per ward in Earth Engine and exported as one small table. Groups:

| Group | Features | Why |
|---|---|---|
| Buildings, level (temporal layer, 2022) | Building count (sum of `building_fractional_count`), built area, mean and upper-percentile height, built volume (area times height), all also per km² | The main signal. People live in buildings. Volume separates a block of flats from a house with the same footprint. |
| Buildings, size distribution (V3 polygons) | Count and share of buildings under 20 m², 20 to 60, 60 to 150, 150 to 400, over 400; median area | Small dense structures suggest informal housing with more people per m². Very large ones are usually not homes. Bin edges are a first guess to tune in the pilot. |
| Buildings, growth | Change in count and volume, 2016 to 2022 | Marks wards that grew since the 2011 census. |
| Night lights | Mean and sum of radiance, 2022 | Separates lit commercial and industrial areas from residential ones, and electrified from unelectrified settlement. |
| Land cover | Share of built-up, cropland, tree cover, bare, water (WorldCover) | Farms and nature reserves have buildings but few residents. |
| Built-up (GHSL) | Built surface and volume, residential versus non-residential share | A second opinion on buildings from a different sensor and method. GHSL splits out non-residential use. |
| Terrain | Mean slope and elevation | Steep land constrains settlement form. |
| Shape and context | Ward area, built share of the ward, distance from the ward centroid to the nearest high-density area (derived from our own building layer) | "Distance to town" without needing OpenStreetMap. |

Changes at R1 (decisions F4 to F8, F16): built volume comes in two forms, summed over the whole ward and summed over built pixels only; `presence_area_m2` is a second, threshold-free built-area measure; mean height is built volume over built area; `lc_other_share` is not a feature; the model's features are an allow-list in the feature registry.

Dropped at R1, kept as the record: the census-informed model would have added one more group, described in section 3b: 2011 population and household density, people per household in 2011, and growth from 1996 to 2011, all carried onto the 2020 wards.

**Not allowed as features in either model:** WorldPop, GHS-POP or Meta population (they contain census information, which is leakage through the back door), anything derived from the 2022 target (including its age, sex or population-group breakdowns), province or municipality identifiers (the model would memorise regional levels and the spatial test would lose meaning), and coordinates in the first version. **Not allowed in the buildings-only model:** any census figure from any year.

Non-residential buildings are the biggest known weakness: Open Buildings does not label use. Night lights, GHSL non-residential share and building size are our only handles on it.

Learn: [Sirko et al. 2021, Continental-Scale Building Detection from High Resolution Satellite Imagery](https://arxiv.org/abs/2107.12283), [Sirko et al. 2023, High-Resolution Building and Road Detection from Sentinel-2](https://arxiv.org/abs/2310.11622) (the method behind the temporal layer), [Earth Engine guide: Statistics of Image Regions](https://developers.google.com/earth-engine/guides/reducers_reduce_regions) (shows `reduceRegions` with `scale`; the function also takes a `crs` argument, which our rules require).

## 3b. Census history and the ward crosswalk

**Outcome: the test below was run once on 15 November 2026 and failed** (municipal totals, and 86.7% of changed wards within 15% against a mark of 90%). Review R1 found no fault in the test and accepted the result (`docs/review-notes/R1.md`, decision M8). Nothing in this section is carried into a model or a release: no 2011 population on 2020 wards, no dwellings history, no negative-growth flag, no "with and without flagged wards" reporting. The section stays as the record of the test and its marks.

Census 2011 exists at ward level, but on older boundaries: persons on the 2016 wards (4,392) and dwellings on the 2011 wards (4,277). The target is on the 2020 wards (4,468). Ward codes are reused between delimitations, so the tables cannot be joined by code. They have to be carried across by geography.

**Building-weighted crosswalk.** Cut the old wards and the new wards against each other. Each piece belongs to one old ward and one new ward. Count the buildings in each piece. An old ward's population is then split among the new wards it overlaps in proportion to the buildings in each piece. Splitting by area instead would put people in empty veld. The polygon cutting runs on the laptop (a few thousand polygons per set) and the building counts per piece come from Earth Engine.

Weights use the 2016 building layer, the earliest year available. The population being moved is from 2011, so the weights are five years late. That is a known error source and is named in the write-up.

**What moves where:**

| Quantity | From | To | Path |
|---|---|---|---|
| Population 2011 | 2016 wards (Stats SA's own realignment) | 2020 wards | One crosswalk step |
| Dwellings 1996, 2001, 2011 | 2011 wards | 2020 wards | One crosswalk step |
| Population 1996, 2001 | 2011 wards | 2020 wards | One crosswalk step |

**The test for "sound", fixed before running anything.** Stats SA publishes Census 2011 persons on both the 2011 wards and the 2016 wards. So carry the 2011-ward figures to the 2016 wards with our method and compare with Stats SA's own figures. Pass marks:

- National and municipal totals are conserved to within 0.1%.
- Among 2016 wards whose boundary changed, median absolute error is under 5% and at least 90% are within 15%.
- For households, compare each ward's share of its municipality's households, because the 2016-ward household file sits 4.3% above the published total.

If it fails, the census-informed model is dropped and the buildings-only model is the whole project. Nothing else depends on the crosswalk.

**The leakage risk, spelled out.** In 119 wards the target was built by scaling the Census 2011 distribution. A model given 2011 population as a feature can predict those wards well for the wrong reason: it is being handed an ingredient of the answer. We cannot remove those wards because Stats SA does not identify them. What we do:

1. The headline estimate never sees census history, so it is clean by construction.
2. The census-informed model is reported with this caveat next to every number.
3. Once 2011 population is on the 2020 wards, wards whose population fell between 2011 and 2022 are flagged. The technical note says the 287 unresolved wards showed negative growth in the Census 2022 counts, and the 119 raked wards are among those 287. Metrics are reported with and without the flagged wards. The flag is a rough proxy, and we expect it to work, we have not shown it. It will catch wards that really did shrink. It may miss raked wards, because their published value is the raked one and need not sit below 2011. Check at R1: the flagged count should land near 287. If it is far off, the split does not isolate the raked wards and is reported as "wards with lower population than in 2011" and nothing more.
4. The flag is used for reporting only. It is computed from the target, so it can never be a feature.

In the other 4,349 wards, 2011 population is ordinary prior information, not leakage. Using it still changes what the estimate is: a census update, not an independent reading of the buildings. That is why it has its own column.

## 4. Validation

**Why random splits mislead.** Neighbouring wards look alike: same housing types, same lights, same household sizes. If ward A is in training and its neighbour B is in the test set, the model scores well on B by remembering A. That score says nothing about how it performs in a district it has never seen. Spatially correlated data make random cross-validation report errors that are too low (Roberts et al. 2017).

**Design:**

- **Primary: grouped 5-fold cross-validation by district.** Every ward in a district municipality or metro lands in the same fold. There are 52 groups (44 districts and 8 metros, confirmed from the Stats SA municipal sheet). Folds are assigned once with a fixed seed, saved to a file, and reused by every model and baseline so results are comparable.
- **Harsher check: leave one province out.** Nine folds. Shows how the model travels to a region with different settlement patterns.
- **For reference only: random 5-fold.** Reported next to the spatial result so readers can see the gap. This comparison is one of the main teaching results of the write-up.
- **Hyperparameters are tuned inside the training folds** (nested cross-validation, with inner folds also grouped by district). Tuning on the test folds would leak.

**Metrics**, all on out-of-fold predictions:

| Metric | What it tells you |
|---|---|
| Median absolute percentage error | Typical ward error. Not dominated by a few extreme wards. |
| RMSE of log density | The quantity the model optimises. Penalises large misses. |
| Mean signed log error | Bias: does the model run high or low overall? |
| Share of wards within 10%, 25%, 50% | Easy to explain to a non-specialist. |
| Municipal-level percentage error | Ward predictions summed per municipality against Census 2022 municipal totals. The ward figures sum exactly to those totals, so this is the same comparison at a coarser level. It shows whether ward errors cancel or pile up within a municipality. |

Each is reported overall, per province and per settlement type. (The split by negative-growth flag was dropped with the crosswalk, decision M8.) R² on log density is never quoted: ward area alone explains about 92% of it (decision M7b).

**Western Cape pilot.** 406 wards across 6 groups. That is enough to prove the pipeline works and too few groups to say anything reliable about model quality. No accuracy claim comes from the pilot. Its results may be published only as a pilot, under leave-one-district-out over the 6 groups, with the sentence in decision W4 beside them.

Learn: [Roberts et al. 2017, Ecography](https://doi.org/10.1111/ecog.02881), [scikit-learn GroupKFold](https://scikit-learn.org/stable/modules/cross_validation.html#group-k-fold).

## 5. Baselines

The model has to beat these, on the same folds, to be worth publishing as a model:

| ID | Baseline | Notes |
|---|---|---|
| B0 | National mean density times ward area | A weak floor: it ignores that wards are drawn to hold similar numbers of voters. |
| B0b | The training-fold median ward population, for every ward | The real floor, added at R1 (decision M7). Across all wards a constant 9,980 people has a median error of 34%. |
| B1 | Building count times people-per-building | The ratio is computed from training folds only. Variants: one national ratio, and one ratio per settlement type. |
| B2 | Linear regression of log population on log built volume | One feature. Shows how much the extra features and the tree model add. Run once with each volume column, both rows reported (decision F15). |
| B3 | WorldPop R2025A and GHS-POP (Meta only if time allows): sum of cells in each ward | Not trained by us. Described with their census inputs, as in `data-sources.md`. |

If LightGBM beats B1 and B2 only slightly, that is a finding worth reporting plainly: most of the signal is in building volume. If a gridded product beats our model, we say so.

## 6. Model

**LightGBM gradient-boosted trees.** They handle mixed-scale features and interactions without manual transformation, train in seconds on 4,468 rows on a laptop CPU, and are what most tabular ML work in industry uses. Small trees and strong regularisation, because 4,468 rows is a small dataset. A short random search (about 30 settings) is enough.

Interpretation uses SHAP values on out-of-fold models, plus ablations (retrain with one feature group removed and see how much error rises).

Learn: [LightGBM docs](https://lightgbm.readthedocs.io/), [SHAP docs](https://shap.readthedocs.io/).

## 7. Uncertainty

Each ward gets a 90% prediction interval: a range intended to contain the comparison figure for 9 wards in 10.

**Method: conformalized quantile regression** (Romano et al. 2019).

1. Train two LightGBM models with the quantile objective, for the 5th and 95th percentiles. Their gap is wide where the data are noisy and narrow where they are not.
2. Quantile models are usually too confident. On held-out calibration data, measure how far outside the range the true values fall, and widen every interval by the amount needed to reach 90%.

**The catch.** The conformal guarantee assumes calibration and test data are exchangeable, roughly that they come from the same distribution. Under spatial splitting they do not: an unseen district can differ from all the calibration districts. So calibration data are also split by district, and we do not claim a guarantee. We report what coverage we measured.

**Checking calibration:**

- Coverage of the 90% interval on out-of-fold wards, overall. Target 88 to 92%.
- The same per fold, per province and per settlement type. Uneven coverage (say 95% in suburbs, 70% in informal areas) is reported, not averaged away.
- Coverage at 50% and 80% too, to see the whole shape.
- Median interval width as a percentage of the estimate. A 90% interval of plus or minus 80% is honest and not useful, and we would say so.

The interval covers model error only. It does not cover uncertainty in the Stats SA ward estimates or the census itself. That sentence goes on the map and in the model card.

Learn: [Angelopoulos and Bates 2021, A Gentle Introduction to Conformal Prediction](https://arxiv.org/abs/2107.07511), [Romano et al. 2019, Conformalized Quantile Regression](https://arxiv.org/abs/1905.03222), [MAPIE docs](https://mapie.readthedocs.io/).

## 8. Error analysis

Each ward gets a settlement type from simple, documented rules on its features (thresholds fixed by prior reasoning before any error was seen, decision M25): dense small-structure, suburban, high-rise or apartment, small town, rural village, farmland and sparse. Then:

- Error and coverage per type.
- A residual map, and Moran's I on the residuals. Clustered residuals mean a regional factor is missing, such as household size.
- The 20 wards with the largest differences: planned as a look at satellite imagery, done as a note from the data only (P14). Nobody looked at imagery. The note ranked named wards, so it was deleted before the repository went public (P26).
- Sensitivity: rerun with 2021 buildings instead of 2022.

Expected weak spots and reasons:

| Where | Why |
|---|---|
| Dense informal settlement | Structures are small and touching, so detections merge or go missing. People per structure is high and variable. |
| Apartment blocks, hostels, student residences | Many people per footprint. Height from Sentinel-2 is coarse. |
| Farms | Sheds, barns and packing houses count as buildings. |
| Industrial and commercial wards | Large buildings, few residents. |
| Traditional rural areas | Homesteads with several structures per household, and migrant workers counted elsewhere. |
| Holiday towns | Houses that are empty on census night. |
| The 119 wards whose official figure is raked from 2011 | Our features see 2022 buildings. The comparison figure there is the 2011 distribution scaled up. A gap is expected and proves nothing about either figure. |
| The 287 wards with unresolved collection status | The census had trouble there. A difference may deserve a closer look, and it is where a second estimate is most useful. |

## 9. Stretch work, in priority order

Moved into the core plan after the data check: the ward crosswalk, the census-informed model, and 2011 to 2022 change per ward (a by-product of the crosswalk). The IEC check is in the core plan if T0.4 finds the data on usable terms: registered voters per ward for 2021 against the adult population from the age bands (ages 20 and over plus two fifths of the 15 to 19 band, which is an approximation). Registration is not population, so this checks rank and rough level only.

Still stretch:

1. **2011 back-test.** Train and test the buildings idea on Census 2011 ward counts with 2011-era covariates (GHSL built-up epochs). Needs a second feature pipeline.
2. **100 m grid.** Spread ward estimates over cells in proportion to built volume.
3. **Deep learning on image patches** (Kaggle GPUs, about 30 hours a week). A small convolutional network on Sentinel-2 patches predicting density, compared against the tabular model on the same folds. Last.

## 10. What would make the results invalid

The source list for reviews. `docs/review-checklist.md` turns each line into a concrete check.

- Any feature that contains census or population-product information.
- Any statistic (ratio, scaling, threshold, imputation value) computed on all rows before splitting.
- Folds where one district appears on both sides.
- Hyperparameters or feature choices tuned on test-fold scores.
- Calibration data from the same district as the wards being covered.
- Published estimates that are in-sample.
- Ward polygons and population rows joined on the wrong ID or boundary year.
- Any join between two ward vintages by code instead of by the crosswalk.
- Any census figure, of any year, among the buildings-only model's features.
- The negative-growth flag, or anything else computed from the 2022 target, used as a feature.
- A crosswalk that was tuned after looking at its test result.
- Earth Engine reductions at the wrong scale, so sums change with the `scale` setting.
