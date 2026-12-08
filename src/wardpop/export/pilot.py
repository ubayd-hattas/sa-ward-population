"""The Western Cape pilot release files (task T4.4p, decisions W2, W4, W7, L2, L3, O2).

`wardpop export --pilot` writes four files to `data/release/pilot-<version>/`:

- `private/ward_estimates.json`: one record per pilot ward, keyed by ward code, with the model
  estimate, its 90% interval and Stats SA's figure in separate, labelled fields.
- `results.json`: the pilot tables from `docs/results.md`, read from the stored run files,
  with the municipal intervals as overall counts for the whole province only (decision W11).
- `manifest.json`: SHA-256 of each file written and of each input read, and the date.
- `schema.json`: a JSON Schema for each of the other three files, and what each field means.

No geometry is read or written, with one exception: `--with-private-map` also writes simplified
outlines to `private/wards_wc_simplified.geojson` for a map on localhost (task T5.4m, decision
P11), and, when `data/processed/errors/` holds the T3.5 log errors, a per-ward residual layer to
`private/ward_residuals.json` (no geometry, M25). Neither file is in the manifest and no public
file mentions it. Ward polygons are not ours to redistribute (decision L2); a table keyed by ward
code is allowed (L3). The wards file is read with only four attribute columns. The ward table is
behind the preview login (decision O2); these files are not for a public page as they stand.

Rounding never narrows an interval: the low end is rounded down and the high end up. The
estimate is rounded to the nearest person, so it stays inside its interval.

The pilot tables come from the `.meta.json` files that `train` wrote beside each prediction
file. The export refuses to run if those files and the prediction files disagree, or if they
were made from different data.
"""

import datetime
import hashlib
import json
import math
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandera.polars as pa
import polars as pl

from wardpop import config, schemas
from wardpop.models.baselines import POPULATION_FILE

SCHEME = "pilot_wc"
RANDOM_SCHEME = "random_5fold"
ESTIMATE_YEAR = 2022
KIND = "model_estimate"
PILOT_NOTICE = (
    "Pilot: Western Cape only, 406 wards in 6 districts. These figures show the pipeline works. "
    "They are not the project's accuracy and will change when the other provinces are added."
)
TITLE = "Independent model estimate of 2022 ward population, Western Cape pilot"
DISCLAIMER = "Independent model estimate, not an official statistic. Not affiliated with Stats SA."
STATSSA_SOURCE = (
    "Stats SA, Ward Level Small Area Population Estimates 2022 (2020 wards). Shown for "
    "comparison. It is not a model output."
)
BOUNDARY_YEAR = 2020
# The ward table is behind the preview login (decision O2), so it goes in a subfolder that a
# plain copy of the release folder into a public directory is easy to leave out (decision P7).
PRIVATE_DIR = "private"
WARD_FILE = f"{PRIVATE_DIR}/ward_estimates.json"
PUBLIC_FILES = ("results.json", "manifest.json", "schema.json")
FILES = (WARD_FILE, *PUBLIC_FILES)
DATA_HASH_KEYS = (
    "folds_file_sha256",
    "folds_content_sha256",
    "features_sha256",
    "population_sha256",
)


class ExportError(ValueError):
    """The release files cannot be written from these inputs."""


def release_name() -> str:
    return f"pilot-{config.VERSION}"


def release_dir() -> Path:
    return config.DATA_DIR / "release" / release_name()


# The ward table ----------------------------------------------------------------------------

WARD_ESTIMATES_FRAME = pa.DataFrameSchema(
    {
        "ward_code": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN)),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([BOUNDARY_YEAR])),
        "ward_number": pa.Column(pl.Int16, pa.Check.in_range(1, 999)),
        "municipality_code": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "municipality_name": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "district_code": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "estimate": pa.Column(pl.Int64, pa.Check.ge(0)),
        "interval_low": pa.Column(pl.Int64, pa.Check.ge(0)),
        "interval_high": pa.Column(pl.Int64, pa.Check.ge(0)),
        "statssa_figure": pa.Column(pl.Int64, pa.Check.ge(0)),
        "difference": pa.Column(pl.Int64),
        "difference_pct": pa.Column(pl.Float64, nullable=True),
        "kind": pa.Column(pl.String, pa.Check.isin([KIND])),
        "model_version": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "pilot": pa.Column(pl.Boolean, pa.Check.isin([True])),
    },
    strict=True,
    ordered=True,
    unique=["ward_code"],
    name="pilot_ward_estimates",
)


