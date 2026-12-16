"""Per-province point errors under leave one province out (G10a, R2 item 1), on synthetic wards.

Every ward in a province is predicted at the same ratio to its actual figure, so each metric
has a value worked out by hand: the median absolute % error and the municipal error equal the
ratio's distance from 1, and the mean signed log error is ln(ratio).
"""

import importlib.util
import math
from pathlib import Path

import pandera.errors
import polars as pl
import pytest

from wardpop import schemas
from wardpop.evaluate import errors, province_lopo
from wardpop.models import tuning

ROOT = Path(__file__).resolve().parents[2]
# Province code, name (against the alphabet), errors held out and on district folds.
PROVINCES = [
    ("1", "Western Cape", 0.30, 0.28),
    ("2", "Northern Cape", 0.10, 0.02),
    ("3", "Free State", 0.25, 0.20),
]


def wards(scheme_errors: dict[str, float]) -> pl.DataFrame:
    rows = []
    for code, name, *_ in PROVINCES:
        for i in range(40):
            rows.append(
                {
                    "ward_id": f"{code}{i:07d}",
                    "boundary_year": 2020,
                    "province_code": code,
                    "province": name,
                    "muni_code": f"{code}{i % 2}",  # two municipalities of 20 wards
                    "actual": 1000.0,
                    "predicted": 1000.0 * (1 + scheme_errors[code]),
                }
            )
    return pl.DataFrame(rows)


LOPO = wards({code: held for code, _, held, _ in PROVINCES})
DISTRICT = wards({code: district for code, _, _, district in PROVINCES})


def test_the_table_has_hand_worked_values_in_province_code_order() -> None:
    table = province_lopo.province_error_table(LOPO, DISTRICT)
    assert table["province_code"].to_list() == ["1", "2", "3"]
    assert table["province"].to_list() == ["Western Cape", "Northern Cape", "Free State"]
    assert table["wards"].to_list() == [40, 40, 40]
    assert table["median_abs_pct_error"].to_list() == pytest.approx([0.30, 0.10, 0.25])
    assert table["mean_signed_log_error"].to_list() == pytest.approx(
        [math.log(1.30), math.log(1.10), math.log(1.25)]
    )
    assert table["municipalities"].to_list() == [2, 2, 2]
    assert table["median_abs_municipal_error"].to_list() == pytest.approx([0.30, 0.10, 0.25])
    assert table["district_median_abs_pct_error"].to_list() == pytest.approx([0.28, 0.02, 0.20])


def test_row_order_ignores_the_input_order_and_the_errors() -> None:
    shuffled = LOPO.sort("ward_id", descending=True)
    table = province_lopo.province_error_table(shuffled, DISTRICT.sort("province"))
    assert table["province_code"].to_list() == ["1", "2", "3"]  # not 2, 3, 1 by error


def test_the_sentence_names_the_two_provinces_with_their_figures() -> None:
    table = province_lopo.province_error_table(LOPO, DISTRICT)
    text = province_lopo.named_provinces_sentence(table)
    # Largest held-out median: Western Cape 30.0%. Largest increase: Northern Cape, 2.0% to
    # 10.0% (+8.0 points), ahead of Free State (+5.0) and Western Cape (+2.0).
    assert "differ most in Western Cape (median 30.0%, mean signed log error +0.262)" in text
    assert (
        "grows most against district folds in Northern Cape, from 2.0% to 10.0% (+8.0 points)"
        in text
    )


def test_no_growth_is_said_plainly() -> None:
    table = province_lopo.province_error_table(DISTRICT, LOPO)  # held out is lower everywhere
    text = province_lopo.named_provinces_sentence(table)
    assert "No province differs more than it does on district folds" in text
    assert "grows most" not in text


