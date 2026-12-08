# The 20 wards with the largest differences

Written by an agent (Claude Opus 5.5) on 8 December 2026, under decision P14. It takes the place of task T3.6, which was Ubayd's to do.

**Internal.** This note lists named wards by the size of their difference from Stats SA's figure. It stays internal until review R4 decides whether any of it may be public (decision W3). It is not public copy under W9 and must not be copied into `web/`, `README.md` or `docs/results.md` before that decision.

## What this note is and is not

- **Data only.** Every observation comes from the national feature table, the fixed settlement-type rules (decision M25) and the stored out-of-fold log errors. Nobody looked at satellite imagery for this note. T3.6 as first planned asked for a look at imagery; P14 replaced that with a data-only note.
- **Which 20.** The 20 wards with the largest absolute log error of the national LightGBM model on the district-grouped 5-fold scheme. The log error is ln(model estimate / Stats SA figure). Each model estimate is out-of-fold: it comes from a model that did not train on the ward's district (decision M2).
- **Point estimates, no intervals.** The national intervals (task T4.1, step G5) do not exist yet, so no estimate here has its interval. That alone keeps this note out of public copy (CLAUDE.md rule 9).
- **Both figures are estimates.** Stats SA calls its ward figures small area estimates (`docs/data-sources.md`). For 4,349 wards they are PES-adjusted Census 2022 figures; for 119 wards they are raked from the Census 2011 distribution, and 287 wards had an unresolved collection status. Stats SA does not say which wards those are (decision M17), so this note cannot say whether any of the 20 is among them.
- **Nothing here says which figure is closer.** A large difference means two methods disagree in that ward. These are areas where independent estimates differ, and some may deserve a closer look.

## Before any public version

- Replace the high-rise and sparse labels with "pooled small type" and drop the 13 and 20 per-type counts. Public tables show only the pool of 33 (decision M25), and small groups can identify places by subtraction (the M23 lesson in `docs/agent-lessons.md`).
- Under W3 there is no ranking of places by size of difference. A list of the 20 wards with the largest differences is not public copy in this form, whatever order its rows are in.
- If the repo is made public, this file and its git history go public with it.

## How the 20 were chosen

The conductor built the list from the stored district-fold files in `data/processed/` and `data/interim/` (not committed) and passed it to this session as a CSV. The selection, as a polars query:

```python
import polars as pl

keys = ["ward_id", "boundary_year"]
residuals = pl.read_parquet("data/processed/errors/residuals_district_5fold.parquet")
predicted = pl.read_parquet("data/processed/predictions/gbm_national_district_5fold.parquet")
population = pl.read_parquet("data/interim/ward_population_2022.parquet")
wards = pl.read_parquet("data/interim/wards_2020.parquet")
features = pl.read_parquet("data/processed/features.parquet")

top20 = (
    residuals.select(*keys, "fold", "province_code", "settlement_type", "log_error")
    .join(predicted.select(*keys, "predicted"), on=keys)
    .join(population.select(*keys, "population"), on=keys)
    .join(wards, on=keys)
    .join(features, on=keys)
    .sort(pl.col("log_error").abs(), descending=True)
    .head(20)
)
```

This session did not rerun it: the worktree has no `data/` folder. The log errors in the CSV match ln(model estimate / Stats SA figure) to within 2e-15.

## The table

Sorted by province code and then ward code, not by size of difference. The ratio is the model estimate divided by the Stats SA figure: above 1, the model estimate is higher; below 1, it is lower. People are rounded to whole numbers. Settlement types are labels from the fixed rules in decision M25 (building density, mean height, small-footprint share and distance to a dense cell), not a description of what is on the ground.