def round_interval(low: float, estimate: float, high: float) -> tuple[int, int, int]:
    """(low, estimate, high) as whole people. Low rounds down and high up, so a rounded
    interval is never narrower than the one it came from."""
    if not (math.isfinite(low) and math.isfinite(estimate) and math.isfinite(high)):
        raise ExportError("an estimate or interval end is not a finite number")
    if not 0 <= low <= estimate <= high:
        raise ExportError(f"interval {low} to {high} does not hold estimate {estimate}")
    return math.floor(low), math.floor(estimate + 0.5), math.ceil(high)


def ward_estimates(
    intervals: pl.DataFrame,
    population: pl.DataFrame,
    wards: pl.DataFrame,
    municipalities: pl.DataFrame,
    model_version: str,
) -> pl.DataFrame:
    """One row per interval ward. `wards` is read without its geometry column.

    Every ward input must be on 2020 boundaries, and wards are joined on code and boundary year
    together (hard rule 5).
    """
    for name, frame in (("intervals", intervals), ("population", population), ("wards", wards)):
        years = frame["boundary_year"].unique().to_list()
        if years != [BOUNDARY_YEAR]:
            raise ExportError(f"{name} boundary_year is {years}, expected [{BOUNDARY_YEAR}]")
    keys = ["ward_id", "boundary_year"]
    joined = (
        intervals.select(*keys, "predicted", "interval_low", "interval_high")
        .join(population.select(*keys, "population"), on=keys, how="left", validate="1:1")
        .join(
            wards.select(*keys, "ward_no", "muni_code", "district_code"),
            on=keys,
            how="left",
            validate="1:1",
        )
        .join(
            municipalities.select("muni_code", "muni_name"),
            on="muni_code",
            how="left",
            validate="m:1",
        )
        .sort("ward_id")
    )
    for column in ("population", "ward_no", "muni_code", "district_code", "muni_name"):
        if joined[column].null_count():
            raise ExportError(f"{joined[column].null_count()} pilot wards have no {column}")
    rows = []
    for r in joined.iter_rows(named=True):
        low, estimate, high = round_interval(r["interval_low"], r["predicted"], r["interval_high"])
        official = round(r["population"])
        rows.append(
            {
                "ward_code": r["ward_id"],
                "boundary_year": r["boundary_year"],
                "ward_number": r["ward_no"],
                "municipality_code": r["muni_code"],
                "municipality_name": r["muni_name"],
                "district_code": r["district_code"],
                "estimate": estimate,
                "interval_low": low,
                "interval_high": high,
                "statssa_figure": official,
                "difference": estimate - official,
                "difference_pct": (estimate - official) / official if official else None,
                "kind": KIND,
                "model_version": model_version,
                "pilot": True,
            }
        )
    frame = pl.DataFrame(
        rows,
        schema_overrides={
            "ward_number": pl.Int16,
            "boundary_year": pl.Int16,
            "difference_pct": pl.Float64,
        },
    )
    validated: pl.DataFrame = WARD_ESTIMATES_FRAME.validate(frame)
    return validated


# Stored runs -------------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_meta(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ExportError(f"missing {path.name}: run `wardpop train` for it first")
    meta: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return meta


def _method_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"method": r["baseline"], **{k: v for k, v in r.items() if k != "baseline"}}
        for r in results
    ]


