Independent model estimate, not an official statistic.

# sa-ward-population: 2022 ward population model estimates

This project makes independent model estimates of 2022 population for South African wards (2020 boundaries) from open satellite-derived building data. It is not affiliated with Stats SA and does not replace any official figure.

Status on 23 November 2026: a Western Cape pilot is live, the national run has not started, and nothing here is a finished accuracy result. Last updated 23 November 2026. Update this README when T2.1b starts, the MDB replies, or any release is cut.

## The live pilot

https://sa-ward-population.vercel.app

The pilot site is quiet on purpose. Every page carries `noindex, nofollow`, there are no posts about it, and SA Data Hub does not link to it (decisions W5, W10). It has three pages: results, method and about. The site build reads only `results.json` and `manifest.json` from the pilot release, which hold the pilot result tables.

It deliberately has no map and no ward table. Drawing ward boundaries needs permission from the Municipal Demarcation Board (MDB), which publishes the boundary files with no licence, and a permission request is out (decision L2). The ward table, with one estimate and interval per ward, stays private for now (decision O2).

Pilot sentence, as shown on the site: "Pilot: Western Cape only, 406 wards in 6 districts. These figures show the pipeline works. They are not the project's accuracy and will change when the other provinces are added."

## Pilot results

Western Cape only: 406 wards in 6 districts. The model is a buildings-only LightGBM. Each ward's estimate comes from a model trained without that ward's district, so no ward is scored by a model that saw it. Errors are percentages compared with Stats SA's ward-level estimates (Ward Level Small Area Population Estimates 2022). A difference shows two methods disagree. It does not show which figure is closer.

| Measure | Model estimate | Best baseline |
|---|---|---|
| Median absolute error, ward level | 32.0% | 39.5% (B1: one people-per-building ratio) |
| Median absolute error, municipal level (25 municipalities) | 14.4% | 23.2% (B0b: every ward gets the median ward population) |
| RMSE of log density | 0.611 | 0.563 (B1) |
| Wards within 25% of the Stats SA figure | 40.1% | 32.5% (B1) |

Three things to read with the table:

- The model's typical ward is closer to the Stats SA figure, but on RMSE of log density B1 is lower (0.563 against 0.611). The model has more large misses on the log scale. The model also runs low overall: mean signed log error is -0.135.
- Holding out a whole district costs the model 9.3 points: 22.7% on random folds, 32.0% on district folds. Random folds flatter the method, so the district figure is the one to use.
- The 90% intervals cover 82.5% of the 406 wards. The target was 88 to 92% (decision M11), so they miss it. Cape Town covers 46.6% (62 of 116 wards sit above their interval). The other districts run from 60.0% (15 wards) to 100.0%. The intervals are wide, with a median width of 278% of the estimate. They cover model error only, not uncertainty in the Stats SA figures.

Six districts cannot support an accuracy claim. These numbers show the pipeline runs end to end and where it already struggles. They will change when the other provinces are added.

Full tables, with every baseline and the shuffled-target leakage check, are in [docs/results.md](docs/results.md). The baselines were run on 16 November, the model on 17 November and the intervals on 20 November 2026.

## Status

Done:

- Ingest of the manual Stats SA files and the three MDB boundary vintages, with checks that totals reproduce.
- Earth Engine feature extraction for all 406 Western Cape wards: buildings (version 3), growth 2016 to 2022, lights, land cover, GHSL, terrain, V3 building sizes and distance to dense areas.
- Features table, fold file (district-grouped, random and pilot schemes), baselines B0, B0b, B1 and B2, the pilot model and the pilot intervals.
- A crosswalk from 2011 to 2020 wards. It failed a test fixed in advance, so it was dropped and is reported as a negative result (decisions M8, M9).
- Pilot export, the static pilot site, a banned-phrase check on public copy, and review RP (go with changes).
- Pilot site deployed on 21 November 2026.

Next, from [docs/implementation-plan.md](docs/implementation-plan.md):

