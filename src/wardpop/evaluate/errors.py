"""Error analysis of the national model: metrics per settlement type and per province, and
Moran's I on the log errors (task T3.5, decision M25).

Everything here reads stored files and fits nothing. The predictions are the out-of-fold
national predictions on the district-grouped folds (T3.2); the settlement types come from
`evaluate.typology`. Each input is refused if it was made from other data.

The log error of a ward is ln(predicted) - ln(actual), the convention of
`validation.metrics`: above 0 the model estimate is higher than Stats SA's figure.

Moran's I asks whether neighbouring wards have similar log errors. Definition (M25):

- Neighbours: two 2020 wards whose polygons lie within `NEIGHBOUR_TOLERANCE_M` (10 m) of each
  other, measured in the equal-area projection. Touching at one point is enough (queen
  contiguity); the 10 m allows for slivers between polygons that should share a border.
- Weights: row-standardised, so each of a ward's k neighbours has weight 1/k.
- Wards with no neighbour are left out and counted.
- I = (n / S0) x sum over pairs of w_ij z_i z_j / sum of z_i², with z the log error minus its
  mean over the n wards, S0 the sum of all weights (equal to n here).
- Under no clustering, I is about -1/(n - 1). The p-value comes from 999 permutations of the
  log errors across the same wards, in SHA-256 order from seed 2022 (no library random
  generator): p = (1 + the number of permuted I at least the observed I) / 1000, one-sided.

The neighbour list is built in memory from the stored ward polygons and never written. The
per-ward log errors are written to `data/processed/errors/` only, for a private residual map
on localhost: nothing here draws or writes ward geometry (decision L2), and the per-ward table
is never published (O2). The public text in `docs/results.md` has group rows only, and a
settlement type with fewer than `MIN_PUBLIC_WARDS` wards is pooled so no small group can be
singled out (M23 lesson).
"""

import datetime
import hashlib
import json
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
import polars as pl

from wardpop import config, schemas
from wardpop.evaluate import typology
from wardpop.validation.metrics import (
    WITHIN_LEVELS,
    log_errors,
    median_abs_municipal_error,
    summary_by,
)

ERROR_SCHEMES: tuple[str, ...] = ("district_5fold",)
MIN_PUBLIC_WARDS = 30  # one ward moves a share by at most 3.3 points (M25)
NEIGHBOUR_TOLERANCE_M = 10.0
MORAN_PERMUTATIONS = 999
MORAN_SEED = 2022
CLUSTER_P = 0.05  # the mark for calling the errors clustered, fixed before the run (M25)
POOLED = "pooled"
POOLED_LABEL = f"Types with fewer than {MIN_PUBLIC_WARDS} wards each, pooled"
METRIC_COLUMNS: tuple[str, ...] = (
    "wards",
    "median_abs_pct_error",
    "rmse_log_density",
    "mean_signed_log_error",
    *(f"within_{round(level * 100)}pct" for level in WITHIN_LEVELS),
)
OUTPUT_DIR = "errors"

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]


class ErrorsError(ValueError):
    """The error analysis cannot run on these inputs."""


# Neighbours and weights -------------------------------------------------------------------


def neighbour_pairs(
    ward_ids: Sequence[str], geoms: Sequence[object], tolerance_m: float = NEIGHBOUR_TOLERANCE_M
) -> pl.DataFrame:
    """Every ordered pair (`ward_id`, `neighbour_id`) of distinct wards within `tolerance_m`.

    `geoms` are shapely geometries in a metric projection, in the order of `ward_ids`.
    """
    import shapely
    from shapely import STRtree

    if len(ward_ids) != len(geoms) or len(set(ward_ids)) != len(ward_ids):
        raise ErrorsError("one distinct ward ID per geometry is needed")
    array = np.asarray(geoms, dtype=object)
    if not all(isinstance(g, shapely.Geometry) for g in array):
        raise ErrorsError("every ward needs a geometry")
    left, right = STRtree(array).query(array, predicate="dwithin", distance=tolerance_m)
    keep = left != right
    ids = np.asarray(ward_ids, dtype=object)
    pairs = pl.DataFrame(
        {"ward_id": ids[left[keep]].tolist(), "neighbour_id": ids[right[keep]].tolist()},
        schema={"ward_id": pl.String, "neighbour_id": pl.String},
    )
    return pairs.unique().sort("ward_id", "neighbour_id")


