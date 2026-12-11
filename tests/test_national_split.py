"""Pilot and national runs write to different places (task G1, R2 open questions 2 and 5).

A synthetic country stands in for the real data: 52 districts in three provinces, six of them
in the Western Cape (province code "1"), five wards each, so the real `folds` stage accepts
it. The features table covers every ward, as the national table does. Every group the national
intervals publish holds at least 30 wards, so their stage runs to the end (decision M25).

The pilot files and the pilot half of `docs/results.md` (everything above `## National`) are
seeded first. Every national run, by hand and through `wardpop all`, must leave them byte for
byte as they were.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.ee import gridded
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.export import release
from wardpop.models import b3, baselines, quantile, tuning
from wardpop.models.baselines import TARGET

REPO = Path(__file__).resolve().parents[1]
# Province code, province, number of districts. 52 district groups, as `check_folds` expects.
PROVINCES = (("1", "WC", 6), ("2", "EC", 23), ("7", "GT", 23))
# Five, so the Western Cape holds 30 wards: a province under 30 stops the interval stage (M25).
WARDS_PER_DISTRICT = 5
TINY = (
    tuning.Setting(0, 2, 4, 10, 0.1, 20, 0.9, 0.8, 1.0),
    tuning.Setting(1, 3, 8, 10, 0.1, 30, 0.7, 1.0, 0.0),
)
PILOT_FILES = (
    *(
        f"{model}_{scheme}.{suffix}"
        for model in ("baselines", "gbm")
        for scheme in ("pilot_wc", "random_5fold")
        for suffix in ("parquet", "meta.json")
    ),
    "intervals_pilot_wc.parquet",
    "intervals_pilot_wc.meta.json",
    "intervals_pilot_wc_calibration.parquet",
    "municipal_pilot_wc.parquet",
    "municipal_pilot_wc.meta.json",
)


def synthetic_country(seed: int = 0) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """The 2020 ward table, the features table and the population, one row per ward."""
    rng = np.random.default_rng(seed)
    rows: list[tuple[str, str, str, str, str]] = []
    district = 0
    for code, name, districts in PROVINCES:
        for _ in range(districts):
            for i in range(WARDS_PER_DISTRICT):
                ward = f"{code}{district:03d}{i:04d}"
                rows.append((ward, f"DC{district}", code, name, f"M{district}{i % 2}"))
            district += 1
    ids = [r[0] for r in rows]
    n = len(ids)
    wards = pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": [2020] * n,
            "district_code": [r[1] for r in rows],
            "province_code": [r[2] for r in rows],
            "province": [r[3] for r in rows],
            "muni_code": [r[4] for r in rows],
            "ward_no": [i % 20 + 1 for i in range(n)],
        },
        schema_overrides={"boundary_year": pl.Int16, "ward_no": pl.Int16},
    )
    data: dict[str, object] = {name: rng.uniform(1.0, 100.0, n) for name in MODEL_FEATURES}
    area = rng.uniform(1.0, 500.0, n)
    count = rng.uniform(100.0, 20000.0, n)
    data["ward_area_km2"] = area
    data["building_count"] = count
    data["building_volume_m3"] = count * rng.uniform(50.0, 400.0, n)
    data["building_volume_built_m3"] = count * rng.uniform(40.0, 300.0, n)
    # At least 10 buildings per km2 with small footprints makes every ward a rural village
    # under the M25 rules. From 1 per km2, about 9% would be farmland, a pool under 30 wards
    # that stops the interval stage.
    data["building_count_per_km2"] = 10.0 + 0.9 * np.asarray(data["building_count_per_km2"])
    features = pl.DataFrame(
        {"ward_id": ids, "boundary_year": [2020] * n, **data},
        schema_overrides={"boundary_year": pl.Int16},
    )
    population = pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": [2020] * n,
            TARGET: 3.0 * count * rng.lognormal(0.0, 0.2, n),
        },
        schema_overrides={"boundary_year": pl.Int16},
    )
    return wards, features, population


class Country:
    """A temporary repo holding the synthetic country, the seeded pilot files and a copy of
    the real `docs/results.md`."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.predictions = config.PROCESSED_DIR / "predictions"
        self.release = config.DATA_DIR / "release" / "pilot-0.2.0"
        self.results = root / "docs" / "results.md"
        wards, features, population = synthetic_country()
        self.wards = wards
        config.INTERIM_DIR.mkdir(parents=True)
        self.predictions.mkdir(parents=True)
        wards.write_parquet(config.INTERIM_DIR / "wards_2020.parquet")
        population.write_parquet(config.INTERIM_DIR / baselines.POPULATION_FILE)
        # The census municipal totals are the sums of the ward figures, as ingest checks.
        population.join(wards.select("ward_id", "muni_code"), on="ward_id").group_by(
            "muni_code"
        ).agg(pl.col(TARGET).sum().alias("population")).with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            ("Municipality " + pl.col("muni_code")).alias("muni_name"),
        ).select("muni_code", "muni_name", "boundary_year", "population").write_parquet(
            config.INTERIM_DIR / "municipal_population_2022.parquet"
        )
        features.write_parquet(config.PROCESSED_DIR / "features.parquet")
        (config.PROCESSED_DIR / "features.meta.json").write_text(
            json.dumps({"province": "ZA", "rows": features.height}), encoding="utf-8"
        )
        self.results.parent.mkdir(parents=True)
        shutil.copyfile(REPO / "docs" / "results.md", self.results)
        shutil.copyfile(REPO / "LICENSE-DATA.md", root / "LICENSE-DATA.md")
        for name in PILOT_FILES:
            (self.predictions / name).write_text(f"pilot file {name}", encoding="utf-8")
        self.release.mkdir(parents=True)
        (self.release / "results.json").write_text("pilot release", encoding="utf-8")
        self.pilot_before = self.pilot_state()

    def pilot_half(self) -> str:
        """Everything in results.md above the national part: the pilot tables and notes."""
        text = self.results.read_text(encoding="utf-8")
        assert "\n## National\n" in text
        return text.split("\n## National\n")[0]

    def pilot_state(self) -> dict[str, bytes | str]:
        state: dict[str, bytes | str] = {"results.md": self.pilot_half()}
        for path in sorted(self.predictions.iterdir()):
            stem = path.name.split(".")[0]
            national = (
                "baselines_national_",
                "gbm_national_",
                "intervals_national_",
                "municipal_national_",
                "constrained_national_",
            )
            if not stem.startswith(national):
                state[path.name] = path.read_bytes()
        for path in sorted(self.release.rglob("*")):
            state[path.relative_to(self.root).as_posix()] = path.read_bytes()
        return state

    def section(self, key: str) -> str:
        text = self.results.read_text(encoding="utf-8")
        return text.split(f"<!-- {key}:start -->")[1].split(f"<!-- {key}:end -->")[0]


