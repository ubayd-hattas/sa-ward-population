"""`wardpop all`: run the pipeline stages in order and skip the ones whose inputs are unchanged.

A stage declares the files it reads (`inputs`), the files it writes (`outputs`), the source code
it depends on (`code`) and its settings (`params`). After a stage succeeds, its SHA-256 over
those four things is stored in `data/processed/pipeline-manifest.json`. On the next run a stage
is skipped only if all of these hold:

- a record exists, and the inputs, code and parameters hash to what the record says;
- every declared output exists and still hashes to what the record says;
- no earlier stage ran in this invocation (a rerun upstream reruns everything after it).

A stage whose output file is missing is never skipped.

Earth Engine is never run from here. The `ee` stage only checks that the cached exports are in
`data/interim`, and stops with the exact command to run by hand when they are not.
"""

import hashlib
import json
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from wardpop import config

MANIFEST_NAME = "pipeline-manifest.json"
MANIFEST_VERSION = 1
PILOT_PROVINCE = "WC"
PILOT_SCHEMES = ("pilot_wc", "random_5fold")

Action = Literal["run", "skip", "cached", "blocked"]
Echo = Callable[..., None]  # typer.echo-like: echo(message, err=False)


class StageError(Exception):
    """A stage could not finish. The message says why."""


class PipelineError(Exception):
    """The request itself is wrong, for example an unknown stage name."""