def neighbour_pairs_lonlat(
    ward_ids: Sequence[str], wkb: Sequence[bytes], tolerance_m: float = NEIGHBOUR_TOLERANCE_M
) -> pl.DataFrame:
    """`neighbour_pairs` for stored WKB in longitude and latitude, measured in metres in the
    equal-area projection of `config.EQUAL_AREA_CRS`."""
    import shapely
    from pyproj import Transformer

    to_metres = Transformer.from_crs(config.STORED_CRS, config.EQUAL_AREA_CRS, always_xy=True)

    def project(xy: Floats) -> Floats:
        x, y = to_metres.transform(xy[:, 0], xy[:, 1])
        return np.column_stack([x, y])

    geoms = shapely.transform(shapely.from_wkb(np.asarray(wkb, dtype=object)), project)
    return neighbour_pairs(ward_ids, list(geoms), tolerance_m)


@dataclass(frozen=True)
class Weights:
    """Row-standardised weights as an edge list over `ward_ids` (wards with a neighbour)."""

    ward_ids: tuple[str, ...]
    rows: Ints
    cols: Ints
    values: Floats
    islands: tuple[str, ...]

    @property
    def s0(self) -> float:
        return float(self.values.sum())


def row_standardised(pairs: pl.DataFrame, ward_ids: Sequence[str]) -> Weights:
    """Weight 1/k for each of a ward's k neighbours. Wards with none are islands."""
    wanted = set(ward_ids)
    outside = set(pairs["ward_id"].to_list()) | set(pairs["neighbour_id"].to_list())
    if outside - wanted:
        raise ErrorsError(f"{len(outside - wanted)} neighbours are not among the wards")
    one_way = pairs.join(
        pairs.select(pl.col("neighbour_id").alias("ward_id"), pl.col("ward_id").alias("other")),
        left_on=["ward_id", "neighbour_id"],
        right_on=["ward_id", "other"],
        how="anti",
    )
    if one_way.height:
        raise ErrorsError("the neighbour list must be symmetric")
    linked = sorted(set(pairs["ward_id"].to_list()))
    index = {w: i for i, w in enumerate(linked)}
    counts = pairs.group_by("ward_id").len()
    k = dict(zip(counts["ward_id"].to_list(), counts["len"].to_list(), strict=True))
    ordered = pairs.sort("ward_id", "neighbour_id")
    rows = np.array([index[w] for w in ordered["ward_id"].to_list()], dtype=np.int64)
    cols = np.array([index[w] for w in ordered["neighbour_id"].to_list()], dtype=np.int64)
    values = np.array([1.0 / k[w] for w in ordered["ward_id"].to_list()], dtype=np.float64)
    islands = tuple(sorted(wanted - set(linked)))
    return Weights(tuple(linked), rows, cols, values, islands)


# Moran's I --------------------------------------------------------------------------------


def morans_i(values: Floats, weights: Weights) -> float:
    """Moran's I of `values`, given in the order of `weights.ward_ids`."""
    n = len(weights.ward_ids)
    if values.shape != (n,):
        raise ErrorsError(f"{values.shape[0]} values for {n} wards")
    if n < 2:
        raise ErrorsError("Moran's I needs at least two wards with a neighbour")
    z = values - values.mean()
    spread = float(np.dot(z, z))
    if spread == 0:
        raise ErrorsError("every value is the same, so Moran's I is not defined")
    cross = float(np.sum(weights.values * z[weights.rows] * z[weights.cols]))
    return (n / weights.s0) * cross / spread


def permutation_orders(ward_ids: Sequence[str], permutations: int, seed: int) -> Iterator[Ints]:
    """For permutation p, the order of the wards by SHA-256 of "<seed>:<p>:<ward_id>"."""
    for p in range(permutations):
        keys = [hashlib.sha256(f"{seed}:{p}:{w}".encode()).digest() for w in ward_ids]
        yield np.array(sorted(range(len(keys)), key=keys.__getitem__), dtype=np.int64)


def permutation_p(observed: float, permuted: Sequence[float]) -> float:
    """One-sided pseudo p-value: (1 + permuted values at least the observed) / (count + 1)."""
    return (1 + sum(v >= observed for v in permuted)) / (len(permuted) + 1)


