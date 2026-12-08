"""Baselines B0, B0b, B1 and B2 (method.md section 5, decisions M6, M7, F15).

Every number a baseline learns (a density, a median, a ratio, a regression line) is fitted on
the training folds only. `fit` sees training rows with their population; `predict` sees the
held-out rows without a population column and refuses one. B3 (gridded products) needs no
fitting and comes with T1.5.

- B0: training mean density (total people over total area) times ward area.
- B0b: the training median ward population, for every ward.
- B1: building count times people per building (total people over total buildings). The
  per-settlement-type variant waits for the settlement types (T3.5).
- B2: least squares of log population on log(volume + 1 m³), once per volume column. The + 1
  keeps a ward with no volume defined and is negligible at ward volumes (10⁵ m³ and up in the
  Western Cape). The prediction is exp of the fitted log, a median like the model's (M1).
"""

import datetime
import hashlib
import json
import math
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from wardpop import config, schemas
from wardpop.validation.metrics import median_abs_municipal_error, summary

BASELINES = ("B0", "B0b", "B1", "B2_volume", "B2_volume_built")
B2_COLUMN = {"B2_volume": "building_volume_m3", "B2_volume_built": "building_volume_built_m3"}
INPUT_COLUMNS = (
    "ward_area_km2",
    "building_count",
    "building_volume_m3",
    "building_volume_built_m3",
)
TARGET = "population"
POPULATION_FILE = "ward_population_2022.parquet"

Params = Mapping[str, float]


class BaselineError(ValueError):
    """A baseline cannot be fitted or applied to these rows."""


def fit(name: str, train: pl.DataFrame) -> Params:
    """Learn one baseline's numbers from training rows (inputs and population)."""
    if train.height == 0:
        raise BaselineError("no training rows")
    pop: list[float] = train[TARGET].to_list()
    if name == "B0":
        return {"density_per_km2": math.fsum(pop) / math.fsum(train["ward_area_km2"].to_list())}
    if name == "B0b":
        return {"population": float(statistics.median(pop))}
    if name == "B1":
        return {
            "people_per_building": math.fsum(pop) / math.fsum(train["building_count"].to_list())
        }
    if name in B2_COLUMN:
        x = [math.log(v + 1.0) for v in train[B2_COLUMN[name]].to_list()]
        y = [math.log(v) for v in pop]
        mx, my = sum(x) / len(x), sum(y) / len(y)
        sxx = sum((a - mx) ** 2 for a in x)
        if sxx == 0:
            raise BaselineError(f"{name}: every training ward has the same volume")
        slope = sum((a - mx) * (b - my) for a, b in zip(x, y, strict=True)) / sxx
        return {"intercept": my - slope * mx, "slope": slope}
    raise BaselineError(f"unknown baseline {name!r}")


def predict(name: str, params: Params, rows: pl.DataFrame) -> list[float]:
    """Apply fitted numbers to held-out rows. Rows must not carry the population."""
    if TARGET in rows.columns:
        raise BaselineError("held-out rows must not carry the population column")
    if name == "B0":
        return [params["density_per_km2"] * a for a in rows["ward_area_km2"].to_list()]
    if name == "B0b":
        return [params["population"]] * rows.height
    if name == "B1":
        return [params["people_per_building"] * c for c in rows["building_count"].to_list()]
    if name in B2_COLUMN:
        return [
            math.exp(params["intercept"] + params["slope"] * math.log(v + 1.0))
            for v in rows[B2_COLUMN[name]].to_list()
        ]
    raise BaselineError(f"unknown baseline {name!r}")


def out_of_fold(
    table: pl.DataFrame, scheme: str, names: tuple[str, ...] = BASELINES
) -> pl.DataFrame:
    """Out-of-fold predictions: for each fold, fit on the other folds, predict this one.

    `table` has `ward_id`, the scheme's fold column, the population and the input columns.
    Rows with no fold in the scheme take no part. Returns one row per ward and baseline.
    """
    rows = table.drop_nulls(scheme)
    folds = sorted(rows[scheme].unique().to_list())
    if len(folds) < 2:
        raise BaselineError(f"{scheme}: need at least two folds, found {len(folds)}")
    parts = []
    for fold in folds:
        train = rows.filter(pl.col(scheme) != fold).select(TARGET, *INPUT_COLUMNS)
        held_out = rows.filter(pl.col(scheme) == fold)
        features = held_out.select(INPUT_COLUMNS)
        for name in names:
            parts.append(
                pl.DataFrame(
                    {
                        "ward_id": held_out["ward_id"],
                        "fold": held_out[scheme].cast(pl.Int8),
                        "baseline": [name] * held_out.height,
                        "predicted": predict(name, fit(name, train), features),
                    }
                )
            )
    return pl.concat(parts).sort("baseline", "ward_id")


# Running on the stored files ---------------------------------------------------------------

