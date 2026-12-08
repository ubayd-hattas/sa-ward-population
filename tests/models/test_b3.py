"""Baseline B3 tests, on synthetic wards and synthetic comparison files only.

No real population and no real product sum is read. The comparison metas are written here in
the shape `ee.gridded.extract_product` writes; `tests/ee/test_gridded.py` runs that function
against the fake client and checks that B3 accepts its real output.
"""

import json
import math
import os
import shutil
import sys
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pandera.errors
import polars as pl
import pytest
import shapely
from shapely.geometry import box
from test_tuning import TINY, _wards
from typer.testing import CliRunner

from wardpop import config
from wardpop.cli import app
from wardpop.ee import gridded
from wardpop.ee.upload import chunk_province
from wardpop.models import b3, baselines, tuning
from wardpop.models.baselines import BASELINES, TARGET
from wardpop.validation.metrics import median_abs_municipal_error, median_abs_pct_error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_copy import WORDING_FILE, banned_phrases

PROVINCES = {"1": "WC", "2": "EC", "3": "NC"}
SCHEME = "district_5fold"
FACTOR = {gridded.WORLDPOP.key: 1.1, gridded.GHS_POP.key: 0.8}
CRS = {gridded.WORLDPOP.key: "EPSG:4326", gridded.GHS_POP.key: "ESRI:54009"}


def _ward_table(table: pl.DataFrame) -> pl.DataFrame:
    """A 2020 ward table for the synthetic wards: small boxes in a row."""
    boxes = [box(18 + 0.01 * i, -33, 18.009 + 0.01 * i, -32.99) for i in range(table.height)]
    return table.select(
        "ward_id",
        "district_code",
        pl.col("province_code").replace_strict(PROVINCES).alias("province"),
    ).with_columns(pl.Series("geometry", [shapely.to_wkb(g) for g in boxes], dtype=pl.Binary))


def _sums(table: pl.DataFrame, key: str) -> dict[str, float]:
    return {w: FACTOR[key] * p for w, p in table.select("ward_id", TARGET).iter_rows()}


def _write_province(
    product: gridded.Product,
    wards: pl.DataFrame,
    province: str,
    values: dict[str, float],
    folder: Path,
) -> None:
    """One province's CSV and meta, in the shape the gridded stage writes."""
    ids = sorted(wards.filter(pl.col("province") == province)["ward_id"].to_list())
    csv_path, meta_path = gridded.output_paths(product, province, folder)
    folder.mkdir(parents=True, exist_ok=True)
    frame = pl.DataFrame(
        {
            "ward_id": ids,
            "boundary_year": [2020] * len(ids),
            product.column: [values[w] for w in ids],
        }
    )
    frame.write_csv(csv_path)
    batches = gridded.plan_product(product, wards, province, chunk_province(wards, province))
    meta = {
        "product": asdict(product),
        "read_crs": CRS[product.key],
        "people_total": float(frame[product.column].sum()),
        "csv_sha256": baselines._sha256(csv_path),
        "batches": [{"district": b.district, "output_asset": b.output} for b in batches],
    }
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def _edit_meta(product: gridded.Product, province: str, change: Callable[[Any], None]) -> None:
    _, meta_path = gridded.output_paths(product, province, gridded.COMPARISON_DIR)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    change(meta)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def _edit_csv(
    product: gridded.Product, province: str, change: Callable[[pl.DataFrame], pl.DataFrame]
) -> None:
    """Change a CSV and keep its meta's hash and total in step, so only the content differs."""
    csv_path, _ = gridded.output_paths(product, province, gridded.COMPARISON_DIR)
    frame = change(pl.read_csv(csv_path, schema_overrides={"ward_id": pl.String}))
    frame.write_csv(csv_path)

    def update(meta: Any) -> None:
        meta["csv_sha256"] = baselines._sha256(csv_path)
        meta["people_total"] = float(frame[product.column].sum())

    _edit_meta(product, province, update)


def _baseline_paths() -> tuple[Path, Path]:
    path = config.PROCESSED_DIR / "predictions" / f"baselines_national_{SCHEME}.parquet"
    return path, path.with_suffix(".meta.json")