@dataclass(frozen=True)
class MoranResult:
    morans_i: float
    expected_i: float
    p_value: float
    permuted_mean: float
    permuted_sd: float
    wards: int
    islands: int
    neighbour_pairs: int
    mean_neighbours: float
    permutations: int
    seed: int
    tolerance_m: float
    weights: str = "row-standardised"

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def moran_test(
    errors: Mapping[str, float],
    pairs: pl.DataFrame,
    permutations: int = MORAN_PERMUTATIONS,
    seed: int = MORAN_SEED,
    tolerance_m: float = NEIGHBOUR_TOLERANCE_M,
) -> MoranResult:
    """Moran's I of the log errors with its permutation p-value."""
    weights = row_standardised(pairs, list(errors))
    values = np.array([errors[w] for w in weights.ward_ids], dtype=np.float64)
    observed = morans_i(values, weights)
    permuted = [
        morans_i(values[o], weights)
        for o in permutation_orders(weights.ward_ids, permutations, seed)
    ]
    n = len(weights.ward_ids)
    return MoranResult(
        morans_i=observed,
        expected_i=-1.0 / (n - 1),
        p_value=permutation_p(observed, permuted),
        permuted_mean=float(np.mean(permuted)),
        permuted_sd=float(np.std(permuted)),
        wards=n,
        islands=len(weights.islands),
        neighbour_pairs=pairs.height // 2,
        mean_neighbours=pairs.height / n,
        permutations=permutations,
        seed=seed,
        tolerance_m=tolerance_m,
    )


# Metrics per group --------------------------------------------------------------------------


def group_metrics(table: pl.DataFrame, column: str, order: Sequence[str]) -> pl.DataFrame:
    """`summary` per value of `column`, in the given order (never sorted by an error)."""
    unknown = set(table[column].to_list()) - set(order)
    if unknown:
        raise ErrorsError(f"{column} has values outside the fixed order: {sorted(unknown)}")
    by = summary_by(table, column)
    rank = {g: i for i, g in enumerate(order)}
    return (
        by.with_columns(pl.col(column).replace_strict(rank, return_dtype=pl.Int64).alias("_rank"))
        .sort("_rank")
        .select(pl.col(column).alias("group"), pl.col("wards").cast(pl.Int64), *METRIC_COLUMNS[1:])
    )


def public_types(table: pl.DataFrame, min_wards: int = MIN_PUBLIC_WARDS) -> pl.DataFrame | None:
    """Per-type rows for publication. Types under `min_wards` wards are pooled into one row.

    None when the pooled row itself would have fewer than `min_wards` wards: its numbers could
    then be worked out for a small group by subtraction from the overall row, so nothing per
    type is published and the decision goes to Ubayd (M25, M23 lesson).
    """
    counts = table.group_by("settlement_type").len()
    small = set(counts.filter(pl.col("len") < min_wards)["settlement_type"].to_list())
    pooled = table.filter(pl.col("settlement_type").is_in(small)).height
    if 0 < pooled < min_wards:
        return None
    relabelled = table.with_columns(
        pl.when(pl.col("settlement_type").is_in(small))
        .then(pl.lit(POOLED))
        .otherwise(pl.col("settlement_type"))
        .alias("settlement_type")
    )
    return group_metrics(relabelled, "settlement_type", (*typology.SETTLEMENT_TYPES, POOLED))


def province_municipal(table: pl.DataFrame) -> pl.DataFrame:
    """Per province code: its municipalities and the median absolute municipal error, from the
    existing `median_abs_municipal_error` (method.md section 4). A municipality lies in one
    province, so each province sums whole municipalities."""
    spread = table.group_by("muni_code").agg(pl.col("province_code").n_unique().alias("n"))
    if spread.filter(pl.col("n") > 1).height:
        raise ErrorsError("a municipality spans more than one province")
    rows = []
    for code in sorted(set(table["province_code"].to_list())):
        part = table.filter(pl.col("province_code") == code)
        rows.append(
            {
                "province_code": code,
                "municipalities": part["muni_code"].n_unique(),
                "median_abs_municipal_error": median_abs_municipal_error(
                    part, "muni_code", "actual", "predicted"
                ),
            }
        )
    return pl.DataFrame(
        rows,
        schema={
            "province_code": pl.String,
            "municipalities": pl.Int64,
            "median_abs_municipal_error": pl.Float64,
        },
    )


