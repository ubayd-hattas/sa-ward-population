from pathlib import Path

import polars as pl
import pytest
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.schemas import PROVINCES
from wardpop.validation.folds import (
    FoldsError,
    assign_groups,
    build_folds,
    check_folds,
    content_sha256,
    fold_hashes,
    read_folds,
    write_folds,
)

# Synthetic 2020 ward table: 52 district groups over 9 provinces, sizes 15 to 154 like the
# real ones, and 6 groups in the Western Cape.
GROUPS_PER_PROVINCE = (6, 8, 5, 5, 11, 4, 4, 4, 5)


def _wards() -> pl.DataFrame:
    rows = []
    group = 0
    for p, n_groups in enumerate(GROUPS_PER_PROVINCE, 1):
        for g in range(n_groups):
            size = 15 + (group * 37) % 140
            code = f"DC{group}"
            for w in range(size):
                rows.append(
                    {
                        "ward_id": f"{p}{g:02d}{w:05d}",
                        "boundary_year": 2020,
                        "district_code": code,
                        "province_code": str(p),
                        "province": PROVINCES[p - 1],
                    }
                )
            group += 1
    return pl.DataFrame(rows).with_columns(pl.col("boundary_year").cast(pl.Int16))


@pytest.fixture(scope="module")
def wards() -> pl.DataFrame:
    return _wards()


@pytest.fixture(scope="module")
def folds(wards: pl.DataFrame) -> pl.DataFrame:
    return build_folds(wards, seed=7)


def test_every_ward_appears_once_with_a_fold_in_each_national_scheme(
    wards: pl.DataFrame, folds: pl.DataFrame
) -> None:
    assert folds.height == wards.height
    assert folds["ward_id"].n_unique() == wards.height
    for scheme in ("district_5fold", "province_lopo", "random_5fold"):
        assert folds[scheme].null_count() == 0


def test_the_synthetic_table_has_52_groups(wards: pl.DataFrame) -> None:
    assert wards["district_code"].n_unique() == 52


@pytest.mark.parametrize(
    ("scheme", "group"),
    [
        ("district_5fold", "district_code"),
        ("province_lopo", "province_code"),
        ("pilot_wc", "district_code"),
    ],
)
def test_no_group_spans_two_folds(folds: pl.DataFrame, scheme: str, group: str) -> None:
    rows = folds.drop_nulls(scheme)
    assert rows.group_by(group).agg(pl.col(scheme).n_unique())[scheme].max() == 1


def test_district_folds_are_balanced(folds: pl.DataFrame) -> None:
    sizes = folds.group_by("district_5fold").len()["len"].to_list()
    assert len(sizes) == 5
    assert max(sizes) <= 2 * min(sizes)


def test_random_folds_differ_in_size_by_at_most_one(folds: pl.DataFrame) -> None:
    sizes = folds.group_by("random_5fold").len()["len"].to_list()
    assert len(sizes) == 5
    assert max(sizes) - min(sizes) <= 1


def test_province_scheme_has_nine_folds(folds: pl.DataFrame) -> None:
    assert folds["province_lopo"].n_unique() == 9


def test_pilot_gives_each_western_cape_group_its_own_fold_and_is_empty_elsewhere(
    folds: pl.DataFrame,
) -> None:
    wc = folds.filter(pl.col("province_code") == "1")
    assert wc["pilot_wc"].null_count() == 0
    assert sorted(wc["pilot_wc"].unique().to_list()) == list(range(6))
    assert folds.filter(pl.col("province_code") != "1")["pilot_wc"].null_count() == (
        folds.height - wc.height
    )


def test_same_seed_same_folds_whatever_the_row_order(wards: pl.DataFrame) -> None:
    a = build_folds(wards, seed=7)
    b = build_folds(wards.sample(fraction=1.0, shuffle=True, seed=1), seed=7)
    assert a.equals(b)
    assert content_sha256(a) == content_sha256(b)


def test_another_seed_gives_other_folds(wards: pl.DataFrame) -> None:
    assert content_sha256(build_folds(wards, seed=7)) != content_sha256(build_folds(wards, seed=8))


def test_assign_groups_keeps_folds_within_one_largest_group() -> None:
    # Greedy placement in seed order: no fold ends more than one largest group above another.
    sizes = {f"g{i}": 5 + (i * 13) % 60 for i in range(30)}
    for seed in range(5):
        out = assign_groups(sizes, n_folds=5, seed=seed)
        totals = [sum(n for g, n in sizes.items() if out[g] == f) for f in range(5)]
        assert max(totals) - min(totals) <= max(sizes.values())


def test_assign_groups_splits_equal_groups_evenly() -> None:
    out = assign_groups({c: 10 for c in "abcdefghij"}, n_folds=5, seed=3)
    assert sorted(list(out.values()).count(f) for f in range(5)) == [2, 2, 2, 2, 2]


