"""Feature contributions (SHAP values) of the national model, out-of-fold (task T3.3, M10).

The module is not called `shap` so it never shadows the `shap` package. It does not use that
package: LightGBM computes the same tree SHAP values itself with `predict(pred_contrib=True)`.
For each ward that call returns one contribution per feature and, last, a base value (the
model's expected output). Base value plus contributions equals the model's raw output, here
the predicted log density.

Out-of-fold. On the district-grouped folds every ward is held out by exactly one outer fold.
For outer fold k this module refits the setting that fold's nested search chose (stored by
T3.2) on the other folds' wards, and explains only fold k's wards with it. So a ward's
contributions come from the one model that never trained on it or on its district (M2).

Before anything is explained, each refitted model must reproduce the stored T3.2 prediction
of every ward it explains to a relative 1e-9, so the explained model is the published one.

Two figures' data come out (`summary`):

1. Mean absolute contribution per feature, and per group of `ablation.FEATURE_GROUPS`. A
   group's value for a ward is the sum of its features' contributions, which SHAP allows
   because contributions add up; its mean absolute value is the group's figure.
2. The group figure per outer fold. The pooled figure mixes five different models (each fold
   chooses its own setting under M24). If one group carries the estimate in one fold only, the
   pooled mean hides it; per fold it shows whether the five models agree.

Every value is in log density. A contribution of 0.1 moves a ward's estimate by about 10%.
Per-ward rows are private and stay in `data/processed/contributions/` (O2, P8).
"""

import datetime
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl

from wardpop import config, schemas
from wardpop.ee.feature_groups import MODEL_FEATURES
from wardpop.evaluate import ablation
from wardpop.evaluate.ablation import FEATURE_GROUPS, check_groups
from wardpop.models import baselines, gbm, tuning
from wardpop.models.baselines import TARGET

SCHEME = "district_5fold"
OUTPUT_DIR = "contributions"
SUM_TOLERANCE = 1e-9  # base plus contributions against the raw output, in log density
REPRODUCE_TOLERANCE = 1e-9  # refitted against stored predictions, relative (as M22)
SETTING_COLUMNS = (
    "candidate",
    "max_depth",
    "num_leaves",
    "min_data_in_leaf",
    "learning_rate",
    "rounds",
    "feature_fraction",
    "bagging_fraction",
    "lambda_l2",
)


class ContributionsError(ValueError):
    """The contributions cannot be computed on these inputs, or a model would explain a ward
    it trained on."""


@dataclass(frozen=True)
class Explained:
    wards: pl.DataFrame  # one row per ward: fold, base value, contribution sum, raw, predicted
    contributions: pl.DataFrame  # one row per ward and feature
    trained_on: Mapping[int, frozenset[str]]  # outer fold -> wards its model trained on


def chosen_settings(search: pl.DataFrame) -> dict[int, tuning.Setting]:
    """The winning setting of each outer fold, rebuilt from a stored search table."""
    winners = search.filter(pl.col("selected")).sort("outer_fold")
    folds = winners["outer_fold"].to_list()
    if len(folds) != len(set(folds)) or not folds:
        raise ContributionsError("the search table needs exactly one winner per outer fold")
    return {
        int(r["outer_fold"]): tuning.Setting(
            candidate=int(r["candidate"]),
            max_depth=int(r["max_depth"]),
            num_leaves=int(r["num_leaves"]),
            min_data_in_leaf=int(r["min_data_in_leaf"]),
            learning_rate=float(r["learning_rate"]),
            rounds=int(r["rounds"]),
            feature_fraction=float(r["feature_fraction"]),
            bagging_fraction=float(r["bagging_fraction"]),
            lambda_l2=float(r["lambda_l2"]),
        )
        for r in winners.select(*SETTING_COLUMNS, "outer_fold").iter_rows(named=True)
    }


