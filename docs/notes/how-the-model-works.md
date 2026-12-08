# How the model works

Written by an agent (Claude Opus 5.5) on 8 December 2026, under decision P14. It takes the place of task T3.4, which was Ubayd's to write.

This note explains the national buildings-only LightGBM model for a reader who has done a first course in statistics. Every result quoted comes from `docs/results.md`, and the section is named beside it. Rules and settings come from `docs/decisions.md` and are cited by decision ID. Nothing here is a new result.

## 1. What the model predicts

Each row is one South African ward on the 2020 boundaries, 4,468 wards in all (`results.md`, National).

The model does not predict people directly. It predicts the **log population density**: the natural log of the ward's population divided by its area in km² (decision M1). Two reasons, from `method.md` section 2:

- Ward populations and areas span several orders of magnitude. A model fitted on raw counts spends most of its effort on the largest numbers. On a log scale an error of 0.1 means roughly a 10% error whether the ward holds 2,000 people or 60,000.
- Predicting density and then multiplying by area means the target no longer grows with ward area. The model can still use ward area as a feature: it has the second-largest mean contribution (0.288, section 8), and the intensive-only ablation (section 8) shows how little the model leans on area and ward totals (+0.6 points of median error).

To turn a prediction back into people: take exp of the predicted log density and multiply by the ward's area. The result is called the **model estimate**.

The model is trained with an **L1 loss**, the sum of absolute errors on the log scale. The value that minimises a sum of absolute errors is a median, not a mean, so the model aims at the median log density for wards that look alike. A median survives the back-transformation: exp of the median of a log is the median of the original quantity. A mean would not, because the mean of a log is not the log of a mean (decision M19, `method.md` section 2).

## 2. What the model sees: the features

A **feature** is one input column. The model sees 44 features and nothing else (`results.md`, Ablations: "Full model (T3.2)", 44 features). They sit on an explicit allow-list in the feature registry, and a test fails if any other column reaches a model (decision F7).

Every feature is computed per ward in Google Earth Engine from open satellite-derived layers. The 44 fall into eight groups (`method.md` section 3). The Features column is how many features the ablation table removes with each group (`results.md`, Ablations: 44 minus the Features column).

| Group | Features | What it measures |
|---|---|---|
| Buildings, level (2022) | 11 | From Google's Open Buildings 2.5D Temporal layer for 2022: building count, built area, two volume measures, a threshold-free built area, mean and 90th-percentile height, count, volume and presence-weighted built area (`presence_area_m2_per_km2`) per km², and volume per building. People live in buildings, so this is the main signal. Volume separates a block of flats from a house with the same footprint. |
| Buildings, size distribution (v3 polygons) | 7 | From the Open Buildings V3 footprint polygons: how many there are, the share in each size bin (under 20 m², 20 to 60, 60 to 150, 150 to 400, 400 and over) and the median footprint area. Small structures can mean more people per m², very large ones are often not homes. |
| Buildings, growth 2016 to 2022 | 6 | Count and volume in 2016, and their change to 2022. |
| Night lights | 2 | Mean and sum of VIIRS radiance in 2022: how much light the ward gives off at night. |
| Land cover | 8 | Shares of the ward under trees, shrub, grass, crops, built-up, bare ground, water and wetland (ESA WorldCover 2021). |
| Built-up (ghsl) | 5 | Built surface and volume from a second source, the EU's Global Human Settlement Layer, including a non-residential share. |
| Terrain | 2 | Mean elevation and mean slope. |
| Shape and context | 3 | Ward area, the share of the ward covered by buildings, and the distance to the nearest 1 km cell with at least 1,000 buildings (a stand-in for "distance to town"). |

What the model never sees (decision M5, CLAUDE.md rule 6): any population product (WorldPop, GHS-POP, Meta), anything derived from the 2022 figures it is scored against, any province, district or municipality code, coordinates, and any census figure of any year. A model handed a population product would be copying census information through the back door. A model handed a region code could memorise the typical density of each region, and then a test on a held-out region would mean little.

## 3. How a gradient-boosted tree model learns

A **decision tree** splits wards into groups by asking yes-or-no questions about features, such as "is building count per km² above 600?". Each final group is a **leaf**, and every ward in a leaf gets the same predicted value. One small tree is a crude predictor.