# Running on the stored files ---------------------------------------------------------------


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def predictions_path(scheme: str) -> Path:
    return config.PROCESSED_DIR / "predictions" / f"gbm_national_{scheme}.parquet"


def load_predictions(scheme: str, hashes: Mapping[str, str]) -> pl.DataFrame:
    """The stored national predictions, refused if made from other data or another search."""
    path = predictions_path(scheme)
    meta_path = path.with_suffix(".meta.json")
    if not path.is_file() or not meta_path.is_file():
        raise ErrorsError(
            f"no national predictions for {scheme}: run "
            f"`uv run wardpop train --model national --scheme {scheme}` first"
        )
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    expected = {**hashes, "tuning_code_sha256": tuning_code_sha256()}
    stale = [key for key, value in expected.items() if meta.get(key) != value]
    if stale:
        raise ErrorsError(
            f"the national predictions were made from other data ({', '.join(stale)}): rerun them"
        )
    if meta.get("fixed_search") is not True or (
        meta.get("search_sha256") != config.NATIONAL_SEARCH_SHA256
    ):
        raise ErrorsError("the national predictions did not come from the fixed search (M24)")
    validated: pl.DataFrame = schemas.MODEL_PREDICTIONS.validate(pl.read_parquet(path))
    if set(validated["scheme"].to_list()) != {scheme}:
        raise ErrorsError(f"the predictions file holds another scheme than {scheme}")
    return validated


def tuning_code_sha256() -> str:
    """Hash of the national model code, as `run_national` records it."""
    from wardpop.models import tuning

    return _sha256(Path(tuning.__file__))


def data_hashes() -> dict[str, str]:
    """SHA-256 of the folds, features and population files (the same as the model run's)."""
    from wardpop.models.gbm import data_hashes as model_hashes

    return model_hashes()


def load_population() -> pl.DataFrame:
    from wardpop.models.baselines import POPULATION_FILE, TARGET

    path = config.INTERIM_DIR / POPULATION_FILE
    if not path.is_file():
        raise ErrorsError(f"missing {POPULATION_FILE}: run the ingest stage first")
    return pl.read_parquet(path, columns=["ward_id", "boundary_year", TARGET]).rename(
        {TARGET: "actual"}
    )


def load_ward_groups() -> pl.DataFrame:
    """`ward_id`, `boundary_year`, `province_code`, `province` and `muni_code` for every 2020
    ward: the province code from the folds file, the rest from the ward table (no geometry)."""
    from wardpop.validation.folds import read_folds
    from wardpop.wards import ward_table_path

    folds = read_folds().select("ward_id", "boundary_year", "province_code")
    path = ward_table_path(2020)
    if not path.is_file():
        raise ErrorsError("no 2020 ward table: run the ingest stage first")
    names = pl.read_parquet(path, columns=["ward_id", "province", "muni_code"])
    return folds.join(names, on="ward_id", how="left", validate="1:1")


def load_geometry() -> tuple[list[str], list[bytes]]:
    """Ward IDs and their stored WKB (EPSG:4326). Read for the neighbour list only."""
    from wardpop.wards import read_ward_geometry, ward_table_path

    if not ward_table_path(2020).is_file():
        raise ErrorsError("no 2020 ward table: run the ingest stage first")
    wards = read_ward_geometry(2020)
    return wards["ward_id"].to_list(), wards["geometry"].to_list()


def ward_table(
    predictions: pl.DataFrame,
    population: pl.DataFrame,
    types: pl.DataFrame,
    provinces: pl.DataFrame,
) -> pl.DataFrame:
    """One row per predicted ward: fold, province, type, actual, predicted and log error."""
    keys = ["ward_id", "boundary_year"]
    table = (
        predictions.select(*keys, "scheme", "fold", "predicted")
        .join(population, on=keys, how="left", validate="1:1")
        .join(types, on=keys, how="left", validate="1:1")
        .join(provinces, on=keys, how="left", validate="1:1")
    )
    for column in ("actual", "settlement_type", "province_code", "province", "muni_code"):
        if table[column].null_count():
            raise ErrorsError(f"{table[column].null_count()} predicted wards have no {column}")
    for name, other in (("population", population), ("settlement types", types)):
        if other.height != table.height:
            raise ErrorsError(f"{name} cover {other.height} wards, predictions {table.height}")
    errors = log_errors(table["actual"].to_list(), table["predicted"].to_list())
    return table.with_columns(pl.Series("log_error", errors, dtype=pl.Float64)).sort("ward_id")


