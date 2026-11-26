"""Error analysis (task T3.5, decision M25), on synthetic wards and squares only.

Moran's I is checked against values worked out by hand on tiny graphs. The run is checked end
to end on a 10 by 10 grid of square wards, with every stored input faked in a temp folder.
"""

import ast
import hashlib
import importlib.util
import json
import math
import re
from pathlib import Path

import numpy as np
import pandera.errors
import polars as pl
import pytest
import shapely
from shapely.geometry import box
from typer.testing import CliRunner

from wardpop import config, schemas
from wardpop.cli import app
from wardpop.evaluate import errors, typology
from wardpop.evaluate.errors import (
    ErrorsError,
    group_metrics,
    moran_test,
    morans_i,
    neighbour_pairs,
    neighbour_pairs_lonlat,
    permutation_orders,
    permutation_p,
    public_types,
    row_standardised,
)
from wardpop.validation.metrics import median_abs_municipal_error, summary

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "wardpop"


def pairs_of(*edges: tuple[str, str]) -> pl.DataFrame:
    both = [*edges, *((b, a) for a, b in edges)]
    return pl.DataFrame(
        {"ward_id": [a for a, _ in both], "neighbour_id": [b for _, b in both]},
        schema={"ward_id": pl.String, "neighbour_id": pl.String},
    )


PATH = pairs_of(("A", "B"), ("B", "C"), ("C", "D"))  # A - B - C - D


def moran_of(values: dict[str, float], pairs: pl.DataFrame) -> float:
    weights = row_standardised(pairs, list(values))
    return morans_i(np.array([values[w] for w in weights.ward_ids]), weights)


# --- Moran's I against hand values -------------------------------------------------------


def test_morans_i_on_a_path_of_four() -> None:
    # z = -1.5, -0.5, 0.5, 1.5; sum z^2 = 5. Row weights: A->B 1, B->A,C 1/2, C->B,D 1/2,
    # D->C 1. Cross sum: 0.75 + (0.375 - 0.125) + (-0.125 + 0.375) + 0.75 = 2. n = S0 = 4.
    assert moran_of({"A": 1, "B": 2, "C": 3, "D": 4}, PATH) == pytest.approx(0.4)


def test_morans_i_on_alternating_values_is_minus_one() -> None:
    # Every neighbour has the opposite sign: each row gives -1, sum -4, over sum z^2 = 4.
    assert moran_of({"A": 1, "B": -1, "C": 1, "D": -1}, PATH) == pytest.approx(-1.0)


def test_morans_i_with_uneven_neighbour_counts() -> None:
    # Triangle A, B, C plus D hanging on C. Values 1, 1, 0, -2: mean 0, sum z^2 = 6.
    # A: 1/2 x 1 x 1 + 1/2 x 1 x 0 = 0.5; B the same; C has z = 0; D: 1 x (-2) x 0 = 0.
    # I = (4 / 4) x 1 / 6.
    pairs = pairs_of(("A", "B"), ("A", "C"), ("B", "C"), ("C", "D"))
    assert moran_of({"A": 1, "B": 1, "C": 0, "D": -2}, pairs) == pytest.approx(1 / 6)


def test_weights_are_row_standardised_and_islands_counted() -> None:
    weights = row_standardised(PATH, ["A", "B", "C", "D", "E"])
    assert weights.ward_ids == ("A", "B", "C", "D")
    assert weights.islands == ("E",)
    assert sorted(weights.values.tolist()) == [0.5, 0.5, 0.5, 0.5, 1.0, 1.0]
    sums = np.bincount(weights.rows, weights=weights.values)
    assert sums.tolist() == [1.0, 1.0, 1.0, 1.0]
    assert weights.s0 == 4.0


def test_bad_neighbour_lists_are_refused() -> None:
    one_way = pl.DataFrame({"ward_id": ["A"], "neighbour_id": ["B"]})
    with pytest.raises(ErrorsError, match="symmetric"):
        row_standardised(one_way, ["A", "B"])
    with pytest.raises(ErrorsError, match="not among"):
        row_standardised(PATH, ["A", "B", "C"])
    weights = row_standardised(PATH, ["A", "B", "C", "D"])
    with pytest.raises(ErrorsError, match="same"):
        morans_i(np.ones(4), weights)


# --- the permutation test ------------------------------------------------------------------


