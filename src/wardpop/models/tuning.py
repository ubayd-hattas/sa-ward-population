"""National buildings-only LightGBM with nested grouped cross-validation (task T3.2).

Decisions M2, M4, M10, M15 and M24. The search space, its draw, the selection rule and the
round count are fixed in `config.py`; this module only runs them.

Outer loop. The scheme's folds come from `folds.parquet` (M3). For outer fold k, the wards in k
are held out. Everything the search does for k uses only the other wards, the outer training
wards.

Inner loop, the search. The outer training wards are split again by the stored
`district_5fold` column, so every inner fold is a set of whole districts and nothing is
re-split. Each of the 30 settings is trained on all inner folds but one and predicts the one
left out, in turn. Every outer training ward is predicted once per setting, by a model that
never saw its district. The setting's score is the mean absolute log error over those
predictions.

Selection and refit. The setting with the lowest score (an exact tie goes to fewer leaves, then
the lower setting number) is trained on all outer training wards with its own rounds and
predicts the held-out wards of k, once. No early stopping: rounds are part of each setting.
So each published prediction comes from a model, and a setting, chosen without the held-out
wards' figures or features.

A guard checks every split as it is made: no held-out ward, and in a district-grouped scheme
no held-out district, may be in any training or scoring set, and an inner training set never
shares a district with the wards it is scored on. A test watches the rows each fit and each
score receive (`tests/models/test_tuning.py`).

The Western Cape was the pilot, so its wards were seen before this search was written. The
results are also scored without them (M15): the same out-of-fold predictions, on the wards
outside the Western Cape, for the model and every baseline. Nothing is retrained for that.
"""

import datetime
import hashlib
import json
import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import lightgbm as lgb
import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models import baselines, gbm
from wardpop.models.baselines import TARGET
from wardpop.validation.metrics import log_errors

INNER_SCHEME = config.NATIONAL_INNER_SCHEME
# The rules `selection_score` and `select` implement. The run refuses a config.py that names
# other ones, so the names in the M24 hash always describe the code that ran.
SELECTION_METRIC = "mean_abs_log_error"
TIE_BREAK = "fewer_leaves_then_lower_setting_number"
# Schemes where every district sits in one outer fold, so a held-out district must never be
# seen. In the random scheme a district is spread over every fold by design (reference only).
GROUPED_SCHEMES = ("district_5fold", "province_lopo")
OUTPUT_STEM = "gbm_national"
NATIONAL_LABELS = {
    "district_5fold": "National model, district-grouped 5-fold (primary)",
    "province_lopo": "National model, leave one province out",
    "random_5fold": "National model, random 5-fold (reference only)",
}
SPACE_NAMES = (
    "max_depth",
    "min_data_in_leaf",
    "learning_rate",
    "step_budget",
    "feature_fraction",
    "bagging_fraction",
    "lambda_l2",
)


class TuningError(ValueError):
    """The nested search cannot run on these rows, or a split would leak."""


@dataclass(frozen=True)
class Setting:
    """One candidate setting, with its number of leaves and rounds already worked out."""

    candidate: int
    max_depth: int
    num_leaves: int
    min_data_in_leaf: int
    learning_rate: float
    rounds: int
    feature_fraction: float
    bagging_fraction: float
    lambda_l2: float

    def params(self) -> dict[str, object]:
        """Full LightGBM parameters: the shared fixed ones and this setting's values."""
        return {
            **config.NATIONAL_FIXED_PARAMS,
            "max_depth": self.max_depth,
            "num_leaves": self.num_leaves,
            "min_data_in_leaf": self.min_data_in_leaf,
            "learning_rate": self.learning_rate,
            "feature_fraction": self.feature_fraction,
            "bagging_fraction": self.bagging_fraction,
            "lambda_l2": self.lambda_l2,
        }

    def as_dict(self) -> dict[str, float | int]:
        return asdict(self)


Predictor = Callable[[pl.DataFrame], list[float]]
Fitter = Callable[[pl.DataFrame, Setting], Predictor]