@dataclass(frozen=True)
class ErrorsRun:
    groups: pl.DataFrame
    public_types: pl.DataFrame | None
    moran: MoranResult
    meta: dict[str, object]
    path: Path


def run_errors(scheme: str = "district_5fold") -> ErrorsRun:
    """Metrics per type and per province, Moran's I, written with a meta file."""
    if scheme not in ERROR_SCHEMES:
        raise ErrorsError(f"the error analysis runs on {', '.join(ERROR_SCHEMES)}, not {scheme!r}")
    hashes = data_hashes()
    predictions = load_predictions(scheme, hashes)
    types = typology.load_types(hashes["features_sha256"])
    table = ward_table(predictions, load_population(), types, load_ward_groups())

    no_municipal = (
        pl.lit(None, dtype=pl.Int64).alias("municipalities"),
        pl.lit(None, dtype=pl.Float64).alias("median_abs_municipal_error"),
    )
    by_type = group_metrics(table, "settlement_type", typology.SETTLEMENT_TYPES)
    codes = sorted(set(table["province_code"].to_list()))
    by_province = group_metrics(table, "province_code", codes).join(
        province_municipal(table), left_on="group", right_on="province_code", how="left"
    )
    names = dict(table.select("province_code", "province").unique().iter_rows())
    published = public_types(table)
    parts = [
        by_type.with_columns(pl.lit("settlement_type").alias("grouping"), *no_municipal),
        by_province.with_columns(
            pl.col("group").replace_strict(names, return_dtype=pl.String),
            pl.lit("province").alias("grouping"),
        ),
    ]
    if published is not None:
        parts.append(
            published.with_columns(
                pl.lit("settlement_type_public").alias("grouping"), *no_municipal
            )
        )
    columns = [c for c in schemas.ERROR_GROUPS.columns if c != "scheme"]
    groups: pl.DataFrame = schemas.ERROR_GROUPS.validate(
        pl.concat([part.select(columns) for part in parts])
        .with_columns(pl.lit(scheme).alias("scheme"))
        .select(*schemas.ERROR_GROUPS.columns)
    )

    ids, wkb = load_geometry()
    missing = set(table["ward_id"].to_list()) - set(ids)
    if missing:
        raise ErrorsError(f"{len(missing)} predicted wards have no polygon")
    wanted = set(table["ward_id"].to_list())
    kept = [(w, g) for w, g in zip(ids, wkb, strict=True) if w in wanted]
    pairs = neighbour_pairs_lonlat([w for w, _ in kept], [g for _, g in kept])
    errors = dict(zip(table["ward_id"].to_list(), table["log_error"].to_list(), strict=True))
    moran = moran_test(errors, pairs)

    residuals: pl.DataFrame = schemas.WARD_RESIDUALS.validate(
        table.select(
            "ward_id",
            "boundary_year",
            "scheme",
            "fold",
            "province_code",
            "settlement_type",
            "log_error",
        )
    )
    out_dir = config.PROCESSED_DIR / OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T3.5",
        "scheme": scheme,
        "wards": table.height,
        **hashes,
        "predictions_sha256": _sha256(predictions_path(scheme)),
        "settlement_types_sha256": _sha256(typology.types_path()),
        "rules_sha256": typology.RULES_SHA256,
        "errors_code_sha256": _sha256(Path(__file__)),
        "min_public_wards": MIN_PUBLIC_WARDS,
        "cluster_p": CLUSTER_P,
        "per_type_published": published is not None,
        "moran": moran.as_dict(),
        "groups": groups.to_dicts(),
    }
    path = out_dir / f"errors_{scheme}.parquet"
    groups.write_parquet(path)
    residuals.write_parquet(out_dir / f"residuals_{scheme}.parquet")
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return ErrorsRun(groups, published, moran, meta, path)


# results.md -------------------------------------------------------------------------------


