# sa-ward-population

Independent ML estimates of 2022 population for South African wards (2020 boundaries), from open satellite-derived building data. Not affiliated with Stats SA.

Read before any task: the task's row in `docs/implementation-plan.md` and only the doc sections it names. Do not re-read the whole repo.

## Commands

```
uv sync                      install
uv run wardpop --help        list pipeline stages
uv run wardpop all           rebuild everything (skips unchanged stages)
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest
```

Done means all four checks pass and you paste the real output.

## Layout

`src/wardpop/` pipeline package (ingest, crosswalk, ee, features, validation, models, evaluate, export). `tests/` mirrors it. `api/` FastAPI. `web/` Next.js map. `docs/` specs and results. `notebooks/` Ubayd's own work, never imported. `data/` is git-ignored except manifests. Full spec: `docs/architecture.md`.

## Hard rules

1. Never download raw building polygons or rasters to the laptop. Reduce in Earth Engine, export small per-ward tables.
2. Never make a request to statssa.gov.za. Stats SA files are placed by hand in `data/raw/`, kept with their downloaded names, never committed, and listed in `data/raw-manifest.json`.
3. Never commit data files, secrets or `.env`. Variable names go in `.env.example`.
4. Memory: 8 GB laptop. Polars or DuckDB for tables. GeoPandas only in `ingest/`. No stage holds more than the feature table.
5. IDs (`ward_id`, municipality codes) are strings. Every ward table carries `boundary_year`. Never join two ward vintages (2011, 2016, 2020) by code: codes are reused for different polygons. Use the crosswalk tables.
6. No leakage. No population product, target-derived value, or region identifier as a feature. The buildings-only model (the `estimate` column) gets no census figure of any year. Census 2011 features go only into the census-informed model. Any ratio, scaler, threshold or imputation is fitted on training folds only. Folds come from `data/processed/folds.parquet`, never re-split. Published estimates are out-of-fold. Checklist: `docs/method.md` section 10.
7. Every Earth Engine reduction sets `scale` and `crs` explicitly.
8. Every pipeline step ships with tests and a pandera schema on its output.
9. Wording: follow `docs/responsible-ai.md`. Say "model estimate" and "areas where independent estimates differ". Never "census error", "ground truth" or "more accurate than" official figures. Every number is shown with its interval.
10. Nothing that costs money. Ask before adding a billing account, a paid tier, a deploy, a public repo or a post.
11. Typed code (mypy strict on `src/`). Plain names. No new dependency without saying why.
12. One task per branch and commit, conventional commits. Never push to `main`.

## Teaching

Ubayd is learning Python ML and geospatial work and wants to understand everything. When a task introduces a concept, explain it in a few plain sentences in the final message and say why it was done that way. Tasks marked "Ubayd" in the plan are his to do: guide and review, do not do them for him.

## End of every task

Finish with the final message format from the global instructions, then this block, filled from the next row in `docs/implementation-plan.md`:

```
NEXT
Task: <task ID and name>
Model: Opus | Sonnet | Fable | Ubayd
Effort: low | medium | high | xhigh | max
Why: <one line on why this model and effort>
Prompt: <the exact prompt to paste into Claude Code to start it>
```

If the next row is a Fable review (R1 to R4), say so and list what to bring.