@pytest.fixture
def country(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Country:
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "data" / "raw")
    monkeypatch.setattr(config, "INTERIM_DIR", tmp_path / "data" / "interim")
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "data" / "processed")
    monkeypatch.setattr(config, "EE_DIR", tmp_path / "data" / "interim" / "ee")
    monkeypatch.setattr(gridded, "COMPARISON_DIR", tmp_path / "data" / "interim" / "ee" / "cmp")
    # The fixed search takes about an hour on the real wards; two tiny settings stand in for
    # it, with their own hash, as the T3.2 tests do.
    monkeypatch.setattr(tuning, "search_settings", lambda: TINY)
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", tuning.search_sha256(TINY))
    # The interval stage fits its quantile models about 150 times per scheme; fewer rounds
    # stand in for the fixed 300, with their own method hash.
    monkeypatch.setattr(config, "NATIONAL_INTERVAL_ROUNDS", 20)
    monkeypatch.setattr(config, "NATIONAL_INTERVAL_SHA256", quantile.method_sha256())
    # The temporary repo has no git history for the release manifest to record.
    monkeypatch.setattr(release, "git_commit", lambda repo: "0" * 40)
    return Country(tmp_path)


def invoke(*args: str) -> str:
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def test_national_runs_by_hand_leave_every_pilot_file_and_section_alone(country: Country) -> None:
    """R2 open question 5: `train --model baselines --scheme random_5fold` with results on
    replaced the pilot random-fold table. Every train command a national table accepts runs
    here, and the pilot half of results.md and every pilot file stay as they were."""
    invoke("folds")
    for scheme in config.NATIONAL_SCHEMES:
        output = invoke("train", "--model", "baselines", "--scheme", scheme)
        assert baselines.NATIONAL_SCHEME_LABELS[scheme] in output
        assert "Western Cape wards only" not in output
        assert (country.predictions / f"baselines_national_{scheme}.parquet").is_file()
        assert "| B0b |" in country.section(f"national_baselines:{scheme}")
        assert baselines.NO_B3_NOTE in country.section(f"national_baselines:{scheme}")
    invoke("train", "--model", "national", "--scheme", "random_5fold", "--no-track")
    assert "| LightGBM |" in country.section("national:random_5fold")

    # The pilot model on a national scheme would score every ward under the pilot label.
    refused = CliRunner().invoke(
        app, ["train", "--model", "gbm", "--scheme", "random_5fold", "--no-track"]
    )
    assert refused.exit_code == 2
    assert "--model national" in refused.output

    assert country.pilot_state() == country.pilot_before