def results_key(scheme: str) -> str:
    return f"errors:{scheme}"


def _metrics_table(
    rows: pl.DataFrame, label: str, names: Mapping[str, str], municipal: bool = False
) -> str:
    extra = " Municipalities | Median abs. municipal % error |" if municipal else ""
    lines = [
        f"| {label} | Wards | Median abs. % error | RMSE log density | Mean signed log error "
        f"| Within 10% | Within 25% | Within 50% |{extra}",
        "|---|---|---|---|---|---|---|---|" + ("---|---|" if municipal else ""),
    ]
    for r in rows.iter_rows(named=True):
        cells = (
            f" {r['municipalities']} | {100 * r['median_abs_municipal_error']:.1f}% |"
            if municipal
            else ""
        )
        lines.append(
            f"| {names.get(r['group'], r['group'])} | {r['wards']} "
            f"| {100 * r['median_abs_pct_error']:.1f}% | {r['rmse_log_density']:.3f} "
            f"| {r['mean_signed_log_error']:+.3f} | {100 * r['within_10pct']:.1f}% "
            f"| {100 * r['within_25pct']:.1f}% | {100 * r['within_50pct']:.1f}% |{cells}"
        )
    return "\n".join(lines)


def moran_sentence(moran: MoranResult) -> str:
    clustered = moran.p_value <= CLUSTER_P and moran.morans_i > moran.expected_i
    reading = (
        "The log errors cluster in space: neighbouring wards tend to differ from Stats SA's "
        "figures in the same direction. That may point to a regional factor the building features "
        "do not carry, such as household size."
        if clustered
        else f"At the {100 * CLUSTER_P:.0f}% mark fixed before the run, this does not show "
        "clustering of the log errors."
    )
    return (
        f"Moran's I of the log errors is {moran.morans_i:.3f} (about {moran.expected_i:.4f} "
        f"expected with no clustering), p = {moran.p_value:.3f} from {moran.permutations} "
        f"permutations. {moran.wards} wards have at least one neighbour, with "
        f"{moran.mean_neighbours:.1f} on average; {moran.islands} have none and are left out. "
        f"Neighbours are wards whose 2020 polygons lie within {moran.tolerance_m:g} m of each "
        "other, and each ward's neighbours share a weight of 1 (decision M25). " + reading
    )


def errors_markdown(run: ErrorsRun) -> str:
    """Per-type, per-province and Moran's I text for results.md. Group rows only."""
    if run.public_types is None:
        raise ErrorsError(
            f"the settlement types under {MIN_PUBLIC_WARDS} wards hold fewer than "
            f"{MIN_PUBLIC_WARDS} wards together, so no per-type table can be published without "
            "singling out a small group. The private files are written; ask Ubayd (M25)."
        )
    provinces = run.groups.filter(pl.col("grouping") == "province")
    small = provinces.filter(pl.col("wards") < MIN_PUBLIC_WARDS)
    if small.height:
        raise ErrorsError(f"{small.height} provinces have fewer than {MIN_PUBLIC_WARDS} wards")
    single = provinces.filter(pl.col("municipalities") < 2)
    if single.height:
        # A median over one municipality is that municipality's own error (W11).
        raise ErrorsError(f"{single.height} provinces hold a single municipality")
    type_names = {**typology.TYPE_LABELS, POOLED: POOLED_LABEL}
    wards = run.meta["wards"]
    return "\n".join(
        [
            f"District-grouped 5-fold, out-of-fold for all {wards} wards. Settlement types come "
            "from fixed rules on building features only, set before this table existed "
            "(decision M25). A type with fewer than "
            f"{MIN_PUBLIC_WARDS} wards is pooled with the other small types.",
            "",
            _metrics_table(run.public_types, "Settlement type", type_names),
            "",
            "By province, in province code order. Municipal error sums each municipality's "
            "out-of-fold ward estimates and compares the sum with the summed Stats SA ward "
            "figures. Only the median over each province's municipalities is shown; no "
            "municipality is listed (decision W11).",
            "",
            _metrics_table(provinces, "Province", {}, municipal=True),
            "",
            moran_sentence(run.moran),
            "",
            "A difference between a model estimate and Stats SA's figure shows that two methods "
            "disagree. It does not show which is closer.",
        ]
    )
