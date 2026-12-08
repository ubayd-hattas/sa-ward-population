"""Baseline B3: each comparison product's people per ward, not trained by us (part of T2.3n).

B3 is WorldPop R2025A and GHS-POP summed in each 2020 ward (method.md section 5, decision D8).
The sums come from the T1.5 CSVs written by `wardpop.ee.gridded`. Nothing is fitted, so the
folds only decide which wards are scored: the same wards, folds and metric functions as every
other row (M6). Both products rest on census inputs (docs/data-sources.md), so agreement with
the comparison figure is never read as accuracy.

This is the only model-side module that may read those CSVs. It is kept out of
`baselines.py` because `gbm.py` and `conformal.py` import that file, so an import there would
put the comparison sums within reach of the training code. No training module imports this
one, directly or through another module, and a test checks it (`tests/ee/test_gridded.py`).
Only the `train` command of the CLI loads it.

`wardpop train --model b3 --scheme <scheme>` runs after `--model baselines` for the same
scheme. It adds the B3 rows to the stored `baselines_national_<scheme>` files, so the national
run (`tuning.stored_baselines`) reports them with the others. The other rows are carried over
as they are. It runs on the national schemes only and needs every 2020 ward, so the pilot files
are never touched. Rerunning the baselines drops the B3 rows. In `wardpop all` the
`train-b3` stage runs right after `train-baselines`, so they come back in the same run.

Inputs are refused when stale: each province's meta must name the product as the code
defines it now, list the output assets that the current ward table would produce (their names
hash the product version, the ward codes and the ward geometry), and record the hash of the
CSV beside it. Every ward must be present once for each product used.

B3 is both products. Decision C12 allows WorldPop alone only if the GHS-POP fix was not done
within one session or its pilot failed a check. That is opted into by hand: a file
`b3-worldpop-only.json` in the comparison folder with a "reason", and no GHS-POP file. B3 then
runs on WorldPop alone and every table and meta says "B3 (WorldPop only)". Without the file,
no GHS-POP sums is refused. GHS-POP in some provinces but not all is refused: nothing is
filled in.
"""

import datetime
import json
import math
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import pandera.errors
import pandera.polars as pa
import polars as pl

from wardpop import config, schemas
from wardpop.ee import gridded
from wardpop.ee.upload import chunk_province
from wardpop.models import baselines, gbm
from wardpop.models.baselines import BASELINES, BaselineError
from wardpop.wards import read_wards

PRODUCT_BASELINES: Mapping[str, str] = {
    gridded.WORLDPOP.key: "B3_worldpop_2022",
    gridded.GHS_POP.key: "B3_ghspop_2020",
}
B3_BASELINES: tuple[str, ...] = tuple(PRODUCT_BASELINES.values())
# The code that decides what the B3 rows are, named from the package root: this module and the
# product definitions. `tuning.stored_baselines` hashes these files again.
CODE_FILES: tuple[str, ...] = ("models/b3.py", "ee/gridded.py")
SCHEME_TITLES: Mapping[str, str] = baselines.NATIONAL_SCHEME_LABELS