def test_all_runs_the_national_train_stages_then_skips_them(country: Country) -> None:
    """`wardpop all` from the folds stage on: folds, national baselines, national model,
    national intervals, municipal intervals, settlement types and the national release (G7b).

    Real here: every stage runner, the folds, the model search (two tiny settings instead of
    the fixed search), the interval fits (20 rounds instead of 300), the settlement types and
    the release writer with its own checks. Stand-ins: the synthetic wards and features, the
    search and round counts, and the git commit the manifest records (the temporary repo has
    none). `ingest`, `features` and the Earth Engine check are not run, below.

    It starts at `folds` because `ingest` needs the Stats SA files and `features` the Earth
    Engine exports; the features stage runs on national inputs in `test_pipeline.py`.
    """
    first = invoke("all", "--from", "folds")
    stages = (
        "folds",
        "train-baselines",
        "train-b3",
        "train-national",
        "train-intervals",
        "train-municipal",
        "types",
        "export",
    )
    for stage in stages:
        line = next(x for x in first.splitlines() if x.startswith(stage))
        assert "RUN" in line, first
    # No comparison sums on disk: the B3 stage does nothing and says so.
    assert "train-b3: no GHS-POP sums" in first
    for scheme in config.NATIONAL_SCHEMES:
        assert (country.predictions / f"baselines_national_{scheme}.parquet").is_file()
        assert (country.predictions / f"gbm_national_{scheme}.parquet").is_file()
        assert "| B0b |" in country.section(f"national_baselines:{scheme}")
        assert "| LightGBM |" in country.section(f"national:{scheme}")
    for scheme in config.NATIONAL_INTERVAL_SCHEMES:
        assert (country.predictions / f"intervals_national_{scheme}.parquet").is_file()
        section = country.section(f"national_intervals:{scheme}")
        assert f"| All wards | {country.wards.height} |" in section
        # Every group holds at least 30 wards, so every breakdown is published (M25, M27).
        assert "| WC |" in section  # the province table, named as in the ward table
        assert "| Rural village |" in section
    assert not (country.predictions / "intervals_national_random_5fold.parquet").exists()
    # 52 districts of two municipalities each: 104, so the overall counts are published.
    municipalities = country.wards["muni_code"].n_unique()
    for scheme in config.NATIONAL_INTERVAL_SCHEMES:
        assert (country.predictions / f"municipal_national_{scheme}.parquet").is_file()
        assert f"| {municipalities} |" in country.section(f"national_municipal:{scheme}")
    assert (country.predictions / "constrained_national_district_5fold.parquet").is_file()
    assert (config.PROCESSED_DIR / "settlement_types.parquet").is_file()
    assert (config.PROCESSED_DIR / "settlement_types.meta.json").is_file()
    assert country.pilot_state() == country.pilot_before

    # The release folder is one `check_release` accepts, and the private files sit beside it.
    out = release.release_dir()
    assert release.check_release(out) == []
    wards = sorted((out / release.WARD_JSON_DIR).glob("*.json"))
    assert len(wards) == country.wards.height
    assert sorted(p.name for p in release.private_dir().iterdir()) == sorted(
        ["manifest.json", release.CONSTRAINED_PRIVATE_FILE]
    )
    # The municipal totals are public (decision W13), one row per municipality.
    munis = pl.read_parquet(out / release.MUNICIPAL_PARQUET_FILE)
    assert munis["municipality_code"].to_list() == sorted(
        pl.read_parquet(out / release.PARQUET_FILE)["municipality_code"].unique().to_list()
    )
    # `types` is the work of `evaluate --step types`: it writes no section of results.md.
    assert "settlement_types" not in country.results.read_text(encoding="utf-8")

    again = invoke("all", "--from", "folds")
    assert "RUN" not in again, again
    assert again.count("skip") == 8

    # A missing ward file, an edited one and a stray one each rerun `export` and nothing else.
    for damage in ("missing", "edited", "stray"):
        victim = wards[0]
        kept = victim.read_bytes()
        stray = out / "notes.txt"
        if damage == "missing":
            victim.unlink()
        elif damage == "edited":
            victim.write_bytes(kept + b" ")
        else:
            stray.write_text("left by hand", encoding="utf-8")
        rerun = invoke("all", "--from", "types")
        assert "skip" in stage_line(rerun, "types"), rerun
        assert "RUN" in stage_line(rerun, "export"), rerun
        assert release.check_release(out) == []
        assert not stray.exists()
        assert victim.read_bytes() == kept
        assert "RUN" not in invoke("all", "--from", "types")
    # One `export` input changed on its own, with no earlier stage run: only `export` reruns.
    licence = country.root / "LICENSE-DATA.md"
    meta = config.PROCESSED_DIR / "settlement_types.meta.json"
    for path in (licence, meta):
        kept_text = path.read_text(encoding="utf-8")
        path.write_text(kept_text + " ", encoding="utf-8")
        reran = invoke("all", "--from", "folds")
        for stage in stages[:-1]:
            assert "RUN" not in stage_line(reran, stage), (path.name, reran)
        assert "RUN" in stage_line(reran, "export"), (path.name, reran)
        assert release.check_release(out) == []
        assert "RUN" not in invoke("all", "--from", "folds")
    # A changed settlement-type file reruns `export`; the pilot release is never touched.
    types_file = config.PROCESSED_DIR / "settlement_types.parquet"
    types_file.unlink()
    rebuilt = invoke("all", "--from", "types")
    assert "RUN" in stage_line(rebuilt, "types"), rebuilt
    assert "RUN" in stage_line(rebuilt, "export"), rebuilt
    assert country.pilot_state() == country.pilot_before