# The search space ---------------------------------------------------------------------------


def _pick(seed: int, draw: int, name: str, size: int) -> int:
    digest = hashlib.sha256(f"{seed}:{draw}:{name}".encode()).hexdigest()
    return int(digest, 16) % size


def search_settings(
    space: Mapping[str, Sequence[float]] = config.NATIONAL_SEARCH_SPACE,
    n: int = config.NATIONAL_SEARCH_SETTINGS,
    seed: int = config.NATIONAL_SEARCH_SEED,
) -> tuple[Setting, ...]:
    """The n distinct settings drawn from the space, in draw order (rule in `config.py`)."""
    if tuple(space) != SPACE_NAMES:
        raise TuningError(f"the search space must list {', '.join(SPACE_NAMES)} in that order")
    if n > math.prod(len(values) for values in space.values()):
        raise TuningError(f"the space has fewer than {n} distinct settings")
    seen: set[tuple[float, ...]] = set()
    out: list[Setting] = []
    draw = 0
    while len(out) < n:
        values = {
            name: options[_pick(seed, draw, name, len(options))] for name, options in space.items()
        }
        draw += 1
        key = tuple(values.values())
        if key in seen:
            continue
        seen.add(key)
        depth, rate = int(values["max_depth"]), float(values["learning_rate"])
        out.append(
            Setting(
                candidate=len(out),
                max_depth=depth,
                num_leaves=2**depth,
                min_data_in_leaf=int(values["min_data_in_leaf"]),
                learning_rate=rate,
                rounds=round(float(values["step_budget"]) / rate),
                feature_fraction=float(values["feature_fraction"]),
                bagging_fraction=float(values["bagging_fraction"]),
                lambda_l2=float(values["lambda_l2"]),
            )
        )
    return tuple(out)