# Printed under every table that holds the B3 rows. The facts come from docs/data-sources.md
# ("Comparison baselines"); the wording rules from docs/responsible-ai.md.
B3_NOTES: tuple[str, ...] = (
    "B3 rows are comparison products summed in each ward. We did not train them and nothing "
    "is fitted for them, so a ward has the same B3 figure under every fold scheme. Both rest "
    "on census inputs. Like every row, they are compared with Stats SA's ward-level "
    "estimates. Agreement with a product built on census inputs is not evidence of accuracy, "
    "and a difference does not show which figure is closer.",
    "B3_worldpop_2022 is WorldPop Global2 R2025A for 2022: census counts for administrative "
    "units spread to 100 m cells with a random forest. For South Africa, WorldPop's census "
    "sources sheet lists Census 2011 small-area counts and Census 2022 at 213 municipal "
    "units, and marks the country as modelled with the 2022 figures only. Its national total "
    "comes from the same Census 2022 municipal figures that the ward figures sum to, so its "
    "municipal column is not an independent test. Its ward columns show how it spreads "
    "municipal totals across wards.",
    "B3_ghspop_2020 is GHS-POP R2023A, 2020 epoch, two years before the census. It "
    "disaggregates CIESIN GPW v4.11, which rests on census inputs, using GHSL built-up. The "
    "project has not recorded which census year it uses for South Africa. Part of a "
    "difference from the 2022 figures can come from the older year and inputs.",
)
# Written by hand in the comparison folder to run B3 on WorldPop alone (decision C12).
WORLDPOP_ONLY_MARKER = "b3-worldpop-only.json"
BOTH_LABEL = "B3 (WorldPop and GHS-POP)"
WORLDPOP_ONLY_LABEL = "B3 (WorldPop only)"
# Used in place of `B3_NOTES` when GHS-POP's sums are absent (decision C12). The WorldPop note
# is the same; the first one says that B3 is one product here.
WORLDPOP_ONLY_NOTES: tuple[str, ...] = (
    f"{WORLDPOP_ONLY_LABEL}. GHS-POP's ward sums are not available, so B3 here is WorldPop "
    "alone. B3 rows are a comparison product summed in each ward. We did not train it and "
    "nothing is fitted for it, so a ward has the same B3 figure under every fold scheme. It "
    "rests on census inputs. Like every row, it is compared with Stats SA's ward-level "
    "estimates. Agreement with a product built on census inputs is not evidence of accuracy, "
    "and a difference does not show which figure is closer.",
    B3_NOTES[1],
)

# One row per ward and product. Same columns as the other stored baseline rows. A sum of 0
# people is refused: the log metrics need a value above 0 in every ward.
B3_PREDICTIONS = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([2020])),
        "scheme": pa.Column(pl.String, pa.Check.isin(list(config.NATIONAL_SCHEMES))),
        "fold": pa.Column(pl.Int8, pa.Check.in_range(0, 8)),
        "baseline": pa.Column(pl.String, pa.Check.isin(list(B3_BASELINES))),
        "predicted": pa.Column(
            pl.Float64,
            [
                pa.Check(lambda s: s.lazyframe.select(pl.col(s.key).is_finite())),
                pa.Check.gt(0),
            ],
        ),
    },
    strict=True,
    ordered=True,
    unique=["ward_id", "baseline"],
    name="b3_predictions",
)

# Product fields that decide what the numbers are. A meta that differs in one is stale.
PRODUCT_FIELDS = (
    "key",
    "version",
    "asset",
    "band",
    "year",
    "native_scale_m",
    "native_crs",
    "properties",
    "check_coverage",
)


class B3Error(BaselineError):
    """The comparison inputs are missing, stale or incomplete, or B3 cannot be scored."""


@dataclass(frozen=True)
class ProductSums:
    sums: pl.DataFrame  # `ward_id`, `predicted`
    read_crs: str
    inputs: dict[str, str]  # file path under `config.INTERIM_DIR` -> SHA-256


def _relative(path: Path) -> str:
    try:
        return path.relative_to(config.INTERIM_DIR).as_posix()
    except ValueError:
        raise B3Error(
            f"{path.name}: the comparison folder must be inside the interim data folder"
        ) from None


def _write_replacing(path: Path, write: Callable[[Path], object]) -> None:
    """Write to a temporary file beside `path`, then swap it in, as the pipeline manifest does."""
    temporary = path.with_name(f"{path.name}.tmp")
    write(temporary)
    os.replace(temporary, path)


