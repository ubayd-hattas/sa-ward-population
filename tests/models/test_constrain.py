"""The constrained variant (task T4.3, decisions M16, M29), on synthetic figures only.

Checked here:

- largest remainder gives the values worked out by hand, ties to the lower ward code;
- whole-people wards add up to each municipal total rounded half up exactly, over many random
  cases with fractional totals, and the unrounded column adds up to the fractional total;
- the model estimate leaves the function bit for bit as it came in;
- municipalities with no total, totals with no wards and bad estimates are refused;
- no module that trains or scores a model imports the constrained variant (rule 6).
"""

import math
import re
from fractions import Fraction
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from wardpop.models import constrain
from wardpop.models.constrain import ConstrainError, largest_remainder, whole_total

SRC = Path(__file__).resolve().parents[2] / "src" / "wardpop"


# By hand ------------------------------------------------------------------------------------


def test_whole_total_rounds_half_up() -> None:
    assert whole_total(10.5) == 11
    assert whole_total(10.4999) == 10
    assert whole_total(0.0) == 0
    assert whole_total(2.5) == 3  # not to the even 2, as Python's round would
    for bad in (-1.0, math.inf, math.nan):
        with pytest.raises(ConstrainError):
            whole_total(bad)


def test_largest_remainder_by_hand() -> None:
    # Quotas 3.5, 2.1 and 1.4: floors 3, 2, 1 leave one person, who goes to the largest
    # remainder, 0.5.
    shares = [Fraction(5), Fraction(3), Fraction(2)]
    assert largest_remainder(shares, 7, ["a", "b", "c"]) == [4, 2, 1]
    # Three equal quotas of 10/3: one person left, and the tie goes to the lower code.
    equal = [Fraction(1)] * 3
    assert largest_remainder(equal, 10, ["c", "a", "b"]) == [3, 4, 3]
    # Two people left over four wards with remainders 0.75, 0.25, 0.5, 0.5: the 0.75 and the
    # lower-coded 0.5.
    quarters = [Fraction(7, 4), Fraction(5, 4), Fraction(3, 2), Fraction(3, 2)]
    assert largest_remainder(quarters, 6, ["w1", "w2", "w3", "w4"]) == [2, 1, 2, 1]
    # A total of 0 gives every ward 0.
    assert largest_remainder(shares, 0, ["a", "b", "c"]) == [0, 0, 0]


def test_largest_remainder_refuses_bad_shares() -> None:
    with pytest.raises(ConstrainError):
        largest_remainder([], 3, [])
    with pytest.raises(ConstrainError):
        largest_remainder([Fraction(1)], 3, ["a", "b"])
    with pytest.raises(ConstrainError):
        largest_remainder([Fraction(1), Fraction(1)], 3, ["a", "a"])
    with pytest.raises(ConstrainError):
        largest_remainder([Fraction(0), Fraction(0)], 3, ["a", "b"])
    with pytest.raises(ConstrainError):
        largest_remainder([Fraction(-1), Fraction(2)], 3, ["a", "b"])


