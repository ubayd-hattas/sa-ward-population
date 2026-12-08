# Architecture and repo specification

Written 15 November 2026. Working name: `sa-ward-population`. Python package: `wardpop`.

**Amended at review R1, 16 November 2026.** `docs/decisions.md` wins where the two disagree. The crosswalk failed its test, so the release has no `estimate_informed`, `population_2011` or `negative_growth_flag` columns and `processed/census_history_on_2020wards.parquet` is never written (M8). Geometry files are published only with MDB's permission (L2, L5). The copy check covers public copy only (W9). The API is optional (C7).

## Principles

1. Earth Engine does the heavy geospatial work. The laptop only ever holds small tables (thousands of rows).
2. Every stage reads files and writes files. No stage depends on memory left over from another.
3. Published data are static, versioned files. The API and the map read those files. If the API host disappears, the files still work.
4. Nothing that costs money, and no service whose loss breaks the project.

## Repo layout

```
sa-ward-population/
  CLAUDE.md
  README.md
  LICENSE                 MIT (code)
  LICENSE-DATA.md         CC BY-NC 4.0 (outputs) plus attributions
  pyproject.toml          uv, ruff, mypy, pytest config
  .github/workflows/      ci.yml, tiles.yml
  docs/                   these documents, model card, data card, report
  src/wardpop/
    cli.py                Typer app: one command per stage, plus `all`
    config.py             paths, asset IDs, seeds, version (one place)
    schemas.py            pandera schemas for every table
    ingest/               read manual downloads, build canonical ward tables
    crosswalk/            carry 2011-era figures onto 2020 wards
    ee/                   Earth Engine reducers and export tasks
    features/             assemble the feature table
    validation/           folds, metrics
    models/               baselines, LightGBM, quantile and conformal
    evaluate/             error analysis, report tables and figures
    export/               release files
  tests/                  mirrors src/, plus fixtures/ (tiny synthetic wards)
  notebooks/              Ubayd's explorations. Not imported by the pipeline.
  data/                   git-ignored except manifests
    raw-manifest.json     committed: file names, sources, SHA-256
    raw/                  manual downloads, kept as downloaded, never committed
    interim/              canonical wards, crosswalks, EE exports (cache)
    processed/            feature table, folds, predictions
    release/v<version>/   files that get published
  api/                    FastAPI app
  web/                    Next.js map
```

One repo holds the pipeline, the API and the map. They are small, they version together, and a recruiter sees the whole system in one place.

## Tooling

| Need | Choice | Why |
|---|---|---|
| Environment | uv | Fast, lockfile, works on Windows. |
| Lint and format | ruff | One tool. |
| Types | mypy in strict mode on `src/` | Catches table and unit mix-ups early. |
| Tests | pytest | Standard. |
| Table schemas | pandera | A wrong join or a missing column fails loudly at the stage boundary. |
| Tables | Polars, with DuckDB for joins. GeoPandas only in `ingest/` for the ward shapefile. | Low memory. The ward shapefile is small enough for GeoPandas. |
| Runner | Typer CLI: `uv run wardpop <stage>` and `uv run wardpop all` | Make is awkward on Windows. A Python CLI is testable. |
| Experiment tracking | MLflow, local, SQLite backend in `mlruns/` (git-ignored) | Recognised by employers, no server needed. Each run logs params, fold file hash, feature table hash, metrics. |
| Data versioning | Content hashes in a manifest per stage. No DVC. | One person, small files. A stage is skipped if its inputs' hashes are unchanged. |

## Pipeline stages