SCHEME_LABELS = {
    "pilot_wc": "Pilot scheme: leave one Western Cape district out (6 folds)",
    "random_5fold": "Random 5-fold, Western Cape wards only, reference only",
    "district_5fold": "District-grouped 5-fold",
    "province_lopo": "Leave one province out",
}
NATIONAL_SCHEME_LABELS: Mapping[str, str] = {
    "district_5fold": "National baselines, district-grouped 5-fold",
    "province_lopo": "National baselines, leave one province out",
    "random_5fold": "National baselines, random 5-fold (reference only)",
}
# The schemes the Western Cape pilot ran on. `random_5fold` is also a national scheme.
PILOT_SCHEMES = ("pilot_wc", "random_5fold")
NATIONAL_FEATURES = "ZA"  # `province` in features.meta.json for the national table (T2.1c)
NATIONAL_STEM = "baselines_national"
NO_B3_NOTE = "B3, the comparison products, is not in this table."
RESULT_COLUMNS = (
    "baseline",
    "wards",
    "median_abs_pct_error",
    "rmse_log_density",
    "mean_signed_log_error",
    "within_10pct",
    "within_25pct",
    "within_50pct",
    "municipalities",
    "median_abs_municipal_error",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def predictions_path(scheme: str, *, national: bool) -> Path:
    """Where a scheme's baseline predictions are stored. National runs have files of their own
    (`baselines_national_<scheme>`, beside the model's `gbm_national_<scheme>`), so a national
    run never writes a pilot file (R2 open questions 2 and 5)."""
    stem = f"{NATIONAL_STEM}_{scheme}" if national else f"baselines_{scheme}"
    return config.PROCESSED_DIR / "predictions" / f"{stem}.parquet"


@dataclass(frozen=True)
class RunScope:
    """Whether a baselines run is the pilot or national, and where it writes."""

    scheme: str
    national: bool

    @property
    def path(self) -> Path:
        return predictions_path(self.scheme, national=self.national)

    @property
    def results_key(self) -> str:
        """The marker key of the run's section in docs/results.md."""
        prefix = "national_baselines" if self.national else "baselines"
        return f"{prefix}:{self.scheme}"

    @property
    def label(self) -> str:
        labels = NATIONAL_SCHEME_LABELS if self.national else SCHEME_LABELS
        return labels.get(self.scheme, self.scheme)


def features_province() -> str | None:
    """The `province` the stored features table was built for (`ZA` is the national table)."""
    meta = (config.PROCESSED_DIR / "features.parquet").with_suffix(".meta.json")
    if not meta.is_file():
        return None
    stored = json.loads(meta.read_text(encoding="utf-8")).get("province")
    return stored if isinstance(stored, str) else None


def run_scope(table: pl.DataFrame, scheme: str) -> RunScope:
    """Pilot or national, decided from the wards the run loaded (`load_table`).

    A run is the pilot only if every ward it scores is in the Western Cape (the first digit
    of a 2020 ward code is its province). One ward from another province makes it national.
    The scheme name cannot decide this alone: `random_5fold` scores the Western Cape on the
    pilot features table and every ward on the national one. A national scheme on the
    Western Cape table is refused, and so is a pilot run on a features table whose meta says
    it is the national one (province ZA).
    """
    from wardpop.validation.folds import PILOT_PROVINCE_CODE

    provinces = table["ward_id"].str.slice(0, 1)
    if table.height and bool((provinces == PILOT_PROVINCE_CODE).all()):
        if scheme not in PILOT_SCHEMES:
            raise BaselineError(
                f"{scheme} is a national scheme, but the features table holds Western Cape "
                "wards only: build the national table first (`uv run wardpop features`)"
            )
        if features_province() == NATIONAL_FEATURES:
            raise BaselineError(
                f"{scheme} is a pilot scheme, but the features table is the national one "
                "(province ZA): a pilot run would rewrite the pilot table from a different "
                "features file. Pilot runs need the Western Cape table "
                "(`uv run wardpop features --province WC`)"
            )
        return RunScope(scheme, national=False)
    if scheme not in config.NATIONAL_SCHEMES:
        raise BaselineError(
            f"{scheme} holds wards outside the Western Cape, which only a national scheme "
            f"({', '.join(config.NATIONAL_SCHEMES)}) may score"
        )
    return RunScope(scheme, national=True)


def code_sha256() -> str:
    """Hash of this file, so stored baseline rows can be matched to the code that made them."""
    return _sha256(Path(__file__))


def load_table(scheme: str, columns: tuple[str, ...] = INPUT_COLUMNS) -> pl.DataFrame:
    """Features, population, the scheme's folds and the municipality, one row per ward.

    Only wards with a feature row and a fold in the scheme are kept. The municipality is for
    the municipal metric only and never reaches `fit`.
    """
    from wardpop.validation.folds import SCHEME_COLUMNS, read_folds
    from wardpop.wards import ward_table_path

    if scheme not in SCHEME_COLUMNS:
        raise BaselineError(f"unknown scheme {scheme!r}; one of {', '.join(SCHEME_COLUMNS)}")
    for path in (config.PROCESSED_DIR / "features.parquet", config.INTERIM_DIR / POPULATION_FILE):
        if not path.is_file():
            raise BaselineError(f"missing {path.name}: run the features and ingest stages first")
    keys = ["ward_id", "boundary_year"]
    features = pl.read_parquet(config.PROCESSED_DIR / "features.parquet").select(*keys, *columns)
    population = pl.read_parquet(config.INTERIM_DIR / POPULATION_FILE).select(*keys, TARGET)
    folds = read_folds().select(*keys, scheme)
    wards = pl.read_parquet(ward_table_path(2020), columns=["ward_id", "muni_code"])
    table = (
        features.join(population, on=keys, how="left", validate="1:1")
        .join(folds, on=keys, how="left", validate="1:1")
        .join(wards, on="ward_id", how="left", validate="1:1")
    )
    for column in (TARGET, "muni_code"):
        if table[column].null_count():
            raise BaselineError(f"{table[column].null_count()} feature wards have no {column}")
    kept = table.drop_nulls(scheme)
    if kept.height == 0:
        raise BaselineError(f"no feature ward has a fold in {scheme}")
    return kept


def score(
    table: pl.DataFrame, predictions: pl.DataFrame, names: tuple[str, ...] = BASELINES
) -> pl.DataFrame:
    """One row of metrics per method in `names` (column `baseline`), out-of-fold only."""
    joined = predictions.join(
        table.select("ward_id", "muni_code", pl.col(TARGET).alias("actual")),
        on="ward_id",
        how="left",
        validate="m:1",
    )
    rows = []
    for name in names:
        part = joined.filter(pl.col("baseline") == name)
        if part.height == 0:
            continue
        metrics = summary(part["actual"].to_list(), part["predicted"].to_list())
        rows.append(
            {
                "baseline": name,
                **metrics,
                "municipalities": float(part["muni_code"].n_unique()),
                "median_abs_municipal_error": median_abs_municipal_error(part),
            }
        )
    return pl.DataFrame(rows).select(RESULT_COLUMNS)


def results_markdown(results: pl.DataFrame, label: str = "Baseline") -> str:
    """The results as a Markdown table."""
    lines = [
        f"| {label} | Wards | Median abs. % error | RMSE log density | Mean signed log error "
        "| Within 10% | Within 25% | Within 50% | Municipalities | Median abs. municipal % error |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results.iter_rows(named=True):
        lines.append(
            f"| {r['baseline']} | {r['wards']:.0f} | {100 * r['median_abs_pct_error']:.1f}% "
            f"| {r['rmse_log_density']:.3f} | {r['mean_signed_log_error']:+.3f} "
            f"| {100 * r['within_10pct']:.1f}% | {100 * r['within_25pct']:.1f}% "
            f"| {100 * r['within_50pct']:.1f}% | {r['municipalities']:.0f} "
            f"| {100 * r['median_abs_municipal_error']:.1f}% |"
        )
    return "\n".join(lines)


def replace_section(document: str, key: str, body: str) -> str:
    """Replace the text between `<!-- key:start -->` and `<!-- key:end -->`."""
    start, end = f"<!-- {key}:start -->", f"<!-- {key}:end -->"
    if start not in document or end not in document:
        raise BaselineError(f"results document lacks the markers for {key}")
    head, rest = document.split(start, 1)
    _, tail = rest.split(end, 1)
    return f"{head}{start}\n{body}\n{end}{tail}"


def run_baselines(scheme: str) -> tuple[pl.DataFrame, pl.DataFrame, RunScope]:
    """Out-of-fold baseline predictions for one scheme, written with a meta file.

    The returned scope says whether this was the pilot or a national run, and so which file
    and which section of docs/results.md it belongs to (`run_scope`).
    """
    from wardpop.validation.folds import fold_hashes, folds_path

    table = load_table(scheme)
    scope = run_scope(table, scheme)
    predictions = out_of_fold(table, scheme).with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"), pl.lit(scheme).alias("scheme")
    )
    validated: pl.DataFrame = schemas.BASELINE_PREDICTIONS.validate(
        predictions.select("ward_id", "boundary_year", "scheme", "fold", "baseline", "predicted")
    )
    results = score(table, validated)
    path = scope.path
    path.parent.mkdir(parents=True, exist_ok=True)
    validated.write_parquet(path)
    hashes = fold_hashes(folds_path())
    meta = {
        "written": datetime.date.today().isoformat(),
        "scheme": scheme,
        "run": "national" if scope.national else "pilot",
        "wards": table.height,
        "folds_file_sha256": hashes.file_sha256,
        "folds_content_sha256": hashes.content_sha256,
        "features_sha256": _sha256(config.PROCESSED_DIR / "features.parquet"),
        "population_sha256": _sha256(config.INTERIM_DIR / POPULATION_FILE),
        "baselines_code_sha256": code_sha256(),
        "results": results.to_dicts(),
    }
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return validated, results, scope
