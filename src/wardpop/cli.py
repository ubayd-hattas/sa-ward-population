"""Command line entry point: one command per pipeline stage, plus `all`.

Stages that are not built yet are stubs. Each later task replaces one stub with the real stage.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated

import typer

from wardpop import config

if TYPE_CHECKING:
    import polars as pl

    from wardpop.ee.buildings import BuildingParams
    from wardpop.ee.client import RealEeClient

app = typer.Typer(
    name="wardpop",
    help="Ward-level population estimates for South Africa, from open building data.",
    no_args_is_help=True,
    add_completion=False,
)

STAGES: dict[str, str] = {
    "ingest": "Read the manual Stats SA downloads into canonical ward tables.",
    "crosswalk": "Carry 2011-era figures onto the 2020 wards.",
    "ee": "Run Earth Engine reductions and export per-ward tables.",
    "features": "Assemble the feature table.",
    "folds": "Assign wards to cross-validation folds.",
    "train": "Train models and write out-of-fold predictions.",
    "evaluate": "Compute metrics and error analysis.",
    "export": "Write the versioned release files.",
    "all": "Run every stage in order, skipping stages whose inputs are unchanged.",
}

# Stages with real commands of their own. Everything else in STAGES is a stub.
IMPLEMENTED: frozenset[str] = frozenset(
    {"ingest", "crosswalk", "ee", "features", "folds", "train", "evaluate", "export", "all"}
)

# Not a stage of `wardpop all`: the 2026-ward product has its own release (decision M30).
NEW_WARDS_HELP = "2022 population on the 2026 wards (docs/notes/new-wards-method.md)."
ee_app = typer.Typer(help=STAGES["ee"], no_args_is_help=True, add_completion=False)
crosswalk_app = typer.Typer(help=STAGES["crosswalk"], no_args_is_help=True, add_completion=False)
new_wards_app = typer.Typer(help=NEW_WARDS_HELP, no_args_is_help=True, add_completion=False)


def _ascii(text: str) -> str:
    """Windows consoles may not print every character a library error contains."""
    return text.encode("ascii", "replace").decode("ascii")


@app.command("ingest", help=STAGES["ingest"])
def ingest() -> None:
    # Imported here so that `wardpop --help` stays fast.
    from wardpop.ingest.raw import IngestError
    from wardpop.ingest.tables import format_report, run_ingest, write_tables

    if not config.RAW_DIR.is_dir():
        typer.echo(
            f"No raw data folder at {config.RAW_DIR}. The Stats SA files are downloaded by hand "
            "and listed in data/raw-manifest.json; see docs/data-sources.md.",
            err=True,
        )
        raise typer.Exit(code=2)
    try:
        result = run_ingest(config.RAW_DIR, config.RAW_MANIFEST)
        written = write_tables(result, config.INTERIM_DIR) if result.ok else []
    except IngestError as err:
        typer.echo(_ascii(f"ingest stopped: {err}"), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(format_report(result, written, root=config.REPO_ROOT))
    if not result.ok:
        raise typer.Exit(code=1)


def _ee_client(command: str) -> "RealEeClient":
    """Sign in to Earth Engine, or exit with what the user must do."""
    # Imported here so that `wardpop --help` does not load the Earth Engine library.
    from wardpop.ee.client import AUTHENTICATE_COMMAND, EeAuthError, initialise

    project = config.ee_project()
    if project is None:
        typer.echo(
            f"No Earth Engine project set. Put {config.EE_PROJECT_VAR}=<project id> in .env "
            "(see .env.example) or set it in the environment.",
            err=True,
        )
        raise typer.Exit(code=2)
    try:
        return initialise(project)
    except EeAuthError:
        typer.echo(
            "Not signed in to Earth Engine. This opens a browser, so run it yourself:\n"
            f"    {AUTHENTICATE_COMMAND}\n"
            f"then run `uv run wardpop ee {command}` again.",
            err=True,
        )
        raise typer.Exit(code=3) from None


def _ward_table() -> "pl.DataFrame":
    from wardpop.wards import read_wards, ward_table_path

    if not ward_table_path(2020).is_file():
        typer.echo("No 2020 ward table yet. Run `uv run wardpop ingest` first.", err=True)
        raise typer.Exit(code=2)
    return read_wards(2020)


@ee_app.command("check")
def ee_check() -> None:
    """Confirm Earth Engine access, every asset the pipeline uses, and one small reduction."""
    from wardpop.ee.check import format_report, run_checks

    client = _ee_client("check")
    results = run_checks(client)
    typer.echo(format_report(results))
    if not all(r.ok for r in results):
        raise typer.Exit(code=1)


@ee_app.command("upload-wards")
def ee_upload_wards(
    province: Annotated[
        list[str] | None,
        typer.Option(help="Province code such as WC. Repeat for several. Default: all."),
    ] = None,
) -> None:
    """Upload the 2020 ward polygons as private table assets, in chunks, and verify them."""
    import ee

    from wardpop.ee.client import EeSetupError
    from wardpop.ee.tasks import EeTaskError
    from wardpop.ee.upload import UploadError, upload_province

    wards = _ward_table()
    provinces = province or sorted(wards["province"].unique())
    client = _ee_client("upload-wards")
    try:
        for code in provinces:
            upload_province(client, wards, code, config.EE_DIR / "eecu-log.csv", echo=typer.echo)
    except (UploadError, EeSetupError, EeTaskError, ee.EEException) as err:
        typer.echo(_ascii(client.scrub(f"upload stopped: {err}")), err=True)
        raise typer.Exit(code=1) from None


@ee_app.command("extract")
def ee_extract(
    province: Annotated[str, typer.Option(help="Province code, for example WC.")],
    district: Annotated[
        list[str] | None,
        typer.Option(help="Run only these districts (a pilot). No province CSV is written."),
    ] = None,
    year: Annotated[int, typer.Option(help="Year of the building layer.")] = 2022,
    threshold: Annotated[
        float, typer.Option(help="Provisional building presence threshold (T1.3 decides).")
    ] = 0.5,
    scale: Annotated[float, typer.Option(help="Reduction scale in metres.")] = 8.0,
) -> None:
    """Building count, built area, height and volume per ward, as one CSV per province."""
    import ee

    from wardpop.ee.budget import BudgetError
    from wardpop.ee.buildings import BuildingParams, ExtractError, extract_province
    from wardpop.ee.client import EeSetupError
    from wardpop.ee.tasks import EeTaskError
    from wardpop.ee.upload import UploadError, chunk_province

    if not 2016 <= year <= 2023 or not 0 < threshold < 1 or scale < 0.5:
        typer.echo("--year must be 2016 to 2023, --threshold between 0 and 1, --scale >= 0.5.")
        raise typer.Exit(code=2)
    wards = _ward_table()
    try:
        chunks = chunk_province(wards, province)
    except UploadError as err:
        typer.echo(_ascii(str(err)), err=True)
        raise typer.Exit(code=2) from None
    client = _ee_client("extract")
    missing = [c.asset for c in chunks if not client.asset_exists(c.asset)]
    if missing:
        typer.echo(
            f"Ward assets for {province} are not uploaded yet ({len(missing)} missing). "
            f"Run `uv run wardpop ee upload-wards --province {province}` first.",
            err=True,
        )
        raise typer.Exit(code=2)
    params = BuildingParams(year=year, presence_threshold=threshold, scale_m=scale)
    try:
        csv_path = extract_province(
            client,
            wards,
            province,
            chunks,
            params,
            config.EE_DIR,
            config.EE_DIR / "eecu-log.csv",
            districts=district,
            echo=typer.echo,
        )
    except (ExtractError, EeTaskError, EeSetupError, BudgetError, ee.EEException) as err:
        typer.echo(_ascii(client.scrub(f"extract stopped: {err}")), err=True)
        raise typer.Exit(code=1) from None
    if csv_path is not None:
        typer.echo(f"Wrote {csv_path.relative_to(config.REPO_ROOT).as_posix()}")


@ee_app.command("check-buildings")
def ee_check_buildings() -> None:
    """Check five Western Cape wards: raster against V3 polygons, scales and thresholds (T1.3)."""
    import json

    import polars as pl
    import shapely

    from wardpop.ee.buildings import utm_crs
    from wardpop.ee.checks import run_buildings_check

    csv_path = config.EE_DIR / "buildings_2022_WC.csv"
    if not csv_path.is_file():
        typer.echo("Run `uv run wardpop ee extract --province WC` first.", err=True)
        raise typer.Exit(code=2)
    buildings = pl.read_csv(csv_path, schema_overrides={"ward_id": pl.String})
    wards = _ward_table().filter(pl.col("province") == "WC")
    client = _ee_client("check-buildings")

    def crs_for(geom: shapely.Geometry) -> str:
        point = shapely.point_on_surface(geom)
        return utm_crs(shapely.get_x(point), shapely.get_y(point))

    import ee

    try:
        result = run_buildings_check(client, buildings, wards, crs_for)
    except ee.EEException as err:
        typer.echo(_ascii(client.scrub(f"check stopped: {err}")), err=True)
        raise typer.Exit(code=1) from None
    out = config.EE_DIR / "buildings-check.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    for ward in result["wards"]:
        typer.echo(
            f"{ward['ward_id']} {ward['kind']:<10} count spread {ward['count_spread']:.2e}, "
            f"volume spread {ward['volume_spread']:.2e}"
        )
    typer.echo(f"Best presence threshold at 8 m: {result['best_threshold_8m']}")
    typer.echo(f"Wrote {out.relative_to(config.REPO_ROOT).as_posix()}")


@ee_app.command("check-bands")
def ee_check_bands() -> None:
    """Every buildings column at 2 to 16 m on eight Western Cape wards (T1.9 scale check)."""
    import json

    import ee
    import polars as pl
    import shapely

    from wardpop.ee.buildings import utm_crs
    from wardpop.ee.checks import run_band_scale_check

    wards = _ward_table().filter(pl.col("province") == "WC")
    client = _ee_client("check-bands")

    def crs_for(geom: shapely.Geometry) -> str:
        point = shapely.point_on_surface(geom)
        return utm_crs(shapely.get_x(point), shapely.get_y(point))

    try:
        result = run_band_scale_check(client, wards, crs_for)
    except ee.EEException as err:
        typer.echo(_ascii(client.scrub(f"check stopped: {err}")), err=True)
        raise typer.Exit(code=1) from None
    out = config.EE_DIR / "buildings-band-check.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    for ward in result["wards"]:
        spreads = ", ".join(
            f"{band} {'n/a' if v is None else f'{v:.2%}'}" for band, v in ward["spread"].items()
        )
        typer.echo(f"{ward['ward_id']} {ward['kind']}: {spreads}")
    typer.echo(f"Wrote {out.relative_to(config.REPO_ROOT).as_posix()}")


@ee_app.command("group")
def ee_group(
    group: Annotated[str, typer.Option(help="Feature group key, for example lights_2022.")],
    province: Annotated[str, typer.Option(help="Province code, for example WC.")],
    district: Annotated[
        list[str] | None, typer.Option(help="Run only these districts (a pilot); no CSV.")
    ] = None,
) -> None:
    """Extract one feature group for a province: one CSV per group (T1.4)."""
    import ee

    from wardpop.ee.budget import BudgetError
    from wardpop.ee.client import EeSetupError
    from wardpop.ee.feature_groups import GROUPS
    from wardpop.ee.groups import GroupError, extract_group
    from wardpop.ee.tasks import EeTaskError
    from wardpop.ee.upload import UploadError, chunk_province

    if group not in GROUPS:
        typer.echo(f"Unknown group {group!r}; choose from {sorted(GROUPS)}", err=True)
        raise typer.Exit(code=2)
    wards = _ward_table()
    try:
        chunks = chunk_province(wards, province)
    except UploadError as err:
        typer.echo(_ascii(str(err)), err=True)
        raise typer.Exit(code=2) from None
    client = _ee_client("group")
    try:
        if any(not client.asset_exists(c.asset) for c in chunks):
            typer.echo(
                f"Run `uv run wardpop ee upload-wards --province {province}` first.", err=True
            )
            raise typer.Exit(code=2)
        path = extract_group(
            client,
            GROUPS[group],
            wards,
            province,
            chunks,
            config.EE_DIR,
            config.EE_DIR / "eecu-log.csv",
            districts=district,
            echo=typer.echo,
        )
    except (GroupError, EeTaskError, EeSetupError, BudgetError, ee.EEException) as err:
        typer.echo(_ascii(client.scrub(f"group stopped: {err}")), err=True)
        raise typer.Exit(code=1) from None
    if path is not None:
        typer.echo(f"Wrote {path.relative_to(config.REPO_ROOT).as_posix()}")


@ee_app.command("gridded")
def ee_gridded(
    product: Annotated[str, typer.Option(help="Comparison product, for example worldpop_2022.")],
    province: Annotated[str, typer.Option(help="Province code, for example WC.")],
    district: Annotated[
        list[str] | None, typer.Option(help="Run only these districts (a pilot); no CSV.")
    ] = None,
) -> None:
    """Sum a comparison product (WorldPop, GHS-POP) in each ward (T1.5). Never a feature."""
    import ee

    from wardpop.ee.budget import BudgetError
    from wardpop.ee.client import EeSetupError
    from wardpop.ee.gridded import COMPARISON_DIR, PRODUCTS, GriddedError, extract_product
    from wardpop.ee.tasks import EeTaskError
    from wardpop.ee.upload import UploadError, chunk_province

    if product not in PRODUCTS:
        typer.echo(f"Unknown product {product!r}; choose from {sorted(PRODUCTS)}", err=True)
        raise typer.Exit(code=2)
    wards = _ward_table()
    try:
        chunks = chunk_province(wards, province)
    except UploadError as err:
        typer.echo(_ascii(str(err)), err=True)
        raise typer.Exit(code=2) from None
    client = _ee_client("gridded")
    try:
        if any(not client.asset_exists(c.asset) for c in chunks):
            typer.echo(
                f"Run `uv run wardpop ee upload-wards --province {province}` first.", err=True
            )
            raise typer.Exit(code=2)
        path = extract_product(
            client,
            PRODUCTS[product],
            wards,
            province,
            chunks,
            COMPARISON_DIR,
            config.EE_DIR / "eecu-log.csv",
            districts=district,
            echo=typer.echo,
        )
    except (GriddedError, EeTaskError, EeSetupError, BudgetError, ee.EEException) as err:
        typer.echo(_ascii(client.scrub(f"gridded stopped: {err}")), err=True)
        raise typer.Exit(code=1) from None
    if path is not None:
        typer.echo(f"Wrote {path.relative_to(config.REPO_ROOT).as_posix()}")


@ee_app.command("plan-national")
def ee_plan_national(
    month: Annotated[
        str | None,
        typer.Option(help="Month to plan, YYYY-MM. Default: the current month (UTC)."),
    ] = None,
) -> None:
    """Read-only plan of the national run (T2.1b): projected EECU per province and group.

    Reads the ward table, the EECU log and the cached CSVs. Never calls Earth Engine.
    """
    from datetime import UTC, datetime

    from wardpop.ee.plan import plan_lines

    try:
        when = datetime.strptime(month, "%Y-%m").replace(tzinfo=UTC) if month else None
    except ValueError:
        typer.echo(f"--month must look like 2026-12, not {month!r}.", err=True)
        raise typer.Exit(code=2) from None
    for line in plan_lines(config.INTERIM_DIR, config.EE_DIR, when or datetime.now(UTC)):
        typer.echo(line)


@ee_app.command("check-scale")
def ee_check_scale(
    province: Annotated[str, typer.Option(help="Province code, for example WC.")] = "WC",
    year: Annotated[int, typer.Option(help="Year of both runs.")] = 2016,
    scale: Annotated[float, typer.Option(help="The coarser scale run, in metres.")] = 16.0,
) -> None:
    """Compare a coarser-scale building run with the stored 8 m one against the F9 marks."""
    import json

    import polars as pl

    from wardpop.ee.buildings import BuildingParams, output_paths
    from wardpop.ee.growth import GrowthError, scale_check

    stored, _ = output_paths(province, BuildingParams(year=year), config.EE_DIR)
    coarse, _ = output_paths(province, BuildingParams(year=year, scale_m=scale), config.EE_DIR)
    for path in (stored, coarse):
        if not path.is_file():
            typer.echo(f"Missing {path.name}: run the extract at that scale first.", err=True)
            raise typer.Exit(code=2)

    def read(name: str) -> pl.DataFrame:
        return pl.read_csv(config.EE_DIR / name, schema_overrides={"ward_id": pl.String})

    try:
        result = scale_check(read(stored.name), read(coarse.name))
    except GrowthError as err:
        typer.echo(_ascii(f"scale check stopped: {err}"), err=True)
        raise typer.Exit(code=1) from None
    out = config.EE_DIR / f"scale-check-{year}_{province}_s{scale:g}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    typer.echo(json.dumps(result, indent=2))
    typer.echo(f"Wrote {out.relative_to(config.REPO_ROOT).as_posix()}")


@ee_app.command("local-features")
def ee_local_features(
    province: Annotated[str, typer.Option(help="Province code, for example WC.")],
) -> None:
    """Growth 2016 to 2022 and local context (area, built share) from existing CSVs."""
    import json
    from datetime import UTC, datetime

    import polars as pl

    from wardpop.ee.context import LocalContextError, local_context
    from wardpop.ee.growth import GrowthError, earlier_run, growth, input_meta, scales_used

    def read(name: str) -> pl.DataFrame:
        path = config.EE_DIR / name
        for needed in (path, path.with_suffix(".meta.json")):
            if not needed.is_file():
                typer.echo(f"Missing {needed.name}: run the extract for that year first.", err=True)
                raise typer.Exit(code=2)
        return pl.read_csv(path, schema_overrides={"ward_id": pl.String})

    # 2016: the 8 m run where one exists (the Western Cape's), else the 16 m run (decision F19).
    try:
        earlier_csv, earlier_meta = earlier_run(config.EE_DIR, province)
    except GrowthError as err:
        typer.echo(_ascii(str(err)), err=True)
        raise typer.Exit(code=2) from None
    later, earlier = read(f"buildings_2022_{province}.csv"), read(earlier_csv.name)
    later_meta = config.EE_DIR / f"buildings_2022_{province}.meta.json"
    try:
        table = growth(later, earlier, later_meta, earlier_meta)
        growth_inputs = {
            **input_meta(later_meta, earlier_meta),
            "scale_m": scales_used(later_meta, earlier_meta),
        }
        local = local_context(_ward_table(), later, province)
    except (GrowthError, LocalContextError) as err:
        typer.echo(_ascii(f"local features stopped: {err}"), err=True)
        raise typer.Exit(code=1) from None
    created = datetime.now(UTC).isoformat(timespec="seconds")
    for name, frame, inputs in (
        (f"growth_2016_2022_{province}", table, growth_inputs),
        (f"context_local_{province}", local, input_meta(later_meta)),
    ):
        frame.write_csv(config.EE_DIR / f"{name}.csv")
        meta = {"created_utc": created, **inputs}
        (config.EE_DIR / f"{name}.meta.json").write_text(
            json.dumps(meta, indent=2), encoding="utf-8"
        )
    typer.echo(
        f"Wrote growth_2016_2022_{province}.csv (2016 from {earlier_csv.name}) and "
        f"context_local_{province}.csv"
    )


@crosswalk_app.command("cut")
def crosswalk_cut() -> None:
    """Cut the 2011, 2016 and 2020 wards into atoms and find unchanged wards (laptop)."""
    import polars as pl

    from wardpop.crosswalk.stage import PAIRS, cut, unchanged_path

    for year in (2011, 2016, 2020):
        _ward_table_for(year)
    atoms = cut(config.INTERIM_DIR)
    need = atoms.filter(pl.col("needs_count"))
    need_km2 = float(need["area_m2"].sum()) / 1e6
    all_km2 = float(atoms["area_m2"].sum()) / 1e6
    typer.echo(
        f"{atoms.height:,} atoms; {need.height:,} need a count, "
        f"{need_km2:,.0f} km2 of {all_km2:,.0f}"
    )
    for old, new in PAIRS:
        matches = pl.read_parquet(unchanged_path(config.INTERIM_DIR, old, new))
        typer.echo(f"{old} to {new}: {matches.height:,} unchanged wards")


def _count_by_province(
    atoms: "pl.DataFrame", params: "BuildingParams", command: str
) -> "pl.DataFrame":
    """Building count per atom, one 2020 province at a time, checking the EECU guard first."""
    import ee
    import polars as pl

    from wardpop.ee.budget import BudgetError, check_budget
    from wardpop.ee.buildings import eecu_projection_lines
    from wardpop.ee.pieces import PILOT_EECU_PER_KM2, PiecesError, count_atoms
    from wardpop.ee.tasks import EeTaskError

    log = config.EE_DIR / "eecu-log.csv"
    client = _ee_client(command)
    rate = PILOT_EECU_PER_KM2
    parts = []
    # One province at a time (first digit of the 2020 ward code), checking the budget before each.
    for province in sorted(atoms["ward_id_2020"].str.slice(0, 1).unique()):
        batch = atoms.filter(pl.col("ward_id_2020").str.starts_with(province))
        km2 = float(batch["area_m2"].sum()) / 1e6
        try:
            used = check_budget(log, km2 * rate / 3600)
        except BudgetError as err:
            typer.echo(f"count stopped before province {province}: {err}", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(f"Province {province}: {km2:,.0f} km2; month so far {used:.1f} EECU-hours")
        try:
            counts, outcomes = count_atoms(client, batch, log, echo=typer.echo, params=params)
        except (PiecesError, EeTaskError, ee.EEException) as err:
            typer.echo(_ascii(client.scrub(f"count stopped: {err}")), err=True)
            raise typer.Exit(code=1) from None
        for line in eecu_projection_lines(outcomes, km2):
            typer.echo(line)
        spent = sum(o.eecu_seconds or 0.0 for o in outcomes)
        if spent > 0:
            rate = max(rate, spent / km2)  # project the next province at the worst rate seen
        parts.append(counts)
    return pl.concat(parts)


@crosswalk_app.command("count")
def crosswalk_count(
    pilot: Annotated[
        str | None,
        typer.Option(help="Count only atoms in 2020 wards with this 5-digit prefix (a pilot)."),
    ] = None,
) -> None:
    """Count 2016 buildings per atom in Earth Engine, province by province under the EECU cap."""
    import polars as pl

    from wardpop.crosswalk.stage import ATOMS, COUNTS
    from wardpop.ee.pieces import COUNT_PARAMS

    path = config.INTERIM_DIR / ATOMS
    if not path.is_file():
        typer.echo("Run `uv run wardpop crosswalk cut` first.", err=True)
        raise typer.Exit(code=2)
    atoms = pl.read_parquet(path).filter(pl.col("needs_count"))
    if pilot:
        atoms = atoms.filter(pl.col("ward_id_2020").str.starts_with(pilot))
    counts = _count_by_province(atoms, COUNT_PARAMS, "crosswalk count")
    out = config.INTERIM_DIR / (
        f"crosswalk_atom_counts_2016_pilot_{pilot}.parquet" if pilot else COUNTS
    )
    counts.write_parquet(out)
    typer.echo(f"Wrote {out.relative_to(config.REPO_ROOT).as_posix()}, {counts.height:,} atoms")


@crosswalk_app.command("build")
def crosswalk_build() -> None:
    """Weights for every pair, the fixed test, and the history table if the test passes."""
    import json

    import pandera.errors
    import polars as pl

    from wardpop.crosswalk.evaluate import format_report
    from wardpop.crosswalk.stage import (
        COUNTS,
        HISTORY,
        MISLABELLED,
        history_table,
        weights_and_test,
        weights_path,
    )
    from wardpop.crosswalk.weights import CrosswalkError

    interim = config.INTERIM_DIR
    for needed, command in ((COUNTS, "count"), (MISLABELLED, "cut")):
        if not (interim / needed).is_file():
            typer.echo(f"Run `uv run wardpop crosswalk {command}` first.", err=True)
            raise typer.Exit(code=2)
    census_on_2016 = pl.read_parquet(interim / "census2011_on_2016wards.parquet")
    census_on_2011 = pl.read_parquet(interim / "census_1996_2011_on_2011wards.parquet")
    try:
        built = weights_and_test(
            interim,
            census_on_2016,
            census_on_2011,
            _ward_table_for(2016).select("ward_id", "muni_code"),
        )
    except (CrosswalkError, pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        typer.echo(_ascii(f"build stopped: {err}"), err=True)
        raise typer.Exit(code=1) from None

    lines = [
        f"Atoms dropped as mislabelled: {built.dropped_atoms.height:,}, "
        f"{float(built.dropped_atoms['outside_m2'].sum()):,.0f} m2 outside their wards in total",
        f"2016 layer coverage over counted atoms: {built.count_coverage:.4f}",
    ]
    for (old, new), table in built.weights.items():
        table.write_parquet(weights_path(interim, old, new))
        bases = dict(table.group_by("basis").len().iter_rows())
        lines.append(
            f"{old} to {new}: {table.height:,} pieces, by basis {bases}; "
            f"{built.area_fallback_wards[(old, new)]} old wards split by area (no buildings)"
        )
    lines.append(format_report(built.test))
    lines.append("Worst 20 changed 2016 wards (error relative to Stats SA):")
    lines += [
        f"  {w} {m} Stats SA {s:,.0f} carried {c:,.0f} error {e:+.1%}"
        for w, m, s, c, e in built.test.worst.iter_rows()
    ]
    report = "\n".join(lines)
    # Saved before anything else can fail: the test runs once.
    (interim / "crosswalk-test-report.txt").write_text(report + "\n", encoding="utf-8")
    (interim / "crosswalk-test-figures.json").write_text(
        json.dumps({"checks": built.test.checks, "figures": built.test.figures}, indent=2),
        encoding="utf-8",
    )
    typer.echo(report)

    if not built.test.persons_pass:
        typer.echo("No census-history table written (test failed).")
        return
    try:
        history = history_table(
            built,
            pl.read_parquet(interim / "ward_population_2022.parquet"),
            census_on_2016,
            census_on_2011,
        )
    except (CrosswalkError, pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        typer.echo(_ascii(f"history not written: {err}"), err=True)
        raise typer.Exit(code=1) from None
    config.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    history.write_parquet(config.PROCESSED_DIR / HISTORY)
    flagged = int(history["reporting_only_negative_growth"].sum())
    typer.echo(f"Wrote processed/{HISTORY}; {flagged} wards below their 2011 population")


@new_wards_app.command("ingest")
def new_wards_ingest() -> None:
    """Read and check the 2026 ward boundaries."""
    from wardpop.ingest.raw import IngestError
    from wardpop.newwards.boundaries import NAMES, municipality_names, read_2026, write_2026

    try:
        result, table = read_2026(config.RAW_DIR)
        for check in result.checks:
            typer.echo(_ascii(f"{'ok  ' if check.ok else 'FAIL'} {check.name}: {check.detail}"))
        path = write_2026(result, table, config.INTERIM_DIR)
        names = municipality_names(config.RAW_DIR)
        names.write_parquet(config.INTERIM_DIR / NAMES)
    except IngestError as err:
        typer.echo(_ascii(f"ingest stopped: {err}"), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(f"Wrote {path.name}, {len(table):,} wards, {names.height} municipalities")


@new_wards_app.command("cut")
def new_wards_cut() -> None:
    """Cut the 2020 wards against the 2026 wards, and 2011 against 2016 for the test (laptop)."""
    import polars as pl

    from wardpop.newwards.build import cut_test
    from wardpop.newwards.pieces import cut

    for year in (2011, 2016, 2020, 2026):
        _ward_table_for(year)
    cut_test(config.INTERIM_DIR)
    atoms, matches, dropped = cut(config.INTERIM_DIR)
    need = atoms.filter(pl.col("needs_count"))
    typer.echo(
        f"{atoms.height:,} pieces, {dropped.height:,} mislabelled; {matches.height:,} unchanged "
        f"wards; {need.height:,} pieces to count, {float(need['area_m2'].sum()) / 1e6:,.0f} km2"
    )


@new_wards_app.command("count")
def new_wards_count() -> None:
    """Count 2022 buildings per piece in Earth Engine, under the monthly guard."""
    import polars as pl

    from wardpop.newwards.pieces import ATOMS, COUNT_PARAMS, COUNTS, check_counts

    path = config.INTERIM_DIR / ATOMS
    if not path.is_file():
        typer.echo("Run `uv run wardpop new-wards cut` first.", err=True)
        raise typer.Exit(code=2)
    atoms = pl.read_parquet(path).filter(pl.col("needs_count"))
    counts = _count_by_province(atoms, COUNT_PARAMS, "new-wards count")
    year = pl.lit(COUNT_PARAMS.year, dtype=pl.Int16).alias("layer_year")
    counts = check_counts(atoms, counts.with_columns(year))
    counts.write_parquet(config.INTERIM_DIR / COUNTS)
    typer.echo(f"Wrote {COUNTS}, {counts.height:,} pieces")


@new_wards_app.command("calibrate")
def new_wards_calibrate() -> None:
    """Test the ranges on the 2011 to 2016 redraw. Needs no 2022 count."""
    from wardpop.newwards.build import calibrate, log_run

    result = calibrate(config.INTERIM_DIR)
    log_run("calibrate", result.marks, config.INTERIM_DIR)
    (config.INTERIM_DIR / "new_wards_calibration.txt").write_text(
        result.text + "\n", encoding="utf-8"
    )
    typer.echo(_ascii(result.text))
    if result.marks.stop:
        typer.echo("A pass mark failed.", err=True)
        raise typer.Exit(code=1)


@new_wards_app.command("build")
def new_wards_build() -> None:
    """Carry the 2022 figures to the 2026 wards, make the ranges and judge the pass marks."""
    from wardpop.newwards.build import build, log_run, write

    built = build(config.INTERIM_DIR)
    log_run("build", built.marks, config.INTERIM_DIR)
    folder = write(built, config.INTERIM_DIR, config.DATA_DIR / "release")
    typer.echo(_ascii(built.text))
    if built.marks.stop:
        typer.echo("A pass mark failed: no figures written.", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Wrote {folder}")


@new_wards_app.command("features")
def new_wards_features(
    dry_run: Annotated[bool, typer.Option(help="Only project the cost; start nothing.")] = False,
    allow_new_list: Annotated[
        bool, typer.Option(help="Accept a ward list that differs from the one begun with.")
    ] = False,
) -> None:
    """Extract the model's features for the changed 2026 wards, under the monthly guard."""
    from wardpop.newwards.features import extract
    from wardpop.newwards.run import refit, wards_to_extract
    from wardpop.wards import read_wards

    # N7 needs no 2026 feature, so it is known before any hours are spent.
    marks = refit(config.DATA_DIR / "release").marks
    typer.echo(_ascii("\n".join(marks.lines)))
    if marks.stop:
        typer.echo("N7 failed: nothing started.", err=True)
        raise typer.Exit(code=1)
    wards = wards_to_extract(config.INTERIM_DIR)
    client = _ee_client("new-wards features")
    log = config.EE_DIR / "eecu-log.csv"
    try:
        table = extract(
            client,
            wards,
            read_wards(2026, config.INTERIM_DIR),
            config.INTERIM_DIR,
            log,
            echo=typer.echo,
            dry_run=dry_run,
            allow_new=allow_new_list,
        )
    except Exception as err:  # any message may hold the project ID, so all are scrubbed
        stop = f"features stopped: {type(err).__name__}: {err}"
        typer.echo(_ascii(client.scrub(stop)), err=True)
        raise typer.Exit(code=1) from None
    if table is not None:
        typer.echo(f"Wrote features of {table.height:,} wards")


