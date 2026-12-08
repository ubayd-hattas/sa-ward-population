"""Ablations of the national model: retrain without one feature group at a time (task T3.3).

Decisions M2, M3, M10, M15, M24, F8 and M26. Everything the procedure fixes is written here and
pinned by `PROCEDURE_SHA256`, before any national score exists.

What an ablation row is. The national model's features are the allow-list (F7). Each row takes
one group of `FEATURE_GROUPS` away and reruns the whole M24 procedure on the features that are
left: the same 30 settings, the same district-grouped inner folds, the same selection rule,
then a refit per outer fold that predicts that fold's held-out wards once. Only the feature
list changes, so the change in error is the cost of losing that group with everything else
retuned. One more row keeps only intensive features (F8): no ward area and no ward total, so
it shows how much of the estimate comes from buildings and how much from how large a ward is.

Ward area. The target is log density, population over ward area (M1), and a predicted density
turns back into people by multiplying with the ward's area. That holds in every row. In the
rows without ward area as a feature, area divides the training population into a density and
multiplies the predicted density back, and the trees never see it.

The full model. The reference row is the stored T3.2 predictions on the district-grouped
folds, read with the same hash checks the error analysis uses. It is not refitted here.

Every prediction is out-of-fold (M2) on the stored folds (M3). Nothing is re-split.
"""

import datetime
import hashlib
import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import lightgbm as lgb
import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines, gbm, tuning
from wardpop.models.baselines import TARGET
from wardpop.validation.metrics import log_errors

SCHEME = "district_5fold"
FULL = "full"
INTENSIVE_ONLY = "intensive_only"
WITHOUT = "without_"
OUTPUT_DIR = "ablation"
AREA = "ward_area_km2"

# The feature groups of `docs/method.md` section 3, as an explicit map (decision M26). Every
# allow-listed feature is in exactly one group; a test checks that. The per-km2 columns and
# volume per building are buildings-level features computed on the laptop (F16), so they go
# with the buildings level: removing the buildings level removes every 2022 building measure.
FEATURE_GROUPS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "buildings_level": (
            "building_count",
            "built_area_m2",
            "building_volume_m3",
            "building_volume_built_m3",
            "presence_area_m2",
            "height_mean_m",
            "height_p90_m",
            "building_count_per_km2",
            "building_volume_m3_per_km2",
            "presence_area_m2_per_km2",
            "volume_per_building_m3",
        ),
        "buildings_sizes": (
            "v3_count",
            "v3_share_lt20",
            "v3_share_20_60",
            "v3_share_60_150",
            "v3_share_150_400",
            "v3_share_ge400",
            "v3_area_median_m2",
        ),
        "buildings_growth": (
            "count_2016",
            "volume_2016_m3",
            "count_change",
            "volume_change_m3",
            "count_ratio",
            "volume_ratio",
        ),
        "night_lights": ("lights_mean", "lights_sum"),
        "land_cover": (
            "lc_tree_share",
            "lc_shrub_share",
            "lc_grass_share",
            "lc_crop_share",
            "lc_built_share",
            "lc_bare_share",
            "lc_water_share",
            "lc_wetland_share",
        ),
        "ghsl_built_up": (
            "ghsl_built_surface_m2",
            "ghsl_built_surface_nres_m2",
            "ghsl_built_volume_m3",
            "ghsl_built_volume_nres_m3",
            "ghsl_nres_surface_share",
        ),
        "terrain": ("elevation_mean_m", "slope_mean_deg"),
        "shape_and_context": ("ward_area_km2", "built_share", "dense_distance_km"),
    }
)
GROUP_LABELS: Mapping[str, str] = MappingProxyType(
    {
        "buildings_level": "Buildings, level (2022)",
        "buildings_sizes": "Buildings, size distribution (v3 polygons)",
        "buildings_growth": "Buildings, growth 2016 to 2022",
        "night_lights": "Night lights",
        "land_cover": "Land cover",
        "ghsl_built_up": "Built-up (ghsl)",
        "terrain": "Terrain",
        "shape_and_context": "Shape and context",
    }
)

# Ward area and every feature that is a total over the ward: a sum that grows with the ward
# when the same kind of land is added (decision F8). Everything else on the allow-list is
# intensive: a share, a ratio, a mean, a median, a per-km2 rate or a distance.
WARD_TOTALS: tuple[str, ...] = (
    "building_count",
    "built_area_m2",
    "building_volume_m3",
    "building_volume_built_m3",
    "presence_area_m2",
    "count_2016",
    "volume_2016_m3",
    "count_change",
    "volume_change_m3",
    "ward_area_km2",
    "lights_sum",
    "ghsl_built_surface_m2",
    "ghsl_built_surface_nres_m2",
    "ghsl_built_volume_m3",
    "ghsl_built_volume_nres_m3",
    "v3_count",
)

