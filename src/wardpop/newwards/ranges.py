"""The splitting range of figure A: bins by share at stake, one conformal limit per bin.

Rules and marks: docs/notes/new-wards-method.md, fixed before any limit was fitted.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import polars as pl

from wardpop.models.conformal import conformal_rank

LEVEL = 0.90
TOP_STAKE = 0.999
MIN_BIN = 200
WIDE_RATIO = 2.0  # high end over low end at which a ward is marked "very uncertain"


class RangeError(ValueError):
    """The calibration wards cannot give a range."""


@dataclass(frozen=True)
class Ranges:
    """Upper edges of every bin but the last (a value equal to an edge is in the lower bin)."""

    edges: tuple[float, ...]
    limits: tuple[float, ...]
    sizes: tuple[int, ...]

    def bin_of(self, stake: float) -> int:
        return next((i for i, edge in enumerate(self.edges) if stake <= edge), len(self.edges))

    def limit(self, stake: float) -> float:
        return self.limits[self.bin_of(stake)]


def score(carried: float, official: float) -> float:
    if official <= 0:
        raise RangeError("a ward with an official figure of 0 has no score")
    return math.inf if carried <= 0 else abs(math.log(carried / official))


def bin_edges(stakes: Sequence[float], min_bin: int = MIN_BIN) -> tuple[float, ...]:
    lower = sorted(s for s in stakes if s < TOP_STAKE)
    m = len(lower)
    if m == 0:
        return ()
    # The last edge is the largest number under TOP_STAKE, so 0.999 and up fall above it.
    last = math.nextafter(TOP_STAKE, 0.0)
    edges = sorted({lower[math.ceil(m / 3) - 1], lower[math.ceil(2 * m / 3) - 1], last})
    while edges:
        sizes = _sizes(stakes, edges)
        small = next((i for i, size in enumerate(sizes) if size < min_bin), None)
        if small is None:
            break
        edges.pop(max(small - 1, 0))  # merge with the bin below, or above for the lowest
    return tuple(edges)


def _sizes(stakes: Sequence[float], edges: Sequence[float]) -> list[int]:
    sizes = [0] * (len(edges) + 1)
    for s in stakes:
        sizes[next((i for i, edge in enumerate(edges) if s <= edge), len(edges))] += 1
    return sizes


def fit(
    stakes: Sequence[float], scores: Sequence[float], level: float = LEVEL, min_bin: int = MIN_BIN
) -> Ranges:
    if len(stakes) != len(scores) or not stakes:
        raise RangeError("stakes and scores must be equally long and not empty")
    edges = bin_edges(stakes, min_bin)
    shell = Ranges(edges, (), ())
    grouped: list[list[float]] = [[] for _ in range(len(edges) + 1)]
    for stake, value in zip(stakes, scores, strict=True):
        grouped[shell.bin_of(stake)].append(value)
    limits = []
    for values in grouped:
        limit = sorted(values)[conformal_rank(len(values), level) - 1]
        if math.isinf(limit):
            raise RangeError("too many wards were carried to 0 for a finite range")
        limits.append(limit)
    return Ranges(edges, tuple(limits), tuple(len(v) for v in grouped))


def held_out(wards: pl.DataFrame, group: str) -> pl.DataFrame:
    """Each group's wards against limits fitted on the other groups.

    `wards` holds ward_id, stake, score, signed (log carried over official) and `group`. Adds
    bin, limit, covered, and side ("inside", "official_below", "official_above").
    """
    parts = []
    for value in sorted(wards[group].unique()):
        rest = wards.filter(pl.col(group) != value)
        ranges = fit(rest["stake"].to_list(), rest["score"].to_list())
        part = wards.filter(pl.col(group) == value)
        stakes = part["stake"].to_list()
        parts.append(
            part.with_columns(
                pl.Series("bin", [ranges.bin_of(s) for s in stakes], dtype=pl.Int64),
                pl.Series("limit", [ranges.limit(s) for s in stakes], dtype=pl.Float64),
            )
        )
    out = pl.concat(parts).with_columns((pl.col("score") <= pl.col("limit")).alias("covered"))
    return out.with_columns(
        pl.when("covered")
        .then(pl.lit("inside"))
        .when(pl.col("signed") > 0)
        .then(pl.lit("official_below"))
        .otherwise(pl.lit("official_above"))
        .alias("side")
    )


def coverage(tested: pl.DataFrame, by: str | None = None) -> pl.DataFrame:
    keys = [by] if by else [pl.lit("all").alias("all")]
    return (
        tested.group_by(keys)
        .agg(
            pl.len().alias("wards"),
            pl.col("covered").mean().alias("coverage"),
            (pl.col("side") == "official_below").sum().alias("official_below"),
            (pl.col("side") == "official_above").sum().alias("official_above"),
        )
        .sort(by or "all")
    )