@new_wards_app.command("model")
def new_wards_model() -> None:
    """Predict the 2026 wards with the stored models, judge N7 and N8, add them to the files."""
    from wardpop.newwards.run import run_model

    marks, folder = run_model(config.INTERIM_DIR, config.DATA_DIR / "release")
    typer.echo(_ascii("\n".join(marks.lines)))
    if marks.stop:
        typer.echo("A pass mark failed: see the method note for what it stops.", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Wrote {folder}")


def _ward_table_for(year: int) -> "pl.DataFrame":
    from wardpop.wards import read_wards, ward_table_path

    if not ward_table_path(year).is_file():
        typer.echo(f"No {year} ward table yet. Run `uv run wardpop ingest` first.", err=True)
        raise typer.Exit(code=2)
    return read_wards(year)


@app.command("features", help=STAGES["features"])
def features(
    province: Annotated[
        str,
        typer.Option(help="Province code, or ZA (the default) for all 4,468 wards in one table."),
    ] = "ZA",
    dictionary: Annotated[
        bool, typer.Option(help="Only rewrite docs/data-dictionary.md from the registry.")
    ] = False,
) -> None:
    from wardpop.features.build import FeaturesError, format_report, run_features
    from wardpop.features.dictionary import write_dictionary

    if dictionary:
        path = write_dictionary()
        typer.echo(f"Wrote {path.relative_to(config.REPO_ROOT).as_posix()}")
        return
    try:
        table, path = run_features(province)
    except FeaturesError as err:
        typer.echo(_ascii(f"features stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    typer.echo(format_report(table, path, root=config.REPO_ROOT))


@app.command("folds", help=STAGES["folds"])
def folds(
    force: Annotated[
        bool,
        typer.Option(help="Replace an existing folds file with different folds. Rarely right."),
    ] = False,
) -> None:
    from wardpop.validation.folds import (
        SCHEME_COLUMNS,
        FoldsError,
        folds_path,
        read_ward_groups,
        write_folds,
    )

    path = folds_path()
    try:
        table, hashes, written = write_folds(read_ward_groups(), path, force=force)
    except FoldsError as err:
        typer.echo(_ascii(f"folds stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    state = "Wrote" if written else "Unchanged"
    typer.echo(f"{state} {path.relative_to(config.REPO_ROOT).as_posix()} ({table.height} wards)")
    for scheme in SCHEME_COLUMNS:
        sizes = table.group_by(scheme).len().drop_nulls(scheme).sort(scheme)["len"].to_list()
        typer.echo(f"  {scheme}: {len(sizes)} folds, wards per fold {sizes}")
    typer.echo(f"  file SHA-256:    {hashes.file_sha256}")
    typer.echo(f"  content SHA-256: {hashes.content_sha256}")


@app.command("train", help=STAGES["train"])
def train(
    model: Annotated[
        str,
        typer.Option(
            help="`baselines`, `b3` (adds the comparison products to a national scheme's "
            "baselines), `gbm` (pilot model), `intervals` (pilot intervals), "
            "`municipal` (pilot municipal summary), `national` (national model with its "
            "nested search, district_5fold, province_lopo or random_5fold), "
            "`national-intervals` (national intervals, district_5fold or province_lopo) or "
            "`national-municipal` (national municipal intervals and, on district_5fold, the "
            "constrained variant)."
        ),
    ] = "baselines",
    scheme: Annotated[
        str,
        typer.Option(help="Fold column: pilot_wc, random_5fold, district_5fold, province_lopo."),
    ] = "pilot_wc",
    write_results: Annotated[
        bool, typer.Option(help="Replace this scheme's table in docs/results.md.")
    ] = True,
    track: Annotated[bool, typer.Option(help="Log the model run to MLflow (mlruns/).")] = True,
) -> None:
    from wardpop.models.baselines import (
        NO_B3_NOTE,
        SCHEME_LABELS,
        BaselineError,
        replace_section,
        results_markdown,
        run_baselines,
    )
    from wardpop.validation.folds import FoldsError

    models = (
        "baselines",
        "b3",
        "gbm",
        "intervals",
        "municipal",
        "national",
        "national-intervals",
        "national-municipal",
    )
    if model not in models:
        typer.echo(
            f"train: model {model!r} is not built yet. Use "
            f"{', '.join(f'`{m}`' for m in models[:-1])} or `{models[-1]}`.",
            err=True,
        )
        raise typer.Exit(code=2)
    extra = ""
    coverage_inside = True
    # Set by the interval branches: the 90% target (M11) and what happens outside it.
    coverage_target = (0.0, 1.0)
    outside_note = ""
    label = SCHEME_LABELS.get(scheme, scheme)
    try:
        if model == "baselines":
            # The wards loaded decide pilot or national, and with it the file and section.
            _, results, scope = run_baselines(scheme)
            path, label = scope.path, scope.label
            key, table = scope.results_key, results_markdown(results)
            extra = NO_B3_NOTE if scope.national else ""
        elif model == "b3":  # comparison products beside the stored national baselines
            # Imported only here: this module reads the comparison sums (M5, D11).
            from wardpop.models.b3 import (
                B3_BASELINES,
                SCHEME_TITLES,
                b3_markdown,
                label_for,
                run_b3,
            )

            results, path = run_b3(scheme)
            used = [n for n in results["baseline"].to_list() if n in B3_BASELINES]
            label = f"{SCHEME_TITLES[scheme]}, with {label_for(used)}"
            key, table = f"national_baselines:{scheme}", b3_markdown(results)
        elif model == "intervals":
            from wardpop.models.conformal import (
                COVERAGE_TARGET,
                ConformalError,
                coverage_markdown,
                run_intervals,
            )
            from wardpop.models.gbm import ModelError

            try:
                coverage, _, path = run_intervals(scheme, track=track)
            except (ConformalError, ModelError) as err:
                raise BaselineError(str(err)) from err
            overall = float(coverage.filter(coverage["fold"].is_null())["coverage"][0])
            coverage_target = COVERAGE_TARGET
            coverage_inside = COVERAGE_TARGET[0] <= overall <= COVERAGE_TARGET[1]
            outside_note = "Recorded as is (P3); review checklist C2 treats it as a should-change."
            key, table = f"intervals:{scheme}", coverage_markdown(coverage)
        elif model == "national-intervals":  # national intervals (T4.1, decision M28)
            from wardpop.models import quantile
            from wardpop.models.gbm import ModelError
            from wardpop.models.tuning import TuningError

            try:
                interval_run = quantile.run_national_intervals(scheme, track=track)
                # Refused when a small group stops publication (M25): the private files are
                # written by then, and results.md is left alone.
                table = quantile.coverage_markdown(interval_run)
            except (quantile.IntervalError, TuningError, ModelError) as err:
                raise BaselineError(str(err)) from err
            path = interval_run.path
            label = quantile.SCHEME_LABELS[scheme]
            coverage_target = quantile.COVERAGE_TARGET
            overall = quantile.overall_coverage(interval_run)
            coverage_inside = coverage_target[0] <= overall <= coverage_target[1]
            outside_note = "Published as measured (decision M27)."
            key = quantile.results_key(scheme)
        elif model == "national-municipal":  # national municipal intervals (T4.3, M29)
            from wardpop.models import municipal_national

            try:
                municipal_run = municipal_national.run_national_municipal(scheme)
                # Under 30 municipalities, or with every total below its interval or every total
                # above it (M25, M29), the private files are written and the section says the
                # summary is withheld, with no count. The command still succeeds, so `wardpop
                # all` reaches the export, which leaves out the municipal files (W17).
                table = municipal_national.summary_markdown(municipal_run)
            except municipal_national.MunicipalNationalError as err:
                raise BaselineError(str(err)) from err
            path = municipal_run.path
            label = municipal_national.SCHEME_LABELS[scheme]
            key = municipal_national.results_key(scheme)
        elif model == "municipal":  # pilot municipal summary from stored files (M23)
            from wardpop.models.municipal import MunicipalError, run_municipal, summary_markdown

            try:
                summary, municipal_meta, path = run_municipal(scheme)
            except MunicipalError as err:
                raise BaselineError(str(err)) from err
            error = float(municipal_meta["median_abs_municipal_error"])  # type: ignore[arg-type]
            key, table = f"municipal:{scheme}", summary_markdown(summary, error)
        elif model == "national":  # national model with its nested search (T3.2, M24)
            from wardpop.models.gbm import ModelError
            from wardpop.models.tuning import (
                NATIONAL_LABELS,
                TuningError,
                national_markdown,
                results_key,
                run_national,
            )

            try:
                run = run_national(scheme, track=track)
            except (TuningError, ModelError) as err:
                raise BaselineError(str(err)) from err
            meta, path = run.meta, run.path
            label = NATIONAL_LABELS.get(scheme, scheme)
            key, table = results_key(scheme), national_markdown(run)
            if scheme == "province_lopo":
                # Per-province point errors beside the district-fold ones (G10a, R2 item 1).
                from wardpop.evaluate.errors import ErrorsError
                from wardpop.evaluate.province_lopo import province_lopo_markdown

                try:
                    table = "\n\n".join([table, province_lopo_markdown()])
                except ErrorsError as err:
                    raise BaselineError(str(err)) from err
        else:
            from wardpop.models.gbm import ModelError, run_model, shuffled_check_line

            try:
                results, meta, path = run_model(scheme, track=track)
            except ModelError as err:
                raise BaselineError(str(err)) from err
            extra = shuffled_check_line(meta["shuffled_target_check"])  # type: ignore[arg-type]
            key, table = f"model:{scheme}", results_markdown(results, label="Method")
    except (BaselineError, FoldsError) as err:
        typer.echo(_ascii(f"train stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    body = "\n\n".join(part for part in (table, extra) if part)
    typer.echo(f"Wrote {path.relative_to(config.REPO_ROOT).as_posix()}")
    typer.echo(label)
    typer.echo(_ascii(body))
    # Said before the results are written, so it is never lost if that write fails.
    checked = model in ("gbm", "national")
    shuffled_failed = checked and not meta["shuffled_target_check"]["passes"]  # type: ignore[index]
    if shuffled_failed:
        typer.echo("train: the shuffled-target check FAILED. Stop and report (P3).", err=True)
    if write_results:
        doc = config.REPO_ROOT / "docs" / "results.md"
        try:
            text = replace_section(doc.read_text(encoding="utf-8"), key, body)
        except (BaselineError, FileNotFoundError) as err:
            typer.echo(_ascii(f"results not written: {err}"), err=True)
            raise typer.Exit(code=1) from None
        doc.write_text(text, encoding="utf-8")
        typer.echo("Updated docs/results.md")
    if shuffled_failed:
        raise typer.Exit(code=1)
    if not coverage_inside:
        low, high = (round(100 * v) for v in coverage_target)
        typer.echo(
            f"train: overall coverage is outside the {low} to {high}% target. {outside_note}",
            err=True,
        )


@app.command("evaluate", help=STAGES["evaluate"])
def evaluate(
    step: Annotated[
        str,
        typer.Option(
            help="`types` (settlement types from building features only), `errors` (metrics "
            "per type and province, Moran's I), `all` (both, types first), `ablation` (retrain "
            "without each feature group, T3.3), `contributions` (SHAP values of the stored "
            "national model, T3.3) or `figures` (the two T3.3 figures from the stored "
            "contributions). `ablation`, `contributions` and `figures` are never part of `all`."
        ),
    ] = "all",
    scheme: Annotated[str, typer.Option(help="Fold column of the national predictions.")] = (
        "district_5fold"
    ),
    write_results: Annotated[
        bool, typer.Option(help="Replace the step's section in docs/results.md.")
    ] = True,
) -> None:
    """Tasks T3.5 (M25) and T3.3 (M26). `types`, `errors` and `contributions` read stored
    files; `ablation` retrains the national model once per feature group."""
    from wardpop.evaluate.errors import ErrorsError, errors_markdown, results_key, run_errors
    from wardpop.evaluate.typology import TYPE_LABELS, TypologyError, run_typology
    from wardpop.models.baselines import BaselineError, replace_section
    from wardpop.validation.folds import FoldsError

    steps = ("types", "errors", "all", "ablation", "contributions", "figures")
    if step not in steps:
        typer.echo(f"evaluate: unknown step {step!r}. Use {', '.join(steps)}.", err=True)
        raise typer.Exit(code=2)
    if step in ("ablation", "contributions", "figures"):
        _evaluate_t33(step, scheme, write_results)
        return
    try:
        if step in ("types", "all"):
            _, meta, path = run_typology()
            typer.echo(f"Wrote {path.relative_to(config.REPO_ROOT).as_posix()}")
            counts = meta["wards_per_type"]
            assert isinstance(counts, dict)
            for name, label in TYPE_LABELS.items():
                typer.echo(f"  {label}: {counts[name]} wards")
        if step == "types":
            return
        run = run_errors(scheme)
        typer.echo(f"Wrote {run.path.relative_to(config.REPO_ROOT).as_posix()}")
        body = errors_markdown(run)
    except (TypologyError, ErrorsError, FoldsError, FileNotFoundError) as err:
        typer.echo(_ascii(f"evaluate stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    typer.echo(_ascii(body))
    if write_results:
        doc = config.REPO_ROOT / "docs" / "results.md"
        try:
            text = replace_section(doc.read_text(encoding="utf-8"), results_key(scheme), body)
        except (BaselineError, FileNotFoundError) as err:
            typer.echo(_ascii(f"results not written: {err}"), err=True)
            raise typer.Exit(code=1) from None
        doc.write_text(text, encoding="utf-8")
        typer.echo("Updated docs/results.md")


def _evaluate_t33(step: str, scheme: str, write_results: bool) -> None:
    """`evaluate --step ablation`, `contributions` or `figures` (task T3.3, decision M26)."""
    from wardpop.evaluate import ablation, contributions
    from wardpop.evaluate.errors import ErrorsError
    from wardpop.models.baselines import BaselineError, replace_section
    from wardpop.models.gbm import ModelError
    from wardpop.models.tuning import TuningError
    from wardpop.validation.folds import FoldsError

    if scheme != "district_5fold":
        typer.echo(f"evaluate: {step} runs on district_5fold only, not {scheme!r}.", err=True)
        raise typer.Exit(code=2)
    try:
        if step == "ablation":
            run = ablation.run_ablation()
            path, key, body = run.path, ablation.results_key(), ablation.ablation_markdown(run)
        elif step == "figures":
            drawn = contributions.draw_figures(
                contributions.load_summary(), config.REPO_ROOT / contributions.FIGURES_DIR
            )
            path, key = drawn[0], contributions.figures_key()
            body = contributions.figures_markdown(drawn)
        else:
            explained = contributions.run_contributions()
            path, key = explained.path, contributions.results_key()
            body = contributions.contributions_markdown(explained)
    except (
        ablation.AblationError,
        contributions.ContributionsError,
        ErrorsError,
        TuningError,
        ModelError,
        BaselineError,
        FoldsError,
        FileNotFoundError,
    ) as err:
        typer.echo(_ascii(f"evaluate stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    typer.echo(f"Wrote {path.relative_to(config.REPO_ROOT).as_posix()}")
    typer.echo(_ascii(body))
    if write_results:
        doc = config.REPO_ROOT / "docs" / "results.md"
        try:
            text = replace_section(doc.read_text(encoding="utf-8"), key, body)
        except (BaselineError, FileNotFoundError) as err:
            typer.echo(_ascii(f"results not written: {err}"), err=True)
            raise typer.Exit(code=1) from None
        doc.write_text(text, encoding="utf-8")
        typer.echo("Updated docs/results.md")


@app.command("export", help=STAGES["export"])
def export(
    pilot: Annotated[
        bool,
        typer.Option(help="Write data/release/pilot-<version>/ from the Western Cape pilot runs."),
    ] = False,
    with_private_map: Annotated[
        bool,
        typer.Option(
            "--with-private-map",
            help="Also write simplified ward outlines to private/ for a map on localhost. "
            "Contains MDB geometry: never published (decision L2).",
        ),
    ] = False,
    release: Annotated[
        bool,
        typer.Option(
            "--release",
            help="Write the national release, data/release/v1.0.0/, from the national runs.",
        ),
    ] = False,
    with_private_geometry: Annotated[
        bool,
        typer.Option(
            "--with-private-geometry",
            help="With --release, also write simplified ward outlines to "
            "data/release-private/. Contains MDB geometry: never published (decision L2).",
        ),
    ] = False,
) -> None:
    if pilot == release:
        typer.echo("export: choose one of `--pilot` or `--release`", err=True)
        raise typer.Exit(code=2)
    if release:
        if with_private_map:
            typer.echo("export: --with-private-map goes with --pilot", err=True)
            raise typer.Exit(code=2)
        _export_release(with_private_geometry)
        return
    if with_private_geometry:
        typer.echo("export: --with-private-geometry goes with --release", err=True)
        raise typer.Exit(code=2)
    import pandera.errors

    from wardpop.export.pilot import ExportError, write_pilot

    try:
        out = write_pilot(with_private_map=with_private_map)
    except (ExportError, pandera.errors.SchemaError) as err:
        typer.echo(_ascii(f"export stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    typer.echo(f"Wrote {out.relative_to(config.REPO_ROOT).as_posix()}/ (4 files, checked)")
    if with_private_map:
        typer.echo("Also wrote private/wards_wc_simplified.geojson: MDB geometry, never publish it")


def _export_release(with_private_geometry: bool) -> None:
    """The national release (task T4.4). Kept apart from the pilot export (decision P16)."""
    import pandera.errors

    from wardpop.export.pilot import ExportError
    from wardpop.export.release import write_release

    try:
        out, hidden = write_release(with_private_geometry=with_private_geometry)
    except (ExportError, pandera.errors.SchemaError) as err:
        typer.echo(_ascii(f"export stopped: {err}"), err=True)
        raise typer.Exit(code=2) from None
    typer.echo(
        f"Wrote {out.relative_to(config.REPO_ROOT).as_posix()}/ (checked against schema.json)"
    )
    typer.echo(
        f"Wrote {hidden.relative_to(config.REPO_ROOT).as_posix()}/: private, never publish it "
        "(decisions M29, W2, L2)"
    )


@app.command("all", help=STAGES["all"])
def run_all(
    from_stage: Annotated[
        str | None, typer.Option("--from", help="Start at this stage; earlier ones are left alone.")
    ] = None,
    only: Annotated[str | None, typer.Option(help="Run just this stage.")] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Say what would run and why. Writes nothing.")
    ] = False,
    force: Annotated[bool, typer.Option(help="Run the selected stages even if unchanged.")] = False,
) -> None:
    """The national pipeline, through the national release. Earth Engine is never run:
    the cached exports must already exist. The pilot commands are run by hand."""
    from wardpop.pipeline import Options, default_stages, manifest_path, run_pipeline

    code = run_pipeline(
        default_stages(),
        manifest_path(),
        Options(only=only, from_stage=from_stage, dry_run=dry_run, force=force),
        typer.echo,
    )
    if code:
        raise typer.Exit(code=code)


def _stub(stage: str) -> Callable[[], None]:
    def run() -> None:
        typer.echo(f"{stage}: not implemented")

    return run


for _name, _help in STAGES.items():
    if _name == "ee":
        app.add_typer(ee_app, name="ee", help=_help)
    elif _name == "crosswalk":
        app.add_typer(crosswalk_app, name="crosswalk", help=_help)
    elif _name not in IMPLEMENTED:
        app.command(name=_name, help=_help)(_stub(_name))

app.add_typer(new_wards_app, name="new-wards", help=NEW_WARDS_HELP)