def results_tables(predictions_dir: Path, population_path: Path) -> dict[str, Any]:
    """The pilot tables, from the stored meta files, after checking they belong together."""
    baselines = _read_meta(predictions_dir / f"baselines_{SCHEME}.meta.json")
    model = _read_meta(predictions_dir / f"gbm_{SCHEME}.meta.json")
    random = _read_meta(predictions_dir / f"gbm_{RANDOM_SCHEME}.meta.json")
    interval_meta = _read_meta(predictions_dir / f"intervals_{SCHEME}.meta.json")
    for name, meta in (("baselines", baselines), ("model", model), ("intervals", interval_meta)):
        if meta["scheme"] != SCHEME:
            raise ExportError(f"the {name} run is for {meta['scheme']}, not {SCHEME}")
    for key in DATA_HASH_KEYS:
        values = {m.get(key) for m in (model, interval_meta, random, baselines)}
        if len(values) != 1 or None in values:
            raise ExportError(f"the stored runs were made from different data ({key})")
    if _sha256(population_path) != model["population_sha256"]:
        raise ExportError(f"{population_path.name} is not the file the stored runs were made from")
    gbm_path = predictions_dir / f"gbm_{SCHEME}.parquet"
    if interval_meta["estimates_sha256"] != _sha256(gbm_path):
        raise ExportError("the intervals were made from other model predictions than are stored")

    municipal = _municipal_tables(predictions_dir, model, interval_meta)
    model_rows = _method_rows(model["results"])
    random_rows = {r["method"]: r for r in _method_rows(random["results"])}
    comparison = [
        {
            "method": r["method"],
            "random_5fold_median_abs_pct_error": random_rows[r["method"]]["median_abs_pct_error"],
            "pilot_wc_median_abs_pct_error": r["median_abs_pct_error"],
        }
        for r in model_rows
        if r["method"] in random_rows
    ]
    coverage = [
        {
            key: r[key]
            for key in (
                "district_code",
                "fold",
                "wards",
                "calibration_wards",
                "width_log",
                "coverage",
                "below",
                "above",
                "median_width_pct",
            )
        }
        for r in interval_meta["coverage"]
    ]
    return {
        "baselines": _method_rows(baselines["results"]),
        "model": [r for r in model_rows if r["method"] == "LightGBM"],
        "model_beside_baselines": model_rows,
        "random_vs_spatial": comparison,
        "coverage_by_district": coverage,
        "interval_level": interval_meta["level"],
        "coverage_target": interval_meta["coverage_target"],
        **municipal,
    }


# Overall counts for the whole province only (decision W11). No municipality or district
# outcome is published: with 1 to 7 municipalities per district, a district row identifies
# places by subtraction or by a uniform outcome. The per-district and per-municipality tables
# stay in data/processed. Every published value is a number; no code or name field exists.
MUNICIPAL_SUMMARY_KEYS = (
    "municipalities",
    "inside",
    "below",
    "above",
    "coverage",
    "median_width_pct",
    "median_abs_municipal_error",
    "interval_level",
)
MUNICIPAL_COUNT_KEYS = ("municipalities", "inside", "below", "above")


def _municipal_tables(
    predictions_dir: Path, model: Mapping[str, Any], interval_meta: Mapping[str, Any]
) -> dict[str, Any]:
    """The municipal summary (decision M23), after checking it belongs to the same runs."""
    meta = _read_meta(predictions_dir / f"municipal_{SCHEME}.meta.json")
    if meta["scheme"] != SCHEME:
        raise ExportError(f"the municipal run is for {meta['scheme']}, not {SCHEME}")
    for key in DATA_HASH_KEYS:
        if meta.get(key) != model.get(key):
            raise ExportError(f"the stored runs were made from different data ({key})")
    if meta["estimates_sha256"] != interval_meta["estimates_sha256"] or meta[
        "intervals_sha256"
    ] != _sha256(predictions_dir / f"intervals_{SCHEME}.parquet"):
        raise ExportError("the municipal summary was made from other intervals than are stored")
    lightgbm = next(r for r in model["results"] if r["baseline"] == "LightGBM")
    if abs(meta["median_abs_municipal_error"] - lightgbm["median_abs_municipal_error"]) > 1e-9:
        raise ExportError("the municipal summary and the model run disagree on municipal error")
    overall = next((r for r in meta["summary"] if r["district_code"] == "All"), None)
    if overall is None:
        raise ExportError("the municipal run has no overall row")
    summary = {
        **{key: overall[key] for key in ("municipalities", "inside", "below", "above")},
        "coverage": overall["coverage"],
        "median_width_pct": overall["median_width_pct"],
        "median_abs_municipal_error": meta["median_abs_municipal_error"],
        "interval_level": meta["level"],
    }
    return {"municipal_summary": municipal_summary_block(summary)}


