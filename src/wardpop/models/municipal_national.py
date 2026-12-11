"""National municipal estimates and intervals, and the constrained variant (task T4.3).

Decisions M16, M23, M28 and M29. Every setting is pinned by one SHA-256 (`method_sha256`); the
run refuses any other. The pilot path (`municipal.py`, `wardpop train --model municipal`) is
unchanged (P16): this module calls its total and width functions as they are.

What a municipal interval is. A municipality's model estimate est_M is the sum of its unrounded
out-of-fold ward estimates (T3.2). Its 90% interval runs from est_M / f to est_M x f, with one
factor f = exp(Q_k) per outer fold k. This extends M23 to the national folds of M28:

1. Inner predictions. For each other fold j of the same scheme, a point model trained on the
   folds other than k and j predicts j's wards. No model behind a score saw k, j, or the ward
   it predicts, and no predicted ward shares a district with k. The model is the pilot model
   with its fixed settings (M13, values in M19), the settings M28 uses for the quantile bands,
   for the same reason: T3.2's fold winners were chosen on the targets of k's calibration wards.
2. Scores. Group the inner predictions by municipality; pred_M is their sum and actual_M the
   sum of Stats SA's ward figures, which is the Census 2022 municipal total (checked).
   s_M = |ln(actual_M) - ln(pred_M)|, each municipality outside k counted once.
3. Q_k is the k-th smallest of the n scores, k = ceil((n + 1) x 0.9), with `conformal_rank`
   unchanged: the split-conformal rank rule.
4. Each municipality in fold k gets est_M x exp(-Q_k) to est_M x exp(Q_k), rounded outward.

The outer out-of-fold residuals are never used: the models behind them trained on k. A
municipality whose wards fall in more than one fold (or district) is refused, as is one with a
ward missing or fewer than two wards.

Why a sum of ward intervals is not an interval of the sum. A 90% ward interval misses for about
1 ward in 10. Adding the low ends of every ward in a municipality assumes every ward misses low
at once, which almost never happens when errors partly cancel, so the sum is far too wide. If
instead the wards of a municipality err together (one district the model reads badly), the
errors do not cancel and the sum is no safer than one ward. Neither case gives 90%. Scoring
whole municipalities measures how ward errors combine, whatever they do.

Publication (W11, M25): only overall counts, the Stats SA totals inside, below and above their
interval and the median width. No per-fold or per-municipality outcome, estimate, interval or
difference goes into `docs/results.md`. With fewer than 30 municipalities, or with every total
below its interval or every total above it, no count goes there (M25): a short section says
the summary is withheld, and the command still succeeds, so `wardpop all` reaches the export,
which leaves out the municipal files and still releases the ward files (W17).
"""

import datetime
import hashlib
import inspect
import json
import math
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.export.pilot import ExportError, round_interval
from wardpop.models import constrain, municipal
from wardpop.models.baselines import TARGET, _sha256
from wardpop.models.conformal import LEVEL, Fitter, conformal_rank, gbm_fitter
from wardpop.validation.metrics import log_errors

OUTPUT_STEM = "municipal_national"
CONSTRAINED_STEM = "constrained_national"
SCHEMES: tuple[str, ...] = ("district_5fold", "province_lopo")
CONSTRAINED_SCHEME = "district_5fold"  # the published estimates (M3)
MUNICIPAL_FILE = "municipal_population_2022.parquet"
MIN_PUBLIC_MUNICIPALITIES = 30  # M25's 30, counted in municipalities
TOTAL_TOLERANCE = 0.001  # people: ward sums against the census total (as ingest checks them)
SCHEME_LABELS = {
    "district_5fold": "National municipal intervals, district-grouped 5-fold (primary)",
    "province_lopo": "National municipal intervals, leave one province out",
}
HELD_OUT = {"district_5fold": "districts", "province_lopo": "provinces"}
# The rules this module implements, in words. They enter the method hash with the settings.
INNER_MODEL = "the pilot model, settings PILOT_LGBM_PARAMS and PILOT_LGBM_ROUNDS, no search"
SCORE = "|ln(actual_M) - ln(pred_M)|; sums of Stats SA ward figures and of inner predictions"
RANK_RULE = "k-th smallest of the n municipal scores, k = ceil((n + 1) x level), each once"
GROUPING = (
    "one width per outer fold, from every municipality outside it, its wards predicted by an "
    "inner model trained on the scheme's folds other than the covered fold and their own"
)
INTERVAL_RULE = (
    "est_M x exp(-Q) to est_M x exp(Q), est_M the sum of unrounded out-of-fold ward estimates; "
    "low floored, estimate rounded half up, high ceiled"
)
PUBLICATION_RULE = (
    "W11: overall counts only (inside, below, above, median width); no per-fold or "
    "per-municipality row; M25: under 30 municipalities, or every total below its interval, "
    "or every total above it, the private files are written, nothing goes into results.md and "
    "the command stops for Ubayd; every total inside stays publishable"
)

