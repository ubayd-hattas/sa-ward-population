"""Cross-validation folds: assigned once, saved, and read by every baseline and model.

Four schemes, one column each (decisions M3, M13):

- `district_5fold`: the primary scheme. Every ward of a district municipality or metro (52
  groups) is in the same one of 5 folds.
- `province_lopo`: leave one province out, 9 folds.
- `random_5fold`: wards assigned at random, for reference only.
- `pilot_wc`: the Western Cape pilot. Each of its 6 groups is its own fold. Empty elsewhere.

Assignment uses no library random generator. Order comes from SHA-256 of the seed and an
ID, so the same seed gives the same folds on any machine and any library version. Nothing here
reads population or any feature: folds depend on ward codes and their groups only.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

import pandera.errors
import polars as pl

from wardpop import config, schemas

DISTRICT_FOLDS = 5
RANDOM_FOLDS = 5
PILOT_PROVINCE = "WC"
PILOT_PROVINCE_CODE = "1"
PILOT_GROUPS = 6
EXPECTED_DISTRICT_GROUPS = 52  # 44 districts and 8 metros (method.md section 4)
SCHEME_COLUMNS = ("district_5fold", "province_lopo", "random_5fold", "pilot_wc")
INPUT_COLUMNS = ("ward_id", "boundary_year", "district_code", "province_code", "province")
BALANCE_MAX_RATIO = 2.0  # review checklist B2: largest district fold at most twice the smallest


class FoldsError(Exception):
    """The ward table cannot be split as the decisions require."""


def _order_key(seed: int, value: str) -> str:
    return hashlib.sha256(f"{seed}:{value}".encode()).hexdigest()


def assign_groups(sizes: dict[str, int], n_folds: int, seed: int) -> dict[str, int]:
    """Put whole groups into folds, balancing the number of wards per fold.

    Groups are visited in an order set by the seed, and each goes to the fold that holds the
    fewest wards so far (the lowest fold number on a tie). The seed decides which groups end up
    together; the greedy step keeps fold sizes close.
    """
    if len(sizes) < n_folds:
        raise FoldsError(f"{len(sizes)} groups cannot fill {n_folds} folds")
    totals = [0] * n_folds
    out: dict[str, int] = {}
    for group in sorted(sizes, key=lambda g: _order_key(seed, g)):
        fold = min(range(n_folds), key=lambda f: (totals[f], f))
        out[group] = fold
        totals[fold] += sizes[group]
    return out


def _check_input(wards: pl.DataFrame) -> None:
    missing = [c for c in INPUT_COLUMNS if c not in wards.columns]
    if missing:
        raise FoldsError(f"ward table lacks {', '.join(missing)}")
    if wards["ward_id"].n_unique() != wards.height:
        raise FoldsError("ward_id is not unique")
    if set(wards["boundary_year"].to_list()) != {2020}:
        raise FoldsError("folds are built on the 2020 wards only")
    for child, parent in (("district_code", "province_code"), ("province_code", "province")):
        spans = wards.group_by(child).agg(pl.col(parent).n_unique()).filter(pl.col(parent) > 1)
        if spans.height:
            raise FoldsError(f"{child} {spans[child].to_list()} spans more than one {parent}")


def build_folds(wards: pl.DataFrame, seed: int = config.FOLD_SEED) -> pl.DataFrame:
    """One row per ward with its fold in each of the four schemes."""
    _check_input(wards)
    table = wards.select(INPUT_COLUMNS).sort("ward_id")

    district_sizes = dict(table.group_by("district_code").len().iter_rows())
    district_fold = assign_groups(district_sizes, DISTRICT_FOLDS, seed)

    provinces = sorted(table["province_code"].unique().to_list())
    province_fold = {code: i for i, code in enumerate(provinces)}

    by_hash = sorted(table["ward_id"].to_list(), key=lambda w: _order_key(seed, w))
    random_fold = {ward: i % RANDOM_FOLDS for i, ward in enumerate(by_hash)}

    pilot = table.filter(pl.col("province") == PILOT_PROVINCE)
    pilot_fold = {code: i for i, code in enumerate(sorted(pilot["district_code"].unique()))}

    out = table.with_columns(
        pl.col("district_code")
        .replace_strict(district_fold, return_dtype=pl.Int8)
        .alias("district_5fold"),
        pl.col("province_code")
        .replace_strict(province_fold, return_dtype=pl.Int8)
        .alias("province_lopo"),
        pl.col("ward_id").replace_strict(random_fold, return_dtype=pl.Int8).alias("random_5fold"),
        pl.when(pl.col("province") == PILOT_PROVINCE)
        .then(pl.col("district_code").replace_strict(pilot_fold, default=None))
        .cast(pl.Int8)
        .alias("pilot_wc"),
    ).drop("province")
    try:
        validated: pl.DataFrame = schemas.FOLDS.validate(out)
    except (pandera.errors.SchemaError, pandera.errors.SchemaErrors) as err:
        raise FoldsError(f"folds table failed its schema: {err}") from err
    check_folds(validated)
    return validated


def check_folds(folds: pl.DataFrame) -> None:
    """Group integrity and balance. Raises FoldsError on the first failure."""
    for scheme, group in (
        ("district_5fold", "district_code"),
        ("province_lopo", "province_code"),
        ("pilot_wc", "district_code"),
    ):
        rows = folds.filter(pl.col(scheme).is_not_null())
        spans = rows.group_by(group).agg(pl.col(scheme).n_unique()).filter(pl.col(scheme) > 1)
        if spans.height:
            raise FoldsError(f"{scheme}: {group} {spans[group].to_list()} is in several folds")
    sizes = folds.group_by("district_5fold").len()["len"]
    if sizes.len() != DISTRICT_FOLDS:
        raise FoldsError(f"district_5fold has {sizes.len()} folds, expected {DISTRICT_FOLDS}")
    if sizes.max() > BALANCE_MAX_RATIO * sizes.min():  # type: ignore[operator]
        raise FoldsError(f"district folds unbalanced: sizes {sorted(sizes.to_list())}")
    groups = folds["district_code"].n_unique()
    if groups != EXPECTED_DISTRICT_GROUPS:
        raise FoldsError(f"{groups} district groups, expected {EXPECTED_DISTRICT_GROUPS}")
    in_pilot = pl.col("province_code") == PILOT_PROVINCE_CODE
    misplaced = folds.filter(in_pilot != pl.col("pilot_wc").is_not_null()).height
    if misplaced:
        raise FoldsError(
            f"pilot_wc is set outside, or empty inside, the pilot province ({misplaced} wards)"
        )
    pilot = folds.filter(in_pilot)
    if (
        pilot["pilot_wc"].n_unique() != PILOT_GROUPS
        or pilot["district_code"].n_unique() != PILOT_GROUPS
    ):
        raise FoldsError(f"pilot_wc must give each of the {PILOT_GROUPS} pilot groups its own fold")


# Hashes ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FoldHashes:
    """`file_sha256` is the file as written. `content_sha256` is over the sorted rows, so it
    stays the same if a new Parquet writer lays out the same folds in different bytes."""

    file_sha256: str
    content_sha256: str


def content_sha256(folds: pl.DataFrame) -> str:
    columns = ("ward_id", "boundary_year", "district_code", "province_code", *SCHEME_COLUMNS)
    digest = hashlib.sha256()
    for row in folds.select(columns).sort("ward_id").iter_rows():
        digest.update((",".join("" if v is None else str(v) for v in row) + "\n").encode())
    return digest.hexdigest()


def fold_hashes(path: Path) -> FoldHashes:
    """Hashes of a stored folds file. Every training run logs both."""
    return FoldHashes(
        file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        content_sha256=content_sha256(pl.read_parquet(path)),
    )


def folds_path(processed_dir: Path | None = None) -> Path:
    return (config.PROCESSED_DIR if processed_dir is None else processed_dir) / "folds.parquet"


def read_folds(path: Path | None = None) -> pl.DataFrame:
    """The stored folds, schema-checked. Models read folds only through this."""
    target = folds_path() if path is None else path
    if not target.is_file():
        raise FoldsError(f"no folds file at {target.name}: run `uv run wardpop folds` first")
    validated: pl.DataFrame = schemas.FOLDS.validate(pl.read_parquet(target))
    check_folds(validated)
    return validated


def write_folds(
    wards: pl.DataFrame, path: Path, seed: int = config.FOLD_SEED, force: bool = False
) -> tuple[pl.DataFrame, FoldHashes, bool]:
    """Write the folds once. An existing file with the same content is left untouched.

    Returns the folds, their hashes and whether the file was written. A different existing
    file is never replaced unless `force` is set: folds are assigned once (decision M3).
    """
    folds = build_folds(wards, seed)
    if path.is_file():
        existing = fold_hashes(path)
        if existing.content_sha256 == content_sha256(folds):
            return folds, existing, False
        if not force:
            raise FoldsError(
                f"{path.name} exists with different folds. Folds are assigned once (M3); "
                "replacing them invalidates every recorded result. Use --force only on purpose."
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    folds.write_parquet(path)
    return folds, fold_hashes(path), True


def read_ward_groups(year: int = 2020, interim_dir: Path | None = None) -> pl.DataFrame:
    """The ward table's ID and group columns, without reading geometry."""
    from wardpop.wards import ward_table_path

    path = ward_table_path(year, interim_dir)
    if not path.is_file():
        raise FoldsError(f"no {year} ward table yet: run `uv run wardpop ingest` first")
    return pl.read_parquet(path, columns=list(INPUT_COLUMNS))