def _case(seed: int, munis: int = 6) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Random ward estimates and fractional municipal totals."""
    rng = np.random.default_rng(seed)
    wards, codes, predicted = [], [], []
    totals = []
    for m in range(munis):
        n = int(rng.integers(2, 15))
        for i in range(n):
            wards.append(f"1{m:03d}{i:04d}")
            codes.append(f"M{m}")
            predicted.append(float(rng.lognormal(8.0, 1.0)))
        totals.append(float(rng.uniform(1_000.0, 500_000.0)))
    estimates = pl.DataFrame({"ward_id": wards, "muni_code": codes, "predicted": predicted})
    census = pl.DataFrame({"muni_code": [f"M{m}" for m in range(munis)], "census_total": totals})
    return estimates, census


def test_whole_people_add_up_to_each_total_exactly_in_many_random_cases() -> None:
    for seed in range(200):
        estimates, census = _case(seed)
        out = constrain.constrain(estimates.sample(fraction=1.0, shuffle=True, seed=seed), census)
        assert constrain.check_sums(out) == census.height
        sums = out.group_by("muni_code").agg(
            pl.col("estimate_constrained").sum(),
            pl.col("estimate_constrained_unrounded").sum(),
            pl.col("census_total").first(),
        )
        for r in sums.iter_rows(named=True):
            assert r["estimate_constrained"] == math.floor(r["census_total"] + 0.5)
            assert r["estimate_constrained_unrounded"] == pytest.approx(
                r["census_total"], rel=1e-12
            )
        # Each ward is within one person of its exact share of the rounded total.
        whole = out.with_columns(
            (
                pl.col("predicted")
                / pl.col("predicted").sum().over("muni_code")
                * (pl.col("census_total") + 0.5).floor()
            ).alias("quota")
        )
        gap = (whole["estimate_constrained"] - whole["quota"]).abs().max()
        assert isinstance(gap, float) and gap < 1.0


def test_the_model_estimate_is_returned_unchanged() -> None:
    estimates, census = _case(7)
    out = constrain.constrain(estimates, census)
    assert out["ward_id"].to_list() == sorted(estimates["ward_id"].to_list())
    expected = estimates.sort("ward_id")["predicted"]
    assert out["predicted"].to_list() == expected.to_list()  # bit for bit, not approximately
    assert set(out.columns) == {
        "ward_id",
        "muni_code",
        "predicted",
        "census_total",
        "scale",
        "estimate_constrained_unrounded",
        "estimate_constrained",
    }


def test_proportional_scaling_by_hand() -> None:
    estimates = pl.DataFrame(
        {
            "ward_id": ["10000001", "10000002", "10000003"],
            "muni_code": ["A", "A", "B"],
            "predicted": [100.0, 300.0, 50.0],
        }
    )
    census = pl.DataFrame({"muni_code": ["A", "B"], "census_total": [1000.4, 80.5]})
    out = constrain.constrain(estimates, census)
    # A: scale 1000.4 / 400; 250.1 and 750.3 unrounded; 1,000 people shared 250 and 750.
    # B: one ward takes the whole total, 80.5 rounded half up to 81.
    assert out["scale"].to_list() == pytest.approx([1000.4 / 400, 1000.4 / 400, 80.5 / 50])
    assert out["estimate_constrained_unrounded"].to_list() == pytest.approx([250.1, 750.3, 80.5])
    assert out["estimate_constrained"].to_list() == [250, 750, 81]


def test_bad_inputs_are_refused() -> None:
    estimates, census = _case(3)
    with pytest.raises(ConstrainError, match="no census total"):
        constrain.constrain(estimates, census.filter(pl.col("muni_code") != "M0"))
    with pytest.raises(ConstrainError, match="no ward estimates"):
        constrain.constrain(
            estimates.filter(pl.col("muni_code") != "M0"),
            census,
        )
    with pytest.raises(ConstrainError, match="twice"):
        constrain.constrain(pl.concat([estimates, estimates.head(1)]), census)
    with pytest.raises(ConstrainError, match="above 0"):
        constrain.constrain(
            estimates.with_columns(
                pl.when(pl.col("ward_id") == estimates["ward_id"][0])
                .then(0.0)
                .otherwise(pl.col("predicted"))
                .alias("predicted")
            ),
            census,
        )
    with pytest.raises(ConstrainError, match="two totals"):
        constrain.constrain(estimates, pl.concat([census, census.head(1)]))


def test_check_sums_refuses_a_miss_of_one_person() -> None:
    estimates, census = _case(11)
    out = constrain.constrain(estimates, census)
    broken = out.with_columns(
        pl.when(pl.col("ward_id") == out["ward_id"][0])
        .then(pl.col("estimate_constrained") + 1)
        .otherwise(pl.col("estimate_constrained"))
        .alias("estimate_constrained")
    )
    with pytest.raises(ConstrainError, match="do not add up"):
        constrain.check_sums(broken)


# Rule 6: the census totals never reach a model ------------------------------------------------


def test_no_training_or_feature_module_imports_the_constrained_variant() -> None:
    """Only the municipal output module may import it. A model, a feature or a fold built
    from census totals would be leakage (rule 6)."""
    allowed = {
        SRC / "models" / "constrain.py",
        SRC / "models" / "municipal_national.py",
    }
    pattern = re.compile(r"^\s*(from|import)\s.*\bconstrain\b", re.MULTILINE)
    offenders = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if path not in allowed and pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_only_the_cli_and_the_pipeline_import_the_municipal_output_module() -> None:
    """The import check above sees direct imports only, so the one module allowed to import
    the constrained variant must itself be imported by nothing that trains a model."""
    allowed = {SRC / "cli.py", SRC / "pipeline.py", SRC / "models" / "municipal_national.py"}
    pattern = re.compile(r"^\s*(from|import)\s.*\bmunicipal_national\b", re.MULTILINE)
    offenders = [
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if path not in allowed and pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
