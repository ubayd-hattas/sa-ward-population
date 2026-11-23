"""Pilot municipal intervals and their published summary (decisions M23, W11).

A municipal interval is a range around a municipality's estimate, from estimate / f to
estimate x f. Each held-out Western Cape district D gets one factor f = exp(Q_D), found from
numbers T4.0 already stored, with no new model:

1. Take the calibration rows that set D's ward width (`calibrates_fold` = D). Each is a ward
   outside D, predicted by an inner model trained on neither D nor the ward's own district.
2. Group them by municipality. pred_M is the sum of the inner predictions, actual_M the sum of
   Stats SA's ward figures, which equals the Census 2022 municipal total.
3. Score each municipality once: s_M = |ln(actual_M) - ln(pred_M)|.
4. Q_D is the k-th smallest of the n_D scores, k = ceil((n_D + 1) x 0.9), the same
   split-conformal rank rule as the ward intervals (`conformal_quantile`).
5. Each municipality in D gets est_M x exp(-Q_D) to est_M x exp(Q_D), where est_M is the sum of
   its unrounded out-of-fold ward estimates (T3.0), rounded outward.

The outer out-of-fold residuals are never used: the models behind them were trained on D.

The per-municipality table stays in `data/processed`. Only a summary is published: how many
Stats SA totals fall inside their interval, overall and per district, and the median width.
No municipality is named, and no municipal estimate, interval or difference leaves the laptop.
"""

import datetime
import json
import math
import statistics
from pathlib import Path
from typing import Any

import polars as pl

from wardpop import config, schemas
from wardpop.export.pilot import MIN_LISTED_MUNICIPALITIES, ExportError, round_interval
from wardpop.models.baselines import POPULATION_FILE, TARGET, _sha256
from wardpop.models.conformal import LEVEL, SCHEME, conformal_quantile, log_scores

MIN_WARDS = 2  # a one-ward municipality would be a ward interval under another name
WIDTH_TOLERANCE = 1e-12  # the stored ward widths must come out the same
SCORE_TOLERANCE = 1e-9  # stored ward scores against scores from the population file
INTERVAL_DATA_KEYS = ("folds_file_sha256", "folds_content_sha256", "features_sha256")


class MunicipalError(ValueError):
    """Municipal intervals cannot be computed for these rows."""


# Totals ------------------------------------------------------------------------------------


def municipal_totals(
    rows: pl.DataFrame, wards: pl.DataFrame, population: pl.DataFrame, what: str
) -> pl.DataFrame:
    """Sum `predicted` and Stats SA's figures per municipality.

    `rows` has `ward_id`, `fold` and `predicted`; `wards` has `ward_id`, `muni_code` and
    `district_code` for every ward; `population` has `ward_id` and the population. Every
    municipality in `rows` must have all its wards there, at least `MIN_WARDS`, in one fold.
    """
    if rows["ward_id"].n_unique() != rows.height:
        raise MunicipalError(f"{what}: a ward appears twice")
    joined = rows.join(
        wards.select("ward_id", "muni_code", "district_code"),
        on="ward_id",
        how="left",
        validate="1:1",
    ).join(population.select("ward_id", TARGET), on="ward_id", how="left", validate="1:1")
    for column in ("muni_code", "district_code", TARGET):
        if joined[column].null_count():
            raise MunicipalError(f"{what}: {joined[column].null_count()} wards have no {column}")
    expected = (
        wards.filter(pl.col("muni_code").is_in(joined["muni_code"].unique().to_list()))
        .group_by("muni_code")
        .agg(pl.len().alias("expected"))
    )
    totals = (
        joined.group_by("muni_code")
        .agg(
            pl.col("district_code").n_unique().alias("districts"),
            pl.col("fold").n_unique().alias("folds"),
            pl.col("district_code").first(),
            pl.col("fold").first(),
            pl.len().alias("wards"),
            pl.col("predicted").sum(),
            pl.col(TARGET).sum().alias("actual"),
        )
        .join(expected, on="muni_code", how="left", validate="1:1")
        .sort("muni_code")
    )
    missing = totals.filter(pl.col("wards") != pl.col("expected"))
    if missing.height:
        raise MunicipalError(
            f"{what}: {missing.height} municipalities are missing wards "
            f"({int((missing['expected'] - missing['wards']).sum())} wards in all)"
        )
    small = totals.filter(pl.col("wards") < MIN_WARDS)
    if small.height:
        raise MunicipalError(
            f"{what}: {small.height} municipalities have fewer than {MIN_WARDS} wards"
        )
    split = totals.filter((pl.col("districts") > 1) | (pl.col("folds") > 1))
    if split.height:
        raise MunicipalError(f"{what}: {split.height} municipalities span more than one fold")
    return totals.select("muni_code", "district_code", "fold", "wards", "predicted", "actual")