def _read_province(
    product: gridded.Product, wards: pl.DataFrame, province: str, comparison_dir: Path
) -> tuple[pl.DataFrame, str, dict[str, str]]:
    """One province's CSV, only if its meta shows it is current. Returns sums, CRS, hashes."""
    csv_path, meta_path = gridded.output_paths(product, province, comparison_dir)
    what = csv_path.name
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    recorded = meta.get("product")
    current = json.loads(json.dumps(asdict(product)))
    if not isinstance(recorded, dict):
        raise B3Error(f"{what}: its meta names no product; rerun the extract")
    differs = [f for f in PRODUCT_FIELDS if recorded.get(f) != current[f]]
    if differs:
        raise B3Error(
            f"{what} is stale: the product's {', '.join(differs)} differ from the code "
            f"(version {recorded.get('version')!r} against {product.version!r}); rerun the extract"
        )
    planned = {
        b.district: b.output
        for b in gridded.plan_product(product, wards, province, chunk_province(wards, province))
    }
    batches = meta.get("batches") or []
    exported = {b.get("district"): b.get("output_asset") for b in batches}
    if exported != planned or len(batches) != len(planned):
        raise B3Error(
            f"{what} is stale: its export batches are not the ones the current ward table and "
            "product give (other wards, geometry or version); rerun the extract"
        )
    sha = baselines._sha256(csv_path)
    if meta.get("csv_sha256") != sha:
        raise B3Error(f"{what} is not the file its meta file describes (csv_sha256 differs)")

    raw = pl.read_csv(csv_path, infer_schema=False)
    if raw.columns != ["ward_id", "boundary_year", product.column]:
        raise B3Error(f"{what}: unexpected columns {raw.columns}")
    try:
        table: pl.DataFrame = gridded.output_schema(product).validate(
            raw.with_columns(
                pl.col("boundary_year").cast(pl.Int16), pl.col(product.column).cast(pl.Float64)
            )
        )
    except (
        pl.exceptions.PolarsError,
        pandera.errors.SchemaError,
        pandera.errors.SchemaErrors,
    ) as err:
        raise B3Error(f"{what} failed its schema: {err}") from err
    expected = set(wards.filter(pl.col("province") == province)["ward_id"].to_list())
    found = set(table["ward_id"].to_list())
    if found != expected:
        raise B3Error(
            f"{what}: {len(expected - found)} wards of {province} are missing and "
            f"{len(found - expected)} are not in it"
        )
    total = meta.get("people_total")
    if not isinstance(total, int | float) or not math.isclose(
        float(table[product.column].sum()), float(total), rel_tol=1e-9, abs_tol=1e-6
    ):
        raise B3Error(f"{what}: the CSV does not sum to the total in its meta file")
    crs = str(meta.get("read_crs") or "")
    if not crs or (product.native_crs is not None and crs != product.native_crs):
        raise B3Error(f"{what}: read in CRS {crs or 'unknown'}")
    return (
        table.select("ward_id", pl.col(product.column).alias("predicted")),
        crs,
        {_relative(csv_path): sha, _relative(meta_path): baselines._sha256(meta_path)},
    )


def read_product(
    product: gridded.Product, wards: pl.DataFrame, comparison_dir: Path
) -> ProductSums:
    """One product's sums for every ward in `wards`, from one current CSV per province."""
    provinces = sorted(wards["province"].unique().to_list())
    absent = [
        province
        for province in provinces
        if not all(p.is_file() for p in gridded.output_paths(product, province, comparison_dir))
    ]
    if absent:
        raise B3Error(
            f"{product.key}: no CSV and meta for {', '.join(absent)}. Every province is "
            "needed (task T1.5); nothing is filled in"
        )
    parts, crs_values, inputs = [], set(), {}
    for province in provinces:
        sums, crs, hashes = _read_province(product, wards, province, comparison_dir)
        parts.append(sums)
        crs_values.add(crs)
        inputs.update(hashes)
    if len(crs_values) != 1:
        raise B3Error(f"{product.key}: provinces were read in several CRS {sorted(crs_values)}")
    return ProductSums(pl.concat(parts).sort("ward_id"), crs_values.pop(), inputs)


def _files_of(product: gridded.Product, comparison_dir: Path) -> list[Path]:
    """The product's CSVs and metas present in the folder, for any province."""
    return [
        path
        for province in schemas.PROVINCES
        for path in gridded.output_paths(product, province, comparison_dir)
        if path.is_file()
    ]


def _folder(comparison_dir: Path | None) -> Path:
    return gridded.COMPARISON_DIR if comparison_dir is None else comparison_dir


def worldpop_only_marker(comparison_dir: Path | None = None) -> Path:
    """The file that opts B3 into WorldPop alone, written by hand (decision C12)."""
    return _folder(comparison_dir) / WORLDPOP_ONLY_MARKER


def comparison_files(comparison_dir: Path | None = None) -> list[Path]:
    """Every comparison CSV and meta B3 could read, and the WorldPop-only marker if present."""
    folder = _folder(comparison_dir)
    found = [p for product in gridded.PRODUCTS.values() for p in _files_of(product, folder)]
    marker = worldpop_only_marker(folder)
    return sorted([*found, marker] if marker.is_file() else found)


