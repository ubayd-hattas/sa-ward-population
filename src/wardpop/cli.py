"""Command line entry point: one command per pipeline stage, plus `all`.

Stages that are not built yet are stubs. Each later task replaces one stub with the real stage.
"""

from collections.abc import Callable

import typer

from wardpop import config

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
IMPLEMENTED: frozenset[str] = frozenset({"ee"})

ee_app = typer.Typer(help=STAGES["ee"], no_args_is_help=True, add_completion=False)


@ee_app.command("check")
def ee_check() -> None:
    """Confirm Earth Engine access, every asset the pipeline uses, and one small reduction."""
    # Imported here so that `wardpop --help` does not load the Earth Engine library.
    from wardpop.ee.check import format_report, run_checks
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
        client = initialise(project)
    except EeAuthError:
        typer.echo(
            "Not signed in to Earth Engine. This opens a browser, so run it yourself:\n"
            f"    {AUTHENTICATE_COMMAND}\n"
            "then run `uv run wardpop ee check` again.",
            err=True,
        )
        raise typer.Exit(code=3) from None
    results = run_checks(client)
    typer.echo(format_report(results))
    if not all(r.ok for r in results):
        raise typer.Exit(code=1)


def _stub(stage: str) -> Callable[[], None]:
    def run() -> None:
        typer.echo(f"{stage}: not implemented")

    return run


for _name, _help in STAGES.items():
    if _name == "ee":
        app.add_typer(ee_app, name="ee", help=_help)
    else:
        app.command(name=_name, help=_help)(_stub(_name))
