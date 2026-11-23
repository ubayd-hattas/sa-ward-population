# Reproduce the pilot

One command rebuilds the Western Cape pilot from the manual Stats SA files and the cached Earth Engine exports:

```
uv sync
uv run wardpop all
```

## What you need first

1. The Stats SA files in `data/raw/`, with their downloaded names. They are listed in `data/raw-manifest.json` with their SHA-256 values. See `docs/data-sources.md`.
2. The Earth Engine exports in `data/interim/ee/` (CSV and meta file for each of buildings, growth, local context and the feature groups).

`all` never runs Earth Engine, so it needs no sign-in and makes no network request. If an export is missing, it stops and prints the command to run by hand, for example:

```
uv run wardpop ee extract --province WC --year 2022
uv run wardpop ee local-features --province WC
uv run wardpop ee group --group lights_2022 --province WC
```

## Stages

In order: `ingest`, `ee` (a check only), `features`, `folds`, `train-baselines`, `train-gbm`, `train-intervals`, `export`.

`export` runs `export --pilot`. `train-*` also update the tables in `docs/results.md`, as `wardpop train` does.

The crosswalk is not part of `all`. It is a tested negative result that feeds no model (decisions M8 and M9), and a rerun would overwrite the recorded test report. `wardpop crosswalk` stays available by hand.

## The first run on an existing `data/`

Nothing is recorded yet, so the first `all` reruns every stage, even if the files are already there. That means new MLflow runs, `docs/results.md` rewritten, and `data/release/pilot-0.2.0/` rewritten in place with a new `written` date. Run `uv run wardpop all --dry-run` first to see what would happen.

## Skipping

After a stage succeeds, `all` records the SHA-256 of its input files, its source code and its parameters, and of its outputs, in `data/processed/pipeline-manifest.json` (git-ignored, like the rest of `data/`).

A stage is skipped only if all of these hold:

- it has a recorded run, and its inputs, code and parameters hash to the same values (code means every `.py` file in `src/wardpop`, plus `pyproject.toml` and `uv.lock`);
- every output file exists and hashes to the recorded value;
- no earlier stage ran in this invocation.

A stage with a missing output file always runs. If a stage runs, every later stage runs too.

## Options

```
uv run wardpop all --dry-run              say what would run and why; writes nothing
uv run wardpop all --from train-gbm       start at a stage; earlier ones are left alone
uv run wardpop all --only features        run one stage
uv run wardpop all --force                run the selected stages even if unchanged
```

Exit codes: 0 done, 1 a stage failed or a file could not be read (the message says which), 2 something is missing or the request is wrong. A dry run exits 2 if a stage could not run yet.

## The folds

`folds.parquet` is never re-split. If it exists with different content, the `folds` stage stops, as `wardpop folds` does.

## Tests

`tests/test_pipeline.py` checks the skipping rules on fake stages and runs the real `features` stage on the invented four-ward inputs. It does not run ingest, the models or export end to end: those need the Stats SA files, which are not in the repository. Each of those stages has its own tests.