def municipal_summary_block(summary: Mapping[str, Any]) -> dict[str, Any]:
    """The published municipal block: exactly the declared keys, every value a number."""
    if set(summary) != set(MUNICIPAL_SUMMARY_KEYS):
        raise ExportError(
            f"the municipal summary must hold exactly {', '.join(MUNICIPAL_SUMMARY_KEYS)}"
        )
    for key in MUNICIPAL_SUMMARY_KEYS:
        value = summary[key]
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
        ):
            raise ExportError(f"municipal_summary.{key} is not a number: {value!r}")
    for key in MUNICIPAL_COUNT_KEYS:
        value = summary[key]
        if not isinstance(value, int) or value < 0:  # 22.0 and -1 are refused
            raise ExportError(
                f"municipal_summary.{key} is not a whole count of 0 or more: {value!r}"
            )
    if summary["inside"] + summary["below"] + summary["above"] != summary["municipalities"]:
        raise ExportError("municipal inside, below and above do not add up")
    return {key: summary[key] for key in MUNICIPAL_SUMMARY_KEYS}


def _header(model_version: str) -> dict[str, Any]:
    return {
        "title": TITLE,
        "estimate_year": ESTIMATE_YEAR,
        "pilot": True,
        "pilot_notice": PILOT_NOTICE,
        "disclaimer": DISCLAIMER,
        "model_version": model_version,
    }


def results_document(tables: Mapping[str, Any], model_version: str) -> dict[str, Any]:
    return {
        **_header(model_version),
        "title": f"{TITLE}: results",
        "notes": [
            "Errors compare model estimates with Stats SA's ward-level estimates. A difference "
            "shows two methods disagree. It does not show which is closer.",
            "Random 5-fold is for reference only: neighbouring wards share folds, so its errors "
            "are lower than for a district the model has not seen.",
            "Intervals cover model error only. Coverage is measured, not guaranteed.",
            "Percentages are fractions: 0.32 means 32%.",
        ],
        **tables,
    }


# The schema --------------------------------------------------------------------------------


def _int(description: str, minimum: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "integer", "description": description}
    if minimum is not None:
        out["minimum"] = minimum
    return out


def _num(description: str, nullable: bool = False) -> dict[str, Any]:
    return {"type": ["number", "null"] if nullable else "number", "description": description}


def _nullable_int(description: str) -> dict[str, Any]:
    return {"type": ["integer", "null"], "description": description}


def _str(description: str, **extra: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **extra}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


def _header_schema() -> dict[str, Any]:
    return {
        "title": _str("Names the product and says 2022.", pattern="(?s).*2022.*"),
        "estimate_year": {"const": ESTIMATE_YEAR, "description": "Year the figures describe."},
        "pilot": {"const": True, "description": "Always true in this release."},
        "pilot_notice": _str("The sentence that stands beside these figures.", const=PILOT_NOTICE),
        "disclaimer": _str("Not an official statistic.", const=DISCLAIMER),
        "model_version": _str("Release name, for example pilot-0.1.0.", minLength=1),
    }