# The rule each row follows, named in the hash (M26).
PROCEDURE = "each row reruns the M24 nested search, inner folds and refit on its own features"
REFERENCE = "stored T3.2 out-of-fold predictions on district_5fold"
# Error change is the row's value minus the full model's, on the same wards.
COMPARED_METRICS: tuple[str, ...] = (
    "median_abs_pct_error",
    "mean_abs_log_error",
    "rmse_log_density",
    "median_abs_municipal_error",
)
SCOPES: tuple[str, ...] = ("all", "outside_western_cape")

# SHA-256 of `procedure_document()` with the fixed M24 search hash. Pinned on 5 December 2026
# in the code-only PR, before any national score existed (decision M26). The run refuses any
# other value, so a changed group, total, metric or search cannot pass unnoticed.
PROCEDURE_SHA256 = "30ccf8300010936c8e30765f39c5d1fb892cd26a32e152a30efb93dfba5938e5"


class AblationError(ValueError):
    """The ablation cannot run on these inputs, or a row would see a removed feature."""


@dataclass(frozen=True)
class Ablation:
    """One row: its name, the groups it removes, and the features it keeps (allow-list order)."""

    name: str
    removed_groups: tuple[str, ...]
    removed: tuple[str, ...]
    features: tuple[str, ...]


# The fixed rules -----------------------------------------------------------------------------


def check_groups(
    groups: Mapping[str, Sequence[str]] = FEATURE_GROUPS, totals: Sequence[str] = WARD_TOTALS
) -> None:
    """The groups split the allow-list exactly, and every total is an allowed feature."""
    listed = [f for members in groups.values() for f in members]
    repeated = sorted({f for f in listed if listed.count(f) > 1})
    if repeated:
        raise AblationError(f"features in more than one group: {', '.join(repeated)}")
    missing = [f for f in MODEL_FEATURES if f not in listed]
    unknown = [f for f in listed if f not in MODEL_FEATURES]
    if missing or unknown:
        raise AblationError(
            f"the groups must split the allow-list exactly: missing {missing}, unknown {unknown}"
        )
    if any(not members for members in groups.values()):
        raise AblationError("a group has no feature")
    if len(set(totals)) != len(totals) or [t for t in totals if t not in MODEL_FEATURES]:
        raise AblationError("ward totals must be distinct allowed features")
    if AREA not in totals:
        raise AblationError("ward area must be among the ward totals (F8)")


def _keep(removed: set[str]) -> tuple[str, ...]:
    return tuple(f for f in MODEL_FEATURES if f not in removed)


def ablations(
    groups: Mapping[str, Sequence[str]] = FEATURE_GROUPS, totals: Sequence[str] = WARD_TOTALS
) -> tuple[Ablation, ...]:
    """One row per group, in the order of `groups`, then the intensive-only row (F8)."""
    check_groups(groups, totals)
    rows = [
        Ablation(f"{WITHOUT}{key}", (key,), tuple(members), _keep(set(members)))
        for key, members in groups.items()
    ]
    rows.append(Ablation(INTENSIVE_ONLY, (), tuple(totals), _keep(set(totals))))
    return tuple(rows)


def procedure_document(search_sha256: str = config.NATIONAL_SEARCH_SHA256) -> dict[str, object]:
    """Everything M26 fixes: groups, totals, scheme, procedure, reference, metrics, search."""
    return {
        "groups": {key: list(members) for key, members in FEATURE_GROUPS.items()},
        "ward_totals": list(WARD_TOTALS),
        "scheme": SCHEME,
        "procedure": PROCEDURE,
        "reference": REFERENCE,
        "compared_metrics": list(COMPARED_METRICS),
        "scopes": list(SCOPES),
        "search_sha256": search_sha256,
    }


