"""Bins, limits and hold-out coverage on invented scores."""

import math
import random

import polars as pl
import pytest

from wardpop.newwards import evaluate as ev
from wardpop.newwards.ranges import RangeError, bin_edges, fit, held_out, score


def test_bins_follow_the_written_rule() -> None:
    stakes = [i / 100 for i in range(1, 10)] + [1.0, 1.0, 1.0]
    edges = bin_edges(stakes, min_bin=1)
    assert edges[:2] == (0.03, 0.06)
    ranges = fit([*stakes] * 20, [0.1] * 240, min_bin=1)
    assert [ranges.bin_of(s) for s in (0.03, 0.031, 0.06, 0.5, 0.9989, 0.999, 1.0)] == [
        0, 1, 1, 2, 2, 3, 3,
    ]  # fmt: skip


def test_small_bins_merge_downwards() -> None:
    stakes = [i / 1000 for i in range(1, 601)] + [1.0] * 5
    assert len(bin_edges(stakes, min_bin=200)) == 2  # the top bin joined the third
    assert bin_edges([0.1] * 50, min_bin=200) == ()


def test_many_equal_stakes_do_not_break_the_bins() -> None:
    ranges = fit([1.0] * 300, [0.2] * 300)
    assert ranges.sizes == (300,)
    assert ranges.limit(0.4) == 0.2


def test_limit_is_the_conformal_rank_and_zero_figures_count_as_misses() -> None:
    values = [i / 100 for i in range(1, 100)]
    assert fit([0.5] * 99, values).limits == (0.90,)  # ceil(100 * 0.9) = 90th smallest
    assert math.isinf(score(0.0, 10.0))
    with pytest.raises(RangeError):
        fit([0.5] * 99, [math.inf] * 50 + values[:49])


def test_a_different_province_is_caught() -> None:
    rng = random.Random(1)
    rows = []
    for province, spread in (("A", 0.05), ("B", 0.05), ("C", 0.05), ("D", 0.5)):
        for i in range(400):
            signed = rng.gauss(0, spread)
            rows.append((f"{province}{i}", province, rng.random(), abs(signed), signed, float(i)))
    wards = pl.DataFrame(
        rows, schema=["ward_id", "province", "stake", "score", "signed", "density"], orient="row"
    )
    tested = held_out(wards, "province")
    share = dict(tested.group_by("province").agg(pl.col("covered").mean()).iter_rows())
    assert share["D"] < 0.5
    assert share["A"] > 0.9
    marks = ev.Marks()
    _, weak, _ = ev.judge_ranges(marks, wards)
    assert weak == ["D"]
    assert marks.passed == {"N4": False, "N5": False}
    assert marks.stop


def test_small_wards_get_a_note_only_when_their_ranges_fall_short() -> None:
    tested = pl.DataFrame(
        {
            "carried": [100.0, 4_999.0, 4_000.0, 5_000.0],
            "province": ["A", "A", "W", "A"],
            "covered": [True, False, False, False],
        }
    )
    assert ev.small_ward_coverage(tested, ["W"]) == 0.5
    assert ev.small_ward_coverage(tested.with_columns(covered=True), []) is None
    assert ev.small_ward_coverage(tested.tail(1), []) is None