def test_permutation_p_by_hand() -> None:
    # Two of four permuted values are at least the observed 0.5: (1 + 2) / (4 + 1).
    assert permutation_p(0.5, [0.1, 0.5, 0.7, 0.2]) == pytest.approx(0.6)
    assert permutation_p(0.9, [0.1, 0.2]) == pytest.approx(1 / 3)


def test_permutations_follow_sha256_order() -> None:
    ids = ["A", "B", "C", "D", "E"]
    orders = list(permutation_orders(ids, 3, 2022))
    for p, order in enumerate(orders):
        assert sorted(order.tolist()) == [0, 1, 2, 3, 4]
        keys = [hashlib.sha256(f"2022:{p}:{w}".encode()).hexdigest() for w in ids]
        assert order.tolist() == sorted(range(5), key=keys.__getitem__)
    assert [o.tolist() for o in permutation_orders(ids, 3, 2022)] == [o.tolist() for o in orders]
    assert len({tuple(o.tolist()) for o in orders}) > 1


def test_a_gradient_is_clustered_and_noise_free_of_pattern() -> None:
    ids = [f"W{r}{c}" for r in range(10) for c in range(10)]
    edges = []
    for r in range(10):
        for c in range(10):
            if c < 9:
                edges.append((f"W{r}{c}", f"W{r}{c + 1}"))
            if r < 9:
                edges.append((f"W{r}{c}", f"W{r + 1}{c}"))
    pairs = pairs_of(*edges)
    gradient = {w: float(int(w[2])) for w in ids}
    result = moran_test(gradient, pairs, permutations=99)
    assert result.morans_i > 0.8
    assert result.p_value == pytest.approx(0.01)  # no permutation reaches it
    assert result.expected_i == pytest.approx(-1 / 99)
    assert result.wards == 100 and result.islands == 0
    assert result.neighbour_pairs == 180
    chequer = {w: float((int(w[1]) + int(w[2])) % 2) for w in ids}
    assert moran_test(chequer, pairs, permutations=99).morans_i == pytest.approx(-1.0)


# --- neighbours from polygons ---------------------------------------------------------------


def test_neighbours_within_the_tolerance_in_metres() -> None:
    geoms = [
        box(0, 0, 100, 100),
        box(105, 0, 200, 100),  # a 5 m gap: neighbours at 10 m
        box(220, 0, 300, 100),  # a 20 m gap from the second: not
        box(100, 100, 150, 150),  # touches the first at one corner only: queen neighbours
    ]
    pairs = neighbour_pairs(["A", "B", "C", "D"], geoms)
    got = set(zip(pairs["ward_id"].to_list(), pairs["neighbour_id"].to_list(), strict=True))
    assert got == {("A", "B"), ("B", "A"), ("A", "D"), ("D", "A"), ("B", "D"), ("D", "B")}
    weights = row_standardised(pairs, ["A", "B", "C", "D"])
    assert weights.islands == ("C",)


def test_neighbours_from_stored_lon_lat_are_measured_in_metres() -> None:
    cells = [
        box(18.40, -33.91, 18.41, -33.90),
        box(18.41, -33.91, 18.42, -33.90),  # shares an edge with the first
        box(18.421, -33.91, 18.43, -33.90),  # about 90 m east of the second
    ]
    wkb = [shapely.to_wkb(g) for g in cells]
    pairs = neighbour_pairs_lonlat(["A", "B", "C"], wkb)
    assert set(pairs["ward_id"].to_list()) == {"A", "B"}
    assert pairs.height == 2


def test_a_missing_geometry_is_refused() -> None:
    with pytest.raises(ErrorsError, match="geometry"):
        neighbour_pairs(["A", "B"], [box(0, 0, 1, 1), None])
    with pytest.raises(ErrorsError, match="distinct"):
        neighbour_pairs(["A", "A"], [box(0, 0, 1, 1), box(1, 0, 2, 1)])


# --- metrics per group ---------------------------------------------------------------------


def grouped(sizes: dict[str, int]) -> pl.DataFrame:
    rows = []
    for t, n in sizes.items():
        for i in range(n):
            rows.append({"settlement_type": t, "actual": 100.0, "predicted": 100.0 + 7 * i})
    return pl.DataFrame(rows)