def b3_can_run(comparison_dir: Path | None = None) -> bool:
    """Whether B3 has what it needs to run: GHS-POP files, or the WorldPop-only opt-in.

    Without either, `train-b3` in `wardpop all` does nothing: WorldPop sums alone do not
    make B3 (C12 allows WorldPop alone only after the GHS-POP fix failed).
    """
    folder = _folder(comparison_dir)
    return bool(_files_of(gridded.PRODUCTS[gridded.GHS_POP.key], folder)) or (
        worldpop_only_marker(folder).is_file()
    )


def worldpop_only_reason(comparison_dir: Path) -> str:
    """The reason recorded in the opt-in marker. Refused if it gives none."""
    marker = worldpop_only_marker(comparison_dir)
    try:
        reason = json.loads(marker.read_text(encoding="utf-8")).get("reason")
    except (ValueError, AttributeError):
        reason = None
    if not isinstance(reason, str) or not reason.strip():
        raise B3Error(
            f'{marker.name} must be JSON with a "reason": why GHS-POP is left out under C12 '
            "(the GHS-POP fix was not done within one session, or its pilot failed a check)"
        )
    return reason.strip()


def products_used(comparison_dir: Path) -> tuple[gridded.Product, ...]:
    """Both products; WorldPop alone only with the opt-in marker (decision C12).

    A GHS-POP with some files is used, so `read_product` refuses it if any province is
    missing or stale. No GHS-POP file and no marker is refused: WorldPop alone is never the
    default. GHS-POP files and the marker together are refused too: one of them is wrong.
    """
    worldpop = gridded.PRODUCTS[gridded.WORLDPOP.key]
    ghspop = gridded.PRODUCTS[gridded.GHS_POP.key]
    has_ghspop = bool(_files_of(ghspop, comparison_dir))
    marker = worldpop_only_marker(comparison_dir)
    if has_ghspop and marker.is_file():
        raise B3Error(
            f"GHS-POP files and {marker.name} are both present: remove the marker to use "
            "GHS-POP, or move the GHS-POP files out to run B3 on WorldPop alone"
        )
    if has_ghspop:
        return (worldpop, ghspop)
    if not marker.is_file():
        raise B3Error(
            "ghspop_2020: no CSV and meta for any province. B3 runs on WorldPop alone only "
            f'under decision C12, opted into with {marker.name} (JSON with a "reason")'
        )
    worldpop_only_reason(comparison_dir)
    return (worldpop,)


def label_for(names: Sequence[str]) -> str:
    """What the B3 rows are, in words: both products, or WorldPop only."""
    if set(names) == set(B3_BASELINES):
        return BOTH_LABEL
    if list(names) == [PRODUCT_BASELINES[gridded.WORLDPOP.key]]:
        return WORLDPOP_ONLY_LABEL
    raise B3Error(f"B3 is WorldPop alone or both products, not {sorted(names)}")


def notes_for(names: Sequence[str]) -> tuple[str, ...]:
    """The notes printed under a table holding these B3 rows."""
    return B3_NOTES if label_for(names) == BOTH_LABEL else WORLDPOP_ONLY_NOTES


def predictions_for(
    table: pl.DataFrame, scheme: str, name: str, sums: pl.DataFrame
) -> pl.DataFrame:
    """One product's B3 rows for the scored wards, with each ward's fold in the scheme.

    The table and the sums must hold exactly the same wards: a join that would drop one is
    refused. A ward with 0 people is refused too. No floor and no exclusion is applied,
    because either would change how B3 is scored.
    """
    scored = set(table["ward_id"].to_list())
    summed = set(sums["ward_id"].to_list())
    if scored != summed or table.height != len(scored) or sums.height != len(summed):
        raise B3Error(
            f"{name}: {len(scored - summed)} scored wards have no sum and "
            f"{len(summed - scored)} summed wards are not scored"
        )
    zero = sorted(sums.filter(pl.col("predicted") <= 0)["ward_id"].to_list())
    if zero:
        raise B3Error(
            f"{name}: {len(zero)} wards sum to 0 people (first: {', '.join(zero[:5])}). The "
            "metrics need a value above 0 in every ward, and a floor or an exclusion would "
            "change the method. Stop and report"
        )
    rows = table.select("ward_id", pl.col(scheme).alias("fold")).join(
        sums, on="ward_id", how="left", validate="1:1"
    )
    return rows.select(
        "ward_id",
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
        pl.lit(scheme).alias("scheme"),
        pl.col("fold").cast(pl.Int8),
        pl.lit(name).alias("baseline"),
        "predicted",
    ).sort("ward_id")