def _split(rows: pl.DataFrame, scheme: str, fold: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The training wards and the held-out wards of one outer fold."""
    return (
        rows.filter(pl.col(scheme) != fold),
        rows.filter(pl.col(scheme) == fold).sort("ward_id"),
    )


def _check_apart(train: pl.DataFrame, held_out: pl.DataFrame) -> None:
    """Refuse a training set that holds a held-out ward or a held-out district."""
    if set(train["ward_id"].to_list()) & set(held_out["ward_id"].to_list()):
        raise ContributionsError("a fold model would explain a ward it trained on")
    if set(train["district_code"].to_list()) & set(held_out["district_code"].to_list()):
        raise ContributionsError("a fold model would explain a district it trained on")


def group_of(groups: Mapping[str, Sequence[str]] = FEATURE_GROUPS) -> dict[str, str]:
    """Feature name to group key."""
    return {feature: key for key, members in groups.items() for feature in members}


def explain_out_of_fold(
    table: pl.DataFrame, chosen: Mapping[int, tuning.Setting], scheme: str = SCHEME
) -> Explained:
    """Contributions for every ward, each from the fold model that held it out.

    `table` has `ward_id`, `district_code`, the population, ward area, every allowed feature
    and the scheme's fold column.
    """
    rows = table.drop_nulls(scheme)
    folds: list[int] = sorted(rows[scheme].unique().to_list())
    if sorted(chosen) != folds:
        raise ContributionsError(f"settings for folds {sorted(chosen)}, table has folds {folds}")
    groups = group_of()
    ward_parts, long_parts = [], []
    trained_on: dict[int, frozenset[str]] = {}
    for fold in folds:
        train, held_out = _split(rows, scheme, fold)
        _check_apart(train, held_out)
        setting = chosen[fold]
        booster = gbm.fit_fold(
            train.select("ward_id", TARGET, *MODEL_FEATURES), setting.params(), setting.rounds
        )
        if booster.feature_name() != list(MODEL_FEATURES):
            raise ContributionsError("a fold model was trained on other features than the list")
        trained_on[fold] = frozenset(train["ward_id"].to_list())
        matrix = gbm._matrix(held_out)
        raw = np.asarray(booster.predict(matrix, raw_score=True), dtype=float)
        contrib = np.asarray(booster.predict(matrix, pred_contrib=True), dtype=float)
        if contrib.shape != (held_out.height, len(MODEL_FEATURES) + 1):
            raise ContributionsError(f"unexpected contribution shape {contrib.shape}")
        features, base = contrib[:, :-1], contrib[:, -1]
        gap = np.abs(features.sum(axis=1) + base - raw)
        if gap.size and float(gap.max()) > SUM_TOLERANCE:
            raise ContributionsError(f"contributions miss the raw output by {gap.max():.3g}")
        area = held_out["ward_area_km2"].to_numpy()
        n = held_out.height
        ward_parts.append(
            pl.DataFrame(
                {
                    "ward_id": held_out["ward_id"],
                    "fold": pl.Series([fold] * n, dtype=pl.Int8),
                    "base_value": base,
                    "contribution_sum": features.sum(axis=1),
                    "raw_prediction": raw,
                    "predicted": np.exp(raw) * area,
                }
            )
        )
        ids = held_out["ward_id"].to_list()
        long_parts.append(
            pl.DataFrame(
                {
                    "ward_id": [w for w in ids for _ in MODEL_FEATURES],
                    "fold": pl.Series([fold] * n * len(MODEL_FEATURES), dtype=pl.Int8),
                    "feature": list(MODEL_FEATURES) * n,
                    "group": [groups[f] for f in MODEL_FEATURES] * n,
                    "value": matrix.reshape(-1),
                    "contribution": features.reshape(-1),
                }
            ).with_columns(pl.col("value").fill_nan(None))
        )
    return Explained(
        wards=pl.concat(ward_parts).sort("ward_id"),
        contributions=pl.concat(long_parts).sort("ward_id", "feature"),
        trained_on=trained_on,
    )


def check_reproduces(wards: pl.DataFrame, stored: pl.DataFrame) -> float:
    """The largest relative difference from the stored predictions, refused above 1e-9."""
    joined = wards.select("ward_id", "fold", "predicted").join(
        stored.select("ward_id", pl.col("fold").alias("stored_fold"), "stored"),
        on="ward_id",
        how="full",
        coalesce=True,
    )
    if joined["predicted"].null_count() or joined["stored"].null_count():
        raise ContributionsError("the explained wards are not the stored predictions' wards")
    if (joined["fold"] != joined["stored_fold"]).any():
        raise ContributionsError("a ward is explained by another fold than it was predicted in")
    relative = (joined["predicted"] - joined["stored"]).abs() / joined["stored"]
    worst = float(relative.max() or 0.0)  # type: ignore[arg-type]
    if worst > REPRODUCE_TOLERANCE:
        raise ContributionsError(
            f"the refitted fold models differ from the stored predictions by up to {worst:.3g} "
            "(relative): they are not the published model"
        )
    return worst


def summary(contributions: pl.DataFrame) -> pl.DataFrame:
    """The data for the two figures (see the module docstring)."""
    by_feature = (
        contributions.group_by("feature", "group")
        .agg(
            pl.len().cast(pl.Int64).alias("wards"),
            pl.col("contribution").abs().mean().alias("mean_abs_contribution"),
        )
        .with_columns(pl.lit("feature").alias("level"), pl.lit(None, dtype=pl.Int8).alias("fold"))
    )
    per_ward_group = contributions.group_by("ward_id", "fold", "group").agg(
        pl.col("contribution").sum()
    )
    by_group = (
        per_ward_group.group_by("group")
        .agg(
            pl.len().cast(pl.Int64).alias("wards"),
            pl.col("contribution").abs().mean().alias("mean_abs_contribution"),
        )
        .with_columns(
            pl.lit("group").alias("level"),
            pl.lit(None, dtype=pl.Int8).alias("fold"),
            pl.lit(None, dtype=pl.String).alias("feature"),
        )
    )
    by_fold = (
        per_ward_group.group_by("fold", "group")
        .agg(
            pl.len().cast(pl.Int64).alias("wards"),
            pl.col("contribution").abs().mean().alias("mean_abs_contribution"),
        )
        .with_columns(
            pl.lit("group_by_fold").alias("level"), pl.lit(None, dtype=pl.String).alias("feature")
        )
    )
    columns = schemas.CONTRIBUTION_SUMMARY.columns
    level_order = {"feature": 0, "group": 1, "group_by_fold": 2}
    combined = pl.concat([part.select(*columns) for part in (by_feature, by_group, by_fold)])
    ordered = combined.sort(
        pl.col("level").replace_strict(level_order, return_dtype=pl.Int8),
        pl.col("fold"),
        pl.col("mean_abs_contribution"),
        pl.col("group"),
        pl.col("feature"),
        descending=[False, False, True, False, False],
        nulls_last=False,
    )
    validated: pl.DataFrame = schemas.CONTRIBUTION_SUMMARY.validate(ordered)
    return validated


# Running on the stored files ---------------------------------------------------------------


def search_path(scheme: str = SCHEME) -> Path:
    return config.PROCESSED_DIR / "predictions" / f"gbm_national_{scheme}_search.parquet"


@dataclass(frozen=True)
class ContributionsRun:
    summary: pl.DataFrame
    meta: dict[str, object]
    path: Path


def run_contributions() -> ContributionsRun:
    """Explain the stored national model on the district folds, out-of-fold, and summarise."""
    from wardpop.evaluate import errors

    check_groups()
    procedure_sha = ablation.procedure_sha256(config.NATIONAL_SEARCH_SHA256)
    if procedure_sha != ablation.PROCEDURE_SHA256:
        raise ContributionsError(
            f"the feature groups are not the ones fixed in decision M26 (hash "
            f"{procedure_sha[:12]}, fixed {ablation.PROCEDURE_SHA256[:12]})"
        )
    hashes = gbm.data_hashes()
    stored = errors.load_predictions(SCHEME, hashes)
    path = search_path()
    if not path.is_file():
        raise ContributionsError(f"no stored search table for {SCHEME}: rerun the national model")
    search: pl.DataFrame = schemas.NATIONAL_SEARCH.validate(pl.read_parquet(path))
    chosen = chosen_settings(search.filter(pl.col("scheme") == SCHEME))
    fixed = {s.candidate: s for s in tuning.search_settings()}
    for fold, setting in chosen.items():
        if fixed.get(setting.candidate) != setting:
            raise ContributionsError(f"fold {fold}'s stored setting is not in the fixed search")
    table = tuning.load_national_table(SCHEME)
    explained = explain_out_of_fold(table, chosen)
    worst = check_reproduces(
        explained.wards, stored.select("ward_id", "fold", pl.col("predicted").alias("stored"))
    )
    keys = (pl.lit(2020, dtype=pl.Int16).alias("boundary_year"), pl.lit(SCHEME).alias("scheme"))
    wards: pl.DataFrame = schemas.WARD_CONTRIBUTIONS.validate(
        explained.wards.with_columns(*keys).select(*schemas.WARD_CONTRIBUTIONS.columns)
    )
    contributions: pl.DataFrame = schemas.FEATURE_CONTRIBUTIONS.validate(
        explained.contributions.with_columns(*keys).select(*schemas.FEATURE_CONTRIBUTIONS.columns)
    )
    figures = summary(contributions)

    out_dir = config.PROCESSED_DIR / OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T3.3",
        "scheme": SCHEME,
        "wards": wards.height,
        "lightgbm_version": lgb.__version__,
        "method": "LightGBM predict(pred_contrib=True), tree SHAP, raw output (log density)",
        "selected": [{"fold": f, "candidate": s.candidate} for f, s in sorted(chosen.items())],
        "largest_relative_difference_from_stored": worst,
        "groups": {key: list(members) for key, members in FEATURE_GROUPS.items()},
        **hashes,
        "national_predictions_sha256": baselines._sha256(errors.predictions_path(SCHEME)),
        "national_search_sha256_file": baselines._sha256(path),
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "contributions_code_sha256": baselines._sha256(Path(__file__)),
        "summary": figures.to_dicts(),
    }
    out = out_dir / f"contributions_{SCHEME}_summary.parquet"
    figures.write_parquet(out)
    wards.write_parquet(out_dir / f"contributions_{SCHEME}_wards.parquet")
    contributions.write_parquet(out_dir / f"contributions_{SCHEME}.parquet")
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return ContributionsRun(figures, meta, out)


# results.md --------------------------------------------------------------------------------


def results_key(scheme: str = SCHEME) -> str:
    return f"contributions:{scheme}"


def contributions_markdown(run: ContributionsRun) -> str:
    """Mean absolute contribution per group, pooled and per fold, and the top ten features."""
    from wardpop.evaluate.ablation import GROUP_LABELS

    figures = run.summary
    groups = figures.filter(pl.col("level") == "group")
    by_fold = figures.filter(pl.col("level") == "group_by_fold")
    folds = sorted(by_fold["fold"].unique().to_list())
    value = {
        (r["fold"], r["group"]): r["mean_abs_contribution"] for r in by_fold.iter_rows(named=True)
    }
    lines = [
        f"Tree SHAP values of the national model, out-of-fold on the district-grouped folds, "
        f"{run.meta['wards']} wards: each ward is explained by the fold model that did not "
        "train on its district. Values are mean absolute contributions to the predicted log "
        "density; 0.1 is about a 10% change in a ward's estimate.",
        "",
        "| Group | All folds | " + " | ".join(f"Fold {f}" for f in folds) + " |",
        "|---|---|" + "---|" * len(folds),
    ]
    for r in groups.iter_rows(named=True):
        per_fold = " | ".join(f"{value[(f, r['group'])]:.3f}" for f in folds)
        lines.append(
            f"| {GROUP_LABELS[r['group']]} | {r['mean_abs_contribution']:.3f} | {per_fold} |"
        )
    top = figures.filter(pl.col("level") == "feature").head(10)
    lines += ["", "| Feature | Group | Mean abs. contribution |", "|---|---|---|"]
    for r in top.iter_rows(named=True):
        lines.append(
            f"| `{r['feature']}` | {GROUP_LABELS[r['group']]} | {r['mean_abs_contribution']:.3f} |"
        )
    return "\n".join(lines)


# Figures -----------------------------------------------------------------------------------

FIGURES_DIR = Path("docs") / "figures"
GROUP_FIGURE = "t33_contributions_by_group.svg"
FOLD_FIGURE = "t33_contributions_by_fold.svg"
BAR_COLOUR = "#2a6f97"  # one hue, dark enough for 4.5:1 on white
FOLD_COLOUR = "#7a7a7a"


def figures_key(scheme: str = SCHEME) -> str:
    return f"contributions-figures:{scheme}"


def summary_path(scheme: str = SCHEME) -> Path:
    return config.PROCESSED_DIR / OUTPUT_DIR / f"contributions_{scheme}_summary.parquet"


def load_summary(scheme: str = SCHEME) -> pl.DataFrame:
    path = summary_path(scheme)
    if not path.is_file():
        raise ContributionsError(
            f"no stored contributions for {scheme}: run `wardpop evaluate --step contributions`"
        )
    stored: pl.DataFrame = schemas.CONTRIBUTION_SUMMARY.validate(pl.read_parquet(path))
    return stored


def draw_figures(figures: pl.DataFrame, out_dir: Path) -> tuple[Path, Path]:
    """The two T3.3 figures (M26), as SVG, from the summary table alone.

    1. Mean absolute contribution per group, all folds pooled: horizontal bars from zero.
    2. The same per outer fold: one dot per fold on a log scale, so the small groups can be
       read beside the building level group, with the pooled value marked.
    Both are aggregates over hundreds of wards and draw no boundary (P8).
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from wardpop.evaluate.ablation import GROUP_LABELS

    groups = figures.filter(pl.col("level") == "group").sort("mean_abs_contribution")
    by_fold = figures.filter(pl.col("level") == "group_by_fold")
    if groups.is_empty() or by_fold.is_empty():
        raise ContributionsError("the summary has no group rows to draw")
    names = groups["group"].to_list()
    labels = [GROUP_LABELS[name] for name in names]
    pooled = groups["mean_abs_contribution"].to_list()
    out_dir.mkdir(parents=True, exist_ok=True)
    with plt.rc_context({"svg.hashsalt": "wardpop-t33", "font.size": 10}):
        metadata: dict[str, str | None] = {"Date": None, "Creator": None}

        fig, ax = plt.subplots(figsize=(9, 4.6))
        ax.barh(labels, pooled, color=BAR_COLOUR)
        for y, value in enumerate(pooled):
            ax.text(value, y, f" {value:.3f}", va="center", fontsize=9)
        ax.set_xlim(0, max(pooled) * 1.15)
        ax.set_xlabel(
            "Mean absolute contribution to predicted log density\n(0.1 is about a 10% change)"
        )
        ax.set_title("Which feature groups move the model estimate\n(out-of-fold, district folds)")
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        group_path = out_dir / GROUP_FIGURE
        fig.savefig(group_path, format="svg", metadata=metadata)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(9, 4.6))
        for y, name in enumerate(names):
            values = by_fold.filter(pl.col("group") == name)["mean_abs_contribution"].to_list()
            ax.scatter(values, [y] * len(values), color=FOLD_COLOUR, s=22, label=None)
        ax.scatter(pooled, range(len(names)), color=BAR_COLOUR, marker="|", s=300, linewidths=2)
        ax.set_yticks(range(len(names)), labels)
        ax.set_xscale("log")
        ax.set_xlabel(
            "Mean absolute contribution, log scale\n"
            "(grey dot: one of the 5 folds; blue bar: all folds pooled)"
        )
        ax.set_title("Do the five fold models agree? (district folds)")
        ax.grid(axis="x", color="#dddddd", linewidth=0.6)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        fig.tight_layout()
        fold_path = out_dir / FOLD_FIGURE
        fig.savefig(fold_path, format="svg", metadata=metadata)
        plt.close(fig)
    return group_path, fold_path


def figures_markdown(paths: Sequence[Path]) -> str:
    """Links to the two figures from docs/results.md, with text alternatives."""
    alts = (
        "Bar chart: mean absolute contribution per feature group, all folds pooled.",
        "Dot plot: mean absolute contribution per feature group for each of the five folds.",
    )
    lines = []
    for path, alt in zip(paths, alts, strict=True):
        lines.append(f"![{alt}](figures/{path.name})")
        lines.append("")
    lines.append(
        "The tables above hold the same numbers as the figures. Figures from "
        "`uv run wardpop evaluate --step figures`, which reads the stored summary only."
    )
    return "\n".join(lines)