def test_group_metrics_use_the_shared_metric_functions_in_fixed_order() -> None:
    table = pl.DataFrame(
        {
            "settlement_type": ["sparse", "sparse", "suburban", "suburban", "suburban"],
            "actual": [100.0, 200.0, 100.0, 100.0, 100.0],
            "predicted": [300.0, 100.0, 110.0, 90.0, 101.0],
        }
    )
    out = group_metrics(table, "settlement_type", typology.SETTLEMENT_TYPES)
    # Suburban errs less than sparse, but stays first: the order is fixed, never by error.
    assert out["group"].to_list() == ["suburban", "sparse"]
    sparse = summary([100.0, 200.0], [300.0, 100.0])
    row = out.filter(pl.col("group") == "sparse").row(0, named=True)
    for key, value in sparse.items():
        assert row[key] == pytest.approx(value), key
    assert row["median_abs_pct_error"] == pytest.approx(1.25)  # median of 2 and 0.5
    with pytest.raises(ErrorsError, match="outside the fixed order"):
        group_metrics(table, "settlement_type", ("suburban",))


def test_small_types_are_pooled_for_publication() -> None:
    table = grouped({"suburban": 40, "farmland": 20, "sparse": 12, "small_town": 3})
    out = public_types(table)
    assert out is not None
    assert out["group"].to_list() == ["suburban", errors.POOLED]
    assert out["wards"].to_list() == [40, 35]


def test_a_pool_under_the_minimum_publishes_no_type() -> None:
    assert public_types(grouped({"suburban": 40, "sparse": 29})) is None
    assert public_types(grouped({"suburban": 40, "sparse": 30})) is not None


@pytest.mark.parametrize(
    "sizes",
    [
        {"suburban": 31, "sparse": 30},
        {"suburban": 100, "farmland": 1, "sparse": 29},
        {"suburban": 5, "farmland": 5, "sparse": 25, "rural_village": 60},
    ],
)
def test_no_published_row_and_no_difference_from_the_total_is_under_the_minimum(
    sizes: dict[str, int],
) -> None:
    out = public_types(grouped(sizes))
    assert out is not None
    counts = out["wards"].to_list()
    assert min(counts) >= errors.MIN_PUBLIC_WARDS
    assert sum(counts) == sum(sizes.values())  # the rows add up to the total, nothing left over


# --- the run on synthetic stored files -------------------------------------------------------

KIND = {  # (density, mean height, share under 20, share 20 to 60, dense distance) per type
    "suburban": (1500.0, 5.0, 0.1, 0.1, 0.0),
    "rural_village": (50.0, 4.0, 0.4, 0.3, 10.0),
    "farmland": (5.0, 5.0, 0.1, 0.1, 20.0),
    "sparse": (0.5, 5.0, 0.1, 0.1, 50.0),
}


def ward_ids() -> list[str]:
    return [f"{1 + i % 3}{i:07d}" for i in range(100)]


def kind_of(i: int, layout: dict[str, int]) -> str:
    edge = 0
    for kind, n in layout.items():
        edge += n
        if i < edge:
            return kind
    raise AssertionError(i)


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, object]:
    return make_stored(
        monkeypatch, tmp_path, {"suburban": 40, "rural_village": 30, "farmland": 15, "sparse": 15}
    )


