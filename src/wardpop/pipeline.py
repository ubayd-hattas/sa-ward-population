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
# The provinces whose cached Earth Engine exports the national run needs. A fixed list, not
# read from the ward table, which `ingest` may write in the same run.
NATIONAL_PROVINCES: tuple[str, ...] = ("EC", "FS", "GT", "KZN", "LIM", "MP", "NC", "NW", "WC")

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


def _ee_hint(stem: str, province: str) -> str:
    if stem.startswith("buildings_"):
        year = stem.split("_")[1]
        return f"uv run wardpop ee extract --province {province} --year {year}"
    if stem.startswith(("growth_", "context_local")):
        return f"uv run wardpop ee local-features --province {province}"
    return f"uv run wardpop ee group --group {stem} --province {province}"


def default_stages() -> list[Stage]:
    """The national pipeline, with paths read from `config` now (so tests can point elsewhere).

    It ends with the settlement types and the national release (task G7b). The pilot train stages and the pilot export are
    not part of it (task G1): the pilot release stays as it is, and the pilot commands are run
    by hand (`docs/reproduce.md`).

    `train-b3` adds B3's rows to the files `train-baselines` writes (task G2). So those files
    are hashed outputs of `train-b3` only: a hand run of the baselines that drops the B3 rows
    reruns `train-b3`, and B3 no longer makes the baselines rerun. With no GHS-POP sums and
    no WorldPop-only opt-in (C12) it does nothing, unless B3 rows from an earlier run remain,
    which it refuses. With sums that are partial or stale it stops `all`.

    `train-intervals` wraps the national model's estimates in intervals (task T4.1, decision
    M28). It reads the national prediction and search files, so it reruns when they change.

    `train-municipal` sums the national estimates per municipality, gives each sum an interval
    and writes the constrained variant (task T4.3, decision M29). It reads the ward interval
    files too, and refuses ward intervals made around other estimates.

    `types` rebuilds the settlement types from the features table, the same work as
    `wardpop evaluate --step types` (task G7b). Like that command it writes no section of
    `docs/results.md`: the per-type error tables come from `evaluate --step errors`, which
    stays a hand step.

    `export` writes the national release, the same work as `wardpop export --release` without
    private geometry (task G7b, decision P19). It hashes the whole release folder, its 4,000
    odd ward files included, and the private files it writes, so a missing or edited file reruns
    it. The pilot release folder is never an input or output (P16). Private geometry is never
    written from `all`. A hand run of `export --release --with-private-geometry` rewrites
    `release-private/v0.9.0/manifest.json`, which is a hashed output here, so the next `all`
    reruns this stage and deletes the outline file (decision P20).
    """
    # Imported here so that `wardpop --help` stays fast.
    from wardpop import cli
    from wardpop.evaluate.typology import OUTPUT_FILE as TYPES_FILE
    from wardpop.evaluate.typology import RULES_SHA256 as TYPES_RULES_SHA256
    from wardpop.export import release
    from wardpop.features.build import FEATURES_FILE, NATIONAL, sources
    from wardpop.models.baselines import POPULATION_FILE, predictions_path
    from wardpop.models.municipal_national import MUNICIPAL_FILE, constrained_path
    from wardpop.models.municipal_national import SCHEMES as MUNICIPAL_SCHEMES
    from wardpop.models.municipal_national import output_paths as municipal_paths
    from wardpop.models.quantile import output_paths as interval_paths
    from wardpop.models.tuning import OUTPUT_STEM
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
    schemes = config.NATIONAL_SCHEMES

    ingest_tables = (
        population,
        interim / "municipal_population_2022.parquet",
        interim / "census2011_on_2016wards.parquet",
        interim / "census_1996_2011_on_2011wards.parquet",
        *(ward_table_path(year) for year in (2020, 2016, 2011)),
    )

    # Earth Engine files made by hand, for every province. Names come from the code that
    # writes and reads them.
    ee_hints: dict[Path, str] = {}
    ee_paths: list[Path] = []
    for province in NATIONAL_PROVINCES:
        for source in sources(province, config.EE_DIR).values():
            command = _ee_hint(source.csv.name.removesuffix(f"_{province}.csv"), province)
            for path in (source.csv, source.meta):
                ee_hints[path] = command
                ee_paths.append(path)

    def baselines_files(scheme: str) -> tuple[Path, Path]:
        path = predictions_path(scheme, national=True)
        return path, path.with_suffix(".meta.json")

    def national_files(scheme: str) -> tuple[Path, Path, Path]:
        path = predictions / f"{OUTPUT_STEM}_{scheme}.parquet"
        search = predictions / f"{OUTPUT_STEM}_{scheme}_search.parquet"
        return path, search, path.with_suffix(".meta.json")

    def train_runner(model: str) -> Callable[[], None]:
        def run() -> None:
            for scheme in schemes:
                cli.train(model=model, scheme=scheme, write_results=True, track=True)

        return _call(run)

    # B3 reads the comparison sums only through `models/b3.py`, the one module allowed to
    # (M5). They are made by hand (`wardpop ee gridded`), so they are not stage inputs: a
    # missing input would block `all`. Their hashes are a parameter instead, so new or changed
    # sums rerun the stage.
    from wardpop.models.b3 import WORLDPOP_ONLY_MARKER, b3_can_run, comparison_files

    comparison = comparison_files()

    def b3_runner() -> None:
        import typer

        if not b3_can_run():
            # B3 rows from an earlier run would stay in the tables with no sums behind them.
            kept = [
                scheme
                for scheme in schemes
                if baselines_files(scheme)[1].is_file()
                and "b3" in json.loads(baselines_files(scheme)[1].read_text(encoding="utf-8"))
            ]
            if kept:
                raise StageError(
                    f"B3 rows from an earlier run remain in the baselines of {', '.join(kept)}, "
                    "but there are no GHS-POP sums and no WorldPop-only opt-in now. Rerun "
                    "`uv run wardpop train --model baselines --scheme <scheme>` for each"
                )
            typer.echo(
                "train-b3: no GHS-POP sums (`uv run wardpop ee gridded`) and no "
                f"{WORLDPOP_ONLY_MARKER} (decision C12), so B3 is left out and the baseline "
                "tables say so"
            )
            return
        train_runner("b3")()

    model_inputs = (features, population, folds, wards_2020)
    baselines_parquets = tuple(baselines_files(s)[0] for s in schemes)
    baselines_metas = tuple(baselines_files(s)[1] for s in schemes)

    # National intervals (T4.1, decision M28) on the two grouped schemes only. They read the
    # national model's predictions and search table, so they run after it.
    interval_schemes = config.NATIONAL_INTERVAL_SCHEMES
    interval_files = {s: interval_paths(s) for s in interval_schemes}

    def intervals_runner() -> None:
        for scheme in interval_schemes:
            cli.train(model="national-intervals", scheme=scheme, write_results=True, track=True)

    # National municipal intervals and the constrained variant (T4.3, decision M29). They wrap
    # the same estimates as the ward intervals, so they run after them.
    municipal_files = {s: municipal_paths(s) for s in MUNICIPAL_SCHEMES}

    def municipal_runner() -> None:
        for scheme in MUNICIPAL_SCHEMES:
            cli.train(model="national-municipal", scheme=scheme, write_results=True, track=False)

    def types_runner() -> None:
        cli.evaluate(step="types", scheme="district_5fold", write_results=False)

    def export_runner() -> None:
        cli.export(pilot=False, with_private_map=False, release=True, with_private_geometry=False)

    types_file = processed / TYPES_FILE
    release_inputs = release.Inputs.under(processed, interim)
    licence = config.REPO_ROOT / release.LICENSE_FILE
    private = release.private_dir()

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
            _call(lambda: cli.features(province=NATIONAL, dictionary=False)),
            inputs=(wards_2020, *ee_paths),
            outputs=(features,),
            sidecars=(features.with_suffix(".meta.json"),),
            code=shared,
            params={"province": NATIONAL},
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
            "Train the national baselines and write out-of-fold predictions.",
            train_runner("baselines"),
            inputs=model_inputs,
            # Not hashed outputs: `train-b3` adds rows to these files next, and a stage reruns
            # when its own hashed output has changed. They must still exist for a skip.
            sidecars=(*baselines_parquets, *baselines_metas),
            code=shared,
            params={"schemes": schemes},
        ),
        Stage(
            "train-b3",
            "Add B3, the comparison products, to the national baselines (decisions D8, C12).",
            b3_runner,
            inputs=model_inputs,
            outputs=baselines_parquets,
            sidecars=baselines_metas,
            code=shared,
            params={
                "schemes": schemes,
                "comparison_sha256": {_show(p): hash_path(p) for p in comparison},
            },
        ),
        Stage(
            "train-national",
            "Train the national model with its nested search (decision M24).",
            train_runner("national"),
            inputs=(*model_inputs, *baselines_parquets),
            outputs=tuple(f for s in schemes for f in national_files(s)[:2]),
            sidecars=tuple(national_files(s)[2] for s in schemes),
            code=shared,
            params={
                "schemes": schemes,
                "search_sha256": config.NATIONAL_SEARCH_SHA256,
                "fixed": dict(config.NATIONAL_FIXED_PARAMS),
            },
        ),
        Stage(
            "train-intervals",
            "National prediction intervals around the national model (decision M28).",
            _call(intervals_runner),
            inputs=(*model_inputs, *(f for s in interval_schemes for f in national_files(s)[:2])),
            outputs=tuple(f for s in interval_schemes for f in interval_files[s][:3]),
            sidecars=tuple(interval_files[s][3] for s in interval_schemes),
            code=shared,
            params={
                "schemes": interval_schemes,
                "method_sha256": config.NATIONAL_INTERVAL_SHA256,
            },
        ),
        Stage(
            "train-municipal",
            "National municipal intervals and the constrained variant (decision M29).",
            _call(municipal_runner),
            inputs=(
                *model_inputs,
                interim / MUNICIPAL_FILE,
                *(national_files(s)[0] for s in MUNICIPAL_SCHEMES),
                *(f for s in interval_schemes for f in interval_files[s][:3]),
            ),
            outputs=(
                *(f for s in MUNICIPAL_SCHEMES for f in municipal_files[s][:3]),
                constrained_path(),
            ),
            sidecars=tuple(municipal_files[s][3] for s in MUNICIPAL_SCHEMES),
            code=shared,
            params={
                "schemes": MUNICIPAL_SCHEMES,
                "method_sha256": config.NATIONAL_MUNICIPAL_SHA256,
            },
        ),
        Stage(
            "types",
            "Rebuild the settlement types from the building features (same as evaluate --step "
            "types).",
            _call(types_runner),
            inputs=(features,),
            outputs=(types_file,),
            sidecars=(types_file.with_suffix(".meta.json"),),
            code=shared,
            params={"rules_sha256": TYPES_RULES_SHA256},
        ),
        Stage(
            "export",
            "Write the national release, data/release/v0.9.0/, without private geometry (P19).",
            _call(export_runner),
            inputs=(*release_inputs.data_files(), *release_inputs.meta_files(), licence),
            # The whole public folder: the tables, schema, manifest, licence copy and every
            # ward file. The private files are listed one by one. The outline file is not
            # listed, but the private manifest is and it names the outlines, so a hand run with
            # private geometry changes it and reruns this stage.
            outputs=(
                release.release_dir(),
                private / release.MUNICIPAL_PRIVATE_FILE,
                private / release.CONSTRAINED_PRIVATE_FILE,
                private / "manifest.json",
            ),
            code=shared,
            params={"release_version": release.RELEASE_VERSION, "scheme": release.SCHEME},
            hints={licence: "it is tracked in the repository (LICENSE-DATA.md)"},
        ),
    ]
