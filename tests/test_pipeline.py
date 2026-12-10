"""`wardpop all`: the skipping rules, tested on fake stages, plus the real features stage.

The national stages run end to end on synthetic wards in `tests/test_national_split.py`.
"""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.pipeline import (
    Options,
    Stage,
    decide,
    load_manifest,
    manifest_path,
    run_pipeline,
)


class Chain:
    """Three fake stages: raw -> a -> b -> c. Each copies its input and counts its runs."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.raw = root / "raw.txt"
        self.raw.write_text("one", encoding="utf-8")
        self.runs: list[str] = []
        self.manifest = root / "manifest.json"
        self.messages: list[str] = []
        self.errors: list[str] = []
        self.params = {"k": 1}
        self.fail: str | None = None
        self.ee_ran = False

    def out(self, name: str) -> Path:
        return self.root / f"{name}.txt"

    def stage(self, name: str, source: Path, params: dict[str, object] | None = None) -> Stage:
        def run() -> None:
            self.runs.append(name)
            if self.fail == name:
                raise RuntimeError("boom")
            self.out(name).write_text(source.read_text(encoding="utf-8") + name, encoding="utf-8")

        return Stage(
            name,
            "fake",
            run,
            inputs=(source,),
            outputs=(self.out(name),),
            params=params or {},
        )

    def stages(self) -> list[Stage]:
        return [
            self.stage("a", self.raw, dict(self.params)),
            self.stage("b", self.out("a")),
            self.stage("c", self.out("b")),
        ]

    def go(self, **options: object) -> int:
        self.messages.clear()
        self.errors.clear()

        def echo(message: str, err: bool = False) -> None:
            (self.errors if err else self.messages).append(message)

        return run_pipeline(self.stages(), self.manifest, Options(**options), echo)  # type: ignore[arg-type]


@pytest.fixture
def chain(tmp_path: Path) -> Chain:
    return Chain(tmp_path)


def test_first_run_runs_every_stage_and_records_them(chain: Chain) -> None:
    assert chain.go() == 0
    assert chain.runs == ["a", "b", "c"]
    assert sorted(load_manifest(chain.manifest)) == ["a", "b", "c"]


def test_unchanged_inputs_skip_everything(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    assert chain.go() == 0
    assert chain.runs == []
    assert all("skip" in m for m in chain.messages)


def test_changed_input_reruns_that_stage_and_every_later_one(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    chain.raw.write_text("two", encoding="utf-8")
    chain.go()
    assert chain.runs == ["a", "b", "c"]


def test_changed_middle_input_leaves_earlier_stages_alone(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    chain.out("a").write_text("edited by hand", encoding="utf-8")
    chain.go()
    # a's output no longer matches its record, so a reruns, and b and c after it.
    assert chain.runs == ["a", "b", "c"]
    chain.runs.clear()
    chain.go(from_stage="b")
    assert chain.runs == []  # b and c are up to date against the rewritten a


def test_changed_parameters_rerun(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    chain.params = {"k": 2}
    chain.go()
    assert chain.runs == ["a", "b", "c"]


def test_changed_code_reruns(chain: Chain, tmp_path: Path) -> None:
    code = tmp_path / "code.py"
    code.write_text("x = 1", encoding="utf-8")

    def stages() -> list[Stage]:
        stage = chain.stage("a", chain.raw)
        return [Stage(**{**stage.__dict__, "code": (code,)})]

    def go() -> int:
        return run_pipeline(stages(), chain.manifest, Options(), lambda *a, **k: None)

    go()
    chain.runs.clear()
    go()
    assert chain.runs == []
    code.write_text("x = 2", encoding="utf-8")
    go()
    assert chain.runs == ["a"]


def test_missing_output_reruns_even_if_inputs_are_unchanged(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    chain.out("b").unlink()
    chain.go()
    assert chain.runs == ["b", "c"]
    assert any("output missing" in m for m in chain.messages)


def test_missing_sidecar_reruns(chain: Chain) -> None:
    sidecar = chain.root / "a.meta.json"

    def run() -> None:
        chain.runs.append("a")
        chain.out("a").write_text("x", encoding="utf-8")
        sidecar.write_text("{}", encoding="utf-8")

    stage = Stage(
        "a", "fake", run, inputs=(chain.raw,), outputs=(chain.out("a"),), sidecars=(sidecar,)
    )
    silent: Callable[..., None] = lambda *a, **k: None  # noqa: E731
    run_pipeline([stage], chain.manifest, Options(), silent)
    sidecar.unlink()
    chain.runs.clear()
    run_pipeline([stage], chain.manifest, Options(), silent)
    assert chain.runs == ["a"]


def test_dry_run_writes_nothing_and_runs_nothing(chain: Chain) -> None:
    assert chain.go(dry_run=True) == 0
    assert chain.runs == []
    assert not chain.manifest.exists()
    assert not chain.out("a").exists()
    assert all("would run" in m for m in chain.messages)
    assert any("no recorded run" in m for m in chain.messages)


def test_dry_run_explains_a_rerun_and_leaves_the_manifest_alone(chain: Chain) -> None:
    chain.go()
    before = chain.manifest.read_text(encoding="utf-8")
    chain.raw.write_text("two", encoding="utf-8")
    chain.runs.clear()
    chain.go(dry_run=True)
    assert chain.runs == []
    assert chain.manifest.read_text(encoding="utf-8") == before
    assert "inputs changed" in chain.messages[0]
    assert "an earlier stage ran" in chain.messages[1]


def test_force_reruns_everything_selected(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    chain.go(force=True)
    assert chain.runs == ["a", "b", "c"]
    chain.runs.clear()
    chain.go(force=True, only="b")
    assert chain.runs == ["b"]


def test_only_runs_one_stage(chain: Chain) -> None:
    chain.go(only="a")
    assert chain.runs == ["a"]
    assert sorted(load_manifest(chain.manifest)) == ["a"]


def test_from_starts_at_that_stage(chain: Chain) -> None:
    chain.go()
    chain.runs.clear()
    chain.go(from_stage="b", force=True)
    assert chain.runs == ["b", "c"]


def test_unknown_stage_and_both_options_are_refused(chain: Chain) -> None:
    assert chain.go(only="nope") == 2
    assert "unknown stage" in chain.errors[0]
    assert chain.go(only="a", from_stage="b") == 2
    assert chain.runs == []


def test_a_failing_stage_stops_the_run_and_names_itself(chain: Chain) -> None:
    chain.fail = "b"
    assert chain.go() == 1
    assert chain.runs == ["a", "b"]
    assert "stage b failed: boom" in chain.errors[0]
    recorded = load_manifest(chain.manifest)
    assert "a" in recorded
    assert "b" not in recorded


def test_a_stage_that_does_not_write_its_output_fails(chain: Chain) -> None:
    stage = Stage("lazy", "fake", lambda: None, inputs=(chain.raw,), outputs=(chain.out("lazy"),))
    code = run_pipeline([stage], chain.manifest, Options(), lambda m, err=False: None)
    assert code == 1


def test_a_corrupt_manifest_means_nothing_is_recorded(chain: Chain) -> None:
    chain.manifest.write_text("{not json", encoding="utf-8")
    assert chain.go() == 0
    assert chain.runs == ["a", "b", "c"]


def test_missing_input_blocks_before_running(chain: Chain) -> None:
    chain.raw.unlink()
    assert chain.go() == 2
    assert chain.runs == []
    assert any("raw.txt" in e for e in chain.errors)


# The Earth Engine stage ---------------------------------------------------------------------


def ee_stages(root: Path, ran: list[str]) -> list[Stage]:
    cached = root / "buildings_2022_WC.csv"
    feature = root / "features.txt"

    def make() -> None:
        ran.append("features")
        feature.write_text(cached.read_text(encoding="utf-8"), encoding="utf-8")

    return [
        Stage(
            "ee",
            "cached",
            None,
            outputs=(cached,),
            hints={cached: "uv run wardpop ee extract --province WC --year 2022"},
        ),
        Stage("features", "fake", make, inputs=(cached,), outputs=(feature,)),
    ]


def test_ee_stage_is_never_executed_and_names_the_command(tmp_path: Path) -> None:
    ran: list[str] = []
    messages: list[str] = []
    errors: list[str] = []

    def echo(message: str, err: bool = False) -> None:
        (errors if err else messages).append(message)

    manifest = tmp_path / "manifest.json"
    code = run_pipeline(ee_stages(tmp_path, ran), manifest, Options(), echo)
    assert code == 2
    assert ran == []
    text = "\n".join(errors)
    assert "buildings_2022_WC.csv" in text
    assert "uv run wardpop ee extract --province WC --year 2022" in text
    assert not manifest.exists()


def test_ee_stage_with_cached_files_lets_later_stages_run(tmp_path: Path) -> None:
    (tmp_path / "buildings_2022_WC.csv").write_text("cached", encoding="utf-8")
    ran: list[str] = []
    manifest = tmp_path / "manifest.json"
    silent: Callable[..., None] = lambda *a, **k: None  # noqa: E731
    assert run_pipeline(ee_stages(tmp_path, ran), manifest, Options(), silent) == 0
    assert ran == ["features"]
    assert "ee" not in load_manifest(manifest)  # checked, never recorded as a run
    ran.clear()
    run_pipeline(ee_stages(tmp_path, ran), manifest, Options(), silent)
    assert ran == []  # a cached check does not make the next stage rerun


def test_dry_run_with_missing_ee_files_lists_them_and_stops_nothing(tmp_path: Path) -> None:
    ran: list[str] = []
    messages: list[str] = []
    errors: list[str] = []

    def echo(message: str, err: bool = False) -> None:
        (errors if err else messages).append(message)

    code = run_pipeline(ee_stages(tmp_path, ran), tmp_path / "m.json", Options(dry_run=True), echo)
    assert code == 2
    assert ran == []
    assert any("BLOCKED" in m for m in messages)
    assert any("ee extract" in m for m in messages)
    assert not (tmp_path / "m.json").exists()


def test_decide_never_skips_without_a_record(tmp_path: Path) -> None:
    source = tmp_path / "in.txt"
    source.write_text("x", encoding="utf-8")
    stage = Stage("s", "fake", lambda: None, inputs=(source,))
    assert decide(stage, None, upstream_ran=False, force=False).action == "run"


# The real stage graph -----------------------------------------------------------------------


def test_real_stages_are_ordered_and_cover_the_spec() -> None:
    from wardpop.pipeline import default_stages

    names = [s.name for s in default_stages()]
    assert names == [
        "ingest",
        "ee",
        "features",
        "folds",
        "train-baselines",
        "train-b3",
        "train-national",
        "train-intervals",
        "train-municipal",
        "types",
        "export",
    ]
    ee = next(s for s in default_stages() if s.name == "ee")
    assert ee.run is None
    features = next(s for s in default_stages() if s.name == "features")
    assert features.params == {"province": "ZA"}


def test_each_output_is_hashed_by_one_stage_only() -> None:
    """A stage reruns when its hashed output changed since its run. So a file two stages
    write (the national baselines, which `train-b3` adds to) is hashed by the last one only,
    or `all` would rerun the first one every time (task G2)."""
    from wardpop.pipeline import default_stages

    stages = {s.name: s for s in default_stages()}
    hashed = [p for s in stages.values() for p in s.outputs]
    assert len(hashed) == len(set(hashed))
    baselines, b3 = stages["train-baselines"], stages["train-b3"]
    assert baselines.outputs == ()
    assert set(b3.outputs) <= set(baselines.sidecars)
    assert set(b3.outputs) <= set(stages["train-national"].inputs)
    assert "comparison_sha256" in b3.params


def test_the_interval_stage_reads_the_national_model_and_names_the_fixed_method() -> None:
    """National intervals (T4.1) wrap the national model's estimates, so they run after it and
    rerun when its predictions or search table change, or when the method hash does (M28)."""
    from wardpop.pipeline import default_stages

    stages = {s.name: s for s in default_stages()}
    intervals, national = stages["train-intervals"], stages["train-national"]
    predictions = config.PROCESSED_DIR / "predictions"
    for scheme in config.NATIONAL_INTERVAL_SCHEMES:
        for name in (f"gbm_national_{scheme}.parquet", f"gbm_national_{scheme}_search.parquet"):
            assert predictions / name in national.outputs
            assert predictions / name in intervals.inputs
        assert predictions / f"intervals_national_{scheme}.parquet" in intervals.outputs
    assert not any("random_5fold" in p.name for p in intervals.outputs)
    assert intervals.params["method_sha256"] == config.NATIONAL_INTERVAL_SHA256


def test_the_municipal_stage_reads_the_estimates_and_the_ward_intervals() -> None:
    """National municipal intervals (T4.3) wrap the same estimates as the ward intervals, so
    they run after them and rerun when the estimates, the ward intervals, the census municipal
    totals or the method hash change (M29)."""
    from wardpop.pipeline import default_stages

    stages = {s.name: s for s in default_stages()}
    municipal, intervals = stages["train-municipal"], stages["train-intervals"]
    names = list(stages)
    assert names.index("train-municipal") == names.index("train-intervals") + 1
    predictions = config.PROCESSED_DIR / "predictions"
    assert config.INTERIM_DIR / "municipal_population_2022.parquet" in municipal.inputs
    assert set(intervals.outputs) <= set(municipal.inputs)
    for scheme in ("district_5fold", "province_lopo"):
        assert predictions / f"gbm_national_{scheme}.parquet" in municipal.inputs
        assert predictions / f"municipal_national_{scheme}.parquet" in municipal.outputs
        assert predictions / f"municipal_national_{scheme}.meta.json" in municipal.sidecars
    assert predictions / "constrained_national_district_5fold.parquet" in municipal.outputs
    assert not any("random_5fold" in p.name for p in municipal.outputs)
    assert municipal.params["method_sha256"] == config.NATIONAL_MUNICIPAL_SHA256


def test_the_types_and_export_stages_declare_what_they_read_and_write() -> None:
    """G7b: `types` is `evaluate --step types` and `export` is `export --release` (P19). The
    release folder is hashed whole, so a missing or edited ward file reruns the stage; the
    pilot release folder is in neither stage."""
    from wardpop.evaluate.typology import RULES_SHA256
    from wardpop.export import pilot, release
    from wardpop.pipeline import default_stages

    stages = {s.name: s for s in default_stages()}
    names = list(stages)
    types, export, municipal = stages["types"], stages["export"], stages["train-municipal"]
    assert names[-2:] == ["types", "export"]
    assert names.index("types") == names.index("train-municipal") + 1
    processed = config.PROCESSED_DIR
    assert types.inputs == (processed / "features.parquet",)
    assert types.outputs == (processed / "settlement_types.parquet",)
    assert types.sidecars == (processed / "settlement_types.meta.json",)
    assert types.params == {"rules_sha256": RULES_SHA256}

    inputs = release.Inputs.under(config.PROCESSED_DIR, config.INTERIM_DIR)
    assert set(export.inputs) >= {*inputs.data_files(), *inputs.meta_files()}
    assert config.REPO_ROOT / "LICENSE-DATA.md" in export.inputs
    assert release.release_dir() in export.outputs
    # The files the release reads from earlier stages are all outputs or sidecars of them.
    produced = {p for n in names for p in (*stages[n].outputs, *stages[n].sidecars)}
    assert set(inputs.data_files()) - {inputs.wards, inputs.municipalities} <= produced
    assert set(inputs.meta_files()) <= produced
    assert inputs.constrained in municipal.outputs
    assert set(types.outputs) <= set(export.inputs)
    assert set(types.sidecars) <= set(export.inputs)
    assert export.params["release_version"] == release.RELEASE_VERSION
    for stage in (types, export):
        for path in (*stage.inputs, *stage.outputs, *stage.sidecars):
            assert pilot.release_dir() not in (path, *path.parents), (stage.name, path)
    private = release.private_dir()
    assert all(p == release.release_dir() or private in p.parents for p in export.outputs), (
        "every output is the public folder or a private file"
    )
    assert private / release.GEOMETRY_PRIVATE_FILE not in export.outputs


def test_the_ee_check_covers_every_province() -> None:
    from wardpop.pipeline import NATIONAL_PROVINCES, default_stages
    from wardpop.schemas import PROVINCES

    assert sorted(NATIONAL_PROVINCES) == sorted(PROVINCES)
    ee = next(s for s in default_stages() if s.name == "ee")
    for province in PROVINCES:
        assert config.EE_DIR / f"buildings_2022_{province}.csv" in ee.outputs


def test_every_real_input_is_written_by_an_earlier_stage_or_given_a_hint() -> None:
    from wardpop.pipeline import default_stages

    stages = default_stages()
    made: set[Path] = set()
    hinted = {p for s in stages for p in s.hints}
    for stage in stages:
        for path in stage.inputs:
            assert path in made or path in hinted or path == config.RAW_MANIFEST, (
                f"{stage.name} reads {path.name}, which nothing makes"
            )
        made.update(stage.outputs, stage.sidecars)


@pytest.fixture
def sandbox(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point every data folder at a temporary one, as the other stage tests do."""
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "data" / "raw")
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "data" / "interim")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "data" / "processed")
    monkeypatch.setattr(config, "EE_DIR", tmp_path / "data" / "interim" / "ee")
    # Set when the module is imported, so moving EE_DIR does not move it: `train-b3` would
    # otherwise hash the real comparison sums of the checkout.
    from wardpop.ee import gridded

    monkeypatch.setattr(gridded, "COMPARISON_DIR", tmp_path / "data" / "interim" / "ee" / "cmp")
    return tmp_path


