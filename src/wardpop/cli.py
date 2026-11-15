"""Command line entry point: one command per pipeline stage, plus `all`.

Every stage is a stub for now. Each later task replaces one stub with the real stage.
"""

from collections.abc import Callable

import typer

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


def _stub(stage: str) -> Callable[[], None]:
    def run() -> None:
        typer.echo(f"{stage}: not implemented")

    return run


for _name, _help in STAGES.items():
    app.command(name=_name, help=_help)(_stub(_name))