@pytest.fixture
def setup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pl.DataFrame:
    """Synthetic national files: table, stored baselines, and both products' CSVs."""
    from wardpop.validation import folds as folds_module
    from wardpop.validation.folds import FoldHashes

    table = _wards()
    wards = _ward_table(table)
    processed, interim = tmp_path / "data" / "processed", tmp_path / "data" / "interim"
    comparison = interim / "ee" / "comparison"
    (processed / "predictions").mkdir(parents=True)
    interim.mkdir(parents=True)
    (processed / "features.parquet").write_bytes(b"features")
    (interim / baselines.POPULATION_FILE).write_bytes(b"population")
    (tmp_path / "docs").mkdir()
    markers = "".join(
        f"<!-- {key}:start -->\n<!-- {key}:end -->\n"
        for key in (f"national_baselines:{SCHEME}", f"national:{SCHEME}")
    )
    (tmp_path / "docs" / "results.md").write_text(markers, encoding="utf-8")
    monkeypatch.setattr(config, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(config, "PROCESSED_DIR", processed)
    monkeypatch.setattr(config, "INTERIM_DIR", interim)
    monkeypatch.setattr(gridded, "COMPARISON_DIR", comparison)
    monkeypatch.setattr(b3, "read_wards", lambda year: wards)
    monkeypatch.setattr(baselines, "load_table", lambda scheme, columns=(): table)
    monkeypatch.setattr(tuning, "load_national_table", lambda scheme: table)
    fake = FoldHashes(file_sha256="f" * 64, content_sha256="c" * 64)
    monkeypatch.setattr(folds_module, "fold_hashes", lambda path: fake)
    monkeypatch.setattr(tuning, "search_settings", lambda: TINY)
    monkeypatch.setattr(config, "NATIONAL_SEARCH_SHA256", tuning.search_sha256(TINY))

    for product in gridded.PRODUCTS.values():
        for province in PROVINCES.values():
            _write_province(product, wards, province, _sums(table, product.key), comparison)

    predictions = baselines.out_of_fold(table, SCHEME).with_columns(
        pl.lit(2020, dtype=pl.Int16).alias("boundary_year"), pl.lit(SCHEME).alias("scheme")
    )
    path, meta_path = _baseline_paths()
    predictions.select(
        "ward_id", "boundary_year", "scheme", "fold", "baseline", "predicted"
    ).write_parquet(path)
    meta = {
        "scheme": SCHEME,
        "folds_file_sha256": fake.file_sha256,
        "folds_content_sha256": fake.content_sha256,
        "features_sha256": baselines._sha256(processed / "features.parquet"),
        "population_sha256": baselines._sha256(interim / baselines.POPULATION_FILE),
        "baselines_code_sha256": baselines.code_sha256(),
        "results": baselines.score(table, predictions).to_dicts(),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return table


def _assert_refused(match: str) -> None:
    """B3 stops with this message and leaves the stored baseline files as they were."""
    before = [p.read_bytes() for p in _baseline_paths()]
    with pytest.raises(b3.B3Error, match=match):
        b3.run_b3(SCHEME)
    assert [p.read_bytes() for p in _baseline_paths()] == before


# Rows and scores ----------------------------------------------------------------------------


def test_b3_rows_join_the_stored_baselines_without_changing_them(setup: pl.DataFrame) -> None:
    path, meta_path = _baseline_paths()
    old_rows = pl.read_parquet(path)
    old_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    results, written = b3.run_b3(SCHEME)
    assert written == path
    rows = pl.read_parquet(path)
    assert rows.head(old_rows.height).equals(old_rows)
    added = rows.slice(old_rows.height)
    b3.B3_PREDICTIONS.validate(added)
    assert added.height == 2 * setup.height
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["results"][: len(BASELINES)] == old_meta["results"]
    assert results["baseline"].to_list() == [*BASELINES, *b3.B3_BASELINES]
    for key in old_meta:
        if key != "results":
            assert meta[key] == old_meta[key]
    assert meta["baseline_notes"] == list(b3.B3_NOTES)
    assert len(meta["appended_input_sha256"]) == 2 * 3 * 2  # products, provinces, CSV and meta


def test_b3_is_the_ward_sum_on_the_same_folds_with_the_same_metrics(setup: pl.DataFrame) -> None:
    results, path = b3.run_b3(SCHEME)
    rows = pl.read_parquet(path)
    folds = dict(setup.select("ward_id", SCHEME).iter_rows())
    for key, name in b3.PRODUCT_BASELINES.items():
        part = rows.filter(pl.col("baseline") == name)
        assert dict(part.select("ward_id", "predicted").iter_rows()) == _sums(setup, key)
        assert dict(part.select("ward_id", "fold").iter_rows()) == folds
        joined = part.join(
            setup.select("ward_id", "muni_code", pl.col(TARGET).alias("actual")), on="ward_id"
        )
        scored = results.filter(pl.col("baseline") == name).row(0, named=True)
        assert scored["wards"] == setup.height
        assert scored["median_abs_pct_error"] == pytest.approx(abs(FACTOR[key] - 1))
        assert scored["mean_signed_log_error"] == pytest.approx(math.log(FACTOR[key]))
        assert scored["median_abs_pct_error"] == median_abs_pct_error(
            joined["actual"].to_list(), joined["predicted"].to_list()
        )
        assert scored["median_abs_municipal_error"] == median_abs_municipal_error(joined)


def test_running_b3_twice_changes_nothing(setup: pl.DataFrame) -> None:
    first, path = b3.run_b3(SCHEME)
    rows = pl.read_parquet(path)
    second, _ = b3.run_b3(SCHEME)
    assert second.equals(first)
    assert pl.read_parquet(path).equals(rows)


# Stale comparison inputs --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version", "0"),
        ("asset", "WorldPop/OTHER"),
        ("band", "other"),
        ("year", 2020),
        ("key", "ghspop_2020"),
        ("properties", []),
    ],
)
def test_a_meta_for_another_product_definition_is_refused(
    setup: pl.DataFrame, field: str, value: object
) -> None:
    _edit_meta(gridded.WORLDPOP, "EC", lambda m: m["product"].update({field: value}))
    _assert_refused(f"stale: the product's {field}")