def test_assign_groups_refuses_too_few_groups() -> None:
    with pytest.raises(FoldsError, match="cannot fill"):
        assign_groups({"a": 1, "b": 1}, n_folds=5, seed=1)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (pl.col("boundary_year").cast(pl.Int16) * 0 + 2016, "2020 wards only"),
        (
            pl.when(pl.col("ward_id").str.ends_with("00000"))
            .then(pl.lit("2"))
            .otherwise(pl.col("province_code"))
            .alias("province_code"),
            "spans more than one",
        ),
    ],
)
def test_bad_input_is_refused(wards: pl.DataFrame, change: pl.Expr, message: str) -> None:
    name = "boundary_year" if "2020" in message else "province_code"
    with pytest.raises(FoldsError, match=message):
        build_folds(wards.with_columns(change.alias(name)))


def test_duplicate_ward_is_refused(wards: pl.DataFrame) -> None:
    with pytest.raises(FoldsError, match="not unique"):
        build_folds(pl.concat([wards, wards.head(1)]))


def test_check_folds_catches_a_district_split_across_folds(folds: pl.DataFrame) -> None:
    first = folds["ward_id"][0]
    broken = folds.with_columns(
        pl.when(pl.col("ward_id") == first)
        .then((pl.col("district_5fold") + 1) % 5)
        .otherwise(pl.col("district_5fold"))
        .cast(pl.Int8)
        .alias("district_5fold")
    )
    with pytest.raises(FoldsError, match="several folds"):
        check_folds(broken)


def test_write_once_then_unchanged_then_refuse_different(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    path = tmp_path / "folds.parquet"
    _, first, written = write_folds(wards, path, seed=7)
    assert written
    _, second, written = write_folds(wards, path, seed=7)
    assert not written
    assert first == second == fold_hashes(path)
    with pytest.raises(FoldsError, match="assigned once"):
        write_folds(wards, path, seed=8)
    _, third, written = write_folds(wards, path, seed=8, force=True)
    assert written and third.content_sha256 != first.content_sha256


def test_read_folds_explains_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FoldsError, match="wardpop folds"):
        read_folds(tmp_path / "folds.parquet")


REAL = config.PROCESSED_DIR / "folds.parquet"


@pytest.mark.skipif(not REAL.is_file(), reason="no folds file on this machine")
def test_stored_folds_meet_the_decisions() -> None:
    folds = read_folds(REAL)
    assert folds.height == 4468
    assert folds["district_code"].n_unique() == 52
    assert folds.drop_nulls("pilot_wc").height == 406
    assert folds["pilot_wc"].drop_nulls().n_unique() == 6


def test_wrong_group_count_is_refused_before_anything_is_written(
    wards: pl.DataFrame, tmp_path: Path
) -> None:
    path = tmp_path / "folds.parquet"
    with pytest.raises(FoldsError, match="51 district groups"):
        write_folds(wards.filter(pl.col("district_code") != "DC10"), path, seed=7)
    assert not path.exists()


def test_check_folds_ties_the_pilot_to_the_western_cape(folds: pl.DataFrame) -> None:
    moved = folds.with_columns(
        pl.when(pl.col("district_code") == "DC0")
        .then(None)
        .when(pl.col("district_code") == "DC6")
        .then(pl.lit(0, dtype=pl.Int8))
        .otherwise(pl.col("pilot_wc"))
        .cast(pl.Int8)
        .alias("pilot_wc")
    )
    with pytest.raises(FoldsError, match="pilot province"):
        check_folds(moved)


def _cli_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, wards: pl.DataFrame) -> Path:
    interim = tmp_path / "data" / "interim"
    interim.mkdir(parents=True)
    wards.write_parquet(interim / "wards_2020.parquet")
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(config, "PROCESSED_DIR", tmp_path / "data" / "processed")
    return tmp_path / "data" / "processed" / "folds.parquet"


def test_cli_writes_then_leaves_the_folds_unchanged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, wards: pl.DataFrame
) -> None:
    path = _cli_env(monkeypatch, tmp_path, wards)
    first = CliRunner().invoke(app, ["folds"])
    assert first.exit_code == 0, first.output
    assert "Wrote data/processed/folds.parquet" in first.output
    assert fold_hashes(path).content_sha256 in first.output
    second = CliRunner().invoke(app, ["folds"])
    assert second.exit_code == 0
    assert "Unchanged" in second.output


def test_cli_refuses_a_ward_table_with_the_wrong_group_count(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, wards: pl.DataFrame
) -> None:
    path = _cli_env(monkeypatch, tmp_path, wards.filter(pl.col("district_code") != "DC10"))
    result = CliRunner().invoke(app, ["folds"])
    assert result.exit_code == 2
    assert "51 district groups" in result.output
    assert not path.exists()