def stage_line(output: str, stage: str) -> str:
    return next(x for x in output.splitlines() if x.startswith(f"{stage} "))


def write_comparison_files(country: Country, opt_in: bool = True) -> None:
    """Placeholder WorldPop files for each province (their metas name no product), and the
    WorldPop-only opt-in of decision C12 unless `opt_in` is False. GHS-POP has none."""
    for province in ("WC", "EC", "GT"):
        for path in gridded.output_paths(gridded.WORLDPOP, province, gridded.COMPARISON_DIR):
            path.parent.mkdir(parents=True, exist_ok=True)
            text = '{"product": null}' if path.suffix == ".json" else f"sums {province}"
            path.write_text(text, "utf-8")
    if opt_in:
        b3.worldpop_only_marker().write_text('{"reason": "GHS-POP pilot failed"}', "utf-8")


def test_all_keeps_the_b3_rows_and_reruns_b3_after_a_hand_run_of_the_baselines(
    country: Country, monkeypatch: pytest.MonkeyPatch
) -> None:
    """G1 report: `train --model b3` rewrote a `train-baselines` output, so the next `all`
    reran the baselines and dropped B3. With the `train-b3` stage it stays."""
    invoke("all", "--from", "folds")
    # WorldPop sums alone are not B3 on WorldPop alone: that needs the C12 opt-in.
    write_comparison_files(country, opt_in=False)
    worldpop_files = invoke("all", "--from", "folds")
    assert "train-b3: no GHS-POP sums" in worldpop_files
    assert "B3, the comparison products, is not in this table." in country.section(
        "national_baselines:district_5fold"
    )
    write_comparison_files(country)
    population = pl.read_parquet(config.INTERIM_DIR / baselines.POPULATION_FILE)

    def read_product(product: gridded.Product, wards: pl.DataFrame, folder: Path) -> Any:
        # Stands in for the CSV checks, tested in test_b3.py: 1.1 times each ward's figure.
        sums = population.select("ward_id", (1.1 * pl.col(TARGET)).alias("predicted"))
        files = b3.comparison_files(folder)
        inputs = {b3._relative(p): baselines._sha256(p) for p in files}
        return b3.ProductSums(sums, "EPSG:4326", inputs)

    monkeypatch.setattr(b3, "read_product", read_product)
    monkeypatch.setattr(b3, "read_wards", lambda year: country.wards)  # it has no geometry
    worldpop = b3.PRODUCT_BASELINES[gridded.WORLDPOP.key]

    def has_b3() -> None:
        for scheme in config.NATIONAL_SCHEMES:
            stored = pl.read_parquet(country.predictions / f"baselines_national_{scheme}.parquet")
            assert worldpop in stored["baseline"].to_list()
            for key in (f"national_baselines:{scheme}", f"national:{scheme}"):
                assert f"| {worldpop} |" in country.section(key)
                assert "B3 (WorldPop only)" in country.section(key)

    new_sums = invoke("all", "--from", "folds")
    assert "skip" in stage_line(new_sums, "train-baselines"), new_sums
    assert "parameters changed" in stage_line(new_sums, "train-b3"), new_sums
    assert "RUN" in stage_line(new_sums, "train-national"), new_sums
    has_b3()

    again = invoke("all", "--from", "folds")
    assert "RUN" not in again, again
    has_b3()

    # A hand run of the baselines drops the B3 rows from one scheme's file: `all` puts them
    # back with `train-b3`, and does not rerun the baselines.
    invoke("train", "--model", "baselines", "--scheme", "district_5fold")
    dropped = pl.read_parquet(country.predictions / "baselines_national_district_5fold.parquet")
    assert worldpop not in dropped["baseline"].to_list()
    after_hand_run = invoke("all", "--from", "folds")
    assert "skip" in stage_line(after_hand_run, "train-baselines"), after_hand_run
    assert "an output changed" in stage_line(after_hand_run, "train-b3"), after_hand_run
    has_b3()
    assert country.pilot_state() == country.pilot_before

    # The opt-in is taken back: the B3 rows already stored are refused, not left in place.
    b3.worldpop_only_marker().unlink()
    withdrawn = CliRunner().invoke(app, ["all", "--from", "folds"])
    assert withdrawn.exit_code == 1, withdrawn.output
    assert "B3 rows from an earlier run remain" in withdrawn.output
    assert "train --model baselines" in withdrawn.output


