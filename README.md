Independent model estimate, not an official statistic.

# sa-ward-population: 2022 ward population model estimates

This project estimates the 2022 population of every South African ward (4,468 wards, 2020 boundaries) from open satellite-derived building data, and gives every estimate a 90% interval. It is by a student, it is not affiliated with Stats SA, and it does not replace any official figure.

It is for researchers, journalists and students who want an independent second estimate to read beside Stats SA's ward figures (the model is trained on those 2022 ward figures as its target, and uses no census figure as a feature), and for anyone learning how spatial validation and prediction intervals work on real data. It is not for allocating funds, for legal or electoral use, or for anything that needs an official or current figure. The full "not for" list is in the [model card](docs/model-card.md).

**Release 1.0.0.** The files are on the [release page](https://github.com/ubayd-hattas/sa-ward-population/releases/tag/v1.0.0) and the figures can be read on the [site](https://sa-ward-population.vercel.app), which has a ward map, a ward lookup and a municipality table. The map's outlines are simplified from Municipal Demarcation Board (MDB) boundaries. MDB has not endorsed this project.

## What the release holds

- `ward_estimates_2022`: one row per ward with the model estimate, its 90% interval, and Stats SA's ward-level figure beside it. CSV and Parquet.
- `municipality_estimates_2022`: one row per municipality (213) with the sum of its wards' estimates, a 90% interval, and Stats SA's municipal figure.
- `schema.json`, `manifest.json` (with a SHA-256 for every file) and `LICENSE-DATA.md`.

Every published ward estimate is out-of-fold: it comes from a model trained without that ward's district. The pipeline writes the files to `data/release/v1.0.0/`, which is git-ignored. The per-ward JSON files are not attached to the GitHub release, because they repeat the ward table.

## Results

All errors compare the model with Stats SA's Ward Level Small Area Population Estimates 2022 (the comparison product, itself an estimate). A difference shows that two methods disagree. It does not show which figure is closer. Figures are from [docs/results.md](docs/results.md).

On district-grouped 5-fold (every ward scored by a model that trained on none of its district), over all 4,468 wards:

| Method | Median abs. % error, ward | RMSE of log density | Median abs. % error, municipality |
|---|---|---|---|
| LightGBM (this model) | 18.0% | 0.355 | 11.5% |
| B2, volume: log population on log building volume | 30.5% | 0.611 | 24.3% |
| B1: one people-per-building ratio | 31.8% | 0.512 | 22.0% |
| B0b: every ward gets the median ward population | 35.8% | 0.691 | 25.5% |

Leaving one whole province out, the model's ward median is 20.9% (best baseline 29.4%). On random folds, shown for reference only, it is 15.3%. Random folds flatter the method, so the district and province figures are the ones to use. The baselines B0 and B3 (WorldPop only) are in [docs/results.md](docs/results.md). B3's municipal column is not an independent test, because WorldPop is built from the same Census 2022 municipal totals.

![Mean absolute contribution of each feature group to the model's predictions](docs/figures/t33_contributions_by_group.svg)

The 2022 building level carries most of the signal. Removing it raises the median error by 0.9 points.

### Intervals, and how wide they are

The 90% intervals cover Stats SA's figure for 90.9% of wards on district folds (91.6% leaving one province out). That was measured, not guaranteed. They are wide:

- the median 90% interval is 100% of the estimate wide;
- 10% of wards have an interval wider than 185% of the estimate, and 1% wider than 996%;
- the widest is 34.8 times as wide as its estimate.

Intervals cover model error only. They do not cover uncertainty in Stats SA's figures or in the census.

### Where it differs most

- By province on district folds, model estimates and Stats SA's figures differ most in the Northern Cape (median 32.4%) and least in Limpopo (13.6%). The Northern Cape's intervals cover 84.9% of wards, 76.7% when the province is held out.
- By settlement type, they differ most in farmland (27.8%) and suburban wards (25.2%).
- 33 wards in the pooled small settlement types differ by 94.1% at the median. Their median interval is 978% of the estimate wide and holds Stats SA's figure for 63.6% of them (24.2% leaving one province out). Read any estimate, interval or difference in a ward of this kind with that in mind.
- Neighbouring wards tend to differ from Stats SA's figures in the same direction (Moran's I 0.363).

## Documents

- [Model card](docs/model-card.md): intended use, the "not for" list, metrics, baselines, uncertainty, limitations.
- [Data card](docs/data-card.md): columns, sources and licences, processing, versions.
- [Results](docs/results.md): every table, with the decision that fixed each rule.
- [Method](docs/method.md), [standing decisions](docs/decisions.md), [responsible-AI wording rules](docs/responsible-ai.md).

## Reproduce

Needs Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```
uv sync
uv run wardpop --help
uv run wardpop all --dry-run     # what would run and why; writes nothing
uv run wardpop all               # rebuild everything, skipping unchanged stages
```

`uv run wardpop all` does not run end to end from a fresh clone. It needs two sets of inputs that are not in the repository:

1. The Stats SA files in `data/raw/`, with their downloaded names, listed with SHA-256 in `data/raw-manifest.json`. Ubayd places them by hand. No code requests statssa.gov.za. The MDB ward shapefiles go in the same folder.
2. The cached Earth Engine exports in `data/interim/ee/`, for all nine provinces. `all` never runs Earth Engine: if an export is missing it stops and prints the command to run by hand. Making those exports needs a Google account with Earth Engine access, a browser sign-in and a Cloud project, and it ran on the free Community tier (150 EECU-hours a month) over November to December 2026. Setup and the quota guard are in [docs/ee-setup.md](docs/ee-setup.md). Raw building polygons and rasters are never downloaded: Earth Engine reduces them to small per-ward tables.

Without those you can still run the tests, which use synthetic data, and read the stored results in `docs/results.md`. The release files are made by `wardpop all` and are not committed. The full stage list and the skipping rules are in [docs/reproduce.md](docs/reproduce.md).

Checks:

```
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest
```

The site is in `web/`: `npm ci`, then `NATIONAL_RELEASE_DIR=<release folder> npm run build`. It reads only the public release files. Deploys are done by Ubayd by hand.

## Limits

Buildings are not people. Open Buildings does not say what a building is used for, and detection is weaker in dense informal settlement and under tree cover. The building layers do not match census night exactly. The estimates are a 2022 snapshot on the 2020 wards: not a current figure, and not valid for the 2026 ward boundaries. Separate 2022 figures for the 2026 wards are on the site's [2026 wards page](https://sa-ward-population.vercel.app/new-wards/), with their limits in [section 10 of the data card](docs/data-card.md) and their terms in [LICENSE-NEW-WARDS.md](LICENSE-NEW-WARDS.md).

The comparison figures are Stats SA's estimates. For 119 wards they come from the 2011 distribution, and 287 wards had an unresolved collection status. Stats SA does not say which, so this project cannot flag them. Agreement with that product is not the same as being close to a true count.

Wording follows [docs/responsible-ai.md](docs/responsible-ai.md): "model estimate" with its interval, and "areas where independent estimates differ". Places are never ranked by size of difference, and a test checks public copy against the banned phrases.

## Licence

- Code: MIT, in `LICENSE`. Libraries that ship with the site keep their own licences, in [web/public/third-party-notices.txt](web/public/third-party-notices.txt).
- Columns this project computes: CC BY-NC 4.0. `LICENSE-DATA.md` lists them.
- Stats SA figures stay under Stats SA's terms: credit Stats SA as the source, say the analysis is your own processing, and get Stats SA's prior written permission before selling the data or a reprocessed version. In the release these are `reference_population` and `difference_pct`.
- Inputs are credited as sources: Google Open Buildings (CC BY 4.0), ESA WorldCover (CC BY 4.0), VIIRS night lights, European Commission JRC GHSL and NASA SRTM.
- The ward outlines on the map are simplified from MDB's 2020 ward boundaries. MDB is their producer and custodian and has not endorsed this project. They are under neither licence above and may not be sold or used commercially: see [LICENSE-BOUNDARIES.md](LICENSE-BOUNDARIES.md). The release files carry no boundaries.

Not affiliated with Statistics South Africa, the University of Cape Town or the Municipal Demarcation Board. The author's father is a director at Stats SA. He had no part in this project, and it uses only published data.

## Contact

Ubayd Hattas, first-year BSc student, University of Cape Town: uhattas@gmail.com. Corrections and questions about the method are welcome.
