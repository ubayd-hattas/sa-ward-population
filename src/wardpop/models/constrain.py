"""The constrained variant: ward estimates scaled to Census 2022 municipal totals (M16, M29).

`estimate_constrained` is a derived output column, never a model input. The model estimate
(`estimate`, the out-of-fold national prediction) is made without any census figure (rule 6);
this module only rescales it afterwards, for readers who need ward figures that add up to the
official municipal totals.

For municipality M with Census 2022 total T_M and out-of-fold ward estimates p_i:

1. Unrounded: c_i = p_i x T_M / sum(p). These add up to T_M, a fractional count (decision D5).
2. Whole people: the total is rounded half up, N_M = floor(T_M + 0.5), the rule `round_interval`
   uses for an estimate. N_M is shared out by largest remainder (Hamilton's method): each
   ward first gets floor(p_i x N_M / sum(p)) people, and the people still missing go one each
   to the wards with the largest remainders, ties to the lower ward code. The whole-people
   figures then add up to N_M exactly.

Shares and remainders are worked out with exact fractions of the stored floats, so no rounding
error in floating point can move a person between wards or make a sum miss N_M by one.

No module that trains or scores a model imports this one (a test checks).
"""

import math
from fractions import Fraction

import polars as pl

ROUNDING_RULE = (
    "unrounded: p x T / sum(p) per municipality; whole people: T rounded half up to N = "
    "floor(T + 0.5), shared by largest remainder of p x N / sum(p) in exact fractions, ties to "
    "the lower ward code"
)


class ConstrainError(ValueError):
    """The estimates cannot be scaled to these municipal totals."""


def whole_total(total: float) -> int:
    """A municipal total in whole people, rounded half up (as `round_interval` rounds)."""
    if not (math.isfinite(total) and total >= 0):
        raise ConstrainError(f"a municipal total must be finite and at least 0, got {total}")
    return math.floor(total + 0.5)


def largest_remainder(shares: list[Fraction], total: int, keys: list[str]) -> list[int]:
    """Share `total` whole units in proportion to `shares` (Hamilton's method).

    Each key gets floor(total x share / sum) units; the units left go one each to the largest
    remainders, ties to the smaller key. The result always sums to `total`.
    """
    if len(shares) != len(keys) or not shares:
        raise ConstrainError("need one share per key, and at least one")
    if len(set(keys)) != len(keys):
        raise ConstrainError("keys must be distinct")
    whole = sum(shares, Fraction(0))
    if any(s < 0 for s in shares) or whole <= 0:
        raise ConstrainError("shares must be at least 0 and add up to more than 0")
    quotas = [s * total / whole for s in shares]
    counts = [math.floor(q) for q in quotas]
    left = total - sum(counts)
    order = sorted(range(len(keys)), key=lambda i: (-(quotas[i] - counts[i]), keys[i]))
    for i in order[:left]:
        counts[i] += 1
    return counts


def constrain(estimates: pl.DataFrame, totals: pl.DataFrame) -> pl.DataFrame:
    """Scale each municipality's ward estimates to its census total.

    `estimates` has one row per ward: `ward_id`, `muni_code` and `predicted` (people, above 0).
    `totals` has one row per municipality: `muni_code` and `census_total`. Every municipality
    must appear in both. Returns the estimate rows, sorted by ward, with `census_total`,
    `scale`, `estimate_constrained_unrounded` and `estimate_constrained` (whole people) added;
    `predicted` is left exactly as it came in.

    Whether every ward of a municipality is present is checked by the caller, which has the
    ward table.
    """
    for column in ("ward_id", "muni_code", "predicted"):
        if estimates[column].null_count():
            raise ConstrainError(f"{estimates[column].null_count()} estimates have no {column}")
    if estimates["ward_id"].n_unique() != estimates.height:
        raise ConstrainError("a ward appears twice")
    if totals["muni_code"].n_unique() != totals.height:
        raise ConstrainError("a municipality has two totals")
    predicted = estimates["predicted"].to_list()
    if not all(math.isfinite(p) and p > 0 for p in predicted):
        raise ConstrainError("every ward estimate must be a finite number above 0")
    ward_munis = set(estimates["muni_code"].to_list())
    total_munis = set(totals["muni_code"].to_list())
    if ward_munis - total_munis:
        raise ConstrainError(
            f"{len(ward_munis - total_munis)} municipalities have no census total: "
            f"{sorted(ward_munis - total_munis)[:5]}"
        )
    if total_munis - ward_munis:
        raise ConstrainError(
            f"{len(total_munis - ward_munis)} census totals have no ward estimates: "
            f"{sorted(total_munis - ward_munis)[:5]}"
        )
    census = dict(totals.select("muni_code", "census_total").iter_rows())
    rows = estimates.select("ward_id", "muni_code", "predicted").sort("ward_id")
    whole_by_ward: dict[str, int] = {}
    for (muni,), part in rows.group_by(["muni_code"], maintain_order=True):
        keys = part["ward_id"].to_list()
        shares = [Fraction(p) for p in part["predicted"].to_list()]
        counts = largest_remainder(shares, whole_total(census[muni]), keys)
        whole_by_ward.update(zip(keys, counts, strict=True))
    scaled = (
        estimates.sort("ward_id")
        .join(
            totals.select("muni_code", "census_total"), on="muni_code", how="left", validate="m:1"
        )
        .with_columns(
            (pl.col("census_total") / pl.col("predicted").sum().over("muni_code")).alias("scale")
        )
        .with_columns(
            (pl.col("predicted") * pl.col("scale")).alias("estimate_constrained_unrounded")
        )
    )
    return scaled.with_columns(
        pl.col("ward_id")
        .replace_strict(whole_by_ward, return_dtype=pl.Int64)
        .alias("estimate_constrained")
    )


def check_sums(constrained: pl.DataFrame) -> int:
    """Every municipality's whole-people wards add up to its total rounded half up.

    Returns the number of municipalities checked. Refuses on any miss, however small.
    """
    sums = constrained.group_by("muni_code").agg(
        pl.col("estimate_constrained").sum().alias("wards"),
        pl.col("census_total").first(),
    )
    missed = [muni for muni, wards, total in sums.iter_rows() if wards != whole_total(float(total))]
    if missed:
        raise ConstrainError(
            f"{len(missed)} municipalities do not add up to their census total in whole people"
        )
    return sums.height