def procedure_sha256(search_sha256: str = config.NATIONAL_SEARCH_SHA256) -> str:
    text = json.dumps(procedure_document(search_sha256), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# Fitting on fewer features -----------------------------------------------------------------


def fit_columns(features: Sequence[str]) -> tuple[str, ...]:
    """The columns a fit receives: ID, population, ward area for the target, the features."""
    area = () if AREA in features else (AREA,)
    return ("ward_id", TARGET, *area, *features)


def predict_columns(features: Sequence[str]) -> tuple[str, ...]:
    """The columns a prediction receives: ID, ward area to turn density into people, features."""
    area = () if AREA in features else (AREA,)
    return ("ward_id", *area, *features)


FitterFor = Callable[[tuple[str, ...]], tuning.Fitter]


def gbm_fitter_for(
    features: tuple[str, ...], on_fit: Callable[[lgb.Booster], None] | None = None
) -> tuning.Fitter:
    """A fitter for `tuning.nested_out_of_fold` that trains and predicts on `features` only.

    The nested loop hands over every allowed column. This cuts them down before LightGBM
    sees anything, so a removed column never reaches a fit or a prediction. Each booster's
    own feature names are checked against `features` and handed to `on_fit`.
    """
    gbm.check_features(features)

    def fit(train: pl.DataFrame, setting: tuning.Setting) -> tuning.Predictor:
        booster = gbm.fit_fold(
            train.select(fit_columns(features)), setting.params(), setting.rounds, features
        )
        if tuple(booster.feature_name()) != features:
            raise AblationError("a booster was trained on other features than its row's")
        if on_fit is not None:
            on_fit(booster)

        def predict(rows: pl.DataFrame) -> list[float]:
            return gbm.predict_fold(booster, rows.select(predict_columns(features)), features)

        return predict

    return fit


@dataclass(frozen=True)
class AblationFits:
    """Out-of-fold predictions (`ablation`, `ward_id`, `fold`, `candidate`, `predicted`) and
    the search tables, one row per ablation, outer fold and setting."""

    predictions: pl.DataFrame
    search: pl.DataFrame


def ablation_out_of_fold(
    table: pl.DataFrame,
    settings: Sequence[tuning.Setting],
    rows: Sequence[Ablation],
    fitter_for: FitterFor = gbm_fitter_for,
) -> AblationFits:
    """The whole M24 procedure once per row, on the stored district-grouped folds."""
    names = [row.name for row in rows]
    if len(set(names)) != len(names) or FULL in names:
        raise AblationError("ablation names must be distinct and not the full model's")
    predictions, searches = [], []
    for row in rows:
        nested = tuning.nested_out_of_fold(table, SCHEME, settings, fitter_for(row.features))
        predictions.append(nested.predictions.with_columns(pl.lit(row.name).alias("ablation")))
        searches.append(
            nested.search.select("outer_fold", "candidate", "score", "selected").with_columns(
                pl.lit(row.name).alias("ablation")
            )
        )
    return AblationFits(
        predictions=pl.concat(predictions).select(
            "ablation", "ward_id", "fold", "candidate", "predicted"
        ),
        search=pl.concat(searches).select(
            "ablation", "outer_fold", "candidate", "score", "selected"
        ),
    )


# Scoring -----------------------------------------------------------------------------------


def mean_abs_log_error(actual: Sequence[float], predicted: Sequence[float]) -> float:
    """Mean |ln(predicted) - ln(actual)|: the M24 selection metric, over every ward."""
    errors = log_errors(actual, predicted)
    return math.fsum(abs(e) for e in errors) / len(errors)


def score_rows(
    table: pl.DataFrame, predictions: pl.DataFrame, rows: Sequence[Ablation], scope: str
) -> pl.DataFrame:
    """Metrics per row and the change against the full model, on the wards of `table`.

    `predictions` has `ablation`, `ward_id` and `predicted`, with the full model's rows under
    `FULL`. Every row must cover the same wards as the full model.
    """
    wards = set(table["ward_id"].to_list())
    part = predictions.filter(pl.col("ward_id").is_in(list(wards)))
    order = (FULL, *(row.name for row in rows))
    for name in order:
        ids = part.filter(pl.col("ablation") == name)["ward_id"].to_list()
        if len(ids) != len(set(ids)) or set(ids) != wards:
            raise AblationError(f"{name}: {len(set(ids))} predicted wards, {len(wards)} expected")
    scored = baselines.score(
        table, part.select("ward_id", pl.col("ablation").alias("baseline"), "predicted"), order
    )
    actual = dict(zip(table["ward_id"].to_list(), table[TARGET].to_list(), strict=True))
    log_error = {}
    for name in order:
        rows_of = part.filter(pl.col("ablation") == name)
        log_error[name] = mean_abs_log_error(
            [actual[w] for w in rows_of["ward_id"].to_list()], rows_of["predicted"].to_list()
        )
    removed = {FULL: ""} | {row.name: ",".join(row.removed_groups) for row in rows}
    kept = {FULL: len(MODEL_FEATURES)} | {row.name: len(row.features) for row in rows}
    out = scored.rename({"baseline": "ablation"}).with_columns(
        pl.lit(scope).alias("scope"),
        pl.col("ablation").replace_strict(removed, return_dtype=pl.String).alias("removed_groups"),
        pl.col("ablation").replace_strict(kept, return_dtype=pl.Int64).alias("features"),
        pl.col("wards").cast(pl.Int64),
        pl.col("municipalities").cast(pl.Int64),
        pl.col("ablation")
        .replace_strict(log_error, return_dtype=pl.Float64)
        .alias("mean_abs_log_error"),
    )
    full = out.filter(pl.col("ablation") == FULL).row(0, named=True)
    out = out.with_columns(*((pl.col(m) - full[m]).alias(f"change_{m}") for m in COMPARED_METRICS))
    return out.select(*schemas.ABLATION_RESULTS.columns)


def results(
    table: pl.DataFrame, full: pl.DataFrame, fits: AblationFits, rows: Sequence[Ablation]
) -> pl.DataFrame:
    """Every row scored on all wards and on the wards outside the Western Cape (M15).

    `full` is the stored national predictions (`ward_id`, `predicted`). Nothing is retrained
    for the second scope: it scores the same out-of-fold predictions on fewer wards.
    """
    from wardpop.validation.folds import PILOT_PROVINCE_CODE

    combined = pl.concat(
        [
            full.select(pl.lit(FULL).alias("ablation"), "ward_id", "predicted"),
            fits.predictions.select("ablation", "ward_id", "predicted"),
        ]
    )
    outside = table.filter(pl.col("province_code") != PILOT_PROVINCE_CODE)
    if outside.height == 0:
        raise AblationError("no ward outside the Western Cape to score (M15)")
    scored: pl.DataFrame = schemas.ABLATION_RESULTS.validate(
        pl.concat(
            [
                score_rows(table, combined, rows, "all"),
                score_rows(outside, combined, rows, "outside_western_cape"),
            ]
        )
    )
    return scored


# Running on the stored files ---------------------------------------------------------------


@dataclass(frozen=True)
class AblationRun:
    results: pl.DataFrame
    meta: dict[str, object]
    path: Path


def run_ablation(track: bool = True) -> AblationRun:
    """Every ablation row on the stored district folds, scored against the stored T3.2 run.

    Runs only the fixed M24 search and only the procedure pinned in `PROCEDURE_SHA256`.
    """
    from wardpop.evaluate import errors

    settings = tuning.search_settings()
    search_sha = tuning.search_sha256(settings)
    if search_sha != config.NATIONAL_SEARCH_SHA256:
        raise AblationError(
            "the search space in config.py no longer gives the settings fixed in decision M24"
        )
    procedure_sha = procedure_sha256(search_sha)
    if procedure_sha != PROCEDURE_SHA256:
        raise AblationError(
            f"the ablation procedure is not the one fixed in decision M26 (hash "
            f"{procedure_sha[:12]}, fixed {PROCEDURE_SHA256[:12]})"
        )
    rows = ablations()
    hashes = gbm.data_hashes()
    stored = errors.load_predictions(SCHEME, hashes)
    table = tuning.load_national_table(SCHEME)
    if set(stored["ward_id"].to_list()) != set(table["ward_id"].to_list()):
        raise AblationError("the stored national predictions cover other wards than the table")

    used: dict[str, set[tuple[str, ...]]] = {row.name: set() for row in rows}
    fits_made = 0

    def recording_fitter_for(features: tuple[str, ...]) -> tuning.Fitter:
        name = next(row.name for row in rows if row.features == features)

        def record(booster: lgb.Booster) -> None:
            nonlocal fits_made
            fits_made += 1
            used[name].add(tuple(booster.feature_name()))

        return gbm_fitter_for(features, on_fit=record)

    started = time.perf_counter()
    fits = ablation_out_of_fold(table, settings, rows, recording_fitter_for)
    seconds = time.perf_counter() - started
    # Each booster's own feature names were checked as it was fitted (`gbm_fitter_for`).
    predictions: pl.DataFrame = schemas.ABLATION_PREDICTIONS.validate(
        fits.predictions.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(SCHEME).alias("scheme"),
        ).select(*schemas.ABLATION_PREDICTIONS.columns)
    )
    search: pl.DataFrame = schemas.ABLATION_SEARCH.validate(
        fits.search.with_columns(pl.lit(SCHEME).alias("scheme")).select(
            *schemas.ABLATION_SEARCH.columns
        )
    )
    scored = results(table, stored, fits, rows)

    out_dir = config.PROCESSED_DIR / OUTPUT_DIR
    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T3.3",
        "scheme": SCHEME,
        "wards": table.height,
        "lightgbm_version": lgb.__version__,
        "procedure_sha256": procedure_sha,
        "search_sha256": search_sha,
        "procedure": procedure_document(search_sha),
        "rows": [
            {
                "ablation": r.name,
                "removed": list(r.removed),
                "features": list(r.features),
                "features_used": list(next(iter(used[r.name]))),
            }
            for r in rows
        ],
        **hashes,
        "national_predictions_sha256": baselines._sha256(errors.predictions_path(SCHEME)),
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "ablation_code_sha256": baselines._sha256(Path(__file__)),
        "fits": fits_made,
        "seconds": round(seconds, 1),
        "results": scored.to_dicts(),
    }
    if track:
        from wardpop.models.tracking import log_run

        everyone = scored.filter(pl.col("scope") == "all")
        meta["mlflow_run_id"] = log_run(
            run_name=f"ablation-{SCHEME}",
            params={
                "procedure_sha256": procedure_sha,
                "search_sha256": search_sha,
                "rows": len(rows),
            },
            tags={"scheme": SCHEME, "task": "T3.3", **hashes},
            metrics={
                f"{r['ablation']}_{m}": float(r[m])
                for r in everyone.iter_rows(named=True)
                for m in COMPARED_METRICS
            }
            | {"fits": float(fits_made), "seconds": seconds},
            documents={
                "procedure": procedure_document(search_sha),
                "results": {"rows": scored.to_dicts()},
            },
        )
    # Written only after tracking succeeded, so the files and the meta never disagree.
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"ablation_{SCHEME}.parquet"
    scored.write_parquet(path)
    predictions.write_parquet(out_dir / f"ablation_{SCHEME}_predictions.parquet")
    search.write_parquet(out_dir / f"ablation_{SCHEME}_search.parquet")
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return AblationRun(scored, meta, path)


