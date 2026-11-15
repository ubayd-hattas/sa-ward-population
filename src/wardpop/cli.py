"""Command line entry point: one command per pipeline stage, plus `all`.

Stages that are not built yet are stubs. Each later task replaces one stub with the real stage.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated

import typer

from wardpop import config

if TYPE_CHECKING:
    import polars as pl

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
IMPLEMENTED: frozenset[str] = frozenset({"ingest", "ee"})

ee_app = typer.Typer(help=STAGES["ee"], no_args_is_help=True, add_completion=False)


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
    except (ExtractError, EeTaskError, EeSetupError, ee.EEException) as err:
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


def _stub(stage: str) -> Callable[[], None]:
    def run() -> None:
        typer.echo(f"{stage}: not implemented")

    return run


for _name, _help in STAGES.items():
    if _name == "ee":
        app.add_typer(ee_app, name="ee", help=_help)
    elif _name not in IMPLEMENTED:
        app.command(name=_name, help=_help)(_stub(_name))