def test_all_stops_at_train_b3_when_the_comparison_sums_are_stale(
    country: Country, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(b3, "read_wards", lambda year: country.wards)  # it has no geometry
    invoke("all", "--from", "folds")
    write_comparison_files(country)  # placeholder metas name no product: B3 refuses them
    result = CliRunner().invoke(app, ["all", "--from", "folds"])
    assert result.exit_code == 1, result.output
    assert "its meta names no product" in result.output
    assert "all: stage train-b3 failed" in result.output
    assert "train-national" not in result.output.split("train-b3")[-1]


def test_a_pilot_scheme_on_the_national_table_is_refused(country: Country) -> None:
    """`pilot_wc` folds hold Western Cape wards only, but a pilot run on the national features
    file would rewrite the pilot table from a different file (G1 review): it stops."""
    invoke("folds")
    table = baselines.load_table("pilot_wc")
    assert table.height == 6 * WARDS_PER_DISTRICT
    with pytest.raises(baselines.BaselineError, match=r"national one.*province ZA"):
        baselines.run_scope(table, "pilot_wc")

    # Run by hand it stops too, and writes no pilot file and no section.
    before = country.results.read_text(encoding="utf-8")
    pilot_file = country.predictions / "baselines_pilot_wc.parquet"
    stored = pilot_file.read_bytes() if pilot_file.exists() else None
    result = CliRunner().invoke(app, ["train", "--model", "baselines", "--scheme", "pilot_wc"])
    assert result.exit_code != 0
    assert "province ZA" in result.output
    assert (pilot_file.read_bytes() if pilot_file.exists() else None) == stored
    assert not list(country.predictions.glob("baselines_national_*"))
    assert country.results.read_text(encoding="utf-8") == before


def test_the_western_cape_table_keeps_the_pilot_scope(country: Country) -> None:
    """On the Western Cape table `random_5fold` is the pilot, and a national scheme is
    refused rather than written anywhere."""
    invoke("folds")
    western_cape = country.wards.filter(pl.col("province") == "WC")["ward_id"]
    features = pl.read_parquet(config.PROCESSED_DIR / "features.parquet")
    features.filter(pl.col("ward_id").is_in(western_cape.implode())).write_parquet(
        config.PROCESSED_DIR / "features.parquet"
    )
    (config.PROCESSED_DIR / "features.meta.json").write_text(
        json.dumps({"province": "WC", "rows": features.height}), encoding="utf-8"
    )
    scope = baselines.run_scope(baselines.load_table("random_5fold"), "random_5fold")
    assert not scope.national
    assert scope.results_key == "baselines:random_5fold"
    with pytest.raises(baselines.BaselineError, match="national scheme"):
        baselines.run_scope(baselines.load_table("district_5fold"), "district_5fold")


def test_national_and_pilot_paths_never_meet() -> None:
    for scheme in config.NATIONAL_SCHEMES:
        national = baselines.RunScope(scheme, national=True)
        pilot = baselines.RunScope(scheme, national=False)
        assert national.path != pilot.path
        assert national.results_key == f"national_baselines:{scheme}"
        assert not national.results_key.startswith("baselines:")