# Set only by tests: lets `run_national_municipal` take a stand-in inner model.
ALLOW_TEST_FITTER = False


class MunicipalNationalError(ValueError):
    """National municipal intervals or the constrained variant cannot be made here."""


# The fixed method ---------------------------------------------------------------------------


def _source_sha256(function: Callable[..., object]) -> str:
    """SHA-256 of a function's source, newlines normalised, so any checkout gives the same."""
    text = inspect.getsource(function).replace("\r\n", "\n")
    return hashlib.sha256(text.encode()).hexdigest()


def method_document() -> dict[str, object]:
    """Everything decision M29 fixes, as plain data."""
    from wardpop.models import conformal

    return {
        "schemes": list(SCHEMES),
        "level": LEVEL,
        "inner_model": INNER_MODEL,
        "params": dict(config.PILOT_LGBM_PARAMS),
        "rounds": config.PILOT_LGBM_ROUNDS,
        "score": SCORE,
        "rank_rule": RANK_RULE,
        "rank_code_sha256": _source_sha256(conformal_rank),
        "rank_slack": conformal._RANK_SLACK,
        "grouping": GROUPING,
        "min_wards": municipal.MIN_WARDS,
        "interval_rule": INTERVAL_RULE,
        "rounding_code_sha256": _source_sha256(round_interval),
        "constrained_scheme": CONSTRAINED_SCHEME,
        "constrained_rule": constrain.ROUNDING_RULE,
        "constrained_code_sha256": [
            _source_sha256(constrain.whole_total),
            _source_sha256(constrain.largest_remainder),
        ],
        # The code that turns predictions into widths, intervals and counts: any edit to it
        # changes the hash.
        "code_sha256": {
            "inner_predictions": _source_sha256(inner_predictions),
            "calibrate": _source_sha256(calibrate),
            "national_intervals": _source_sha256(national_intervals),
            "municipal_totals": _source_sha256(municipal.municipal_totals),
            "calibration_widths": _source_sha256(municipal.calibration_widths),
            "conformal_quantile": _source_sha256(conformal.conformal_quantile),
            "log_scores": _source_sha256(conformal.log_scores),
            "log_errors": _source_sha256(log_errors),
            "summary_table": _source_sha256(summary_table),
            "publication_stops": _source_sha256(publication_stops),
            "constrain": _source_sha256(constrain.constrain),
        },
        "total_tolerance": TOTAL_TOLERANCE,
        "publication_rule": PUBLICATION_RULE,
        "min_public_municipalities": MIN_PUBLIC_MUNICIPALITIES,
    }


