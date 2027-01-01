"""Figure B, steps 1 and 3: the project's model on the 2026 wards, and marks N7 and N8.

An unchanged ward keeps its published estimate. A changed ward is predicted by the models of the
one fold all its 2020 wards belong to, so the models never saw those wards' figures.
"""

import polars as pl

from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.export.pilot import round_interval
from wardpop.models import tuning
from wardpop.models.baselines import TARGET
from wardpop.models.quantile import interval_ends, lightgbm_band, sorted_band
from wardpop.newwards.evaluate import Marks

MODEL = "new_wards_model_2022.parquet"
SCHEME = "district_5fold"
LEVEL = 0.9
REPRODUCE_MAX = 1e-9
INTERVAL_MAX = 1.0
GAP_MEDIAN_MAX = 0.03
GAP_MAX = 0.10
GAP_SHARE_MIN = 0.95


def predict_rows(
    table: pl.DataFrame,
    rows: pl.DataFrame,
    chosen: dict[int, tuning.Setting],
    adjustments: dict[int, float],
) -> pl.DataFrame:
    """ward_id, predicted, low, high for `rows` (ward_id, fold, features), each by its own fold.

    `table` is the 2020 training table with its fold column. No row of fold k trains the models
    that predict fold k.
    """
    out = []
    for fold in sorted(rows["fold"].unique().to_list()):
        train = table.filter(pl.col(SCHEME) != fold).select("ward_id", TARGET, *MODEL_FEATURES)
        target = rows.filter(pl.col("fold") == fold).sort("ward_id")
        features = target.select("ward_id", *MODEL_FEATURES)
        point = tuning.gbm_fitter(train, chosen[fold])(features)
        low, high = sorted_band(lightgbm_band(train)(features), LEVEL)
        areas = target["ward_area_km2"].to_list()
        ends = [
            interval_ends(a, b, adjustments[fold], p, area)[:2]
            for a, b, p, area in zip(low, high, point, areas, strict=True)
        ]
        out.append(
            pl.DataFrame(
                {
                    "ward_id": target["ward_id"],
                    "predicted": point,
                    "low": [e[0] for e in ends],
                    "high": [e[1] for e in ends],
                }
            )
        )
    return pl.concat(out).sort("ward_id")


def judge_reproduction(
    marks: Marks, redone: pl.DataFrame, stored: pl.DataFrame, published: pl.DataFrame
) -> None:
    """N7. `stored`: ward_id, predicted. `published`: ward_id, interval_low, interval_high."""
    both = redone.join(stored.select("ward_id", stored="predicted"), on="ward_id").join(
        published.select("ward_id", "interval_low", "interval_high"), on="ward_id"
    )
    if not both.height == redone.height == stored.height == published.height:
        raise ValueError("the refitted, stored and published wards differ")
    worst = float((both["predicted"] / both["stored"] - 1).abs().max())  # type: ignore[arg-type]
    gap = 0
    for row in both.iter_rows(named=True):
        low, _, high = round_interval(row["low"], row["predicted"], row["high"])
        gap = max(gap, abs(low - row["interval_low"]), abs(high - row["interval_high"]))
    marks.add(
        "N7",
        worst <= REPRODUCE_MAX and gap <= INTERVAL_MAX,
        f"{both.height:,} estimates to {worst:.1e}, interval ends to {gap} people",
    )


def judge_municipal(
    marks: Marks,
    new: pl.DataFrame,
    old: pl.DataFrame,
    left_out: set[str],
) -> pl.DataFrame:
    """N8 over changed wards. `new`: muni_code, estimate (empty where blank); `old` the same."""
    gaps = (
        new.group_by("muni_code")
        .agg(pl.col("estimate").sum().alias("new"), pl.col("estimate").null_count().alias("blank"))
        .join(old.group_by("muni_code").agg(pl.col("estimate").sum().alias("old")), on="muni_code")
    )
    blank = set(gaps.filter(pl.col("blank") > 0)["muni_code"])
    used = (
        gaps.filter((pl.col("blank") == 0) & ~pl.col("muni_code").is_in(sorted(left_out)))
        .with_columns((pl.col("new") / pl.col("old") - 1).abs().alias("gap"))
        .sort("gap", descending=True)
    )
    if used.is_empty():
        raise ValueError("no municipality can be compared for N8")
    median = float(used["gap"].median())  # type: ignore[arg-type]
    inside = int((used["gap"] <= GAP_MAX).sum())
    share = inside / used.height
    marks.add(
        "N8",
        median < GAP_MEDIAN_MAX and share >= GAP_SHARE_MIN,
        f"{used.height} municipalities, median gap {median:.2%}, {inside} ({share:.1%}) within "
        f"10%; left out: {len(left_out)} that took part in a transfer and "
        f"{len(blank - left_out)} others with a blank ward",
    )
    return used


def model_table(
    predictions: pl.DataFrame,
    folds: pl.DataFrame,
    matches: pl.DataFrame,
    published: pl.DataFrame,
) -> pl.DataFrame:
    """ward_id, model_estimate, model_low, model_high, model_note for every 2026 ward."""
    columns = ["ward_id", "model_estimate", "model_low", "model_high"]
    kept = matches.join(published, left_on="ward_id_2020", right_on="ward_id", how="left").select(
        pl.col("ward_id_2026").alias("ward_id"),
        pl.col("estimate").alias("model_estimate"),
        pl.col("interval_low").alias("model_low"),
        pl.col("interval_high").alias("model_high"),
    )
    if kept["model_estimate"].null_count():
        raise ValueError("an unchanged ward has no published estimate")
    rounded = [
        (w, e, lo, hi)
        for w, p, a, b in predictions.select("ward_id", "predicted", "low", "high").iter_rows()
        for lo, e, hi in [round_interval(a, p, b)]
    ]
    whole = {"ward_id": pl.String, **dict.fromkeys(columns[1:], pl.Int64)}
    changed = pl.DataFrame(rounded, schema=whole, orient="row")
    blank = folds.filter(pl.col("fold").is_null()).select("ward_id")
    if set(changed["ward_id"]) != set(folds.drop_nulls("fold")["ward_id"]):
        raise ValueError("the predicted wards are not the wards of one fold")
    return pl.concat(
        [kept.cast(dict(whole)), changed, blank],  # type: ignore[arg-type]
        how="diagonal",
    ).with_columns(
        pl.when(pl.col("model_estimate").is_null()).then(pl.lit("spans_folds")).alias("model_note")
    )