# Widths ------------------------------------------------------------------------------------


def calibration_widths(
    calibration: pl.DataFrame,
    wards: pl.DataFrame,
    population: pl.DataFrame,
    level: float = LEVEL,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """One municipal width per held-out fold, and the municipal scores behind it.

    Widths: `fold`, `calibration_municipalities`, `width_log`. Scores: `calibrates_fold`,
    `muni_code`, `fold`, `score`. A municipality of the held-out fold never scores for it, and
    every municipality outside it must.
    """
    universe = municipal_totals(
        calibration.unique("ward_id").select("ward_id", "fold", "predicted"),
        wards,
        population,
        "calibration",
    ).select("muni_code", "fold")
    widths, parts = [], []
    for held_out in sorted(calibration["calibrates_fold"].unique().to_list()):
        rows = calibration.filter(pl.col("calibrates_fold") == held_out)
        totals = municipal_totals(
            rows.select("ward_id", "fold", "predicted"),
            wards,
            population,
            f"calibration for fold {held_out}",
        )
        if (totals["fold"] == held_out).any():
            raise MunicipalError(f"fold {held_out} is calibrated by one of its own municipalities")
        outside = sorted(universe.filter(pl.col("fold") != held_out)["muni_code"].to_list())
        if totals["muni_code"].to_list() != outside:
            raise MunicipalError(
                f"fold {held_out}: calibrated by {totals.height} municipalities, "
                f"expected the {len(outside)} outside it"
            )
        scores = log_scores(totals["actual"].to_list(), totals["predicted"].to_list())
        widths.append(
            {
                "fold": held_out,
                "calibration_municipalities": totals.height,
                "width_log": conformal_quantile(scores, level),
            }
        )
        parts.append(
            pl.DataFrame(
                {
                    "calibrates_fold": pl.Series([held_out] * totals.height, dtype=pl.Int8),
                    "muni_code": totals["muni_code"],
                    "fold": totals["fold"].cast(pl.Int8),
                    "score": pl.Series(scores, dtype=pl.Float64),
                }
            )
        )
    frame = pl.DataFrame(
        widths,
        schema={"fold": pl.Int8, "calibration_municipalities": pl.Int64, "width_log": pl.Float64},
    )
    return frame, pl.concat(parts)


# Intervals and summary ---------------------------------------------------------------------


def municipal_intervals(
    estimates: pl.DataFrame,
    wards: pl.DataFrame,
    population: pl.DataFrame,
    widths: pl.DataFrame,
    level: float = LEVEL,
) -> pl.DataFrame:
    """One row per municipality: summed out-of-fold estimates and the rounded interval."""
    totals = municipal_totals(
        estimates.select("ward_id", "fold", "predicted"), wards, population, "estimates"
    ).join(widths.select("fold", "width_log"), on="fold", how="left", validate="m:1")
    if totals["width_log"].null_count():
        raise MunicipalError(f"{totals['width_log'].null_count()} municipalities have no width")
    rows = []
    for r in totals.iter_rows(named=True):
        factor = math.exp(r["width_log"])
        try:
            low, estimate, high = round_interval(
                r["predicted"] / factor, r["predicted"], r["predicted"] * factor
            )
        except ExportError as err:
            raise MunicipalError(str(err)) from err
        rows.append(
            {
                "muni_code": r["muni_code"],
                "district_code": r["district_code"],
                "boundary_year": 2020,
                "scheme": SCHEME,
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
    validated: pl.DataFrame = schemas.MUNICIPAL_INTERVALS.validate(frame)
    return validated


def summary_table(intervals: pl.DataFrame, widths: pl.DataFrame) -> pl.DataFrame:
    """Counts per held-out district and over all municipalities. No municipality is named.

    A Stats SA total is inside when low <= total <= high, on the rounded (published) ends.
    Width is (high - low) / estimate, with the unrounded estimate.
    """
    flagged = intervals.with_columns(
        (pl.col("statssa_total") < pl.col("interval_low")).alias("is_below"),
        (pl.col("statssa_total") > pl.col("interval_high")).alias("is_above"),
        ((pl.col("interval_high") - pl.col("interval_low")) / pl.col("predicted")).alias("w"),
    )
    calibration = dict(zip(widths["fold"], widths["calibration_municipalities"], strict=True))

    def row(part: pl.DataFrame, district: str, fold: int | None) -> dict[str, object]:
        below, above = int(part["is_below"].sum()), int(part["is_above"].sum())
        return {
            "district_code": district,
            "fold": fold,
            "municipalities": part.height,
            "calibration_municipalities": None if fold is None else calibration[fold],
            "inside": part.height - below - above,
            "below": below,
            "above": above,
            "coverage": 1 - (below + above) / part.height,
            "median_width_pct": float(statistics.median(part["w"].to_list())),
        }

    rows = []
    for fold in sorted(flagged["fold"].unique().to_list()):
        part = flagged.filter(pl.col("fold") == fold)
        codes = part["district_code"].unique().to_list()
        if len(codes) != 1:
            raise MunicipalError(f"fold {fold} holds {len(codes)} districts, expected one")
        rows.append(row(part, codes[0], fold))
    rows.append(row(flagged, "All", None))
    frame = pl.DataFrame(
        rows,
        schema={
            "district_code": pl.String,
            "fold": pl.Int8,
            "municipalities": pl.Int64,
            "calibration_municipalities": pl.Int64,
            "inside": pl.Int64,
            "below": pl.Int64,
            "above": pl.Int64,
            "coverage": pl.Float64,
            "median_width_pct": pl.Float64,
        },
    )
    validated: pl.DataFrame = schemas.MUNICIPAL_SUMMARY.validate(frame)
    return validated


def median_abs_error(intervals: pl.DataFrame) -> float:
    """Median over municipalities of |summed estimate / Stats SA total - 1|, unrounded."""
    return float(
        statistics.median(
            abs(p / a - 1)
            for p, a in zip(intervals["predicted"], intervals["statssa_total"], strict=True)
        )
    )


def summary_markdown(summary: pl.DataFrame, median_error: float, level: float = LEVEL) -> str:
    """The summary table and the sentences that must stand beside it (decision W11)."""
    pct = f"{100 * level:.0f}%"
    lines = [
        f"| District | Fold | Municipalities | Calibration municipalities "
        f"| Stats SA total inside the {pct} interval | Below the interval | Above the interval |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in summary.iter_rows(named=True):
        if r["fold"] is not None and r["municipalities"] < MIN_LISTED_MUNICIPALITIES:
            continue  # public copy (W9): counted in "All" only
        fold = "" if r["fold"] is None else str(r["fold"])
        calibration = (
            "" if r["calibration_municipalities"] is None else str(r["calibration_municipalities"])
        )
        lines.append(
            f"| {r['district_code']} | {fold} | {r['municipalities']} | {calibration} "
            f"| {r['inside']} | {r['below']} | {r['above']} |"
        )
    overall = summary.filter(pl.col("fold").is_null()).row(0, named=True)
    districts = summary.filter(pl.col("fold").is_not_null()).height
    n = overall["municipalities"]
    return "\n".join(
        [
            *lines,
            "",
            f"Stats SA's municipal total falls inside the {pct} interval for {overall['inside']} "
            f"of {n} municipalities ({100 * overall['coverage']:.1f}%). This was measured in "
            "held-out districts, not guaranteed, and has no target (decision M23). The median "
            f"interval is {100 * overall['median_width_pct']:.0f}% of the estimate wide. The "
            f"median municipal error of the estimates is {100 * median_error:.1f}%.",
            "",
            f"With {n} municipalities in {districts} districts one municipality moves coverage "
            f"by about {100 / n:.0f} points. Cape Town is one municipality and also its own "
            "district, so its width comes only from the smaller municipalities elsewhere.",
            "",
            f"Districts with fewer than {MIN_LISTED_MUNICIPALITIES} municipalities are counted "
            "in the overall figure but not listed on their own, because such a row would "
            "describe one or two named places (decision W11).",
            "",
            "The interval covers model error only. It does not cover uncertainty in Stats SA's "
            "figures or in the census itself. A difference between a model estimate and a Stats "
            "SA total shows that two methods disagree. It does not show which is closer.",
        ]
    )


# Running on the stored files ---------------------------------------------------------------


def check_stored_widths(
    calibration: pl.DataFrame, intervals: pl.DataFrame, population: pl.DataFrame
) -> None:
    """The calibration file must give back the stored ward widths and scores (decision M23)."""
    joined = calibration.join(
        population.select("ward_id", TARGET), on="ward_id", how="left", validate="m:1"
    )
    if joined[TARGET].null_count():
        raise MunicipalError(f"{joined[TARGET].null_count()} calibration wards have no population")
    recomputed = log_scores(joined[TARGET].to_list(), joined["predicted"].to_list())
    if any(abs(a - b) > SCORE_TOLERANCE for a, b in zip(recomputed, joined["score"], strict=True)):
        raise MunicipalError("the calibration scores were made from another population file")
    stored = intervals.group_by("fold").agg(
        pl.col("width_log").n_unique().alias("n"), pl.col("width_log").first()
    )
    if (stored["n"] != 1).any():
        raise MunicipalError("a fold has more than one stored ward width")
    stored_widths = dict(zip(stored["fold"], stored["width_log"], strict=True))
    for fold in sorted(calibration["calibrates_fold"].unique().to_list()):
        width = conformal_quantile(
            calibration.filter(pl.col("calibrates_fold") == fold)["score"].to_list()
        )
        if fold not in stored_widths or abs(width - stored_widths[fold]) > WIDTH_TOLERANCE:
            raise MunicipalError(
                f"fold {fold}: the calibration file does not give the stored ward width"
            )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise MunicipalError(f"missing {path.name}: run `wardpop train` for it first")
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def _two_thousand_twenty(frame: pl.DataFrame, name: str) -> None:
    years = frame["boundary_year"].unique().to_list()
    if years != [2020]:
        raise MunicipalError(f"{name} boundary_year is {years}, expected [2020]")


def run_municipal(scheme: str = SCHEME) -> tuple[pl.DataFrame, dict[str, object], Path]:
    """Municipal widths, intervals and the summary for the pilot, from stored files only."""
    if scheme != SCHEME:
        raise MunicipalError(f"municipal intervals are for the {SCHEME} scheme only (M23)")
    predictions = config.PROCESSED_DIR / "predictions"
    estimates_path = predictions / f"gbm_{scheme}.parquet"
    intervals_path = predictions / f"intervals_{scheme}.parquet"
    calibration_path = predictions / f"intervals_{scheme}_calibration.parquet"
    population_path = config.INTERIM_DIR / POPULATION_FILE
    wards_path = config.INTERIM_DIR / "wards_2020.parquet"
    for path in (estimates_path, intervals_path, calibration_path, population_path, wards_path):
        if not path.is_file():
            raise MunicipalError(f"missing {path.name}: run the stage that writes it first")
    interval_meta = _read_json(intervals_path.with_suffix(".meta.json"))
    model_meta = _read_json(estimates_path.with_suffix(".meta.json"))
    hashes = {
        "estimates_sha256": _sha256(estimates_path),
        "intervals_sha256": _sha256(intervals_path),
        "calibration_sha256": _sha256(calibration_path),
        "population_sha256": _sha256(population_path),
        "wards_sha256": _sha256(wards_path),
    }
    if interval_meta.get("estimates_sha256") != hashes["estimates_sha256"]:
        raise MunicipalError("the stored intervals were made from other model predictions")
    if interval_meta.get("population_sha256") != hashes["population_sha256"]:
        raise MunicipalError(f"{population_path.name} is not the file the intervals used")

    calibration: pl.DataFrame = schemas.CALIBRATION_SCORES.validate(
        pl.read_parquet(calibration_path)
    )
    intervals: pl.DataFrame = schemas.MODEL_INTERVALS.validate(pl.read_parquet(intervals_path))
    estimates: pl.DataFrame = schemas.MODEL_PREDICTIONS.validate(pl.read_parquet(estimates_path))
    population = pl.read_parquet(population_path, columns=["ward_id", "boundary_year", TARGET])
    # Geometry never leaves the file: only attribute columns are read.
    wards = pl.read_parquet(
        wards_path, columns=["ward_id", "boundary_year", "muni_code", "district_code"]
    )
    for frame, name in ((population, "population"), (wards, "wards"), (calibration, "calibration")):
        _two_thousand_twenty(frame, name)
    a = estimates.select("ward_id", "fold", "predicted").sort("ward_id")
    b = intervals.select("ward_id", "fold", "predicted").sort("ward_id")
    if not a.equals(b):
        raise MunicipalError("the stored intervals and model predictions hold different estimates")

    check_stored_widths(calibration, intervals, population)
    widths, scores = calibration_widths(calibration, wards, population)
    table = municipal_intervals(estimates, wards, population, widths)
    calibrated = sorted(scores["muni_code"].unique().to_list())
    if calibrated != table["muni_code"].to_list():
        raise MunicipalError("the calibration and the estimates cover different municipalities")
    summary = summary_table(table, widths)
    median_error = median_abs_error(table)
    model_row = next(
        (r for r in model_meta.get("results", []) if r.get("baseline") == "LightGBM"), None
    )
    if model_row is None or (
        abs(model_row["median_abs_municipal_error"] - median_error) > SCORE_TOLERANCE
    ):
        raise MunicipalError("the municipal error differs from the stored model run")

    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "scheme": scheme,
        "level": LEVEL,
        "municipalities": table.height,
        "wards": int(table["wards"].sum()),
        # The data the intervals were made from, so the export can check the runs belong together.
        **{key: interval_meta.get(key) for key in INTERVAL_DATA_KEYS},
        **hashes,
        "municipal_code_sha256": _sha256(Path(__file__)),
        "widths": widths.to_dicts(),
        "summary": summary.to_dicts(),
        "median_abs_municipal_error": median_error,
    }
    out_dir = config.PROCESSED_DIR / "predictions"
    path = out_dir / f"municipal_{scheme}.parquet"
    table.write_parquet(path)
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return summary, meta, path