| Stage | Command | Input | Output | Runs on |
|---|---|---|---|---|
| ingest | `wardpop ingest` | Manual downloads in `data/raw/`, located through `data/raw-manifest.json` and checked against its SHA-256 values | `interim/ward_population_2022.parquet` (total, sex, 18 age bands), `interim/municipal_population_2022.parquet`, `interim/census2011_on_2016wards.parquet`, `interim/census_1996_2011_on_2011wards.parquet`, and once boundary files exist `interim/wards_<year>.parquet` for 2020, 2016 and 2011 (ID, parent codes, area, geometry) | Laptop |
| crosswalk | `wardpop crosswalk` | The three ward geometry tables, building counts per overlap piece from Earth Engine | `interim/crosswalk_2016_to_2020.parquet`, `interim/crosswalk_2011_to_2020.parquet`, `interim/crosswalk_2011_to_2016.parquet` (test only), `processed/census_history_on_2020wards.parquet`, a test report | Laptop and EE |
| ee-upload | `wardpop ee upload-wards` | `interim/wards_2020.parquet` | Ward polygons as an Earth Engine table asset | Laptop to EE |
| ee-extract | `wardpop ee extract --province WC` | EE asset, public EE datasets | One CSV per province per feature group in `interim/ee/`, plus a log of EECU used | EE batch tasks |
| features | `wardpop features` | EE exports | `processed/features.parquet`, `docs/data-dictionary.md` | Laptop |
| folds | `wardpop folds` | `interim/wards_2020.parquet` | `processed/folds.parquet` (rebuilt from a fixed seed, not committed, hash recorded in each run) | Laptop |
| train | `wardpop train` | features, folds, population | Out-of-fold predictions, models, MLflow run | Laptop |
| evaluate | `wardpop evaluate` | Predictions | Metrics tables, figures, `docs/results.md` | Laptop |
| export | `wardpop export` | Predictions, wards | `release/v<version>/` | Laptop |
| all | `wardpop all` | Everything above except Earth Engine | The national pipeline: ingest, features, folds, national baselines, national model (decision P16). The pilot runs and pilot export are run by hand. The crosswalk is left out (decisions M8, M9) | Skips stages whose inputs, code and parameters are unchanged (`data/processed/pipeline-manifest.json`). Never runs Earth Engine |

The SuperWEB exports need a dedicated reader (semicolon separator, decimal comma, header block, `Total` row and column, three label formats). The rules are listed in `data-sources.md` under "Files on disk". Tables of different ward vintages are never joined by ward code, only through a crosswalk table.

"One command rebuilds everything" means: given the manual Stats SA files and the cached Earth Engine exports in `data/interim`, `uv run wardpop all` rebuilds the national tables and models. The national release export joins it in task G7b. `all` never calls Earth Engine. If an export is missing it stops and prints the `wardpop ee ...` command to run by hand. A stage is skipped only when the SHA-256 of its inputs, its code (the whole `src/wardpop` package, `pyproject.toml` and `uv.lock`) and its parameters match the manifest, every output file is present and still hashes to the recorded value, and no earlier stage ran in the same invocation. How to run it: `docs/reproduce.md`.

### Earth Engine rules

- Never export raw building polygons. Reduce to per-ward numbers in Earth Engine and export the table.
- Building counts come from summing the temporal raster band, which is far cheaper than joining 1.8 billion polygons to wards. The V3 polygons are used only for the size-distribution features, filtered to South Africa and reduced per ward.
- Work in batches (one province or district per task) so a failed task loses little and tasks can resume.
- Every reduction states its `scale` and `crs` explicitly. A test checks that a sum is stable when the scale setting changes.
- The pilot records EECU-hours used. The national run does not start until the projected total fits inside the monthly 150 with room to spare.

## Release files (the contract)

Everything downstream, including SA Data Hub, reads only these. Frozen at review R3.

```
release/v1.0.0/
  ward_estimates.csv
  ward_estimates.parquet
  municipality_estimates.csv
  wards.pmtiles                 simplified ward polygons + estimate fields
  wards_simplified.geojson      fallback if tiles are unavailable
  schema.json                   column names, types, units, descriptions
  manifest.json                 version, date, git commit, input hashes, model run ID, metrics summary
  LICENSE-DATA.md
```

`ward_estimates` columns:

| Column | Type | Notes |
|---|---|---|
| `ward_id` | string | The 8-digit Stats SA ward code (confirmed). Digits 1 to 5 identify the municipality. String, never integer. |
| `boundary_year` | int | 2020 |
| `ward_number`, `municipality_code`, `municipality_name`, `district_code`, `province_code` | string | Official codes, for example `CPT`, `WC`. |
| `estimate_year` | int | 2022 |
| `estimate` | int | Out-of-fold point estimate from the buildings-only model. |
| `interval_low`, `interval_high` | int | 90% prediction interval for `estimate`. |
| `estimate_constrained` | int | `estimate` scaled to the Census 2022 municipal total. |
| `estimate_informed`, `informed_low`, `informed_high` | | Not published. The crosswalk failed its test (decision M8). |
| `population_2011` | | Not published, same reason. |
| `negative_growth_flag` | | Not published, same reason. |
| `reference_population` | int | Stats SA ward-level estimate, with source named in `schema.json`. |
| `difference_pct` | float | `(estimate - reference) / reference`. |
| `settlement_type` | string | From `method.md` section 8. |
| `model_version` | string | Same as the release version. |
| `kind` | string | Always `model_estimate`. Lets any consumer keep these apart from official figures. |