@dataclass(frozen=True)
class Stage:
    """One pipeline stage and everything that decides whether it must run.

    `run` is None for a cached stage (Earth Engine): it is never run, only checked.
    `sidecars` are files the stage also writes (meta files with dates): they must exist for a
    skip, but are not hashed. `hints` say how to make a missing path by hand.
    """

    name: str
    summary: str
    run: Callable[[], None] | None
    inputs: tuple[Path, ...] = ()
    outputs: tuple[Path, ...] = ()
    sidecars: tuple[Path, ...] = ()
    code: tuple[Path, ...] = ()
    params: Mapping[str, object] = field(default_factory=dict)
    hints: Mapping[Path, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    stage: Stage
    action: Action
    reason: str


@dataclass(frozen=True)
class Options:
    only: str | None = None
    from_stage: str | None = None
    dry_run: bool = False
    force: bool = False


# Hashing ------------------------------------------------------------------------------------


def _show(path: Path) -> str:
    try:
        return path.relative_to(config.REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _tree_files(path: Path, suffix: str | None = None) -> list[Path]:
    return sorted(
        p for p in path.rglob("*") if p.is_file() and (suffix is None or p.suffix == suffix)
    )


def hash_path(path: Path) -> str | None:
    """SHA-256 of a file, or of every file under a folder (names and contents). None if absent."""
    if path.is_file():
        return _file_sha256(path)
    if path.is_dir():
        return _combine(
            {p.relative_to(path).as_posix(): _file_sha256(p) for p in _tree_files(path)}
        )
    return None


def _combine(parts: Mapping[str, object]) -> str:
    text = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def inputs_hash(stage: Stage) -> str:
    return _combine({_show(p): hash_path(p) for p in stage.inputs})


def code_files(stage: Stage) -> list[Path]:
    """The files a stage's code hash covers. A folder counts every `.py` file under it."""
    files: list[Path] = []
    for path in stage.code:
        files += _tree_files(path, ".py") if path.is_dir() else [path]
    return [f for f in files if f.is_file()]


def code_hash(stage: Stage) -> str:
    """Hash of the source files a stage depends on."""
    return _combine({_show(f): _file_sha256(f) for f in code_files(stage)})


def params_hash(stage: Stage) -> str:
    return _combine(dict(stage.params))


def outputs_hash(stage: Stage) -> dict[str, str | None]:
    return {_show(p): hash_path(p) for p in stage.outputs}


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def _missing(paths: tuple[Path, ...]) -> list[Path]:
    return [p for p in paths if not p.exists()]


# Manifest -----------------------------------------------------------------------------------


def manifest_path() -> Path:
    return config.PROCESSED_DIR / MANIFEST_NAME


def load_manifest(path: Path) -> dict[str, dict[str, Any]]:
    """The recorded runs by stage name. A missing or unreadable file means nothing is recorded."""
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        stages = loaded["stages"]
    except (ValueError, KeyError, TypeError):
        return {}
    if loaded.get("version") != MANIFEST_VERSION or not isinstance(stages, dict):
        return {}
    return dict(stages)


def save_manifest(path: Path, stages: Mapping[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = {"version": MANIFEST_VERSION, "stages": dict(stages)}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def record_for(stage: Stage) -> dict[str, Any]:
    return {
        "inputs_sha256": inputs_hash(stage),
        "code_sha256": code_hash(stage),
        "params_sha256": params_hash(stage),
        "outputs_sha256": outputs_hash(stage),
        "completed_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }


# Deciding what to run -----------------------------------------------------------------------


def describe_missing(paths: list[Path], stages: list[Stage]) -> list[str]:
    """Lines that say what is missing and how to make it, grouped by the command or stage."""
    hints: dict[Path, str] = {p: h for s in stages for p, h in s.hints.items()}
    producers: dict[Path, str] = {p: s.name for s in stages for p in (*s.outputs, *s.sidecars)}
    groups: dict[str, list[str]] = {}
    for path in paths:
        if path in hints:
            key = hints[path]
        elif path in producers:
            key = f"written by stage `{producers[path]}`"
        else:
            key = "no stage writes this: place it by hand"
        groups.setdefault(key, []).append(_show(path))
    return [f"  {key}\n      missing: {', '.join(files)}" for key, files in groups.items()]


def decide(
    stage: Stage,
    record: Mapping[str, Any] | None,
    upstream_ran: bool,
    force: bool,
    will_exist: frozenset[Path] = frozenset(),
) -> Decision:
    """Run, skip, accept cached files, or stop, with the reason in words.

    `will_exist` holds outputs of earlier stages that a dry run expects to produce.
    """
    if stage.run is None:
        missing = _missing(stage.outputs)
        if missing:
            return Decision(stage, "blocked", f"{len(missing)} cached files missing")
        return Decision(stage, "cached", "cached files present (never run from here)")
    missing_inputs = [p for p in _missing(stage.inputs) if p not in will_exist]
    if missing_inputs:
        return Decision(stage, "blocked", f"{len(missing_inputs)} inputs missing")
    if force:
        return Decision(stage, "run", "--force")
    if record is None:
        return Decision(stage, "run", "no recorded run")
    if upstream_ran:
        return Decision(stage, "run", "an earlier stage ran")
    if record.get("inputs_sha256") != inputs_hash(stage):
        return Decision(stage, "run", "inputs changed")
    if record.get("code_sha256") != code_hash(stage):
        return Decision(stage, "run", "code changed")
    if record.get("params_sha256") != params_hash(stage):
        return Decision(stage, "run", "parameters changed")
    absent = _missing((*stage.outputs, *stage.sidecars))
    if absent:
        return Decision(stage, "run", f"output missing: {', '.join(_show(p) for p in absent)}")
    if record.get("outputs_sha256") != outputs_hash(stage):
        return Decision(stage, "run", "an output changed since the recorded run")
    return Decision(stage, "skip", "inputs, code and parameters unchanged")


def select(stages: list[Stage], options: Options) -> list[Stage]:
    names = [s.name for s in stages]
    for given in (options.only, options.from_stage):
        if given is not None and given not in names:
            raise PipelineError(f"unknown stage {given!r}; stages are {', '.join(names)}")
    if options.only is not None and options.from_stage is not None:
        raise PipelineError("use --only or --from, not both")
    if options.only is not None:
        return [s for s in stages if s.name == options.only]
    if options.from_stage is not None:
        return stages[names.index(options.from_stage) :]
    return list(stages)


# Running ------------------------------------------------------------------------------------


def run_pipeline(
    stages: list[Stage],
    manifest_file: Path,
    options: Options,
    echo: Echo,
) -> int:
    """Run the selected stages.

    Returns 0 on success, 1 if a stage failed or a file could not be read, 2 if one is blocked.

    A blocked stage (missing inputs, or Earth Engine files that must be made by hand) stops a
    real run before anything after it starts. A dry run lists every stage and writes nothing.
    """
    try:
        selected = select(stages, options)
    except PipelineError as err:
        echo(f"all: {err}", err=True)
        return 2
    manifest = load_manifest(manifest_file)
    upstream_ran = False
    pending: set[Path] = set()
    blocked = False

    for stage in selected:
        try:
            decision = decide(
                stage, manifest.get(stage.name), upstream_ran, options.force, frozenset(pending)
            )
        except OSError as err:
            echo(f"all: could not read a file for stage {stage.name}: {_ascii(str(err))}", err=True)
            return 1
        verb = {"run": "RUN", "skip": "skip", "cached": "ok", "blocked": "BLOCKED"}[decision.action]
        prefix = "would run" if options.dry_run and decision.action == "run" else verb
        echo(f"{stage.name:<16} {prefix:<9} {decision.reason}")

        if decision.action == "blocked":
            blocked = True
            to_list = _missing(stage.outputs) if stage.run is None else _missing(stage.inputs)
            to_list = [p for p in to_list if p not in pending]
            for line in describe_missing(to_list, stages):
                echo(line, err=not options.dry_run)
            if options.dry_run:
                # Judge the later stages as if this one were fixed, so each problem shows once.
                pending.update(stage.outputs, stage.sidecars)
                upstream_ran = upstream_ran or stage.run is not None
                continue
            echo(f"all: stopped at {stage.name}: it cannot run yet", err=True)
            return 2
        if decision.action != "run":
            continue
        if options.dry_run:
            upstream_ran = True
            pending.update(stage.outputs, stage.sidecars)
            continue

        assert stage.run is not None  # a stage with run=None is never decided as "run"
        manifest.pop(stage.name, None)  # a failed run must not leave an old record standing
        try:
            stage.run()
            unwritten = _missing((*stage.outputs, *stage.sidecars))
            if unwritten:
                raise StageError(f"did not write {', '.join(_show(p) for p in unwritten)}")
        except Exception as err:
            save_manifest(manifest_file, manifest)
            text = _ascii(str(err))
            echo(f"all: stage {stage.name} failed: {text or type(err).__name__}", err=True)
            return 1
        try:
            manifest[stage.name] = record_for(stage)
            save_manifest(manifest_file, manifest)
        except OSError as err:
            echo(f"all: could not record stage {stage.name}: {_ascii(str(err))}", err=True)
            return 1
        upstream_ran = True

    if blocked:
        echo("all: dry run found stages that cannot run yet (see above)", err=True)
        return 2
    return 0


# The real stages ----------------------------------------------------------------------------


def _call(function: Callable[[], None]) -> Callable[[], None]:
    """Run a CLI stage in this process; a non-zero `typer.Exit` becomes a StageError."""
    import typer

    def run() -> None:
        try:
            function()
        except typer.Exit as exit_:
            if exit_.exit_code:
                raise StageError(f"exited with code {exit_.exit_code} (message above)") from None

    return run


def refuse_national_features(features: Path) -> None:
    """Stop the pilot train stages on a national features table (T2.1c).

    `random_5fold` has a fold for every ward, so on a national table a pilot run would score
    all 4,468 wards under the Western Cape label. `--from` and `--only` skip the features
    stage, so the check sits here too.
    """
    meta = features.with_suffix(".meta.json")
    if meta.is_file() and json.loads(meta.read_text(encoding="utf-8")).get("province") == "ZA":
        raise StageError(
            f"{features.name} is the national table; the pilot stages train on the Western "
            "Cape table only (see docs/notes/feature-groups.md)"
        )


def _ee_hint(stem: str) -> str:
    if stem.startswith("buildings_"):
        year = stem.split("_")[1]
        return f"uv run wardpop ee extract --province {PILOT_PROVINCE} --year {year}"
    if stem.startswith(("growth_", "context_local")):
        return f"uv run wardpop ee local-features --province {PILOT_PROVINCE}"
    return f"uv run wardpop ee group --group {stem} --province {PILOT_PROVINCE}"


def default_stages() -> list[Stage]:
    """The pilot pipeline, with paths read from `config` now (so tests can point elsewhere)."""
    # Imported here so that `wardpop --help` stays fast.
    from wardpop import cli
    from wardpop.export import pilot
    from wardpop.features.build import FEATURES_FILE, sources
    from wardpop.models.baselines import POPULATION_FILE
    from wardpop.validation.folds import folds_path
    from wardpop.wards import ward_table_path

    src = Path(__file__).resolve().parent
    # Every stage depends on the whole package and the locked environment: a change to any
    # source file, to `pyproject.toml` or to `uv.lock` reruns everything.
    shared = (src, src.parents[1] / "pyproject.toml", src.parents[1] / "uv.lock")
    interim, processed = config.INTERIM_DIR, config.PROCESSED_DIR
    predictions = processed / "predictions"
    population = interim / POPULATION_FILE
    wards_2020 = ward_table_path(2020)
    features = processed / FEATURES_FILE
    folds = folds_path()

    ingest_tables = (
        population,
        interim / "municipal_population_2022.parquet",
        interim / "census2011_on_2016wards.parquet",
        interim / "census_1996_2011_on_2011wards.parquet",
        *(ward_table_path(year) for year in (2020, 2016, 2011)),
    )

    # Earth Engine files made by hand. Names come from the code that writes and reads them.
    ee_files = sources(PILOT_PROVINCE, config.EE_DIR)
    ee_hints: dict[Path, str] = {}
    ee_paths: list[Path] = []
    for source in ee_files.values():
        command = _ee_hint(source.csv.name.removesuffix(f"_{PILOT_PROVINCE}.csv"))
        for path in (source.csv, source.meta):
            ee_hints[path] = command
            ee_paths.append(path)
    features_inputs = tuple(ee_paths)

    def baselines_files(scheme: str) -> tuple[Path, Path]:
        return (
            predictions / f"baselines_{scheme}.parquet",
            predictions / f"baselines_{scheme}.meta.json",
        )

    def gbm_files(scheme: str) -> tuple[Path, Path]:
        return predictions / f"gbm_{scheme}.parquet", predictions / f"gbm_{scheme}.meta.json"

    def train_runner(model: str) -> Callable[[], None]:
        def run() -> None:
            refuse_national_features(features)
            for scheme in PILOT_SCHEMES:
                cli.train(model=model, scheme=scheme, write_results=True, track=True)

        return _call(run)

    def intervals_run() -> None:
        cli.train(model="intervals", scheme="pilot_wc", write_results=True, track=True)

    model_inputs = (features, population, folds, wards_2020)
    intervals_files = (
        predictions / "intervals_pilot_wc.parquet",
        predictions / "intervals_pilot_wc_calibration.parquet",
    )

    def municipal_run() -> None:
        cli.train(model="municipal", scheme="pilot_wc", write_results=True, track=False)

    municipal_file = predictions / "municipal_pilot_wc.parquet"
    release = pilot.release_dir()
    release_files = tuple(release / name for name in pilot.FILES)

    return [
        Stage(
            "ingest",
            cli.STAGES["ingest"],
            _call(cli.ingest),
            inputs=(config.RAW_MANIFEST, config.RAW_DIR),
            outputs=ingest_tables,
            code=shared,
            hints={config.RAW_DIR: "place the Stats SA files by hand (docs/data-sources.md)"},
        ),
        Stage(
            "ee",
            "Check the cached Earth Engine exports. Never run from `all`.",
            None,
            outputs=tuple(ee_paths),
            hints=ee_hints,
        ),
        Stage(
            "features",
            cli.STAGES["features"],
            _call(lambda: cli.features(province=PILOT_PROVINCE, dictionary=False)),
            inputs=(wards_2020, *features_inputs),
            outputs=(features,),
            sidecars=(features.with_suffix(".meta.json"),),
            code=shared,
            params={"province": PILOT_PROVINCE},
        ),
        Stage(
            "folds",
            cli.STAGES["folds"],
            _call(lambda: cli.folds(force=False)),
            inputs=(wards_2020,),
            outputs=(folds,),
            code=shared,
            params={"seed": config.FOLD_SEED},
        ),
        Stage(
            "train-baselines",
            "Train the baselines and write out-of-fold predictions.",
            train_runner("baselines"),
            inputs=model_inputs,
            outputs=tuple(baselines_files(s)[0] for s in PILOT_SCHEMES),
            sidecars=tuple(baselines_files(s)[1] for s in PILOT_SCHEMES),
            code=shared,
            params={"schemes": PILOT_SCHEMES},
        ),
        Stage(
            "train-gbm",
            "Train the pilot gradient-boosted model.",
            train_runner("gbm"),
            inputs=(*model_inputs, *(baselines_files(s)[0] for s in PILOT_SCHEMES)),
            outputs=tuple(gbm_files(s)[0] for s in PILOT_SCHEMES),
            sidecars=tuple(gbm_files(s)[1] for s in PILOT_SCHEMES),
            code=shared,
            params={
                "schemes": PILOT_SCHEMES,
                "rounds": config.PILOT_LGBM_ROUNDS,
                "lgbm": dict(config.PILOT_LGBM_PARAMS),
            },
        ),
        Stage(
            "train-intervals",
            "Add the pilot prediction intervals.",
            _call(intervals_run),
            inputs=(*model_inputs, gbm_files("pilot_wc")[0]),
            outputs=intervals_files,
            sidecars=(intervals_files[0].with_suffix(".meta.json"),),
            code=shared,
            params={"scheme": "pilot_wc", "lgbm": dict(config.PILOT_LGBM_PARAMS)},
        ),
        Stage(
            "train-municipal",
            "Add the pilot municipal intervals and their summary (decision M23).",
            _call(municipal_run),
            inputs=(
                population,
                wards_2020,
                *gbm_files("pilot_wc"),
                *intervals_files,
                intervals_files[0].with_suffix(".meta.json"),
            ),
            outputs=(municipal_file,),
            sidecars=(municipal_file.with_suffix(".meta.json"),),
            code=shared,
            params={"scheme": "pilot_wc"},
        ),
        Stage(
            "export",
            "Write the pilot release files (`export --pilot`).",
            _call(lambda: cli.export(pilot=True)),
            inputs=(
                population,
                wards_2020,
                interim / "municipal_population_2022.parquet",
                *(baselines_files("pilot_wc")),
                *(gbm_files("pilot_wc")),
                *(gbm_files("random_5fold")),
                *intervals_files,
                intervals_files[0].with_suffix(".meta.json"),
                municipal_file.with_suffix(".meta.json"),
            ),
            outputs=release_files,
            code=shared,
            params={"release": pilot.release_name()},
        ),
    ]