- National building extraction from 1 December 2026, spread over three months to stay inside the free Earth Engine quota.
- National baselines and national LightGBM with out-of-fold estimates for all 4,468 wards, then ablations and error analysis.
- Full prediction intervals that replace the pilot ones, and a municipal view.
- Review points R2, R3 and R4 before launch, each run by a fresh session that wrote none of the code.
- Launch: remove `noindex`, publish a release, and post. Each needs Ubayd's yes. The map waits for MDB permission, and without it by 11 January 2027 the launch site is tables and charts only.

## Reproduce the pilot

Needs Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Stages that need data or Earth Engine are marked.

```
uv sync
uv run wardpop --help
```

Pipeline stages, in order:

```
uv run wardpop ingest                           # needs manual Stats SA and MDB files
uv run wardpop folds
uv run wardpop ee check                         # needs Earth Engine sign-in
uv run wardpop ee upload-wards                  # needs Earth Engine
uv run wardpop ee extract --province WC         # needs Earth Engine
uv run wardpop ee extract --province WC --year 2016   # needs Earth Engine, read by ee local-features
uv run wardpop ee group --group <key> --province WC   # needs Earth Engine, one run per feature group
uv run wardpop ee local-features --province WC
uv run wardpop features --province WC
uv run wardpop train --model baselines --scheme pilot_wc
uv run wardpop train --model gbm --scheme pilot_wc
uv run wardpop train --model intervals
uv run wardpop export --pilot
```

`uv run wardpop all` runs ingest, a check of the cached Earth Engine exports, the national features table, folds, the national baselines and the national model, in that order, and skips a stage whose inputs, code and outputs are unchanged. It never runs Earth Engine: if a cached export is missing it stops and prints the command to run by hand. The first run on an existing `data/` reruns every stage, so use `uv run wardpop all --dry-run` first. Details are in [docs/reproduce.md](docs/reproduce.md). It has not yet been run end to end on real data. The pilot commands above are not part of it and are run by hand. `train --model baselines` and `train --model gbm` rewrite their table in `docs/results.md` by default; pass `--no-write-results` to avoid that. An example group key is `lights_2022`. The feature columns each group produces are listed in [docs/data-dictionary.md](docs/data-dictionary.md).

Files you place by hand, never committed:

- The Stats SA files listed in `data/raw-manifest.json` (ward-level estimates 2022 and the Census 2011 SuperWEB exports) go in `data/raw/` under their downloaded names, with SHA-256 in the manifest. The code never makes a request to statssa.gov.za.
- The MDB ward boundary shapefiles for 2011, 2016 and 2020 are listed in the same manifest and also go in `data/raw/`.

Earth Engine needs a Google account with Earth Engine access, a Cloud project, and a browser sign-in. Setup and the monthly quota guard (110 logged hours of the 150 free) are in [docs/ee-setup.md](docs/ee-setup.md). Raw building polygons and rasters are never downloaded: Earth Engine reduces them to small per-ward tables.

Checks:

```
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest
```

## Limits and wording

Buildings are not people, building detection is weaker in dense informal settlement and under tree cover, and the building layers do not match census night exactly. The estimates are a 2022 snapshot on the 2020 wards, not a current figure and not valid for the 2026 ward boundaries.

The comparison figures are Stats SA's estimates, and for 119 wards they come from the 2011 distribution, so agreement with them is not the same as being close to the truth. Public wording says "model estimate" with its interval, and "areas where independent estimates differ". It never ranks places by size of difference. The rules are in [docs/responsible-ai.md](docs/responsible-ai.md) and a test checks public copy against them.

## Licence

- Code: MIT, in `LICENSE`.
- Columns this project computes: CC BY-NC 4.0. `LICENSE-DATA.md` lists them.
- Stats SA figures stay under Stats SA's terms: credit Stats SA as the source, say the analysis is your own processing, and get Stats SA's prior written permission before selling the data or a reprocessed version.
- Inputs are credited as sources: Google Open Buildings (CC BY 4.0), ESA WorldCover (CC BY 4.0), VIIRS night lights, European Commission JRC GHSL and NASA SRTM.

Details are in [LICENSE-DATA.md](LICENSE-DATA.md).

## More documentation

Everything else is in [docs/](docs/): standing decisions (`decisions.md`), method (`method.md`), architecture, data sources, the implementation plan, review notes, and how the site was deployed (`deploy.md`).