def search_sha256(settings: Sequence[Setting]) -> str:
    """SHA-256 of everything M24 fixes, as canonical JSON: the settings, the parameters they
    share, the inner fold column, the selection metric and the tie-break rule (from config)."""
    document = {
        "fixed": dict(config.NATIONAL_FIXED_PARAMS),
        "inner_scheme": config.NATIONAL_INNER_SCHEME,
        "selection_metric": config.NATIONAL_SELECTION_METRIC,
        "tie_break": config.NATIONAL_TIE_BREAK,
        "settings": [s.as_dict() for s in settings],
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def results_key(scheme: str) -> str:
    """The marker key of a national results section in docs/results.md."""
    return f"national:{scheme}"


# Scoring and selection ----------------------------------------------------------------------


def selection_score(scored: pl.DataFrame) -> float:
    """Mean |ln(predicted) - ln(actual)| over the scored wards (`actual`, `predicted`)."""
    errors = log_errors(scored["actual"].to_list(), scored["predicted"].to_list())
    return math.fsum(abs(e) for e in errors) / len(errors)


def select(scores: pl.DataFrame, settings: Sequence[Setting]) -> int:
    """The winning setting number: lowest score, then fewer leaves, then the lower number."""
    leaves = {s.candidate: s.num_leaves for s in settings}
    rows = scores.select("candidate", "score").iter_rows()
    best = min(rows, key=lambda r: (r[1], leaves[r[0]], r[0]))
    return int(best[0])


# The nested loop ----------------------------------------------------------------------------


def gbm_fitter(train: pl.DataFrame, setting: Setting) -> Predictor:
    """LightGBM with one setting, through the same fit and predict as the pilot model."""
    booster = gbm.fit_fold(train, setting.params(), setting.rounds)

    def predict(rows: pl.DataFrame) -> list[float]:
        return gbm.predict_fold(booster, rows)

    return predict


def _check_apart(held_out: pl.DataFrame, used: pl.DataFrame, grouped: bool, what: str) -> None:
    """Refuse a set that holds a held-out ward, or, when `grouped`, a held-out district."""
    wards = set(held_out["ward_id"].to_list()) & set(used["ward_id"].to_list())
    if wards:
        raise TuningError(f"{what} holds {len(wards)} held-out wards")
    if grouped:
        districts = set(held_out["district_code"].to_list()) & set(used["district_code"].to_list())
        if districts:
            raise TuningError(f"{what} holds held-out districts {sorted(districts)}")


def _outer_split(rows: pl.DataFrame, scheme: str, fold: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The outer training wards and the held-out wards of one outer fold."""
    return (
        rows.filter(pl.col(scheme) != fold),
        rows.filter(pl.col(scheme) == fold).sort("ward_id"),
    )


def search(
    train: pl.DataFrame,
    held_out: pl.DataFrame,
    settings: Sequence[Setting],
    fit: Fitter = gbm_fitter,
    grouped: bool = True,
) -> pl.DataFrame:
    """Every setting's inner score, from the outer training wards only.

    `held_out` is passed only so the guard can check each split against it; none of its rows
    is fitted, predicted or scored here.
    """
    inner_folds: list[int] = sorted(train[INNER_SCHEME].drop_nulls().unique().to_list())
    if len(inner_folds) < 2:
        raise TuningError(f"need at least two inner folds, found {len(inner_folds)}")
    parts: dict[int, list[pl.DataFrame]] = {s.candidate: [] for s in settings}
    for inner in inner_folds:
        fit_rows = train.filter(pl.col(INNER_SCHEME) != inner)
        score_rows = train.filter(pl.col(INNER_SCHEME) == inner).sort("ward_id")
        _check_apart(held_out, fit_rows, grouped, "an inner training set")
        _check_apart(held_out, score_rows, grouped, "an inner scoring set")
        _check_apart(score_rows, fit_rows, True, "an inner training set (inner folds)")
        features = score_rows.select("ward_id", *MODEL_FEATURES)
        for setting in settings:
            predict = fit(fit_rows.select("ward_id", TARGET, *MODEL_FEATURES), setting)
            parts[setting.candidate].append(
                pl.DataFrame(
                    {
                        "ward_id": score_rows["ward_id"],
                        "actual": score_rows[TARGET],
                        "predicted": pl.Series(predict(features), dtype=pl.Float64),
                    }
                )
            )
    rows = []
    for setting in settings:
        scored = pl.concat(parts[setting.candidate])
        if scored.height != train.height or scored["ward_id"].n_unique() != train.height:
            raise TuningError("every outer training ward must be scored exactly once")
        rows.append(
            {
                **setting.as_dict(),
                "inner_folds": len(inner_folds),
                "inner_wards": scored.height,
                "score": selection_score(scored),
            }
        )
    return pl.DataFrame(rows)


@dataclass(frozen=True)
class Nested:
    """Out-of-fold predictions (`ward_id`, `fold`, `candidate`, `predicted`) and the search
    table (one row per outer fold and setting, with its inner score and whether it won)."""

    predictions: pl.DataFrame
    search: pl.DataFrame


def nested_out_of_fold(
    table: pl.DataFrame, scheme: str, settings: Sequence[Setting], fit: Fitter = gbm_fitter
) -> Nested:
    """Nested cross-validation over the scheme's stored folds.

    `table` has `ward_id`, `district_code`, the population, the allow-listed features, the
    scheme's fold column and the inner fold column. Rows with no fold in the scheme take no
    part.
    """
    if not settings:
        raise TuningError("no settings to search")
    numbers = [s.candidate for s in settings]
    if len(set(numbers)) != len(numbers):
        raise TuningError("setting numbers must be distinct")
    by_number = {s.candidate: s for s in settings}
    rows = table.drop_nulls(scheme)
    folds: list[int] = sorted(rows[scheme].unique().to_list())
    if len(folds) < 2:
        raise TuningError(f"{scheme}: need at least two folds, found {len(folds)}")
    grouped = scheme in GROUPED_SCHEMES
    predictions, searches = [], []
    for fold in folds:
        train, held_out = _outer_split(rows, scheme, fold)
        _check_apart(held_out, train, grouped, "an outer training set")
        scores = search(train, held_out, settings, fit, grouped)
        chosen = select(scores, settings)
        searches.append(
            scores.with_columns(
                pl.lit(fold, dtype=pl.Int8).alias("outer_fold"),
                (pl.col("candidate") == chosen).alias("selected"),
            )
        )
        predict = fit(train.select("ward_id", TARGET, *MODEL_FEATURES), by_number[chosen])
        predictions.append(
            pl.DataFrame(
                {
                    "ward_id": held_out["ward_id"],
                    "fold": held_out[scheme].cast(pl.Int8),
                    "candidate": pl.Series([chosen] * held_out.height, dtype=pl.Int64),
                    "predicted": pl.Series(
                        predict(held_out.select("ward_id", *MODEL_FEATURES)), dtype=pl.Float64
                    ),
                }
            )
        )
    return Nested(
        predictions=pl.concat(predictions).sort("ward_id"),
        search=pl.concat(searches).sort("outer_fold", "candidate"),
    )


def shuffled_target_check(
    table: pl.DataFrame, scheme: str, settings: Sequence[Setting], fit: Fitter = gbm_fitter
) -> dict[str, float | bool]:
    """The nested model and B0b on shuffled ward populations, same folds (checklist A7, M21).

    The whole procedure runs on the shuffled target, search included, so the check covers the
    search as well as the fits.
    """
    shuffled = gbm.shuffle_population(table)
    truth = dict(zip(shuffled["ward_id"].to_list(), shuffled[TARGET].to_list(), strict=True))
    model = nested_out_of_fold(shuffled, scheme, settings, fit).predictions
    floor = baselines.out_of_fold(shuffled, scheme, names=("B0b",))

    def error(predictions: pl.DataFrame) -> float:
        from wardpop.validation.metrics import median_abs_pct_error

        actual = [truth[w] for w in predictions["ward_id"].to_list()]
        return median_abs_pct_error(actual, predictions["predicted"].to_list())

    model_error, floor_error = error(model), error(floor)
    return {
        "model_median_abs_pct_error": model_error,
        "b0b_median_abs_pct_error": floor_error,
        "margin": gbm.SHUFFLE_MARGIN,
        "passes": model_error >= floor_error - gbm.SHUFFLE_MARGIN,
    }


# Running on the stored files ---------------------------------------------------------------


def with_fold_columns(table: pl.DataFrame, folds: pl.DataFrame) -> pl.DataFrame:
    """Add district, province and inner fold columns from the folds file.

    Refuses a table that lacks any ward of the folds file: a national run needs every 2020
    ward, so a Western Cape pilot features table is stopped here.
    """
    keys = ["ward_id", "boundary_year"]
    missing = folds.join(table.select(keys), on=keys, how="anti").height
    if missing:
        raise TuningError(
            f"the features table lacks {missing} of the {folds.height} wards in folds.parquet. "
            "A national run needs every ward (task T2.1c); is this the pilot features table?"
        )
    extra = [c for c in ("district_code", "province_code", INNER_SCHEME) if c not in table.columns]
    return table.join(folds.select(*keys, *extra), on=keys, how="left", validate="1:1")


def load_national_table(scheme: str) -> pl.DataFrame:
    """Features, population, folds and municipality for every ward, with the fold columns."""
    from wardpop.validation.folds import read_folds

    if scheme not in config.NATIONAL_SCHEMES:
        raise TuningError(
            f"the national model runs on {', '.join(config.NATIONAL_SCHEMES)}, not {scheme!r}. "
            "The pilot scheme keeps its fixed settings (M13)."
        )
    return with_fold_columns(baselines.load_table(scheme, columns=MODEL_FEATURES), read_folds())


def _baseline_meta(scheme: str) -> dict[str, object]:
    path = baselines.predictions_path(scheme, national=True).with_suffix(".meta.json")
    meta: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return meta


def _check_appended(scheme: str, added: set[str]) -> None:
    """Refuse added baseline rows whose recorded files have changed since.

    Inputs are named from the interim data folder and code from the package root. This
    module only hashes those files. It never reads comparison figures and never imports the
    code that does.
    """
    meta = _baseline_meta(scheme)
    inputs = meta.get("appended_input_sha256", {})
    code = meta.get("appended_code_sha256", {})
    predictions_sha = meta.get("appended_predictions_sha256")
    if not isinstance(inputs, dict) or not isinstance(code, dict):
        raise TuningError(
            f"the {scheme} baselines meta has a malformed record of added rows: rerun the baselines"
        )
    if added and not (inputs and code and predictions_sha):
        raise TuningError(
            f"stored baselines for {scheme} hold {', '.join(sorted(added))} with no record of "
            "their inputs: rerun the baselines"
        )
    package = Path(__file__).resolve().parents[1]
    files = [
        *((config.INTERIM_DIR / name, name, sha) for name, sha in inputs.items()),
        *((package / name, name, sha) for name, sha in code.items()),
    ]
    if predictions_sha is not None:
        stored_path = baselines.predictions_path(scheme, national=True)
        files.append((stored_path, stored_path.name, predictions_sha))
    stale = [n for path, n, sha in files if not path.is_file() or baselines._sha256(path) != sha]
    if stale:
        raise TuningError(
            f"rows added to the {scheme} baselines were made from files that have changed "
            f"({', '.join(sorted(stale))}): rerun the baselines, then the step that added them"
        )


def stored_baselines(
    scheme: str, hashes: Mapping[str, str], table: pl.DataFrame
) -> tuple[pl.DataFrame, tuple[str, ...]]:
    """The stored baseline predictions and their names, refused if stale or for other wards.

    Every baseline the file holds is reported, in the order of `baselines.BASELINES` and then
    by name, so rows added later (B3) join the table. A step that adds rows records the hashes
    of its inputs and code in the meta file, and they are checked again here.
    """
    stored = gbm._baseline_predictions(scheme, hashes, national=True)
    present = set(stored["baseline"].unique().to_list())
    _check_appended(scheme, present - set(baselines.BASELINES))
    missing = [name for name in baselines.BASELINES if name not in present]
    if missing:
        raise TuningError(f"stored baselines for {scheme} lack {', '.join(missing)}: rerun them")
    wards = set(table["ward_id"].to_list())
    for name in sorted(present):
        ids = stored.filter(pl.col("baseline") == name)["ward_id"].to_list()
        if len(ids) != len(set(ids)) or set(ids) != wards:
            raise TuningError(
                f"stored {name} predictions for {scheme} cover other wards than the model "
                f"({len(set(ids))} against {len(wards)}): rerun the baselines"
            )
    names = (
        *baselines.BASELINES,
        *sorted(n for n in present if n not in baselines.BASELINES),
    )
    return stored, names


@dataclass(frozen=True)
class NationalRun:
    results: pl.DataFrame
    results_without_western_cape: pl.DataFrame
    check: dict[str, float | bool]
    meta: dict[str, object]
    path: Path


def run_national(
    scheme: str, track: bool = True, settings: Sequence[Setting] | None = None
) -> NationalRun:
    """Nested search, out-of-fold predictions, scores beside the baselines, written and logged.

    With `settings` left out, the fixed space from `config.py` runs, and only if it still has
    the hash fixed in decision M24. Passing settings is for tests; the meta says which ran.
    """
    from wardpop.validation.folds import PILOT_PROVINCE_CODE

    if scheme not in config.NATIONAL_SCHEMES:
        raise TuningError(
            f"the national model runs on {', '.join(config.NATIONAL_SCHEMES)}, not {scheme!r}. "
            "The pilot scheme keeps its fixed settings (M13)."
        )
    named = (config.NATIONAL_SELECTION_METRIC, config.NATIONAL_TIE_BREAK)
    if named != (SELECTION_METRIC, TIE_BREAK):
        raise TuningError(
            f"config.py names the selection rule {named}, but this code implements "
            f"{(SELECTION_METRIC, TIE_BREAK)} (decision M24)"
        )
    fixed_search = settings is None
    run_settings = search_settings() if settings is None else tuple(settings)
    sha = search_sha256(run_settings)
    if fixed_search and sha != config.NATIONAL_SEARCH_SHA256:
        raise TuningError(
            "the search space in config.py no longer gives the settings fixed in decision M24 "
            f"(hash {sha[:12]}, fixed {config.NATIONAL_SEARCH_SHA256[:12]}). A change after "
            "national results exist must be listed in docs/notes/leakage-check.md (M15)."
        )
    table = load_national_table(scheme)
    hashes = gbm.data_hashes()
    stored, names = stored_baselines(
        scheme, {**hashes, "baselines_code_sha256": baselines.code_sha256()}, table
    )

    used: set[tuple[str, ...]] = set()
    fits = 0

    def fit(train: pl.DataFrame, setting: Setting) -> Predictor:
        nonlocal fits
        fits += 1
        booster = gbm.fit_fold(train, setting.params(), setting.rounds)
        used.add(tuple(booster.feature_name()))

        def predict(rows: pl.DataFrame) -> list[float]:
            return gbm.predict_fold(booster, rows)

        return predict

    started = time.perf_counter()
    nested = nested_out_of_fold(table, scheme, run_settings, fit)
    model_fits = fits
    if used != {tuple(MODEL_FEATURES)}:
        raise TuningError("the model was trained on other features than the allow-list")
    predictions: pl.DataFrame = schemas.MODEL_PREDICTIONS.validate(
        nested.predictions.with_columns(
            pl.lit(2020, dtype=pl.Int16).alias("boundary_year"),
            pl.lit(scheme).alias("scheme"),
            pl.lit(gbm.MODEL_NAME).alias("model"),
        ).select("ward_id", "boundary_year", "scheme", "fold", "model", "predicted")
    )
    if predictions.height != table.height:
        raise TuningError(f"{predictions.height} predictions for {table.height} wards")
    search_table: pl.DataFrame = schemas.NATIONAL_SEARCH.validate(
        nested.search.with_columns(
            pl.lit(scheme).alias("scheme"), pl.col("inner_folds").cast(pl.Int8)
        ).select(*schemas.NATIONAL_SEARCH.columns)
    )

    combined = pl.concat(
        [
            predictions.select("ward_id", pl.col("model").alias("baseline"), "predicted"),
            stored.select("ward_id", "baseline", "predicted"),
        ]
    )
    methods = (gbm.MODEL_NAME, *names)
    results = baselines.score(table, combined, names=methods)
    outside = table.filter(pl.col("province_code") != PILOT_PROVINCE_CODE)
    if outside.height == 0:
        raise TuningError("no ward outside the Western Cape to score (M15)")
    results_outside = baselines.score(
        outside, combined.filter(pl.col("ward_id").is_in(outside["ward_id"])), names=methods
    )
    check = shuffled_target_check(table, scheme, run_settings, fit)
    seconds = time.perf_counter() - started
    selected = [
        {"fold": int(r["outer_fold"]), "candidate": int(r["candidate"])}
        for r in search_table.filter(pl.col("selected")).iter_rows(named=True)
    ]

    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T3.2",
        "scheme": scheme,
        "wards": table.height,
        "wards_outside_western_cape": outside.height,
        "lightgbm_version": lgb.__version__,
        "fixed_search": fixed_search,
        "search_seed": config.NATIONAL_SEARCH_SEED,
        "search_sha256": sha,
        "selection_metric": config.NATIONAL_SELECTION_METRIC,
        "tie_break": config.NATIONAL_TIE_BREAK,
        "inner_scheme": INNER_SCHEME,
        "fixed_params": dict(config.NATIONAL_FIXED_PARAMS),
        "settings": [s.as_dict() for s in run_settings],
        "selected": selected,
        "features_used": list(next(iter(used))),
        **hashes,
        "tuning_code_sha256": baselines._sha256(Path(__file__)),
        "fits_model": model_fits,
        "fits_with_shuffled_check": fits,
        "seconds": round(seconds, 1),
        "baseline_notes": _baseline_meta(scheme).get("baseline_notes", []),
        "results": results.to_dicts(),
        "results_outside_western_cape": results_outside.to_dicts(),
        "shuffled_target_check": check,
    }
    if track:
        from wardpop.models.tracking import log_run

        model_row = results.filter(pl.col("baseline") == gbm.MODEL_NAME).row(0, named=True)
        outside_row = results_outside.filter(pl.col("baseline") == gbm.MODEL_NAME).row(
            0, named=True
        )
        meta["mlflow_run_id"] = log_run(
            run_name=f"national-gbm-{scheme}",
            params={
                "search_seed": config.NATIONAL_SEARCH_SEED,
                "search_settings": len(run_settings),
                "search_sha256": sha,
                "fixed_search": fixed_search,
                "selection_metric": config.NATIONAL_SELECTION_METRIC,
                "tie_break": config.NATIONAL_TIE_BREAK,
                "inner_scheme": INNER_SCHEME,
                **{f"fixed_{k}": v for k, v in config.NATIONAL_FIXED_PARAMS.items()},
                **{f"fold_{s['fold']}_setting": s["candidate"] for s in selected},
            },
            tags={"scheme": scheme, "task": "T3.2", **hashes},
            metrics={
                **{k: float(v) for k, v in model_row.items() if k != "baseline"},
                **{f"outside_wc_{k}": float(v) for k, v in outside_row.items() if k != "baseline"},
                "shuffled_model_median_abs_pct_error": float(check["model_median_abs_pct_error"]),
                "shuffled_b0b_median_abs_pct_error": float(check["b0b_median_abs_pct_error"]),
                "fits": float(fits),
                "seconds": seconds,
            },
            documents={
                "features_used": {"features": meta["features_used"]},
                "results": {"rows": results.to_dicts()},
                "results_outside_western_cape": {"rows": results_outside.to_dicts()},
                "settings": {"settings": meta["settings"]},
                "search": {"rows": search_table.to_dicts()},
            },
        )
    # Written only after tracking succeeded, so the files and the meta never disagree.
    out_dir = config.PROCESSED_DIR / "predictions"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{OUTPUT_STEM}_{scheme}.parquet"
    predictions.write_parquet(path)
    search_table.write_parquet(out_dir / f"{OUTPUT_STEM}_{scheme}_search.parquet")
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return NationalRun(results, results_outside, check, meta, path)


def national_markdown(run: NationalRun) -> str:
    """The model beside every baseline, all wards and without the Western Cape, for results.md."""
    meta = run.meta
    selected = meta["selected"]
    assert isinstance(selected, list)
    chosen = ", ".join(f"fold {s['fold']} setting {s['candidate']}" for s in selected)
    sha = str(meta["search_sha256"])
    notes = meta.get("baseline_notes") or []
    if not isinstance(notes, list):
        raise TuningError("the baseline notes in the meta file are not a list: rerun the baselines")
    if not any(str(m).startswith("B3") for m in run.results["baseline"].to_list()):
        notes = ["B3, the comparison products, is not in these tables."]
    return "\n".join(
        [
            f"{NATIONAL_LABELS.get(str(meta['scheme']), str(meta['scheme']))}. Out-of-fold for "
            f"all {meta['wards']} wards. Each fold's setting was chosen by a nested search over "
            "district-grouped inner folds that never held its wards (decision M24).",
            "",
            baselines.results_markdown(run.results, label="Method"),
            "",
            f"Without the Western Cape ({meta['wards_outside_western_cape']} wards, decision "
            "M15): the same out-of-fold predictions, scored on the wards outside the pilot "
            "province.",
            "",
            baselines.results_markdown(run.results_without_western_cape, label="Method"),
            "",
            *(line for note in notes for line in (str(note), "")),
            gbm.shuffled_check_line(run.check),
            "",
            f"Settings chosen by the inner folds: {chosen}. Search space SHA-256 `{sha[:16]}`, "
            f"{'the fixed space' if meta['fixed_search'] else 'NOT the fixed space'}.",
        ]
    )
