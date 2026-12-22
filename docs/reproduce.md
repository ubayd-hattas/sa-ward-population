# Reproduce the runs

One command rebuilds the national tables and models from the manual Stats SA files and the cached Earth Engine exports:

```
uv sync
uv run wardpop all
```

## What you need first

1. The Stats SA files in `data/raw/`, with their downloaded names. They are listed in `data/raw-manifest.json` with their SHA-256 values. See `docs/data-sources.md`.
2. The Earth Engine exports in `data/interim/ee/` for all nine provinces (CSV and meta file for each of buildings, growth, local context and the feature groups).

`all` never runs Earth Engine, so it needs no sign-in and makes no network request. If an export is missing, it stops and prints the command to run by hand, for example:

```
uv run wardpop ee extract --province WC --year 2022
uv run wardpop ee local-features --province WC
uv run wardpop ee group --group lights_2022 --province WC
```

## Stages

In order: `ingest`, `ee` (a check only), `features` (the national table, `--province ZA`), `folds`, `train-baselines` (B0 to B2 on `district_5fold`, `province_lopo` and `random_5fold`), `train-b3` (adds B3 to those baselines), `train-national` (the national model with its nested search, the longest stage), `train-intervals` (national intervals around that model on `district_5fold` and `province_lopo`, decision M28; by hand, `uv run wardpop train --model national-intervals --scheme <scheme>`), `train-municipal` (national municipal intervals on the same two schemes and, on `district_5fold`, the constrained variant, decision M29; by hand, `uv run wardpop train --model national-municipal --scheme <scheme>`), `types` (the settlement types from the features table; by hand, `uv run wardpop evaluate --step types`), `export` (the national release; by hand, `uv run wardpop export --release`).

`train-*` also update the national tables in `docs/results.md`, as `wardpop train` does. They write the national files (`baselines_national_<scheme>`, `gbm_national_<scheme>`, `intervals_national_<scheme>`, `municipal_national_<scheme>`, `constrained_national_district_5fold`) and the national sections only (decision P16).

`train-b3` adds the B3 rows to the `baselines_national_<scheme>` files that `train-baselines` writes, so only `train-b3` hashes those files (decision P17). A hand run of `wardpop train --model baselines` drops the B3 rows, and the next `all` puts them back without rerunning the baselines. The comparison sums in `data/interim/ee/comparison/` are made by hand with `wardpop ee gridded`. With no GHS-POP sums, `train-b3` prints a line and does nothing, and the tables say B3 is not in them. B3 runs on WorldPop alone only in the two cases of decision C12, recorded by hand as `data/interim/ee/comparison/b3-worldpop-only.json` holding `{"reason": "..."}` with no GHS-POP file present; the tables then say "B3 (WorldPop only)". Sums that are partial or stale stop `all` at `train-b3` with the reason, and so do B3 rows left from an earlier run once their sums or the opt-in are gone.

## The national release

`all` ends with the release. The `types` stage rebuilds `data/processed/settlement_types.parquet` and its meta file, the same work as `evaluate --step types`. It writes no section of `docs/results.md`, as that step does not; the per-type error tables stay a hand step (`uv run wardpop evaluate --step errors`). The `export` stage then writes the release, the same work as:

```
uv run wardpop export --release
```

It writes `data/release/v0.9.0/` (`ward_estimates_2022.csv` and `.parquet`, `municipality_estimates_2022.csv` and `.parquet`, one JSON file per ward under `api-static/v1/wards/`, `schema.json`, `manifest.json`, `LICENSE-DATA.md`) and checks every file against `schema.json` after writing it. Files that are not published go to `data/release-private/v0.9.0/`: the constrained estimates, `ward_estimates_constrained_2022.csv` (W14), and with `--with-private-geometry` the ward outlines (L10: the release holds no geometry). The export refuses inputs that do not belong together, such as intervals made around other estimates (decision P19) or municipal estimates that are not the sums of the ward estimates. While the municipal run records a publication stop it leaves out the municipal files and still writes the ward files (decision W17). The full file and column list is in `docs/architecture.md`, "Release files".