def test_the_markdown_has_one_row_per_province_and_neutral_wording(tmp_path: Path) -> None:
    text = province_lopo.province_error_markdown(province_lopo.province_error_table(LOPO, DISTRICT))
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    assert rows[1:] == [
        "| Western Cape | 40 | 30.0% | +0.262 | 2 | 30.0% | 28.0% |",
        "| Northern Cape | 40 | 10.0% | +0.095 | 2 | 10.0% | 2.0% |",
        "| Free State | 40 | 25.0% | +0.223 | 2 | 25.0% | 20.0% |",
    ]
    spec = importlib.util.spec_from_file_location("copy_check", ROOT / "tests" / "test_copy.py")
    assert spec and spec.loader
    copy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(copy)
    phrases = copy.banned_phrases((ROOT / "docs" / "responsible-ai.md").read_text(encoding="utf-8"))
    page = tmp_path / "page.md"
    page.write_text(text, encoding="utf-8")
    assert copy.find_banned([page], phrases) == []
    assert "worst" not in text.lower()


def test_small_or_single_municipality_provinces_are_refused() -> None:
    few = LOPO.filter(~((pl.col("province_code") == "3") & (pl.col("ward_id") > "30000019")))
    with pytest.raises(errors.ErrorsError, match="fewer than 30 wards"):
        province_lopo.province_error_table(
            few, DISTRICT.filter(pl.col("ward_id").is_in(few["ward_id"]))
        )
    single = LOPO.with_columns(
        pl.when(pl.col("province_code") == "3")
        .then(pl.lit("30"))
        .otherwise(pl.col("muni_code"))
        .alias("muni_code")
    )
    with pytest.raises(errors.ErrorsError, match="single municipality"):
        province_lopo.province_error_table(single, DISTRICT)
    with pytest.raises(errors.ErrorsError, match="same wards"):
        province_lopo.province_error_table(LOPO, DISTRICT.head(100))


def test_the_schema_refuses_bad_figures() -> None:
    good = province_lopo.province_error_table(LOPO, DISTRICT)
    schemas.PROVINCE_LOPO_ERRORS.validate(good)
    for column, value in (
        ("median_abs_pct_error", -0.1),
        ("mean_signed_log_error", float("inf")),
        ("district_median_abs_pct_error", -0.1),
        ("wards", 0),
        ("province", ""),
    ):
        bad = good.with_columns(pl.lit(value).cast(good.schema[column]).alias(column))
        with pytest.raises(pandera.errors.SchemaError):
            schemas.PROVINCE_LOPO_ERRORS.validate(bad)
    with pytest.raises(pandera.errors.SchemaError):
        schemas.PROVINCE_LOPO_ERRORS.validate(good.with_columns(pl.lit("1").alias("province_code")))


def test_the_stored_loader_reads_both_schemes(monkeypatch: pytest.MonkeyPatch) -> None:
    by_scheme = {"province_lopo": LOPO, "district_5fold": DISTRICT}
    seen: list[str] = []

    def fake_predictions(scheme: str, hashes: object) -> pl.DataFrame:
        seen.append(scheme)
        return by_scheme[scheme].select("ward_id", "boundary_year", "predicted")

    ward_info = LOPO.select("ward_id", "boundary_year", "actual")
    groups = LOPO.select("ward_id", "boundary_year", "province_code", "province", "muni_code")
    monkeypatch.setattr(errors, "load_predictions", fake_predictions)
    monkeypatch.setattr(errors, "data_hashes", lambda: {})
    monkeypatch.setattr(errors, "load_population", lambda: ward_info)
    monkeypatch.setattr(errors, "load_ward_groups", lambda: groups)
    text = province_lopo.province_lopo_markdown()
    assert seen == ["province_lopo", "district_5fold"]
    assert "| Northern Cape | 40 | 10.0% |" in text


def test_the_module_is_not_the_hashed_tuning_file() -> None:
    # tuning.py is hashed into the stored predictions (`errors.tuning_code_sha256`), so the new
    # table must be written by other code.
    assert Path(province_lopo.__file__).name != "tuning.py"
    assert "province_lopo_markdown" not in Path(tuning.__file__).read_text(encoding="utf-8")