**Gradient boosting** builds many small trees one after another. LightGBM is the library that does it here. In outline (this is general LightGBM behaviour under the L1 loss, described from its documented design and not checked against LightGBM's source):

1. Start every ward at one constant, the median log density of the training wards.
2. Work out each ward's **residual**: actual log density minus current prediction.
3. Grow a small tree that groups wards with similar residuals. Under the L1 loss the tree is grown on the sign of the residual (too high or too low), and each leaf's value is set from the median residual of the wards in it.
4. Add that tree's values to every ward's prediction, shrunk by the **learning rate** (0.02, 0.05 or 0.1 here), so no single tree moves the prediction far.
5. Repeat for a fixed number of **rounds**, between 100 and 2,000 here.

The final prediction is the starting constant plus the shrunken values of every tree. Each tree takes on a little of what the trees before it left over.

With 4,468 rows the table is small, so the trees are kept small and regularised (decision M10). **Regularisation** means rules that stop the model from fitting noise. The settings the search can choose from (decision M24):

- Depth 2, 3, 4 or 5, with 2^depth leaves: how many questions a tree may ask in a row.
- At least 20, 40 or 80 wards per leaf, so no leaf is set by a handful of wards.
- Feature fraction 0.5, 0.7 or 0.9: each tree sees a random share of the features.
- Bagging fraction 0.6, 0.8 or 1.0: each tree sees a random share of the wards.
- An L2 penalty of 0, 1 or 10, a penalty that makes splits harder to justify. Under the L1 loss LightGBM resets each leaf to the median residual of its wards, so the penalty acts mainly on which splits are made, not on the final leaf values.
- Rounds equal to a step budget of 10, 20 or 40 divided by the learning rate.

## 4. How the model is tested: folds

If you test a model on the rows it was trained on, it can look perfect by remembering them. So the wards are split into **folds**. The model is trained on all folds but one and predicts the one left out, and this is repeated for every fold. A prediction for a ward made by a model that never trained on it is an **out-of-fold prediction**. Every published ward estimate is out-of-fold (decision M2).

How the folds are drawn matters. Neighbouring wards look alike: the same kinds of houses, the same lights, similar household sizes. If ward A is in training and its neighbour B is in the test fold, the model scores well on B partly by remembering A. That score says little about a district the model has never seen (`method.md` section 4, Roberts et al. 2017).

So the primary test is **district-grouped 5-fold**: every ward of a district municipality or metro goes into the same fold. There are 52 such groups, assigned to 5 folds once, with a fixed seed, and stored in `data/processed/folds.parquet` (decisions M3, M19). Every model and baseline reads the same file. Two other schemes are reported beside it: **leave one province out** (9 folds, each a whole province, a harsher test) and **random 5-fold** (reference only).

The model's median absolute percentage error on all 4,468 wards (`results.md`, the three "National model beside the baselines" sections):

| Scheme | Median abs. % error |
|---|---|
| District-grouped 5-fold (primary) | 18.0% |
| Leave one province out | 20.9% |
| Random 5-fold (reference only) | 15.3% |

The random folds give the lowest error, as expected when neighbours share a fold. The gap between 15.3% and 18.0% mostly reflects neighbours in the training folds, not the method.

**Median absolute percentage error** is the middle value, over all wards, of |model estimate minus Stats SA figure| divided by the Stats SA figure. Half the wards differ by less than this, half by more. It is not pulled about by a few extreme wards.

## 5. How the settings are chosen: the nested search

The settings in section 3 have to be chosen somehow. Choosing them by the score on the test fold would tune the model to that fold, and the score would then look better than it is. So the choice happens inside the training folds only. This is **nested cross-validation** (decisions M4, M24, `src/wardpop/models/tuning.py`):

- **Outer loop.** Hold out one fold, say fold k. Everything below uses only the other wards, the outer training wards.
- **Inner loop.** Split the outer training wards again by district, using the stored district folds. For each of 30 fixed settings, train on all inner folds but one and predict the one left out, in turn. Every outer training ward gets one prediction per setting from a model that never saw its district. A setting's score is the mean absolute log error over those predictions.
- **Selection and refit.** The setting with the lowest score wins (a tie goes to fewer leaves, then the lower setting number). It is trained once on all outer training wards and predicts the wards of fold k, once. There is no early stopping, because stopping on a held-out score would tune on it.

The 30 settings were drawn and pinned by a hash on 25 November 2026, before any national feature table or score existed (decision M24, `docs/notes/leakage-check.md`). Different outer folds can pick different settings. On the district scheme they picked settings 29, 2, 3, 29 and 14 (`results.md`, National model beside the baselines, district-grouped 5-fold).

## 6. Results beside the baselines

A model is worth publishing only if it does better than simple methods under the same test (decision M6). The **baselines**, all run on the same folds (`results.md`, How to read the baseline tables):

- **B0**: one training-fold density (total people over total area) times ward area.
- **B0b**: every ward gets the training-fold median ward population.
- **B1**: building count times one training-fold people-per-building ratio.
- **B2**: a straight line fitted to log population against log building volume, run with two volume columns.
- **B3**: a published population grid summed in each ward. Not trained by us. Here WorldPop alone (section 10).

On the district-grouped folds (`results.md`, National model beside the baselines, district-grouped 5-fold). B0 and B2_volume_built are left out of this table to keep it short; both are in `results.md`.

| Method | Median abs. % error | RMSE log density | Within 50% | Median abs. municipal % error |
|---|---|---|---|---|
| LightGBM | 18.0% | 0.355 | 89.2% | 11.5% |
| B0b | 35.8% | 0.691 | 64.2% | 25.5% |
| B1 | 31.8% | 0.512 | 72.3% | 22.0% |
| B2_volume | 30.5% | 0.611 | 69.8% | 24.3% |
| B3_worldpop_2022 | 33.7% | 0.653 | 64.2% | 0.1% |

**RMSE of log density** is the square root of the mean squared error on the log scale, on the same log scale the model is fitted on. It punishes large misses more than the median does. **Within 50%** is the share of wards whose model estimate lies within 50% of the Stats SA figure. **Municipal error** sums each municipality's out-of-fold ward estimates and compares the sum with the summed Stats SA ward figures.

The best baseline differs by metric, so the model is compared with the best one for each (decision M20): B2_volume on median ward error (30.5% against 18.0%), B1 on RMSE (0.512 against 0.355) and B1 on municipal error (22.0% against 11.5%). B3's municipal error of 0.1% is not a test: WorldPop's South African figures are built from the same Census 2022 municipal totals that the ward figures sum to (`results.md`, B3 note under each national table).

No R² is quoted anywhere in this project. Ward area alone sets much of the log density: B0b, which ignores every feature and gives each ward the same population, scores an RMSE of log density of 0.691 on the district folds (table above), against 3.022 for B0 (in `results.md`), which gives each ward the same density. A figure such as R² would therefore look high for almost any model (decision M7b).

The **mean signed log error** of +0.023 (same table) is the average of log(model estimate / Stats SA figure). Near zero means the model runs neither high nor low overall.

## 7. The shuffled-target check

A model can score well for a bad reason: if the answer leaks into the features, the model reads it back. The **shuffled-target check** tests for one kind of leak (decision M21). Ward populations are shuffled at random across wards, so they no longer match their buildings. The whole procedure, nested search included, is rerun on the shuffled figures. If nothing leaks, the features say nothing about the shuffled figures, so the model should do no better than B0b, which ignores the features.

The mark, fixed before the run: the model's median error may not be more than 2 points below B0b's. On the district scheme the model scored 35.9% against 34.2% for B0b, so the check passes (`results.md`, National model beside the baselines, district-grouped 5-fold). The other two schemes pass too.

What it shows: the scored label and the held-out rows do not reach the fit or the search. Only the population is shuffled; the features stay as they are, so the check says nothing about a feature that carries census information. That guarantee comes from elsewhere: the allow-list (decision F7) and the list of banned inputs (decision M5). What it does not show: that there is no other kind of leak. The full checklist is in `docs/notes/leakage-check.md`.

## 8. What the model relies on: ablations and SHAP

Two checks ask which features matter (decision M26). They answer different questions.

An **ablation** removes one feature group, reruns the whole nested search on what is left, and measures how much the error rises. It asks: how much worse is the model without this group?

**SHAP values** split each ward's prediction into one contribution per feature: how far that feature pushed the predicted log density up or down from the average. The contributions add up exactly to the prediction minus the average. The mean absolute contribution over all wards says how much a feature moves predictions, in either direction. Here each ward is explained by the fold model that never trained on its district. A contribution of 0.1 is about a 10% change in a ward's estimate (`results.md`, Feature contributions).

What they show (`results.md`, Ablations, Feature contributions and "What the T3.3 tables show"):

- The 2022 building level carries the largest contribution, 1.562, about five times the next group. Building count per km² alone contributes 1.395.
- Shape and context is second, 0.323, mostly ward area (0.288).
- Removing the building level raises the median error the most, from 18.0% to 18.9% (+0.9 points). The cost is small next to its contribution, probably because building signal also sits in the V3 size group and GHSL, which can stand in for it.
- Every other group changes the median error by half a point or less. Each row is one run with no repeat, so changes that small are not read as findings.
- Shape and context has the second largest contribution, yet removing it does not raise the error (-0.3 points). The model can recover the same information from other columns. A large contribution does not mean a group is needed, which is why both checks are run.
- Keeping only **intensive features** (no ward area and no ward totals, decision F8) raises the median error by 0.6 points. An intensive feature is one that does not grow with the size of the ward, such as buildings per km², unlike a total such as building count.

## 9. Why the comparison with Stats SA is not a measure of truth

Every error figure in this note compares the model estimate with Stats SA's Ward Level Small Area Population Estimates 2022 (decision D1). Those are estimates too, and Stats SA calls them that (`data-sources.md`).

- For 4,349 wards the Stats SA figure is the Census 2022 figure for the ward, adjusted using the Post-Enumeration Survey (`results.md`, Limits of the comparison figures).
- For 119 wards it is a value raked from the Census 2011 distribution. **Raking** adjusts old counts until they add up to new totals; here, Census 2011 figures on the 2020 wards were scaled to match Census 2022 municipal totals.
- 287 wards had an unresolved collection status.
- Stats SA does not publish which wards are the 119 or the 287, so they cannot be picked out (decision M17).

The model is also trained on these figures. So "18.0% median error" means "the model estimate and Stats SA's figure differ by 18.0% at the median, in districts the model never trained on". Where they differ, two methods disagree. The difference does not say which figure is closer to how many people lived there.

## 10. Main limits

- **The 119 raked wards (M17).** They are inside every agreement figure and cannot be removed. A buildings-based estimate has no reason to agree with a figure scaled from 2011 (`results.md`, Limits of the comparison figures).
- **The 33 wards in the pooled small settlement types.** Each ward gets a settlement type from fixed rules on building features (decision M25). Types with fewer than 30 wards are pooled. For those 33 wards the median difference is 94.1% and only 18.2% are within 50%, against 15.9% to 27.8% for the five main types (`results.md`, Error analysis and "What the T3.5 tables show"). Read any single estimate in a ward of this kind with that in mind. `docs/notes/largest-differences.md` looks at some of them; that note is internal, so drop this pointer if this note is ever made public.
- **Spatial clustering.** **Moran's I** measures whether neighbouring wards have similar values; 0 means no pattern, positive means neighbours are alike. On the log errors it is 0.363, against about -0.0002 expected with no clustering, p = 0.001 from 999 permutations (`results.md`, Error analysis). Neighbouring wards tend to differ from Stats SA's figures in the same direction. That may point to a regional factor the building features do not carry, such as household size.
- **Provinces differ.** The Northern Cape differs most (32.4% median, mean signed log error +0.212), Limpopo least (13.6%) (`results.md`, Error analysis).
- **B3 is WorldPop alone (C12).** GHS-POP's ward sums are not available, so B3 runs on WorldPop only and is labelled "B3 (WorldPop only)" (`results.md`, B3 note under each national table). The GHS-POP run stopped when one Western Cape ward summed to a negative population (`docs/progress-log.md`, G2). R2 decides whether WorldPop-only B3 blocks a go (decision C12).
- **The Western Cape was the pilot.** Its wards were seen before the national search was written, so every national table is also scored without them. On district folds the median error moves from 18.0% to 17.5% (`results.md`, National, "Without the Western Cape").
- **No national intervals yet.** Every published estimate needs an interval (CLAUDE.md rule 9). The national intervals are task T4.1 (step G5). This note quotes none.
- **Buildings are not people.** Open Buildings does not say what a building is used for. Factories, sheds, schools and empty holiday homes count the same as homes (`responsible-ai.md`, Known limitations).