def test_a_new_product_version_in_the_code_refuses_the_old_files(
    setup: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    newer = replace(gridded.WORLDPOP, version="2")
    monkeypatch.setitem(gridded.PRODUCTS, newer.key, newer)
    _assert_refused("version")


def test_changed_ward_geometry_makes_the_files_stale(
    setup: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    wards = _ward_table(setup)
    moved = shapely.to_wkb(box(30, -30, 30.01, -29.99))
    changed = wards.with_columns(
        pl.when(pl.col("ward_id") == wards["ward_id"][0])
        .then(pl.lit(moved, dtype=pl.Binary))
        .otherwise(pl.col("geometry"))
        .alias("geometry")
    )
    monkeypatch.setattr(b3, "read_wards", lambda year: changed)
    _assert_refused("export batches")


@pytest.mark.parametrize("change", ["drop", "repeat"])
def test_a_missing_or_repeated_batch_is_refused(setup: pl.DataFrame, change: str) -> None:
    def edit(meta: Any) -> None:
        if change == "drop":
            meta["batches"] = meta["batches"][1:]
        else:
            meta["batches"].append(meta["batches"][0])

    _edit_meta(gridded.GHS_POP, "WC", edit)
    _assert_refused("export batches")


def test_an_edited_csv_is_refused_by_its_hash(setup: pl.DataFrame) -> None:
    csv_path, _ = gridded.output_paths(gridded.WORLDPOP, "WC", gridded.COMPARISON_DIR)
    csv_path.write_text(csv_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    _assert_refused("csv_sha256")


def test_a_meta_without_a_csv_hash_is_refused(setup: pl.DataFrame) -> None:
    _edit_meta(gridded.WORLDPOP, "WC", lambda m: m.pop("csv_sha256"))
    _assert_refused("csv_sha256")


def test_a_total_that_differs_from_the_meta_is_refused(setup: pl.DataFrame) -> None:
    _edit_meta(gridded.WORLDPOP, "NC", lambda m: m.update(people_total=m["people_total"] + 1))
    _assert_refused("does not sum")


def test_worldpop_read_in_another_crs_is_refused(setup: pl.DataFrame) -> None:
    _edit_meta(gridded.WORLDPOP, "NC", lambda m: m.update(read_crs="EPSG:32734"))
    _assert_refused("CRS")


def test_provinces_in_two_crs_are_refused(setup: pl.DataFrame) -> None:
    _edit_meta(gridded.GHS_POP, "NC", lambda m: m.update(read_crs="EPSG:4326"))
    _assert_refused("several CRS")


# No silent gaps ------------------------------------------------------------------------------


@pytest.mark.parametrize("suffix", [".csv", ".meta.json"])
def test_a_missing_province_file_is_refused(setup: pl.DataFrame, suffix: str) -> None:
    (gridded.COMPARISON_DIR / f"worldpop_2022_EC{suffix}").unlink()
    _assert_refused("no CSV and meta for EC")


def test_worldpop_alone_runs_labelled_so(setup: pl.DataFrame) -> None:
    """Decision C12: with no GHS-POP file and the opt-in written, B3 is WorldPop alone, and
    says so."""
    for path in gridded.COMPARISON_DIR.glob("ghspop_*"):
        path.unlink()
    _opt_in()
    results, path = b3.run_b3(SCHEME)
    worldpop = b3.PRODUCT_BASELINES[gridded.WORLDPOP.key]
    assert results["baseline"].to_list() == [*BASELINES, worldpop]
    rows = pl.read_parquet(path)
    assert set(rows["baseline"].unique().to_list()) == {*BASELINES, worldpop}
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["b3"]["label"] == "B3 (WorldPop only)"
    assert meta["b3"]["worldpop_only_reason"] == "GHS-POP pilot failed a check"
    assert list(meta["b3"]["products"]) == [worldpop]
    assert f"ee/comparison/{b3.WORLDPOP_ONLY_MARKER}" in meta["appended_input_sha256"]
    assert meta["baseline_notes"] == list(b3.WORLDPOP_ONLY_NOTES)
    assert all("ghspop" not in name for name in meta["appended_input_sha256"])
    text = b3.b3_markdown(results)
    assert text.count("B3 (WorldPop only)") == 1
    assert "B3_ghspop" not in text and "Both" not in text

    # The national run reports it with the same label and no GHS-POP row.
    run = tuning.run_national(SCHEME, track=False)
    assert run.results["baseline"].to_list() == ["LightGBM", *BASELINES, worldpop]
    assert "B3 (WorldPop only)" in tuning.national_markdown(run)


def _opt_in(text: str = '{"reason": "GHS-POP pilot failed a check"}') -> None:
    b3.worldpop_only_marker().write_text(text, encoding="utf-8")


def test_both_products_are_labelled_so(setup: pl.DataFrame) -> None:
    _, path = b3.run_b3(SCHEME)
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["b3"]["label"] == "B3 (WorldPop and GHS-POP)"
    assert meta["b3"]["worldpop_only_reason"] is None


def test_worldpop_alone_without_the_opt_in_is_refused(setup: pl.DataFrame) -> None:
    """C12 allows WorldPop alone only after the GHS-POP fix failed: never by default."""
    for path in gridded.COMPARISON_DIR.glob("ghspop_*"):
        path.unlink()
    assert not b3.b3_can_run()
    _assert_refused("no CSV and meta for any province.*b3-worldpop-only.json")


@pytest.mark.parametrize("text", ["{}", '{"reason": "  "}', "not json"])
def test_an_opt_in_with_no_reason_is_refused(setup: pl.DataFrame, text: str) -> None:
    for path in gridded.COMPARISON_DIR.glob("ghspop_*"):
        path.unlink()
    _opt_in(text)
    assert b3.b3_can_run()
    _assert_refused('must be JSON with a "reason"')


def test_the_opt_in_beside_ghspop_files_is_refused(setup: pl.DataFrame) -> None:
    _opt_in()
    _assert_refused("both present")


@pytest.mark.parametrize("suffix", [".csv", ".meta.json"])
def test_ghspop_in_some_provinces_only_is_refused(setup: pl.DataFrame, suffix: str) -> None:
    """A partial GHS-POP is not quietly dropped to WorldPop alone."""
    (gridded.COMPARISON_DIR / f"ghspop_2020_EC{suffix}").unlink()
    _assert_refused("ghspop_2020: no CSV and meta for EC")


def test_ghspop_alone_is_not_enough(setup: pl.DataFrame) -> None:
    for path in gridded.COMPARISON_DIR.glob("worldpop_*"):
        path.unlink()
    _assert_refused("worldpop_2022: no CSV and meta")


def test_the_label_names_only_the_two_known_choices() -> None:
    worldpop, ghspop = (b3.PRODUCT_BASELINES[p.key] for p in (gridded.WORLDPOP, gridded.GHS_POP))
    assert b3.label_for([worldpop]) == "B3 (WorldPop only)"
    assert b3.label_for([ghspop, worldpop]) == "B3 (WorldPop and GHS-POP)"
    with pytest.raises(b3.B3Error):
        b3.label_for([ghspop])
    with pytest.raises(b3.B3Error):
        b3.label_for([])


def test_comparison_files_lists_what_is_there(setup: pl.DataFrame, tmp_path: Path) -> None:
    assert len(b3.comparison_files()) == 2 * 3 * 2  # products, provinces, CSV and meta
    assert b3.comparison_files(tmp_path / "nowhere") == []
    _opt_in()  # the opt-in is listed too, so writing it reruns `train-b3`
    assert b3.worldpop_only_marker() in b3.comparison_files()


def test_a_csv_short_of_a_ward_is_refused(setup: pl.DataFrame) -> None:
    _edit_csv(gridded.GHS_POP, "EC", lambda f: f.slice(1))
    _assert_refused("1 wards of EC are missing")


def test_a_repeated_ward_is_refused(setup: pl.DataFrame) -> None:
    _edit_csv(gridded.GHS_POP, "EC", lambda f: pl.concat([f, f.head(1)]))
    _assert_refused("failed its schema")


@pytest.mark.parametrize("value", [None, -1.0, float("nan")])
def test_a_bad_value_is_refused(setup: pl.DataFrame, value: float | None) -> None:
    first = pl.int_range(pl.len()) == 0
    column = gridded.WORLDPOP.column
    csv_path, _ = gridded.output_paths(gridded.WORLDPOP, "WC", gridded.COMPARISON_DIR)
    frame = pl.read_csv(csv_path, schema_overrides={"ward_id": pl.String})
    frame.with_columns(
        pl.when(first).then(pl.lit(value, dtype=pl.Float64)).otherwise(column).alias(column)
    ).write_csv(csv_path)
    _edit_meta(gridded.WORLDPOP, "WC", lambda m: m.update(csv_sha256=baselines._sha256(csv_path)))
    _assert_refused("failed its schema")


def test_a_ward_with_zero_people_stops_the_run(setup: pl.DataFrame) -> None:
    column = gridded.WORLDPOP.column
    _edit_csv(
        gridded.WORLDPOP,
        "WC",
        lambda f: f.with_columns(
            pl.when(pl.int_range(pl.len()) == 0).then(0.0).otherwise(column).alias(column)
        ),
    )
    _assert_refused("1 wards sum to 0 people")


def test_a_features_table_short_of_a_ward_is_refused(
    setup: pl.DataFrame, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(baselines, "load_table", lambda scheme: setup.slice(1))
    _assert_refused("needs every 2020 ward")


def test_the_join_refuses_to_drop_a_ward(setup: pl.DataFrame) -> None:
    sums = pl.DataFrame({"ward_id": setup["ward_id"], "predicted": setup[TARGET]})
    with pytest.raises(b3.B3Error, match="1 scored wards have no sum"):
        b3.predictions_for(setup, SCHEME, "B3_worldpop_2022", sums.slice(1))
    with pytest.raises(b3.B3Error, match="1 summed wards are not scored"):
        b3.predictions_for(setup.slice(1), SCHEME, "B3_worldpop_2022", sums)


# Stored baselines, schemes and the pilot ----------------------------------------------------


def test_stale_stored_baselines_are_refused(setup: pl.DataFrame) -> None:
    (config.PROCESSED_DIR / "features.parquet").write_bytes(b"newer features")
    _assert_refused("features_sha256")


def test_stored_baselines_missing_a_row_are_refused(setup: pl.DataFrame) -> None:
    path, _ = _baseline_paths()
    pl.read_parquet(path).filter(pl.col("baseline") != "B0b").write_parquet(path)
    _assert_refused("B0b rows")


def test_the_pilot_scheme_is_refused(setup: pl.DataFrame) -> None:
    with pytest.raises(b3.B3Error, match="pilot tables do not change"):
        b3.run_b3("pilot_wc")


def test_the_existing_baselines_do_not_include_b3() -> None:
    assert BASELINES == ("B0", "B0b", "B1", "B2_volume", "B2_volume_built")


def test_the_schema_refuses_other_names_and_zero(setup: pl.DataFrame) -> None:
    sums = pl.DataFrame({"ward_id": setup["ward_id"], "predicted": setup[TARGET]})
    rows = b3.predictions_for(setup, SCHEME, "B3_worldpop_2022", sums)
    b3.B3_PREDICTIONS.validate(rows)
    for bad in (
        rows.with_columns(pl.lit("B1").alias("baseline")),
        rows.with_columns(pl.lit(0.0).alias("predicted")),
        rows.with_columns(pl.lit("pilot_wc").alias("scheme")),
        pl.concat([rows, rows.head(1)]),
    ):
        with pytest.raises(pandera.errors.SchemaError):
            b3.B3_PREDICTIONS.validate(bad)


# The national run reads them ----------------------------------------------------------------


def test_the_national_run_reports_b3_with_the_other_baselines(setup: pl.DataFrame) -> None:
    b3.run_b3(SCHEME)
    run = tuning.run_national(SCHEME, track=False)
    methods = ["LightGBM", *BASELINES, *sorted(b3.B3_BASELINES)]
    assert run.results["baseline"].to_list() == methods
    assert run.results_without_western_cape["baseline"].to_list() == methods
    outside = setup.filter(pl.col("province_code") != "1").height
    assert (run.results_without_western_cape["wards"] == outside).all()
    text = tuning.national_markdown(run)
    for note in b3.B3_NOTES:
        assert note in text
    assert "is not in these tables" not in text


def test_a_national_run_without_b3_says_so(setup: pl.DataFrame) -> None:
    run = tuning.run_national(SCHEME, track=False)
    assert run.results["baseline"].to_list() == ["LightGBM", *BASELINES]
    assert "B3, the comparison products, is not in these tables." in tuning.national_markdown(run)


@pytest.mark.parametrize("name", ["worldpop_2022_WC.csv", "ghspop_2020_NC.meta.json"])
def test_the_national_run_refuses_b3_rows_from_changed_files(
    setup: pl.DataFrame, name: str
) -> None:
    b3.run_b3(SCHEME)
    path = gridded.COMPARISON_DIR / name
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(tuning.TuningError, match=f"files that have changed.*{name}"):
        tuning.run_national(SCHEME, track=False)


def _edit_baseline_meta(change: Callable[[Any], None]) -> None:
    _, meta_path = _baseline_paths()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    change(meta)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")


def test_b3_records_the_bytes_of_its_code_and_the_product_definitions(
    setup: pl.DataFrame,
) -> None:
    b3.run_b3(SCHEME)
    path, meta_path = _baseline_paths()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    package = Path(gridded.__file__).parents[1]
    assert meta["appended_code_sha256"] == {
        name: baselines._sha256(package / name) for name in ("models/b3.py", "ee/gridded.py")
    }
    assert meta["appended_predictions_sha256"] == baselines._sha256(path)
    assert not list(path.parent.glob("*.tmp"))


@pytest.mark.parametrize("name", ["models/b3.py", "ee/gridded.py"])
def test_the_national_run_refuses_b3_rows_from_changed_code(setup: pl.DataFrame, name: str) -> None:
    b3.run_b3(SCHEME)
    _edit_baseline_meta(lambda m: m["appended_code_sha256"].update({name: "older"}))
    with pytest.raises(tuning.TuningError, match=f"files that have changed \\({name}"):
        tuning.run_national(SCHEME, track=False)


def test_the_national_run_refuses_a_parquet_the_meta_was_not_written_with(
    setup: pl.DataFrame,
) -> None:
    b3.run_b3(SCHEME)
    path, _ = _baseline_paths()
    pl.read_parquet(path).with_columns(pl.col("predicted") * 2).write_parquet(path)
    with pytest.raises(tuning.TuningError, match=r"baselines_national_district_5fold\.parquet"):
        tuning.run_national(SCHEME, track=False)


@pytest.mark.parametrize("key", ["appended_input_sha256", "appended_code_sha256"])
def test_a_malformed_record_is_refused(setup: pl.DataFrame, key: str) -> None:
    b3.run_b3(SCHEME)
    _edit_baseline_meta(lambda m: m.update({key: ["not", "a", "table"]}))
    with pytest.raises(tuning.TuningError, match="malformed record"):
        tuning.run_national(SCHEME, track=False)


@pytest.mark.parametrize("failing", [".parquet", ".meta.json"])
@pytest.mark.parametrize("earlier_run", [False, True])
def test_a_failed_write_leaves_no_meta_vouching_for_another_parquet(
    setup: pl.DataFrame, monkeypatch: pytest.MonkeyPatch, failing: str, earlier_run: bool
) -> None:
    if earlier_run:
        b3.run_b3(SCHEME)
        _edit_csv(
            gridded.WORLDPOP,
            "WC",
            lambda f: f.with_columns(pl.col(gridded.WORLDPOP.column) * 2),
        )
    path, meta_path = _baseline_paths()
    before = path.read_bytes(), meta_path.read_bytes()
    real = os.replace

    def replace(source: Path, target: Path) -> None:
        if str(target).endswith(failing):
            raise OSError("disk full")
        real(source, target)

    monkeypatch.setattr(b3.os, "replace", replace)
    with pytest.raises(OSError, match="disk full"):
        b3.run_b3(SCHEME)
    assert meta_path.read_bytes() == before[1]
    if failing == ".parquet":
        assert path.read_bytes() == before[0]
    else:  # new rows beside the old meta: the national run must not accept them
        with pytest.raises(tuning.TuningError, match=r"no record of|files that have changed"):
            tuning.run_national(SCHEME, track=False)
    monkeypatch.setattr(b3.os, "replace", real)
    b3.run_b3(SCHEME)  # running the step again repairs the pair
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["appended_predictions_sha256"] == baselines._sha256(path)


def test_a_comparison_folder_outside_the_interim_data_is_refused(
    setup: pl.DataFrame, tmp_path: Path
) -> None:
    outside = tmp_path / "elsewhere"
    shutil.copytree(gridded.COMPARISON_DIR, outside)
    with pytest.raises(b3.B3Error, match="inside the interim data folder"):
        b3.run_b3(SCHEME, comparison_dir=outside)


def test_the_national_run_refuses_added_rows_with_no_record(setup: pl.DataFrame) -> None:
    b3.run_b3(SCHEME)
    _, meta_path = _baseline_paths()
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    del meta["appended_input_sha256"]
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(tuning.TuningError, match="no record of"):
        tuning.run_national(SCHEME, track=False)


# The command and the copy -------------------------------------------------------------------


def test_train_b3_writes_the_national_baseline_section(setup: pl.DataFrame) -> None:
    result = CliRunner().invoke(app, ["train", "--model", "b3", "--scheme", SCHEME])
    assert result.exit_code == 0, result.output
    assert "National baselines, district-grouped 5-fold, with B3 (WorldPop and GHS-POP)" in (
        result.output
    )
    doc = (config.REPO_ROOT / "docs" / "results.md").read_text(encoding="utf-8")
    section = doc.split(f"<!-- national_baselines:{SCHEME}:start -->")[1].split(
        f"<!-- national_baselines:{SCHEME}:end -->"
    )[0]
    for name in (*BASELINES, *b3.B3_BASELINES):
        assert f"| {name} | {setup.height} |" in section
    assert "Median abs. municipal % error" in section
    assert b3.B3_NOTES[0] in section


def test_train_b3_stops_cleanly_on_a_missing_file(setup: pl.DataFrame) -> None:
    (gridded.COMPARISON_DIR / "worldpop_2022_EC.csv").unlink()
    result = CliRunner().invoke(app, ["train", "--model", "b3", "--scheme", SCHEME])
    assert result.exit_code == 2
    assert "train stopped" in result.output


def test_the_committed_results_file_has_every_national_baseline_section() -> None:
    doc = (Path(__file__).resolve().parents[2] / "docs" / "results.md").read_text(encoding="utf-8")
    for scheme in config.NATIONAL_SCHEMES:
        baselines.replace_section(doc, f"national_baselines:{scheme}", "x")
    assert set(b3.SCHEME_TITLES) == set(config.NATIONAL_SCHEMES)


@pytest.mark.parametrize("notes", [b3.B3_NOTES, b3.WORLDPOP_ONLY_NOTES])
def test_the_b3_notes_follow_the_wording_rules(notes: tuple[str, ...]) -> None:
    text = " ".join(notes).lower()
    for phrase in banned_phrases(WORDING_FILE.read_text(encoding="utf-8")):
        assert phrase.lower() not in text, phrase
    assert "census inputs" in text
    assert "not evidence of accuracy" in text
    assert "docs/" not in text and ".md" not in text
