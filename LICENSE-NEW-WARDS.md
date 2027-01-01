# Licence for the 2026-ward files

This file covers `new_wards_2022.csv`, `new_wards_sources.csv` and the `README.txt` that goes with them. They are a separate product from release 1.0.0, which has its own terms in `LICENSE-DATA.md`. The code is under the MIT licence in `LICENSE`.

The files are not official statistics. They are not affiliated with or endorsed by Statistics South Africa or the Municipal Demarcation Board (MDB).

## Stats SA's terms

`carried_2022`, `carried_low` and `carried_high` in the ward file, and `people` in the sources file, are reworked from Stats SA's Ward Level Small Area Population Estimates, 2022. They are not ours to license and stay under Stats SA's terms:

- credit Stats SA as the source of the basic data;
- say that the analysis is your own processing;
- get Stats SA's prior written permission before you sell the data or a reprocessed version.

The first two conditions are on Stats SA's copyright page (https://www.statssa.gov.za/?page_id=425), as Ubayd checked it on 21 November and 8 December 2026. The third comes from Stats SA publications and is kept as a condition (decisions L1 and L7). If the terms turn out to be stricter, these columns are withdrawn.

## CC BY-NC 4.0

`model_estimate`, `model_low`, `model_high` and `model_note` are computed by this project, as are `basis`, `very_uncertain` and the building shares in the sources file. They are under [Creative Commons Attribution-NonCommercial 4.0 International](https://creativecommons.org/licenses/by-nc/4.0/). Credit: Ubayd Hattas, sa-ward-population. Quote an estimate with its interval.

## Boundaries

The files hold no boundaries. Ward codes, ward numbers and municipality codes and names come from MDB and are not ours to license. The 2026 ward boundaries were used to make the files. MDB is the producer and custodian of those boundaries and has not endorsed this project. MDB's own text on reuse is quoted in `LICENSE-BOUNDARIES.md`. Get the boundaries from [MDB's open data portal](https://dataportal-mdb-sa.opendata.arcgis.com/).

## Attribution

- **Statistics South Africa.** Ward Level Small Area Population Estimates, 2022, for the carried figures and as the model's training target. Census 2011 figures on the 2011 and 2016 wards, for testing the ranges.
- **Municipal Demarcation Board.** Ward boundaries of 2011, 2016, 2020 and 2026.
- **Google Open Buildings.** 2.5D Temporal v1 and V3 polygons, by Google Research, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **The model's other inputs** are credited in `LICENSE-DATA.md`.
- **Prior work.** [Daniel de Kadt and Lethokuhle Sikosana](https://ddekadt.com/elections/sa-2026/) moved the same Stats SA figures onto the 2026 wards by another method. Their work was not used to make these files.
