"""Figure B from the stored files: which wards to extract, then predict, judge and release."""

import json
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from wardpop import config
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.models.tuning import Setting
from wardpop.newwards import build as b
from wardpop.newwards import pieces as pc
from wardpop.newwards.build import log_run
from wardpop.newwards.evaluate import Marks
from wardpop.newwards.features import FEATURES, FEATURES_META, selection, ward_folds
from wardpop.newwards.model import (
    LEVEL,
    MODEL,
    SCHEME,
    judge_municipal,
    judge_reproduction,
    model_table,
    predict_rows,
)
from wardpop.newwards.release import remove_release, write_release
from wardpop.wards import read_wards

PUBLISHED = Path("v1.0.0") / "ward_estimates_2022.parquet"  # the release of 24 December 2026


def _folds(interim: Path) -> pl.DataFrame:
    """ward_id, fold of every changed 2026 ward."""
    stored = pl.read_parquet(config.PROCESSED_DIR / "folds.parquet")
    return ward_folds(
        pl.read_parquet(interim / b.WEIGHTS),
        pl.read_parquet(interim / pc.UNCHANGED),
        stored.select("ward_id", pl.col(SCHEME).alias("fold")),
    )


def wards_to_extract(interim: Path) -> pl.DataFrame:
    """Changed 2026 wards that one fold can predict, as rows of the ward table."""
    ids = _folds(interim).drop_nulls("fold")["ward_id"].to_list()
    return read_wards(2026, interim).filter(pl.col("ward_id").is_in(ids)).sort("ward_id")


@dataclass(frozen=True)
class Refit:
    """The stored models' inputs, and N7: the models reproduce what was published for 2020."""

    table: pl.DataFrame
    chosen: dict[int, Setting]
    adjustments: dict[int, float]
    published: pl.DataFrame
    marks: Marks


def refit(release_dir: Path) -> Refit:
    from wardpop.models import quantile, tuning

    stored, chosen, _ = quantile._stored_inputs(SCHEME)
    table = tuning.load_national_table(SCHEME).drop_nulls(SCHEME)
    meta = json.loads(quantile.output_paths(SCHEME)[3].read_text(encoding="utf-8"))
    adjustments = {
        int(a["fold"]): float(a["adjustment_log"])
        for a in meta["adjustments"]
        if a["level"] == LEVEL
    }
    published = pl.read_parquet(release_dir / PUBLISHED).select(
        "ward_id", "estimate", "interval_low", "interval_high"
    )
    marks = Marks()
    rows = table.select("ward_id", pl.col(SCHEME).alias("fold"), *MODEL_FEATURES)
    redone = predict_rows(table, rows, chosen, adjustments)
    judge_reproduction(marks, redone, stored.select("ward_id", "predicted"), published)
    return Refit(table, chosen, adjustments, published, marks)


def check_features(interim: Path) -> None:
    """The stored features must be those of today's ward list and shapes."""
    path = interim / FEATURES_META
    if not path.is_file() or json.loads(path.read_text(encoding="utf-8")) != selection(
        wards_to_extract(interim)
    ):
        raise ValueError(
            "the features were made for other wards or shapes: run `new-wards features` again"
        )


def run_model(interim: Path, release_dir: Path) -> tuple[Marks, Path | None]:
    """Predict, judge and write. N7 failing withdraws everything, N8 failing only figure B."""
    fit = refit(release_dir)
    marks, published = fit.marks, fit.published
    if marks.stop:
        log_run("model", marks, interim)
        (interim / MODEL).unlink(missing_ok=True)
        remove_release(release_dir)
        return marks, None
    check_features(interim)
    folds, matches = _folds(interim), pl.read_parquet(interim / pc.UNCHANGED)
    features = pl.read_parquet(interim / FEATURES)
    rows = folds.drop_nulls("fold").join(features, on="ward_id", how="left", validate="1:1")
    if rows["ward_area_km2"].null_count():
        raise ValueError("a ward has no features: run `new-wards features` again")
    redone = predict_rows(fit.table, rows, fit.chosen, fit.adjustments)
    new = model_table(redone, folds, matches, published)
    facts = json.loads((interim / b.FACTS).read_text(encoding="utf-8"))
    munis_2020, munis_2026 = b._munis(2020), b._munis(2026)
    judge_municipal(
        marks,
        new.filter(pl.col("ward_id").is_in(folds["ward_id"].to_list()))
        .join(munis_2026, on="ward_id")
        .select("muni_code", pl.col("model_estimate").alias("estimate")),
        published.filter(~pl.col("ward_id").is_in(matches["ward_id_2020"].to_list()))
        .join(munis_2020, on="ward_id")
        .select("muni_code", "estimate"),
        set(facts["left_out"]),
    )
    marks.lines.append(f"{folds['fold'].null_count()} changed wards span folds, so are left blank")
    log_run("model", marks, interim)
    if marks.stop:
        (interim / MODEL).unlink(missing_ok=True)
    else:
        new.write_parquet(interim / MODEL)
    folder = write_release(
        pl.read_parquet(interim / b.FIGURES),
        pl.read_parquet(interim / b.WEIGHTS),
        pl.read_parquet(interim / "ward_population_2022.parquet").select("ward_id", "population"),
        facts["weak"],
        facts["small"],
        release_dir,
        None if marks.stop else new,
        "withheld",
    )
    return marks, folder