def method_sha256() -> str:
    text = json.dumps(method_document(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# Inner predictions --------------------------------------------------------------------------


def _check_apart(covered: pl.DataFrame, used: pl.DataFrame, what: str) -> None:
    """Refuse a set that shares a ward or a district with `covered`."""
    wards = set(covered["ward_id"].to_list()) & set(used["ward_id"].to_list())
    if wards:
        raise MunicipalNationalError(f"{what} holds {len(wards)} wards it must not see")
    districts = set(covered["district_code"].to_list()) & set(used["district_code"].to_list())
    if districts:
        raise MunicipalNationalError(f"{what} holds districts it must not see: {sorted(districts)}")


def _folds(rows: pl.DataFrame, scheme: str) -> list[int]:
    folds: list[int] = sorted(rows[scheme].unique().to_list())
    if len(folds) < 3:
        raise MunicipalNationalError(f"{scheme}: need at least three folds, found {len(folds)}")
    return folds


def inner_predictions(
    table: pl.DataFrame, scheme: str, covered: int, fit: Fitter = gbm_fitter
) -> pl.DataFrame:
    """The predictions that set fold `covered`'s width: inner leave-one-fold-out over the rest.

    For each other fold j, a model trained on every fold except `covered` and j predicts j's
    wards. Returns `ward_id`, `fold`, `calibrates_fold` and `predicted` (people).
    """
    rows = table.drop_nulls(scheme)
    folds = _folds(rows, scheme)
    if covered not in folds:
        raise MunicipalNationalError(f"{scheme}: no fold {covered}")
    covered_rows = rows.filter(pl.col(scheme) == covered)
    parts = []
    for inner in (f for f in folds if f != covered):
        train = rows.filter(~pl.col(scheme).is_in([covered, inner]))
        target = rows.filter(pl.col(scheme) == inner).sort("ward_id")
        _check_apart(covered_rows, train, "an inner training set (the covered fold)")
        _check_apart(target, train, "an inner training set (the fold it predicts)")
        _check_apart(covered_rows, target, "a calibration set")
        predict = fit(train.select("ward_id", TARGET, *MODEL_FEATURES))
        predicted = predict(target.select("ward_id", *MODEL_FEATURES))
        parts.append(
            pl.DataFrame(
                {
                    "ward_id": target["ward_id"],
                    "fold": target[scheme].cast(pl.Int8),
                    "calibrates_fold": pl.Series([covered] * target.height, dtype=pl.Int8),
                    "predicted": pl.Series(predicted, dtype=pl.Float64),
                }
            )
        )
    return pl.concat(parts).sort("ward_id")


def calibrate(table: pl.DataFrame, scheme: str, fit: Fitter = gbm_fitter) -> pl.DataFrame:
    """Inner predictions for every covered fold of the scheme."""
    rows = table.drop_nulls(scheme)
    return pl.concat(
        [inner_predictions(rows, scheme, fold, fit) for fold in _folds(rows, scheme)]
    ).sort("calibrates_fold", "ward_id")


# Intervals and summary ---------------------------------------------------------------------


def check_census_totals(totals: pl.DataFrame, census: pl.DataFrame) -> None:
    """The summed Stats SA ward figures must be the census municipal totals (M23)."""
    joined = totals.select("muni_code", "actual").join(
        census.select("muni_code", "census_total"), on="muni_code", how="left", validate="1:1"
    )
    if joined["census_total"].null_count():
        raise MunicipalNationalError(
            f"{joined['census_total'].null_count()} municipalities have no census total"
        )
    gap = float((joined["actual"] - joined["census_total"]).abs().max() or 0.0)  # type: ignore[arg-type]
    if gap > TOTAL_TOLERANCE:
        raise MunicipalNationalError(
            f"the ward figures miss their census municipal totals by up to {gap:.3g} people"
        )


def national_intervals(
    estimates: pl.DataFrame,
    wards: pl.DataFrame,
    population: pl.DataFrame,
    widths: pl.DataFrame,
    scheme: str,
    level: float = LEVEL,
) -> pl.DataFrame:
    """One row per municipality: summed out-of-fold estimates and the rounded interval."""
    try:
        totals = municipal.municipal_totals(
            estimates.select("ward_id", "fold", "predicted"), wards, population, "estimates"
        )
    except municipal.MunicipalError as err:
        raise MunicipalNationalError(str(err)) from err
    totals = totals.join(widths.select("fold", "width_log"), on="fold", how="left", validate="m:1")
    if totals["width_log"].null_count():
        raise MunicipalNationalError(
            f"{totals['width_log'].null_count()} municipalities have no width"
        )
    rows = []
    for r in totals.iter_rows(named=True):
        factor = math.exp(r["width_log"])
        try:
            low, estimate, high = round_interval(
                r["predicted"] / factor, r["predicted"], r["predicted"] * factor
            )
        except ExportError as err:
            raise MunicipalNationalError(str(err)) from err
        rows.append(
            {
                "muni_code": r["muni_code"],
                "district_code": r["district_code"],
                "boundary_year": 2020,
                "scheme": scheme,
                "fold": r["fold"],
                "wards": r["wards"],
                "level": level,
                "predicted": r["predicted"],
                "width_log": r["width_log"],
                "interval_low": low,
                "estimate": estimate,
                "interval_high": high,
                "statssa_total": r["actual"],
            }
        )
    frame = pl.DataFrame(
        rows,
        schema_overrides={"boundary_year": pl.Int16, "fold": pl.Int8, "wards": pl.Int64},
    )
    validated: pl.DataFrame = schemas.NATIONAL_MUNICIPAL_INTERVALS.validate(frame)
    return validated


SUMMARY_COLUMNS: dict[str, type[pl.DataType]] = {
    "fold": pl.Int8,
    "municipalities": pl.Int64,
    "calibration_municipalities": pl.Int64,
    "width_log": pl.Float64,
    "inside": pl.Int64,
    "below": pl.Int64,
    "above": pl.Int64,
    "coverage": pl.Float64,
    "median_width_pct": pl.Float64,
}


def summary_table(intervals: pl.DataFrame, widths: pl.DataFrame) -> pl.DataFrame:
    """Counts per outer fold, then over all municipalities (fold empty). Names no municipality.

    A Stats SA total is inside when low <= total <= high, on the rounded ends. Width is
    (high - low) / the unrounded estimate. The fold rows stay private (W11).
    """
    flagged = intervals.with_columns(
        (pl.col("statssa_total") < pl.col("interval_low")).alias("is_below"),
        (pl.col("statssa_total") > pl.col("interval_high")).alias("is_above"),
        ((pl.col("interval_high") - pl.col("interval_low")) / pl.col("predicted")).alias("w"),
    )
    by_fold = {r["fold"]: r for r in widths.iter_rows(named=True)}

    def row(part: pl.DataFrame, fold: int | None) -> dict[str, object]:
        below, above = int(part["is_below"].sum()), int(part["is_above"].sum())
        width = None if fold is None else by_fold[fold]
        return {
            "fold": fold,
            "municipalities": part.height,
            "calibration_municipalities": None
            if width is None
            else width["calibration_municipalities"],
            "width_log": None if width is None else width["width_log"],
            "inside": part.height - below - above,
            "below": below,
            "above": above,
            "coverage": 1 - (below + above) / part.height,
            "median_width_pct": float(statistics.median(part["w"].to_list())),
        }

    rows = [
        row(flagged.filter(pl.col("fold") == fold), fold)
        for fold in sorted(flagged["fold"].unique().to_list())
    ]
    rows.append(row(flagged, None))
    validated: pl.DataFrame = schemas.NATIONAL_MUNICIPAL_SUMMARY.validate(
        pl.DataFrame(rows, schema=SUMMARY_COLUMNS)
    )
    return validated


def publication_stops(summary: pl.DataFrame) -> list[str]:
    """Why nothing may go into results.md (M25). Empty if the overall counts may.

    Under 30 municipalities one municipality moves the count by more than 3.3 points. If every
    total falls below its interval, or every one above, the counts give each municipality's
    direction. Every total inside stays publishable: the intervals are not published, so
    "inside" gives no direction.
    """
    overall = summary.filter(pl.col("fold").is_null()).row(0, named=True)
    n = int(overall["municipalities"])
    stops = []
    if n < MIN_PUBLIC_MUNICIPALITIES:
        stops.append(f"{n} municipalities, fewer than {MIN_PUBLIC_MUNICIPALITIES}")
    for side in ("below", "above"):
        if int(overall[side]) == n:
            stops.append(f"every one of the {n} municipal totals falls {side} its interval")
    return stops


def fold_diagnostics(intervals: pl.DataFrame) -> list[dict[str, object]]:
    """Per outer fold, the width beside the median absolute municipal log error of the
    published estimates. Private (meta file only): it shows whether a fold's width, set by the
    pilot-setting inner models, is wider or narrower than the T3.2 estimates' own error there.
    """
    errors = intervals.with_columns(
        (pl.col("statssa_total").log() - pl.col("predicted").log()).abs().alias("error")
    )
    return [
        {
            "fold": int(fold),
            "width_log": float(part["width_log"][0]),
            "median_abs_log_error": float(statistics.median(part["error"].to_list())),
        }
        for (fold,), part in errors.sort("fold").group_by(["fold"], maintain_order=True)
    ]


# Running on the stored files ---------------------------------------------------------------


def output_paths(scheme: str) -> tuple[Path, Path, Path, Path]:
    """Intervals, inner predictions, municipal scores and the meta file of one scheme."""
    out = config.PROCESSED_DIR / "predictions"
    stem = f"{OUTPUT_STEM}_{scheme}"
    path = out / f"{stem}.parquet"
    return (
        path,
        out / f"{stem}_calibration.parquet",
        out / f"{stem}_scores.parquet",
        path.with_suffix(".meta.json"),
    )


def constrained_path() -> Path:
    return config.PROCESSED_DIR / "predictions" / f"{CONSTRAINED_STEM}_{CONSTRAINED_SCHEME}.parquet"


def results_key(scheme: str) -> str:
    """The marker key of a national municipal section in docs/results.md."""
    return f"national_municipal:{scheme}"


def _read_census() -> pl.DataFrame:
    path = config.INTERIM_DIR / MUNICIPAL_FILE
    if not path.is_file():
        raise MunicipalNationalError(f"missing {MUNICIPAL_FILE}: run the ingest stage first")
    census = pl.read_parquet(path, columns=["muni_code", "boundary_year", "population"])
    if census["boundary_year"].unique().to_list() != [2020]:
        raise MunicipalNationalError(f"{MUNICIPAL_FILE} is not on 2020 boundaries")
    if census["muni_code"].dtype != pl.String:
        raise MunicipalNationalError("municipality codes must be strings")
    return census.select("muni_code", pl.col("population").alias("census_total"))


def _read_wards() -> pl.DataFrame:
    from wardpop.wards import ward_table_path

    path = ward_table_path(2020)
    if not path.is_file():
        raise MunicipalNationalError("no 2020 ward table: run the ingest stage first")
    # Geometry never leaves the file: only attribute columns are read.
    wards = pl.read_parquet(
        path, columns=["ward_id", "boundary_year", "muni_code", "district_code"]
    )
    if wards["boundary_year"].unique().to_list() != [2020]:
        raise MunicipalNationalError("the ward table is not on 2020 boundaries")
    return wards


def _check_intervals_run(scheme: str, predictions_sha256: str) -> str:
    """The ward intervals (T4.1) must wrap the same estimates; returns their method hash."""
    from wardpop.models import quantile

    meta_path = quantile.output_paths(scheme)[3]
    if not meta_path.is_file():
        raise MunicipalNationalError(
            f"no national ward intervals for {scheme}: run "
            f"`uv run wardpop train --model national-intervals --scheme {scheme}` first"
        )
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("national_predictions_sha256") != predictions_sha256:
        raise MunicipalNationalError(
            "the ward intervals were made around other national estimates: rerun them first"
        )
    if meta.get("method_sha256") != config.NATIONAL_INTERVAL_SHA256:
        raise MunicipalNationalError("the ward intervals did not come from the method of M28")
    return str(meta["method_sha256"])


@dataclass(frozen=True)
class MunicipalRun:
    summary: pl.DataFrame
    meta: dict[str, object]
    path: Path


def run_national_municipal(scheme: str, fit: Fitter | None = None) -> MunicipalRun:
    """Inner predictions, widths, municipal intervals, the summary and, for the published
    scheme, the constrained ward estimates. Written to data/processed only."""
    from wardpop.evaluate import errors
    from wardpop.models import gbm, tuning

    if fit is not None and not ALLOW_TEST_FITTER:
        raise MunicipalNationalError(
            "a stand-in inner model is for tests only: municipal widths come from the fixed "
            "pilot settings (decision M29)"
        )
    if scheme not in SCHEMES:
        raise MunicipalNationalError(
            f"national municipal intervals run on {', '.join(SCHEMES)}, not {scheme!r}: random "
            "folds split every district (decisions M28, M29)"
        )
    sha = method_sha256()
    if sha != config.NATIONAL_MUNICIPAL_SHA256:
        raise MunicipalNationalError(
            f"the municipal method in the code is not the one fixed in decision M29 (hash "
            f"{sha[:12]}, fixed {config.NATIONAL_MUNICIPAL_SHA256[:12]})"
        )
    hashes = gbm.data_hashes()
    try:
        stored = errors.load_predictions(scheme, hashes)
    except errors.ErrorsError as err:
        raise MunicipalNationalError(str(err)) from err
    predictions_sha = _sha256(errors.predictions_path(scheme))
    interval_sha = _check_intervals_run(scheme, predictions_sha)
    table = tuning.load_national_table(scheme).drop_nulls(scheme)
    if set(stored["ward_id"].to_list()) != set(table["ward_id"].to_list()):
        raise MunicipalNationalError("the stored estimates cover other wards than the features")
    folds = stored.select("ward_id", "fold").join(
        table.select("ward_id", pl.col(scheme).cast(pl.Int8).alias("table_fold")),
        on="ward_id",
        validate="1:1",
    )
    if (folds["fold"] != folds["table_fold"]).any():
        raise MunicipalNationalError("a stored estimate's fold is not its fold in the folds file")
    census = _read_census()
    wards = _read_wards()
    population = table.select("ward_id", TARGET)

    fits = 0
    inner = gbm_fitter if fit is None else fit

    def counted(train: pl.DataFrame) -> Callable[[pl.DataFrame], list[float]]:
        nonlocal fits
        fits += 1
        return inner(train)

    calibration = calibrate(table, scheme, counted)
    try:
        widths, scores = municipal.calibration_widths(calibration, wards, population, LEVEL)
    except municipal.MunicipalError as err:
        raise MunicipalNationalError(str(err)) from err
    estimates = stored.select("ward_id", "fold", "predicted")
    intervals = national_intervals(estimates, wards, population, widths, scheme)
    check_census_totals(
        intervals.select("muni_code", pl.col("statssa_total").alias("actual")), census
    )
    if sorted(scores["muni_code"].unique().to_list()) != intervals["muni_code"].to_list():
        raise MunicipalNationalError("the calibration and the estimates cover other municipalities")
    if sorted(census["muni_code"].to_list()) != intervals["muni_code"].to_list():
        raise MunicipalNationalError("the estimates do not cover every census municipality")
    summary = summary_table(intervals, widths)
    stops = publication_stops(summary)

    keys = (pl.lit(2020, dtype=pl.Int16).alias("boundary_year"), pl.lit(scheme).alias("scheme"))
    calibration_out: pl.DataFrame = schemas.NATIONAL_MUNICIPAL_CALIBRATION.validate(
        calibration.with_columns(*keys).select(*schemas.NATIONAL_MUNICIPAL_CALIBRATION.columns)
    )
    scores_out: pl.DataFrame = schemas.NATIONAL_MUNICIPAL_SCORES.validate(
        scores.with_columns(*keys).select(*schemas.NATIONAL_MUNICIPAL_SCORES.columns)
    )
    constrained_out: pl.DataFrame | None = None
    constrained_munis = None
    if scheme == CONSTRAINED_SCHEME:
        with_munis = estimates.join(
            wards.select("ward_id", "muni_code"), on="ward_id", how="left", validate="1:1"
        )
        try:
            scaled = constrain.constrain(with_munis, census)
            constrained_munis = constrain.check_sums(scaled)
        except constrain.ConstrainError as err:
            raise MunicipalNationalError(str(err)) from err
        constrained_out = schemas.NATIONAL_CONSTRAINED.validate(
            scaled.with_columns(*keys).select(*schemas.NATIONAL_CONSTRAINED.columns)
        )
        if not constrained_out["predicted"].equals(estimates.sort("ward_id")["predicted"]):
            raise MunicipalNationalError("the constrained variant changed a model estimate")

    paths = output_paths(scheme)
    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T4.3",
        "scheme": scheme,
        "level": LEVEL,
        "municipalities": intervals.height,
        "wards": int(intervals["wards"].sum()),
        "method_sha256": sha,
        "method": method_document(),
        "fixed_fitter": fit is None,
        "inner_fits": fits,
        **hashes,
        "national_predictions_sha256": predictions_sha,
        "interval_method_sha256": interval_sha,
        "census_sha256": _sha256(config.INTERIM_DIR / MUNICIPAL_FILE),
        "municipal_code_sha256": _sha256(Path(__file__)),
        "constrained_municipalities": constrained_munis,
        "publication_stops": stops,
        "summary": summary.to_dicts(),
        "fold_diagnostics": fold_diagnostics(intervals),
    }
    paths[0].parent.mkdir(parents=True, exist_ok=True)
    intervals.write_parquet(paths[0])
    calibration_out.write_parquet(paths[1])
    scores_out.write_parquet(paths[2])
    if constrained_out is not None:
        constrained_out.write_parquet(constrained_path())
    paths[3].write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return MunicipalRun(summary, meta, paths[0])


# results.md --------------------------------------------------------------------------------


def withheld_markdown(scheme: str) -> str:
    """The results.md section while the run records a publication stop (M25, M29, W17).

    It names the stop by its decisions only. The stop's own reasons carry counts or an
    outcome all on one side, which is what the stop withholds, so they stay in the private
    meta file.
    """
    parts = [
        "The municipal run recorded a publication stop (decisions M25, M29), so this summary is "
        "withheld."
    ]
    if scheme == CONSTRAINED_SCHEME:
        parts.append(
            "`municipality_estimates_2022.csv` and `.parquet` are left out of the release too. "
            "The ward files are still released (decision W17)."
        )
    parts.append(
        "No count is given here: a small count, or an outcome all on one side, could single "
        "out a municipality."
    )
    return " ".join(parts)


def summary_markdown(run: MunicipalRun) -> str:
    """The public summary: overall counts only (W11). While M25 or M29 stops publication, a
    short withheld section instead, with no count, so `wardpop all` goes on to the export and
    its ward-only release (W17)."""
    stops = run.meta["publication_stops"]
    assert isinstance(stops, list)
    scheme = str(run.meta["scheme"])
    if stops:
        return withheld_markdown(scheme)
    pct = f"{100 * LEVEL:.0f}%"
    overall = run.summary.filter(pl.col("fold").is_null()).row(0, named=True)
    n = overall["municipalities"]
    parts = [
        f"| Municipalities | Stats SA total inside the {pct} interval | Below the interval "
        "| Above the interval | Median width, % of the estimate |",
        "|---|---|---|---|---|",
        f"| {n} | {overall['inside']} | {overall['below']} | {overall['above']} "
        f"| {100 * overall['median_width_pct']:.0f}% |",
        "",
        f"Stats SA's municipal total falls inside the {pct} interval for {overall['inside']} of "
        f"{n} municipalities ({100 * overall['coverage']:.1f}%). This was measured in held-out "
        f"{HELD_OUT[scheme]}, not guaranteed, and has no target (decision M29).",
        "",
        "These counts are for the whole country only, with no fold or province row and no "
        f"ranking (decisions W11, W3). With {n} municipalities, one municipality moves coverage "
        f"by about {100 / n:.1f} points.",
        "",
    ]
    if scheme == CONSTRAINED_SCHEME:
        parts += [
            f"Each municipality's model estimate, its {pct} interval and Stats SA's figure are "
            "published in `municipality_estimates_2022`, sorted by municipality code (decisions "
            "W13, W16).",
            "",
        ]
    constrained = run.meta.get("constrained_municipalities")
    if constrained:
        parts += [
            f"The constrained ward figures add up to the Census 2022 total, rounded to whole "
            f"people, in every one of the {constrained} municipalities (checked by the run).",
            "",
        ]
    parts.append(
        "The interval covers model error only. It does not cover uncertainty in Stats SA's "
        "figures or in the census itself. A difference between a model estimate and a Stats SA "
        "total shows that two methods disagree. It does not show which is closer."
    )
    return "\n".join(parts)