def build_schema() -> dict[str, Any]:
    ward = _object(
        {
            "ward_code": _str(
                "2020 ward code, 8 digits, a string.", pattern=schemas.WARD_ID_PATTERN
            ),
            "boundary_year": {
                "const": BOUNDARY_YEAR,
                "description": "Ward boundary vintage. Codes are never joined across vintages.",
            },
            "ward_number": _int("Ward number inside its municipality.", 1),
            "municipality_code": _str("Municipality code, for example CPT.", minLength=1),
            "municipality_name": _str("Municipality name.", minLength=1),
            "district_code": _str("District municipality code.", minLength=1),
            "estimate": _int(
                "Model estimate of the 2022 population, whole people, out-of-fold.", 0
            ),
            "interval_low": _int("Low end of the 90% interval for estimate, rounded down.", 0),
            "interval_high": _int("High end of the 90% interval for estimate, rounded up.", 0),
            "statssa_figure": _int(
                "Stats SA's ward-level 2022 estimate, to whole people. Not a model output.", 0
            ),
            "difference": _int(
                "estimate minus statssa_figure. Two methods differing, not an error."
            ),
            "difference_pct": _num("difference divided by statssa_figure, a fraction.", True),
            "kind": _str("What `estimate` is.", const=KIND),
            "model_version": _str("Release name, for example pilot-0.1.0.", minLength=1),
            "pilot": {"const": True, "description": "Always true in this release."},
        }
    )
    ward_file = _object(
        {
            **_header_schema(),
            "statssa_source": _str("Source and product name of statssa_figure.", minLength=1),
            "wards": {**_array(ward), "minItems": 1},
        }
    )
    metrics = {
        "wards": _num("Wards scored."),
        "median_abs_pct_error": _num("Median absolute percentage error, as a fraction."),
        "rmse_log_density": _num("Root mean squared error of log density."),
        "mean_signed_log_error": _num("Mean of ln(predicted) - ln(Stats SA figure)."),
        "within_10pct": _num("Share of wards within 10% of the Stats SA figure."),
        "within_25pct": _num("Share of wards within 25%."),
        "within_50pct": _num("Share of wards within 50%."),
        "municipalities": _num("Municipalities scored."),
        "median_abs_municipal_error": _num("Median absolute municipal percentage error, fraction."),
    }
    method_row = _object({"method": _str("Method name.", minLength=1), **metrics})
    results_file = _object(
        {
            **_header_schema(),
            "notes": _array(_str("A sentence to read with the tables.")),
            "baselines": _array(method_row),
            "model": _array(method_row),
            "model_beside_baselines": _array(method_row),
            "random_vs_spatial": _array(
                _object(
                    {
                        "method": _str("Method name.", minLength=1),
                        "random_5fold_median_abs_pct_error": _num("Random folds, reference only."),
                        "pilot_wc_median_abs_pct_error": _num("Leave one district out."),
                    }
                )
            ),
            "coverage_by_district": _array(
                _object(
                    {
                        "district_code": _str(
                            "District, or All for every pilot ward.", minLength=1
                        ),
                        "fold": _nullable_int("Fold number, empty for All."),
                        "wards": _int("Wards in the district.", 1),
                        "calibration_wards": _nullable_int("Wards that set this district's width."),
                        "width_log": _num("Log-scale half-width of the interval.", True),
                        "coverage": _num("Share of wards whose Stats SA figure is inside."),
                        "below": _int("Wards whose Stats SA figure is under the interval.", 0),
                        "above": _int("Wards whose Stats SA figure is over the interval.", 0),
                        "median_width_pct": _num("Median (high - low) / estimate, a fraction."),
                    }
                )
            ),
            "interval_level": _num("Nominal level of the intervals."),
            "coverage_target": _array({"type": "number"}),
            "municipal_summary": _object(
                {
                    "municipalities": _int(
                        "Municipalities with a municipal interval, the whole province. No "
                        "municipality or district is listed (decision W11).",
                        1,
                    ),
                    "inside": _int("Municipalities whose Stats SA total is inside.", 0),
                    "below": _int("Municipalities whose Stats SA total is under it.", 0),
                    "above": _int("Municipalities whose Stats SA total is over it.", 0),
                    "coverage": _num("inside / municipalities. Measured, no target (M23)."),
                    "median_width_pct": _num("Median (high - low) / estimate, a fraction."),
                    "median_abs_municipal_error": _num(
                        "Median absolute municipal percentage error, a fraction."
                    ),
                    "interval_level": _num("Nominal level of the municipal intervals."),
                }
            ),
        }
    )
    hashes: dict[str, Any] = {
        "type": "object",
        "additionalProperties": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "minProperties": 1,
    }
    manifest_file = _object(
        {
            "title": _str("Names the product and says 2022.", pattern="(?s).*2022.*"),
            "model_version": _str("Release name.", minLength=1),
            "written": _str("Date written, YYYY-MM-DD.", pattern=r"^\d{4}-\d{2}-\d{2}$"),
            "files": {**hashes, "description": "SHA-256 of each other public file."},
            "private_files": {
                **hashes,
                "description": "SHA-256 of files that stay behind the preview login (O2).",
            },
            "inputs": {**hashes, "description": "SHA-256 of each stored input read."},
        }
    )
    return {
        "title": f"{TITLE}: file schemas",
        "description": (
            "One JSON Schema per file, using the keywords type, properties, required, "
            "additionalProperties, items, const, enum, pattern, minLength, minimum and "
            "minProperties and minItems. All figures describe 2022. No geometry. Cross-field "
            "rules (low <= estimate <= high, unique ward codes, difference = estimate - "
            "statssa_figure) are enforced by pandera before writing, not by check_release."
        ),
        "estimate_year": ESTIMATE_YEAR,
        "files": {
            WARD_FILE: ward_file,
            "results.json": results_file,
            "manifest.json": manifest_file,
        },
    }