def run_b3(scheme: str, comparison_dir: Path | None = None) -> tuple[pl.DataFrame, Path]:
    """Score B3 beside the stored baselines of one national scheme and add it to their files.

    Returns the results of every stored baseline (B3 last) and the predictions path.
    """
    if scheme not in config.NATIONAL_SCHEMES:
        raise B3Error(
            f"B3 runs on {', '.join(config.NATIONAL_SCHEMES)}, not {scheme!r}. The pilot "
            "tables do not change"
        )
    comparison_dir = gridded.COMPARISON_DIR if comparison_dir is None else comparison_dir
    wards = read_wards(2020)
    table = baselines.load_table(scheme)
    every_ward = set(wards["ward_id"].to_list())
    if set(table["ward_id"].to_list()) != every_ward:
        raise B3Error(
            f"B3 needs every 2020 ward: the features table gives {table.height} of "
            f"{len(every_ward)}. Is this the pilot features table (task T2.1c)?"
        )

    hashes = {**gbm.data_hashes(), "baselines_code_sha256": baselines.code_sha256()}
    try:
        stored = gbm._baseline_predictions(scheme, hashes, national=True)
    except gbm.ModelError as err:
        raise B3Error(str(err)) from err
    path = baselines.predictions_path(scheme, national=True)
    meta_path = path.with_suffix(".meta.json")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    others = stored.filter(~pl.col("baseline").is_in(list(B3_BASELINES)))
    for name in BASELINES:
        ids = others.filter(pl.col("baseline") == name)["ward_id"].to_list()
        if len(ids) != len(every_ward) or set(ids) != every_ward:
            raise B3Error(
                f"stored {name} rows for {scheme} do not cover every ward: rerun the baselines"
            )

    parts, inputs, products = [], {}, {}
    used = products_used(comparison_dir)
    names = tuple(PRODUCT_BASELINES[p.key] for p in used)
    reason = worldpop_only_reason(comparison_dir) if len(used) == 1 else None
    if reason is not None:  # the opt-in is an input too: a change to it makes the rows stale
        marker = worldpop_only_marker(comparison_dir)
        inputs[_relative(marker)] = baselines._sha256(marker)
    for product in used:
        name = PRODUCT_BASELINES[product.key]
        read = read_product(product, wards, comparison_dir)
        parts.append(predictions_for(table, scheme, name, read.sums))
        inputs.update(read.inputs)
        products[name] = {"key": product.key, "version": product.version, "read_crs": read.read_crs}
    try:
        b3_rows: pl.DataFrame = B3_PREDICTIONS.validate(
            pl.concat(parts).sort("baseline", "ward_id")
        )
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise B3Error(f"B3 predictions failed their schema: {err}") from err

    # The other rows and their stored results are carried over, not computed again.
    kept = [r for r in meta["results"] if r["baseline"] not in B3_BASELINES]
    results = [*kept, *baselines.score(table, b3_rows, names=names).to_dicts()]
    # The predictions go first and the meta, which records their hash, second. If either write
    # fails, no meta vouches for a file it was not written with.
    combined = pl.concat([others, b3_rows])
    _write_replacing(path, combined.write_parquet)
    package = Path(__file__).resolve().parents[1]
    meta.update(
        {
            "results": results,
            "baseline_notes": list(notes_for(names)),
            # `tuning.stored_baselines` hashes all of these again before it reports the rows.
            "appended_predictions_sha256": baselines._sha256(path),
            "appended_input_sha256": inputs,
            "appended_code_sha256": {n: baselines._sha256(package / n) for n in CODE_FILES},
            "b3": {
                "written": datetime.date.today().isoformat(),
                "label": label_for(names),
                "worldpop_only_reason": reason,
                "products": products,
            },
        }
    )
    text = json.dumps(meta, indent=2)
    _write_replacing(meta_path, lambda p: p.write_text(text, encoding="utf-8"))
    return pl.DataFrame(results).select(baselines.RESULT_COLUMNS), path


def b3_markdown(results: pl.DataFrame) -> str:
    """Every baseline of the scheme, with what B3 is built from written under the table."""
    names = [n for n in results["baseline"].to_list() if n in B3_BASELINES]
    return "\n\n".join([baselines.results_markdown(results), *notes_for(names)])