The `export` stage hashes the whole release folder, every ward file included, and the two private files it writes (the constrained file and the private manifest). A missing, edited or extra file there makes the next `all` run it again, and the rerun removes files it does not write. Its inputs are the national estimates, intervals, municipal and constrained files, the settlement types, their meta files, the population, ward and municipal tables, and `LICENSE-DATA.md`. The stage never writes private geometry. `uv run wardpop export --release --with-private-geometry` does, by hand, and it rewrites `data/release-private/v0.9.0/manifest.json`. That manifest is a hashed output of the stage, so the next `all` reruns `export` and deletes the outlines: make them again after each `all`. An M28 publication stop fails its train stage, so `all` ends before `export`. An M29 stop does not: `train-municipal` writes a section to `docs/results.md` that says the municipal summary and files are withheld, with no count, and `all` goes on to `export`, which writes the ward files and leaves out the municipal files (decision W17). The export also refuses to run when `src/`, `pyproject.toml`, `uv.lock` or `LICENSE-DATA.md` has uncommitted changes (decision P20). The manifest records the git commit at the time of the run; a commit that changes none of the stage's inputs or source does not rerun the stage.

## The pilot

The Western Cape pilot is not part of `all`, and its release in `data/release/` is left as it is. Its commands still run by hand:

```
uv run wardpop train --model baselines --scheme pilot_wc
uv run wardpop train --model gbm --scheme pilot_wc
uv run wardpop train --model intervals
uv run wardpop train --model municipal
uv run wardpop export --pilot
```

The pilot train commands need the Western Cape features table (`wardpop features --province WC`, with the national table moved aside first). On the national table (features meta `province` is `ZA`) `train --model baselines --scheme pilot_wc` is refused, because it would rewrite the pilot table from a different features file; a test checks this. The pilot `random_5fold` runs need the Western Cape table: on the national table `train --model baselines --scheme random_5fold` is a national run, and `train --model gbm --scheme random_5fold` is refused. `export --pilot` checks that every pilot run, `random_5fold` included, was made from the same features file, so a pilot export needs the whole pilot chain rerun on the Western Cape table (`wardpop features --province WC`, after moving the national table aside). That rewrites `data/release/pilot-<version>/`, so do it only on purpose. Not tested on real data.

The crosswalk is not part of `all`. It is a tested negative result that feeds no model (decisions M8 and M9), and a rerun would overwrite the recorded test report. `wardpop crosswalk` stays available by hand.

## The first run on an existing `data/`

Without a record, or after a code change, `all` reruns every stage, even if the files are already there. That means new MLflow runs and the national sections of `docs/results.md` rewritten. Run `uv run wardpop all --dry-run` first to see what would happen.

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
uv run wardpop all --from folds           start at a stage; earlier ones are left alone
uv run wardpop all --only features        run one stage
uv run wardpop all --force                run the selected stages even if unchanged
```

Exit codes: 0 done, 1 a stage failed or a file could not be read (the message says which), 2 something is missing or the request is wrong. A dry run exits 2 if a stage could not run yet.

## The folds

`folds.parquet` is never re-split. If it exists with different content, the `folds` stage stops, as `wardpop folds` does.

## Tests

`tests/test_pipeline.py` checks the skipping rules on fake stages and runs the real `features` stage on invented inputs for two provinces. `tests/test_national_split.py` runs `all --from folds` on a synthetic country of 208 wards in 52 districts, through the train stages, `types` and `export`, and checks that the release folder passes `check_release`, that a second run skips every stage, that a missing, edited or extra release file reruns `export` alone, and that no pilot file or pilot table changes. The search is two tiny settings and the interval fits use 20 rounds instead of 300, and the git commit is faked; every stage runner and the release writer are real. Ingest is not run end to end: it needs the Stats SA files, which are not in the repository, and has its own tests.