# A small validator --------------------------------------------------------------------------
# jsonschema is not a dependency of this project, and the files use few keywords, so a short
# checker of those keywords is written here instead of adding a package.


def _type_ok(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    raise ExportError(f"unknown schema type {name!r}")


def schema_errors(value: Any, schema: Mapping[str, Any], path: str = "$") -> list[str]:
    """Why `value` does not fit `schema`, one line per fault. Empty when it fits."""
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        return [f"{path}: expected {schema['const']!r}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} is not one of {schema['enum']}"]
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, t) for t in types):
            return [f"{path}: expected {'/'.join(types)}, got {type(value).__name__}"]
    errors: list[str] = []
    if isinstance(value, int | float) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            errors.append(f"{path}: not a finite number")
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value} is below {schema['minimum']}")
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, list) and "minItems" in schema and len(value) < schema["minItems"]:
        errors.append(f"{path}: fewer than {schema['minItems']} items")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors.extend(schema_errors(item, schema["items"], f"{path}[{i}]"))
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{path}: missing {name}")
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errors.append(f"{path}: fewer than {schema['minProperties']} entries")
        extra = schema.get("additionalProperties", True)
        for name, item in value.items():
            if name in properties:
                errors.extend(schema_errors(item, properties[name], f"{path}.{name}"))
            elif extra is False:
                errors.append(f"{path}: unexpected field {name}")
            elif isinstance(extra, dict):
                errors.extend(schema_errors(item, extra, f"{path}.{name}"))
    return errors


def check_release(directory: Path) -> list[str]:
    """Validate the three data files in `directory` against its own `schema.json`."""
    schema = json.loads((directory / "schema.json").read_text(encoding="utf-8"))
    errors: list[str] = []
    for name, file_schema in schema["files"].items():
        document = json.loads((directory / name).read_text(encoding="utf-8"))
        errors.extend(f"{name} {e}" for e in schema_errors(document, file_schema))
    return errors


# Writing -----------------------------------------------------------------------------------


def _dump(document: Mapping[str, Any]) -> str:
    try:
        return json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    except ValueError as err:
        raise ExportError(f"a value cannot be written as JSON: {err}") from err