| Ward code | Province | Municipality code | Settlement type (M25 rule) | Stats SA figure | Model estimate | Ratio |
|---|---|---|---|---|---|---|
| 21004012 | EC | EC104 | Farmland | 204 | 2,041 | 10.0 |
| 21504002 | EC | EC154 | Rural village | 73 | 9,050 | 123.6 |
| 30605007 | NC | NC065 | Sparse | 1,863 | 18,664 | 10.0 |
| 30606003 | NC | NC066 | Sparse | 1,245 | 14,531 | 11.7 |
| 30606006 | NC | NC066 | Sparse | 1,382 | 15,114 | 10.9 |
| 30607005 | NC | NC067 | Farmland | 925 | 4,910 | 5.3 |
| 30607006 | NC | NC067 | Farmland | 1,148 | 11,034 | 9.6 |
| 30805006 | NC | NC085 | Sparse | 4,022 | 18,021 | 4.5 |
| 30807016 | NC | NC087 | Sparse | 6,569 | 30,147 | 4.6 |
| 34503002 | NC | NC453 | Rural village | 2,576 | 15,032 | 5.8 |
| 34503008 | NC | NC453 | Rural village | 110 | 4,499 | 40.9 |
| 64005022 | NW | NW405 | Suburban | 506 | 2,514 | 5.0 |
| 79800059 | GT | JHB | High-rise or apartment | 13,031 | 1,119 | 0.086 |
| 79800062 | GT | JHB | High-rise or apartment | 14,993 | 881 | 0.059 |
| 79800063 | GT | JHB | High-rise or apartment | 76,487 | 1,001 | 0.013 |
| 79800064 | GT | JHB | High-rise or apartment | 38,181 | 2,752 | 0.072 |
| 79800067 | GT | JHB | High-rise or apartment | 25,362 | 5,397 | 0.213 |
| 79800123 | GT | JHB | High-rise or apartment | 24,539 | 3,650 | 0.149 |
| 79900081 | GT | TSH | High-rise or apartment | 23,522 | 4,757 | 0.202 |
| 93601003 | LIM | LIM361 | Rural village | 926 | 6,613 | 7.1 |

Across the 20: the model estimate is higher than the Stats SA figure in 13 wards, all outside Gauteng, and lower in 7, all in Gauteng and all typed high-rise or apartment. Nine of the 20 are in the Northern Cape, which holds 232 of the 4,468 wards (`docs/results.md`, Error analysis).

"Per building" below means a figure divided by the ward's 2022 building count from the Open Buildings temporal layer (a sum of fractional counts, so not a whole number).

## Gauteng wards typed high-rise or apartment (7 wards)

Six wards in the City of Johannesburg (municipality code JHB, ward codes starting 798) and one in Tshwane (TSH, ward code starting 799). The model estimate is 0.013 to 0.213 times the Stats SA figure.

What the building features show:

- Small, densely built wards: 0.36 to 4.71 km², 1,410 to 2,442 buildings per km², WorldCover built-up share 0.55 to 0.94.
- Tall buildings by the layer's own height: mean height of built pixels 12.0 to 36.4 m, unmasked volume 2,114 to 6,657 m³ per building.
- Bright at night: mean VIIRS radiance 36.5 to 47.3.
- The Stats SA figure is 3.8 to 75.3 people per building. The model estimate is 0.81 to 2.23 per building.
- Ward 79800063 has the largest Stats SA figure of the 20, 76,487 on 0.48 km², with 1,015 buildings and a mean height of 36.4 m.

The model estimate stays near one to two people per building even where the buildings are tall. `method.md` section 8 lists apartment blocks, hostels and student residences as an expected weak spot: many people per footprint, and a height layer from Sentinel-2 that is coarse. The features here match that description. They do not show how many people live in these buildings.

All six Johannesburg wards are in district fold 4, so their estimates come from a model that trained on no Johannesburg ward. Johannesburg is a metro, and each metro is one district group (`method.md` section 4, decision M3).

## Large, sparsely built Northern Cape wards (7 wards)

