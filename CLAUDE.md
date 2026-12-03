# sa-ward-population

Independent ML estimates of 2022 population for South African wards (2020 boundaries), from open satellite-derived building data. Not affiliated with Stats SA.

Read before any task: `docs/decisions.md`, the task's row in `docs/implementation-plan.md`, and only the doc sections it names. Do not re-read the whole repo.

Lessons from earlier tasks: `docs/agent-lessons.md`.

`docs/decisions.md` lists every standing decision and wins over older docs. Do not reopen one without new evidence. If you have new evidence on method, licence or framing, stop and ask Ubayd. Add a line there for any new standing decision, in the same PR.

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
2. No script, pipeline or agent loop makes a request to statssa.gov.za. The one exception: the `browse-for-me` skill in Ubayd's own Chrome, while Ubayd is there, a few pages at a time, stopping at any block, with Ubayd's yes before each download. Stats SA files go into `data/raw/` unchanged, keep their downloaded names, are never committed, and are listed in `data/raw-manifest.json`.
3. Never commit data files, secrets or `.env`. Variable names go in `.env.example`.
4. Memory: 8 GB laptop. Polars or DuckDB for tables. GeoPandas only in `ingest/`. No stage holds more than the feature table.
5. IDs (`ward_id`, municipality codes) are strings. Every ward table carries `boundary_year`. Never join two ward vintages (2011, 2016, 2020) by code: codes are reused for different polygons. Use the crosswalk tables.
6. No leakage. No population product, target-derived value, or region identifier as a feature. The buildings-only model (the `estimate` column) gets no census figure of any year. There is no census-informed model: the crosswalk failed its test and it was dropped at review R1 (decision M8). The crosswalk tables feed no model. Model features come only from the allow-list in the feature registry. Any ratio, scaler, threshold or imputation is fitted on training folds only. Folds come from `data/processed/folds.parquet`, never re-split. Published estimates are out-of-fold. Checklist: `docs/method.md` section 10.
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
Model: Opus | Sonnet | Ubayd
Effort: low | medium | high | xhigh | max
Why: <one line on why this model and effort>
Prompt: <the exact prompt to paste into Claude Code to start it>
```

If the next row is a review point (RP, R2, R3 or R4), say so, list what to bring, and give the prompt for a fresh Opus session at xhigh.

## Reviews

Review points are run by Opus at xhigh, following `docs/review-checklist.md`, in a fresh session that wrote none of the code or copy under review. The reviewer changes no code, test, pass mark or data. It appends its verdict to `docs/review-notes/<ID>.md`. Changes it asks for become separate tasks. A reviewer does not move a pass mark and does not reopen `docs/decisions.md`: it writes down the evidence and leaves the decision to Ubayd.

## Autonomy rules

Ubayd has asked for autonomous work through the plan. Follow these until he withdraws them.

### Loop

1. Work each task on its own branch, with small logical conventional commits that each leave the repo working.
2. Run `ruff check`, `ruff format --check`, `mypy src` and `pytest` before every push.
3. Open a PR and wait for CI. If CI is green and the PR only touches docs, tests, config or code covered by passing tests, merge it yourself with a merge commit, sync `main`, and move to the next task in `docs/implementation-plan.md`.
4. If CI fails, fix it on the same branch. Two failed fix attempts on the same problem means stop and report.
5. After each task, append a one-line entry to `docs/progress-log.md` (date, task, PR link, result), then continue.

### Stop only when

- The next task is tagged Ubayd, or tagged with a different model from this session's, or tagged with a higher effort than this session's. Stop and give the NEXT block. If the next task has the same model and the same or a lower effort (an Opus session reaching another Opus task, for example), continue.
- A decision would change the method, the data licence position or the framing rules in `docs/responsible-ai.md`.
- A review point marked in the implementation plan is reached. Write `docs/review-notes/<ID>.md` summarising what was built, what was verified and open questions, then stop. The review runs in a fresh Opus session at xhigh. A session never reviews its own work, and never continues past a review that has not returned a go.
- Anything would touch `data/raw` contents, real secrets (keys, tokens, credentials), branch protection or another repo.
- A deploy, a DNS change, a public repo or a post is next. Each needs Ubayd's yes in that session.
- Earth Engine authentication needs Ubayd's browser sign-in.

Do not ask about anything else. Make the reasonable call, note it in the PR description, and keep going. When stopping, give a short summary: tasks completed, PRs merged, anything Ubayd must do, and the NEXT block.
