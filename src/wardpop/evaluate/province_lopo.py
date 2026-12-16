"""Point errors of the national model per held-out province (task G10a, R2 item 1).

Leave one province out holds each province out in turn, so each province's rows here are
scored by a model that never saw any ward of it. Beside each province sits the same province's
median absolute % error on the district-grouped folds, so a change between the two schemes
traces to two figures in one row.

Everything reads the stored national predictions of the two schemes and fits nothing. The
code lives in its own module: `models/tuning.py` is hashed into the stored predictions, so
editing it would make them stale. Nothing here is part of any pinned method hash.

Rows are in province code order, never ordered by an error (decision W3). The sentence under
the table names two provinces with their figures, in the wording of `docs/responsible-ai.md`:
"differ most", never a ranking of the places.
"""

import polars as pl

from wardpop import schemas
from wardpop.evaluate import errors

LOPO = "province_lopo"
DISTRICT = "district_5fold"
MIN_PUBLIC_WARDS = errors.MIN_PUBLIC_WARDS


def _pct(value: float) -> str:
    return f"{100 * value:.1f}%"


def province_error_table(lopo: pl.DataFrame, district: pl.DataFrame) -> pl.DataFrame:
    """One row per province, in code order: leave one province out metrics and the district
    fold median beside them.

    Both inputs have one row per ward with `province_code`, `province`, `muni_code`, `actual`
    and `predicted`, and cover the same wards. A province under `MIN_PUBLIC_WARDS` wards or
    with a single municipality is refused (a median over one municipality is that
    municipality's own error, decision W11).
    """
    if set(lopo["ward_id"].to_list()) != set(district["ward_id"].to_list()):
        raise errors.ErrorsError("the two schemes do not predict the same wards")
    codes = sorted(set(lopo["province_code"].to_list()))
    by_lopo = errors.group_metrics(lopo, "province_code", codes).join(
        errors.province_municipal(lopo), left_on="group", right_on="province_code", how="left"
    )
    by_district = errors.group_metrics(district, "province_code", codes).select(
        "group", pl.col("median_abs_pct_error").alias("district_median_abs_pct_error")
    )
    names = dict(lopo.select("province_code", "province").unique().iter_rows())
    table = (
        by_lopo.join(by_district, on="group", how="left", validate="1:1")
        .with_columns(
            pl.col("group").alias("province_code"),
            pl.col("group").replace_strict(names, return_dtype=pl.String).alias("province"),
        )
        .select(
            "province_code",
            "province",
            "wards",
            "median_abs_pct_error",
            "mean_signed_log_error",
            "municipalities",
            "median_abs_municipal_error",
            "district_median_abs_pct_error",
        )
    )
    small = table.filter(pl.col("wards") < MIN_PUBLIC_WARDS)
    if small.height:
        raise errors.ErrorsError(
            f"{small.height} provinces have fewer than {MIN_PUBLIC_WARDS} wards"
        )
    single = table.filter(pl.col("municipalities") < 2)
    if single.height:
        raise errors.ErrorsError(f"{single.height} provinces hold a single municipality")
    validated: pl.DataFrame = schemas.PROVINCE_LOPO_ERRORS.validate(table)
    return validated


def named_provinces_sentence(table: pl.DataFrame) -> str:
    """Two provinces named with their figures: the largest median difference when held out,
    and the largest increase against district folds. Ties go to the lower province code."""
    rows = list(table.iter_rows(named=True))
    largest = max(rows, key=lambda r: r["median_abs_pct_error"])
    grown = max(rows, key=lambda r: r["median_abs_pct_error"] - r["district_median_abs_pct_error"])
    change = grown["median_abs_pct_error"] - grown["district_median_abs_pct_error"]
    first = (
        f"With the province held out, model estimates and Stats SA's figures differ most in "
        f"{largest['province']} (median {_pct(largest['median_abs_pct_error'])}, "
        f"mean signed log error {largest['mean_signed_log_error']:+.3f})."
    )
    if change <= 0:
        return first + " No province differs more than it does on district folds."
    second = (
        f" The difference grows most against district folds in {grown['province']}, from "
        f"{_pct(grown['district_median_abs_pct_error'])} to "
        f"{_pct(grown['median_abs_pct_error'])} ({100 * change:+.1f} points)."
    )
    return first + second


def province_error_markdown(table: pl.DataFrame) -> str:
    """The table and the sentence for results.md."""
    lines = [
        "| Held-out province | Wards | Median abs. % error | Mean signed log error "
        "| Municipalities | Median abs. municipal % error "
        "| Median abs. % error, district folds |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in table.iter_rows(named=True):
        lines.append(
            f"| {r['province']} | {r['wards']} | {_pct(r['median_abs_pct_error'])} "
            f"| {r['mean_signed_log_error']:+.3f} | {r['municipalities']} "
            f"| {_pct(r['median_abs_municipal_error'])} "
            f"| {_pct(r['district_median_abs_pct_error'])} |"
        )
    return "\n".join(
        [
            "By held-out province, in province code order, from the same out-of-fold "
            "predictions. Each province is scored by a model that trained on no ward of it. "
            "The last column is the same province's median on the district-grouped folds. "
            "Municipal error sums each municipality's estimates and compares the sum with "
            "Stats SA's summed ward figures; only the median over a province's municipalities "
            "is shown (decision W11).",
            "",
            *lines,
            "",
            named_provinces_sentence(table),
            "",
            "A difference between a model estimate and Stats SA's figure shows that two methods "
            "disagree. It does not show which is closer.",
        ]
    )


def _ward_table(scheme: str, population: pl.DataFrame, groups: pl.DataFrame) -> pl.DataFrame:
    keys = ["ward_id", "boundary_year"]
    predictions = errors.load_predictions(scheme, errors.data_hashes())
    table = (
        predictions.select(*keys, "predicted")
        .join(population, on=keys, how="left", validate="1:1")
        .join(groups, on=keys, how="left", validate="1:1")
    )
    for column in ("actual", "province_code", "province", "muni_code"):
        if table[column].null_count():
            raise errors.ErrorsError(
                f"{table[column].null_count()} predicted wards have no {column}"
            )
    return table.sort("ward_id")


def province_lopo_markdown() -> str:
    """The per-province section, from the stored predictions of both schemes (each refused if
    made from other data). Needs the district-fold national model to have run."""
    population, groups = errors.load_population(), errors.load_ward_groups()
    lopo = _ward_table(LOPO, population, groups)
    district = _ward_table(DISTRICT, population, groups)
    return province_error_markdown(province_error_table(lopo, district))