# results.md --------------------------------------------------------------------------------


def results_key(scheme: str = SCHEME) -> str:
    return f"ablation:{scheme}"


def _label(name: str) -> str:
    if name == FULL:
        return "Full model (T3.2)"
    if name == INTENSIVE_ONLY:
        return "Intensive features only (no ward area, no ward totals)"
    return f"Without {GROUP_LABELS[name.removeprefix(WITHOUT)].lower()}"


def _table(scored: pl.DataFrame) -> str:
    lines = [
        "| Model | Features | Median abs. % error | Change (points) | Mean abs. log error "
        "| Change | RMSE log density | Change | Median abs. municipal % error "
        "| Change (points) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in scored.iter_rows(named=True):
        lines.append(
            f"| {_label(r['ablation'])} | {r['features']} "
            f"| {100 * r['median_abs_pct_error']:.1f}% "
            f"| {100 * r['change_median_abs_pct_error']:+.1f} "
            f"| {r['mean_abs_log_error']:.3f} | {r['change_mean_abs_log_error']:+.3f} "
            f"| {r['rmse_log_density']:.3f} | {r['change_rmse_log_density']:+.3f} "
            f"| {100 * r['median_abs_municipal_error']:.1f}% "
            f"| {100 * r['change_median_abs_municipal_error']:+.1f} |"
        )
    return "\n".join(lines)


def ablation_markdown(run: AblationRun) -> str:
    """Error change per removed group, all wards and without the Western Cape."""
    everyone = run.results.filter(pl.col("scope") == "all")
    outside = run.results.filter(pl.col("scope") == "outside_western_cape")
    sha = str(run.meta["procedure_sha256"])
    return "\n".join(
        [
            f"Out-of-fold on the district-grouped folds, {run.meta['wards']} wards. Each row "
            "reruns the whole nested search on the features it keeps (decision M26). A positive "
            "change means the error is higher without that group, or for the intensive-only "
            "row, higher without ward area and the ward totals.",
            "",
            _table(everyone),
            "",
            f"Without the Western Cape ({outside.row(0, named=True)['wards']} wards, decision "
            "M15): the same out-of-fold predictions, scored on the wards outside the pilot "
            "province.",
            "",
            _table(outside),
            "",
            f"Procedure SHA-256 `{sha[:16]}`.",
        ]
    )