def test_all_dry_run_on_an_empty_data_folder_explains_what_is_missing(sandbox: Path) -> None:
    result = CliRunner().invoke(app, ["all", "--dry-run"])
    assert result.exit_code == 2
    assert "ingest" in result.output
    assert "place the Stats SA files by hand" in result.output
    assert "uv run wardpop ee extract --province WC --year 2022" in result.output
    assert "crosswalk" not in result.output
    assert not (sandbox / "data" / "processed").exists()


def test_real_features_stage_runs_then_skips(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real `features` stage on invented inputs for two provinces, through `wardpop all`.

    It builds the national table: every ward of the two provinces in the ward table.
    """
    monkeypatch.syspath_prepend(str(Path(__file__).parent / "features"))
    from feature_inputs import EC_IDS, IDS, write_inputs, write_ward_table

    monkeypatch.setattr("wardpop.pipeline.NATIONAL_PROVINCES", ("EC", "WC"))
    write_inputs(config.EE_DIR)
    write_inputs(config.EE_DIR, "EC", EC_IDS)
    write_ward_table(config.INTERIM_DIR)

    runner = CliRunner()
    first = runner.invoke(app, ["all", "--only", "features"])
    assert first.exit_code == 0, first.output
    assert "RUN" in first.output
    features = config.PROCESSED_DIR / "features.parquet"
    assert features.is_file()
    meta = json.loads(features.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["province"] == "ZA"
    assert meta["rows"] == len(IDS) + len(EC_IDS)
    assert "features" in json.loads(manifest_path().read_text(encoding="utf-8"))["stages"]

    again = runner.invoke(app, ["all", "--only", "features"])
    assert again.exit_code == 0, again.output
    assert "skip" in again.output

    features.unlink()
    rerun = runner.invoke(app, ["all", "--only", "features"])
    assert "output missing" in rerun.output
    assert features.is_file()


def test_every_real_stage_hashes_the_whole_package_and_the_lock_files() -> None:
    from wardpop.pipeline import code_files, default_stages

    src = Path(config.__file__).resolve().parent
    needed = {
        src / "cli.py",
        src / "ee" / "feature_groups.py",
        src / "models" / "baselines.py",
        src / "export" / "pilot.py",
        src.parents[1] / "uv.lock",
        src.parents[1] / "pyproject.toml",
    }
    for stage in default_stages():
        if stage.run is None:
            continue
        assert needed <= set(code_files(stage)), stage.name


class Package:
    """A stand-in source tree: package files, a lock file, and three stages that hash all of it."""

    def __init__(self, root: Path) -> None:
        self.package = root / "pkg"
        (self.package / "ee").mkdir(parents=True)
        self.cli = self.package / "cli.py"
        self.feature = self.package / "ee" / "feature_groups.py"
        self.lock = root / "uv.lock"
        self.cli.write_text("a = 1", encoding="utf-8")
        self.feature.write_text("MODEL_FEATURES = ['x']", encoding="utf-8")
        self.lock.write_text("lock 1", encoding="utf-8")
        self.runs: list[str] = []
        self.root = root
        self.manifest = root / "manifest.json"
        source = root / "in.txt"
        source.write_text("x", encoding="utf-8")
        self.stages = [self.stage(n, source) for n in ("features", "train-gbm", "export")]

    def stage(self, name: str, source: Path) -> Stage:
        out = self.root / f"{name}.txt"

        def run() -> None:
            self.runs.append(name)
            out.write_text(name, encoding="utf-8")

        return Stage(
            name,
            "fake",
            run,
            inputs=(source,),
            outputs=(out,),
            code=(self.package, self.lock),
        )

    def go(self) -> None:
        self.runs.clear()
        run_pipeline(self.stages, self.manifest, Options(), lambda *a, **k: None)


@pytest.mark.parametrize("edit", ["cli", "feature", "lock"])
def test_editing_cli_a_feature_module_or_the_lock_reruns_the_stages(
    tmp_path: Path, edit: str
) -> None:
    package = Package(tmp_path)
    package.go()
    package.go()
    assert package.runs == []
    target = {"cli": package.cli, "feature": package.feature, "lock": package.lock}[edit]
    target.write_text("changed", encoding="utf-8")
    package.go()
    assert package.runs == ["features", "train-gbm", "export"]


def test_a_file_that_cannot_be_read_exits_with_a_message_not_a_traceback(
    chain: Chain, monkeypatch: pytest.MonkeyPatch
) -> None:
    chain.go()
    chain.runs.clear()

    def locked(path: Path) -> str:
        raise PermissionError(13, "file is locked", str(path))

    monkeypatch.setattr("wardpop.pipeline._file_sha256", locked)
    assert chain.go() == 1
    assert "could not read a file for stage a" in chain.errors[0]
    assert chain.runs == []


def test_no_stage_of_all_writes_a_pilot_file() -> None:
    """The pilot runs and the pilot release are outside `wardpop all` (task G1)."""
    from wardpop.export import pilot
    from wardpop.pipeline import default_stages

    predictions = config.PROCESSED_DIR / "predictions"
    pilot_stems = [
        f"{model}_{scheme}"
        for model in ("baselines", "gbm", "intervals", "municipal")
        for scheme in ("pilot_wc", "random_5fold")
    ]
    for stage in default_stages():
        for path in (*stage.outputs, *stage.sidecars):
            assert pilot.release_dir() not in path.parents, (stage.name, path)
            if path.parent == predictions:
                stem = path.name.split(".")[0]
                assert not any(stem.startswith(p) for p in pilot_stems), (stage.name, path)