def make_stored(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, layout: dict[str, int]
) -> dict[str, object]:
    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    (processed / "predictions").mkdir(parents=True)
    interim.mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "results.md").write_text(
        "x\n<!-- errors:district_5fold:start -->\n<!-- errors:district_5fold:end -->\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)

    ids = ward_ids()
    kinds = [kind_of(i, layout) for i in range(100)]
    rows = [KIND[k] for k in kinds]
    data: dict[str, object] = {"ward_id": ids, "boundary_year": [2020] * 100}
    for k, name in enumerate(typology.INPUTS):
        data[name] = [r[k] for r in rows]
    pl.DataFrame(data).with_columns(pl.col("boundary_year").cast(pl.Int16)).write_parquet(
        processed / "features.parquet"
    )
    actual = [1000.0 * (1 + i % 7) for i in range(100)]
    pl.DataFrame(
        {"ward_id": ids, "boundary_year": [2020] * 100, "population": actual}
    ).with_columns(pl.col("boundary_year").cast(pl.Int16)).write_parquet(
        interim / "ward_population_2022.parquet"
    )
    # Log errors that grow from west to east across the grid: clustered by construction.
    log_error = [0.05 * (i % 10) - 0.2 for i in range(100)]
    predicted = [a * math.exp(e) for a, e in zip(actual, log_error, strict=True)]
    pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": [2020] * 100,
            "scheme": ["district_5fold"] * 100,
            "fold": [i % 5 for i in range(100)],
            "model": ["LightGBM"] * 100,
            "predicted": predicted,
        }
    ).with_columns(
        pl.col("boundary_year").cast(pl.Int16), pl.col("fold").cast(pl.Int8)
    ).write_parquet(processed / "predictions" / "gbm_national_district_5fold.parquet")

    def sha(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    hashes = {
        "folds_file_sha256": "f" * 64,
        "folds_content_sha256": "c" * 64,
        "features_sha256": sha(processed / "features.parquet"),
        "population_sha256": sha(interim / "ward_population_2022.parquet"),
    }
    meta = {
        **hashes,
        "tuning_code_sha256": errors.tuning_code_sha256(),
        "fixed_search": True,
        "search_sha256": config.NATIONAL_SEARCH_SHA256,
    }
    (processed / "predictions" / "gbm_national_district_5fold.meta.json").write_text(
        json.dumps(meta), encoding="utf-8"
    )
    monkeypatch.setattr(errors, "data_hashes", lambda: dict(hashes))
    groups = pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": [2020] * 100,
            "province_code": [w[0] for w in ids],
            "province": [("WC", "EC", "NC")[int(w[0]) - 1] for w in ids],
            # Four municipalities per province, each inside one province.
            "muni_code": [f"M{w[0]}{i % 4}" for i, w in enumerate(ids)],
        }
    ).with_columns(pl.col("boundary_year").cast(pl.Int16))
    monkeypatch.setattr(errors, "load_ward_groups", lambda: groups)
    cells = [
        box(
            18.0 + 0.01 * (i % 10),
            -33.0 - 0.01 * (i // 10 + 1),
            18.01 + 0.01 * (i % 10),
            -33.0 - 0.01 * (i // 10),
        )
        for i in range(100)
    ]
    wkb = [shapely.to_wkb(c) for c in cells]
    monkeypatch.setattr(errors, "load_geometry", lambda: (list(ids), wkb))
    return {
        "ids": ids,
        "kinds": kinds,
        "actual": actual,
        "predicted": predicted,
        "meta": meta,
        "groups": groups,
    }


def test_run_errors_writes_groups_residuals_and_meta(stored: dict[str, object]) -> None:
    typology.run_typology()
    run = errors.run_errors("district_5fold")
    groups = schemas.ERROR_GROUPS.validate(pl.read_parquet(run.path))
    residuals = schemas.WARD_RESIDUALS.validate(
        pl.read_parquet(config.PROCESSED_DIR / "errors" / "residuals_district_5fold.parquet")
    )
    assert residuals.height == 100
    assert "geometry" not in residuals.columns and "geometry" not in groups.columns
    by_type = groups.filter(pl.col("grouping") == "settlement_type")
    assert by_type["group"].to_list() == ["suburban", "rural_village", "farmland", "sparse"]
    kinds, actual, predicted = stored["kinds"], stored["actual"], stored["predicted"]
    assert isinstance(kinds, list) and isinstance(actual, list) and isinstance(predicted, list)
    picked = [i for i, k in enumerate(kinds) if k == "farmland"]
    expected = summary([actual[i] for i in picked], [predicted[i] for i in picked])
    row = by_type.filter(pl.col("group") == "farmland").row(0, named=True)
    for key, value in expected.items():
        assert row[key] == pytest.approx(value), key
    provinces = groups.filter(pl.col("grouping") == "province")
    assert provinces["group"].to_list() == ["WC", "EC", "NC"]
    assert provinces["municipalities"].to_list() == [4, 4, 4]
    # Municipal error per province, from the shared metric function on that province's wards.
    ward_groups = stored["groups"]
    assert isinstance(ward_groups, pl.DataFrame)
    wards = ward_groups.with_columns(pl.Series("actual", actual), pl.Series("predicted", predicted))
    for code, name in (("1", "WC"), ("2", "EC"), ("3", "NC")):
        part = wards.filter(pl.col("province_code") == code)
        want = median_abs_municipal_error(part, "muni_code", "actual", "predicted")
        got = provinces.filter(pl.col("group") == name)["median_abs_municipal_error"][0]
        assert got == pytest.approx(want), name
    others = groups.filter(pl.col("grouping") != "province")
    assert others["municipalities"].null_count() == others.height
    public = groups.filter(pl.col("grouping") == "settlement_type_public")
    assert public["group"].to_list() == ["suburban", "rural_village", errors.POOLED]
    assert run.moran.morans_i > 0.5 and run.moran.p_value == pytest.approx(0.001)
    assert run.moran.wards == 100 and run.moran.islands == 0
    assert run.moran.neighbour_pairs == 180 + 162  # queen: edges plus diagonals on a 10 x 10 grid
    meta = json.loads(run.path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["rules_sha256"] == typology.RULES_SHA256
    assert meta["per_type_published"] is True
    for path in (config.PROCESSED_DIR / "errors").iterdir():
        assert config.PROCESSED_DIR in path.parents


def test_stale_predictions_are_refused(stored: dict[str, object]) -> None:
    typology.run_typology()
    meta_path = config.PROCESSED_DIR / "predictions" / "gbm_national_district_5fold.meta.json"
    for key, value in (
        ("features_sha256", "older"),
        ("tuning_code_sha256", "older"),
        ("fixed_search", False),
    ):
        meta = dict(stored["meta"])  # type: ignore[call-overload]
        meta[key] = value
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        with pytest.raises(ErrorsError):
            errors.run_errors("district_5fold")
    assert not (config.PROCESSED_DIR / "errors").exists()


def test_types_from_other_features_are_refused(stored: dict[str, object]) -> None:
    typology.run_typology()
    meta_path = config.PROCESSED_DIR / "settlement_types.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["features_sha256"] = "older"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(typology.TypologyError, match="other features"):
        errors.run_errors("district_5fold")


def test_types_from_other_code_are_refused(stored: dict[str, object]) -> None:
    typology.run_typology()
    meta_path = config.PROCESSED_DIR / "settlement_types.meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["typology_code_sha256"] = "older"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(typology.TypologyError, match="other code"):
        errors.run_errors("district_5fold")


def test_a_municipality_across_provinces_is_refused() -> None:
    table = pl.DataFrame(
        {
            "province_code": ["1", "1", "2", "2"],
            "muni_code": ["A", "B", "B", "C"],
            "actual": [100.0] * 4,
            "predicted": [110.0] * 4,
        }
    )
    with pytest.raises(ErrorsError, match="spans"):
        errors.province_municipal(table)


def test_province_municipal_error_by_hand() -> None:
    # Province 1: A sums 100 + 100 against 150 + 90 (error 0.2), B 200 against 150 (0.25),
    # C 100 against 130 (0.3). Median of 0.2, 0.25, 0.3 is 0.25.
    table = pl.DataFrame(
        {
            "province_code": ["1", "1", "1", "1"],
            "muni_code": ["A", "A", "B", "C"],
            "actual": [100.0, 100.0, 200.0, 100.0],
            "predicted": [150.0, 90.0, 150.0, 130.0],
        }
    )
    row = errors.province_municipal(table).row(0, named=True)
    assert row["municipalities"] == 3
    assert row["median_abs_municipal_error"] == pytest.approx(0.25)


def test_a_province_of_one_municipality_is_not_published(stored: dict[str, object]) -> None:
    typology.run_typology()
    run = errors.run_errors("district_5fold")
    one = run.groups.with_columns(
        pl.when(pl.col("group") == "NC")
        .then(pl.lit(1, dtype=pl.Int64))
        .otherwise(pl.col("municipalities"))
        .alias("municipalities")
    )
    with pytest.raises(ErrorsError, match="single municipality"):
        errors.errors_markdown(
            errors.ErrorsRun(one, run.public_types, run.moran, run.meta, run.path)
        )


def test_the_group_schema_keeps_municipal_columns_to_provinces(
    stored: dict[str, object],
) -> None:
    typology.run_typology()
    groups = errors.run_errors("district_5fold").groups
    bad = groups.with_columns(pl.lit(3, dtype=pl.Int64).alias("municipalities"))
    with pytest.raises(pandera.errors.SchemaError):
        schemas.ERROR_GROUPS.validate(bad)


def test_ward_geometry_is_read_with_only_three_columns(tmp_path: Path) -> None:
    import geopandas as gpd

    from wardpop.wards import read_ward_geometry

    frame = gpd.GeoDataFrame(
        {
            "ward_id": ["10000001", "10000002"],
            "boundary_year": pl.Series([2020, 2020], dtype=pl.Int16).to_numpy(),
            "ward_no": pl.Series([1, 2], dtype=pl.Int16).to_numpy(),
            "muni_code": ["CPT", "CPT"],
        },
        geometry=[box(18.4, -33.9, 18.41, -33.89), box(18.41, -33.9, 18.42, -33.89)],
        crs="EPSG:4326",
    )
    frame.to_parquet(tmp_path / "wards_2020.parquet")
    out = read_ward_geometry(2020, tmp_path)
    assert out.columns == ["ward_id", "boundary_year", "geometry"]
    assert out.schema["geometry"] == pl.Binary
    assert shapely.from_wkb(out["geometry"][0]).equals(box(18.4, -33.9, 18.41, -33.89))
    frame.to_crs("EPSG:3857").to_parquet(tmp_path / "wards_2020.parquet")
    with pytest.raises(ValueError, match="EPSG:4326"):
        read_ward_geometry(2020, tmp_path)


def test_only_the_district_scheme_is_analysed() -> None:
    with pytest.raises(ErrorsError, match="district_5fold"):
        errors.run_errors("random_5fold")


def test_cli_evaluate_writes_the_results_section(stored: dict[str, object]) -> None:
    result = CliRunner().invoke(app, ["evaluate"])
    assert result.exit_code == 0, result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "| Suburban | 40 |" in doc
    assert f"| {errors.POOLED_LABEL} | 30 |" in doc
    assert "| WC | 34 |" in doc
    assert "| Municipalities | Median abs. municipal % error |" in doc
    type_header = next(line for line in doc.splitlines() if line.startswith("| Settlement type"))
    assert type_header.endswith("| Within 50% |")  # municipalities span types: no column there
    assert "Moran's I of the log errors is" in doc
    assert "cluster in space" in doc
    ids = stored["ids"]
    assert isinstance(ids, list)
    assert not any(w in doc for w in ids)  # no ward is named
    assert not re.search(r"\b[1-9]\d{7}\b", doc)


def test_a_small_pool_stops_before_anything_public(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    make_stored(
        monkeypatch, tmp_path, {"suburban": 40, "rural_village": 35, "farmland": 15, "sparse": 10}
    )
    result = CliRunner().invoke(app, ["evaluate"])
    assert result.exit_code == 2
    assert "ask Ubayd" in result.output
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    assert "Suburban" not in doc
    # The private files are still written for Ubayd to look at.
    assert (config.PROCESSED_DIR / "errors" / "errors_district_5fold.parquet").is_file()


def test_cli_evaluate_types_only(stored: dict[str, object]) -> None:
    result = CliRunner().invoke(app, ["evaluate", "--step", "types"])
    assert result.exit_code == 0, result.output
    assert "Suburban: 40 wards" in result.output
    assert not (config.PROCESSED_DIR / "errors").exists()


def test_cli_evaluate_without_markers_reports_it(stored: dict[str, object]) -> None:
    (config.REPO_ROOT / "docs" / "results.md").write_text("no markers\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["evaluate"])
    assert result.exit_code == 1
    assert "results not written" in result.output


# --- public copy and guards ---------------------------------------------------------------


def _copy_check() -> object:
    spec = importlib.util.spec_from_file_location("copy_check", ROOT / "tests" / "test_copy.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_written_text_has_no_banned_phrase(stored: dict[str, object], tmp_path: Path) -> None:
    typology.run_typology()
    text = errors.errors_markdown(errors.run_errors("district_5fold"))
    copy = _copy_check()
    phrases = copy.banned_phrases(  # type: ignore[attr-defined]
        (ROOT / "docs" / "responsible-ai.md").read_text(encoding="utf-8")
    )
    page = tmp_path / "errors.md"
    page.write_text(text, encoding="utf-8")
    assert copy.find_banned([page], phrases) == []  # type: ignore[attr-defined]


def test_the_committed_results_file_has_the_error_section() -> None:
    from wardpop.models.baselines import replace_section

    doc = (ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    for scheme in errors.ERROR_SCHEMES:
        key = errors.results_key(scheme)
        start, end = f"<!-- {key}:start -->", f"<!-- {key}:end -->"
        assert doc.count(start) == 1 and doc.count(end) == 1, key
        assert doc.index(start) < doc.index(end)
        replace_section(doc, key, "body")


def imports_of(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module, *(f"{node.module}.{a.name}" for a in node.names)}
    return found


def test_the_evaluate_package_uses_no_geopandas_and_writes_no_release() -> None:
    files = sorted((SRC / "evaluate").glob("*.py"))
    assert {p.name for p in files} >= {"typology.py", "errors.py"}
    for path in files:
        imported = imports_of(path)
        assert not [m for m in imported if m.split(".")[0] == "geopandas"], path.name
        assert "wardpop.ee.gridded" not in imported, path.name
        text = path.read_text(encoding="utf-8")
        assert "RELEASE_DIR" not in text and "web/" not in text, path.name