`reference_population` and `population_2011` republish or rework Stats SA figures. They are not ours to license: they stay under Stats SA's reuse terms, and `LICENSE-DATA.md` says so. CC BY-NC covers only the columns this project produced. If the terms on the Stats SA site turn out stricter than expected, these columns and `difference_pct` are dropped and the docs link to the source files instead. Reference figures are rounded to whole people at publication. The source values are fractional.

Versioning is semantic: major for a schema or boundary change, minor for a retrained model, patch for corrections. A published version is never edited. Releases are attached to GitHub Releases, which gives each version a permanent URL.

## API

Read-only, small, and replaceable by static files.

- **FastAPI** in `api/`, loading `ward_estimates.parquet` and `municipality_estimates.csv` into memory at start (a few thousand rows).
- **Endpoints** under `/api/v1/`:
  - `GET /wards/{ward_id}`
  - `GET /wards?municipality=CPT&limit=&offset=`
  - `GET /municipalities/{code}` and `GET /municipalities`
  - `GET /meta` (version, date, licence, citation, metrics summary)
  - OpenAPI docs at `/api/v1/docs`
- Every response carries `kind: "model_estimate"`, the interval, the model version and a link to the method page.
- **Caching:** data for a version never change, so responses send long `Cache-Control` headers and Vercel's CDN serves most requests without invoking the function.
- **Rate limiting:** an in-memory limiter does not work across serverless instances. Decision: rely on CDN caching and small paginated responses, add a per-IP limiter in the app as a best effort, and state the limits in the docs. Platform-level rate limiting is available on Hobby (verified 15 November 2026): one WAF rate-limit rule per project, fixed window, counted per IP, and counters are kept per region so the limit is approximate. T5.2 configures that one rule.
- **Host:** Vercel Python function, same platform as the frontend, no expiring credit. Limits in `data-sources.md`.
- **Fallback:** the export stage also writes `api-static/v1/wards/<ward_id>.json`. If Python hosting on the free tier stops working, the frontend and documentation point at those files and nothing else changes.

## Frontend

- **Next.js (App Router), TypeScript, Tailwind**, in `web/`. Use the current Next.js major at build time. SA Data Hub is moving to Next 16, so match it.
- **MapLibre GL JS** with a **PMTiles** file served as a static asset. No tile server and no map API key. Basemap: a free vector style that needs no key, chosen and licence-checked in T5.4.
- **Tiles are built in GitHub Actions** with tippecanoe on Ubuntu, because tippecanoe does not run natively on Windows. The workflow takes the release GeoJSON and uploads `wards.pmtiles` to the GitHub Release.
- **Pages:** map with ward search, ward detail (estimate, interval, comparison figure, settlement type, plain-language caveats), municipality table, method, downloads, about.
- **Accessibility:** the map is never the only route to a number. Every figure is reachable through search and a table. Colour scale chosen for colour-blind readers, with a text legend.
- **Design tokens** live in one file, `web/src/styles/tokens.css`, copied from SA Data Hub with its commit hash recorded. See `sa-data-hub-integration.md`.

## CI

`ci.yml`, on every push and pull request:

1. `uv sync --frozen`
2. `ruff check` and `ruff format --check`
3. `mypy src`
4. `pytest`, including a run of the whole pipeline from `features` to `export` on a synthetic fixture of about 60 fake wards
5. `web/`: typecheck, lint, build
6. A copy check: fails if banned phrases from `responsible-ai.md` appear in `web/`, `docs/` or `README.md`

No Earth Engine calls in CI. Earth Engine code is tested with recorded small responses and a manual smoke command.

## Memory budget

The laptop has 8 GB with little free. Rules:

- No stage loads more than the feature table (thousands of rows, tens of columns).
- OpenStreetMap extracts and raw raster downloads are not part of version 1.
- LightGBM runs with `n_jobs=4` and small trees. The 30-setting search with nested folds should take minutes. If it takes more than 20, reduce the search, do not parallelise further.
- MLflow UI and the Next.js dev server are not run at the same time as training.

## Secrets

Earth Engine authentication uses the local credential store from `earthengine authenticate`. The project ID is read from the `EE_PROJECT` environment variable. No keys in the repo, and `.env` is git-ignored with a committed `.env.example` listing variable names.