def write_pilot(
    out_dir: Path | None = None,
    processed_dir: Path | None = None,
    interim_dir: Path | None = None,
    today: datetime.date | None = None,
    with_private_map: bool = False,
) -> Path:
    """Build the four files, check them against the schema, then write them.

    With `with_private_map`, also write the simplified ward outlines under `private/`. Without
    it, no geometry is read and no map file is written.
    """
    out = release_dir() if out_dir is None else out_dir
    processed = config.PROCESSED_DIR if processed_dir is None else processed_dir
    interim = config.INTERIM_DIR if interim_dir is None else interim_dir
    predictions = processed / "predictions"
    version = release_name()

    model_path = predictions / f"gbm_{SCHEME}.parquet"
    intervals_path = predictions / f"intervals_{SCHEME}.parquet"
    population_path = interim / POPULATION_FILE
    wards_path = interim / "wards_2020.parquet"
    municipal_path = interim / "municipal_population_2022.parquet"
    for path in (model_path, intervals_path, population_path, wards_path, municipal_path):
        if not path.is_file():
            raise ExportError(f"missing {path.name}: run the stage that writes it first")

    tables = results_tables(predictions, population_path)
    intervals: pl.DataFrame = schemas.MODEL_INTERVALS.validate(pl.read_parquet(intervals_path))
    stored = pl.read_parquet(model_path).select("ward_id", "predicted").sort("ward_id")
    same = intervals.select("ward_id", "predicted").sort("ward_id")
    if not stored["ward_id"].equals(same["ward_id"]) or (
        stored["predicted"].to_list() != same["predicted"].to_list()
    ):
        raise ExportError("the intervals and the model predictions hold different estimates")

    # Geometry never leaves the file: only these four attribute columns are read.
    wards = pl.read_parquet(
        wards_path, columns=["ward_id", "boundary_year", "ward_no", "muni_code", "district_code"]
    )
    table = ward_estimates(
        intervals,
        pl.read_parquet(population_path, columns=["ward_id", "boundary_year", "population"]),
        wards,
        pl.read_parquet(municipal_path, columns=["muni_code", "muni_name"]),
        version,
    )
    contents = {
        WARD_FILE: _dump(
            {**_header(version), "statssa_source": STATSSA_SOURCE, "wards": table.to_dicts()}
        ),
        "results.json": _dump(results_document(tables, version)),
        "schema.json": _dump(build_schema()),
    }
    inputs = {
        p.name: _sha256(p)
        for p in sorted(
            [
                model_path,
                model_path.with_suffix(".meta.json"),
                intervals_path,
                intervals_path.with_suffix(".meta.json"),
                predictions / f"baselines_{SCHEME}.meta.json",
                predictions / f"gbm_{RANDOM_SCHEME}.meta.json",
                predictions / f"municipal_{SCHEME}.meta.json",
                population_path,
                wards_path,
                municipal_path,
            ]
        )
    }
    manifest = {
        "title": f"{TITLE}: manifest",
        "model_version": version,
        "written": (today or datetime.date.today()).isoformat(),
        "files": {
            name: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for name, text in sorted(contents.items())
            if name != WARD_FILE
        },
        "private_files": {
            WARD_FILE: hashlib.sha256(contents[WARD_FILE].encode("utf-8")).hexdigest()
        },
        "inputs": inputs,
    }
    contents["manifest.json"] = _dump(manifest)

    # Checked in memory first, so a bad file is never left on disk.
    schema = build_schema()["files"]
    errors = [
        f"{name} {e}"
        for name, file_schema in schema.items()
        for e in schema_errors(json.loads(contents[name]), file_schema)
    ]
    if errors:
        raise ExportError("the files break their schema:\n" + "\n".join(errors[:10]))
    (out / PRIVATE_DIR).mkdir(parents=True, exist_ok=True)
    for name in FILES:
        (out / name).write_bytes(contents[name].encode("utf-8"))
    # Checked again as written, against the schema.json just written, so what is on disk is
    # what was checked.
    written = check_release(out)
    if written:
        raise ExportError("the written files break schema.json:\n" + "\n".join(written[:10]))
    if not with_private_map:
        # Map files left by an earlier flagged run must not sit beside a plain release.
        (out / PRIVATE_DIR / "wards_wc_simplified.geojson").unlink(missing_ok=True)
        (out / PRIVATE_DIR / "ward_residuals.json").unlink(missing_ok=True)
    if with_private_map:
        from wardpop.ingest.private_map import (
            ERRORS_DIRNAME,
            RESIDUAL_SCHEME,
            PrivateMapError,
            write_private_map,
            write_private_residuals,
        )

        try:
            write_private_map(wards_path, table["ward_code"].to_list(), out)
            # The residual layer is optional: it needs `wardpop evaluate` to have run.
            errors_dir = processed / ERRORS_DIRNAME
            if (errors_dir / f"residuals_{RESIDUAL_SCHEME}.parquet").is_file():
                write_private_residuals(errors_dir, table["ward_code"].to_list(), out)
            else:
                (out / PRIVATE_DIR / "ward_residuals.json").unlink(missing_ok=True)
        except PrivateMapError as err:
            raise ExportError(str(err)) from err
    return out