Wards 30605007, 30606003, 30606006, 30607005, 30607006, 30805006 and 30807016, in districts DC6 and DC8 (municipalities NC065, NC066, NC067, NC085 and NC087). Five are typed sparse and two farmland. The model estimate is 4.5 to 11.7 times the Stats SA figure.

What the building features show:

- Very large wards with very few buildings per km²: 986 to 28,456 km², 0.49 to 2.28 buildings per km².
- Far from any dense settlement: 19 to 96 km to the nearest 1 km cell with 1,000 or more buildings.
- Almost no light at night: mean radiance below 0.02 in every one.
- In each of the seven, the 2022 building count (2,250 to 13,917) is larger than the Stats SA figure (925 to 6,569). The Stats SA figure is 0.10 to 0.47 people per building; the model estimate is 0.95 to 2.18.
- All seven are in district fold 3.

`method.md` section 8 lists farms as an expected weak spot: sheds, barns and packing houses count as buildings, and the building layer does not say what a building is used for. The features show many detected structures and few people in the Stats SA figure. They do not show what the structures are.

## Rural wards with few people per building in the Stats SA figure (5 wards)

Wards 21004012 (EC104, farmland), 21504002 (EC154, rural village), 34503002 and 34503008 (both NC453, rural village) and 93601003 (LIM361, rural village). The model estimate is 5.8 to 123.6 times the Stats SA figure. The Stats SA figures are 73 to 2,576, against 622 to 16,770 buildings: 0.008 to 0.33 people per building in the Stats SA figure, 0.90 to 3.28 in the model estimate.

Ward by ward:

- **21504002** (EC154): 73 people in the Stats SA figure, 8,834 buildings on 70 km² (126 per km²). Mean height 4.4 m, no GHSL non-residential surface, building count 1.17 times its 2016 count. This ward has the largest ratio of the 20.
- **34503008** (NC453): 110 people, 4,933 buildings on 236 km². Mean height 9.3 m, 1,410 m³ per building, GHSL non-residential share 0.147, night lights 3.0.
- **34503002** (NC453): 2,576 people, 16,770 buildings on 1,527 km². The building count is 1.94 times its 2016 count, the largest growth among the 20.
- **93601003** (LIM361): 926 people, 3,311 buildings on 5.3 km² (627 per km²). 43% of V3 footprints are under 20 m², the median footprint is 21.9 m², and mean height is 3.1 m.
- **21004012** (EC104): 204 people, 622 buildings on 19.7 km². Mean height 8.8 m, 1,753 m³ per building, GHSL non-residential share 0.067.

In all five the Stats SA figure is below one person for every three buildings, and in two it is below one person for every 40. The model estimate is close to one person per building or more in each. Whether the buildings are lived in is not something the features can show.

## A North West ward typed suburban (1 ward)

Ward 64005022 (NW405): 0.89 km², 1,270 buildings (1,426 per km²). Stats SA figure 506 (0.40 per building), model estimate 2,514 (1.98 per building), ratio 5.0. Night lights 22.1, WorldCover built-up share 0.70, GHSL non-residential share 0.13, 2,217 m³ per building, median V3 footprint 144 m². `method.md` section 8 lists industrial and commercial wards (large buildings, few residents) as an expected weak spot. The features alone do not show which buildings are homes.

## Pooled small settlement types

Under M25, settlement types with fewer than 30 wards are pooled in public tables, and `docs/results.md` shows only the pool of 33 wards (median difference 94.1%). The pool is the 13 wards typed high-rise or apartment and the 20 typed sparse. Twelve of those 33 are in this list: all 7 high-rise wards above and 5 of the sparse ones. The per-type counts in this paragraph are internal for the same reason as the rest of the note (M25, W3).

## What this note cannot say

- Which figure is closer in any ward.
- Whether any ward is one of the 119 raked or 287 unresolved wards (M17).
- What any building is used for, or whether it is lived in. No imagery was looked at.
- How wide each estimate's interval is (no national intervals yet).
