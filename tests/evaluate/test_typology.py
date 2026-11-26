"""Settlement-type rules (task T3.5, decision M25), on synthetic features only.

The rules may read building features and nothing else, and they are pinned by a hash so a
changed threshold cannot pass unnoticed after a per-type error table exists.
"""

import ast
import json
from pathlib import Path

import polars as pl
import pytest

from wardpop import config, schemas
from wardpop.ee.feature_groups import DERIVED_FEATURES, MODEL_FEATURES, feature_sources
from wardpop.evaluate import typology
from wardpop.evaluate.typology import (
    INPUTS,
    RULES,
    SETTLEMENT_TYPES,
    Condition,
    Rule,
    TypologyError,
    classify,
)

SRC = Path(__file__).resolve().parents[2] / "src" / "wardpop"

# The hash fixed in decision M25. Changing a rule changes it, and this test then fails.
PINNED = "a6319ac4115c6f39f329c4e17e73fbce296728ff1d8b8f082beda1d3c9999a37"


def features(*rows: tuple[float | None, ...]) -> pl.DataFrame:
    """Rows of (density, mean height, share under 20 m2, share 20 to 60 m2, dense distance)."""
    data: dict[str, list[object]] = {
        "ward_id": [f"1{i:07d}" for i in range(len(rows))],
        "boundary_year": [2020] * len(rows),
    }
    for k, name in enumerate(INPUTS):
        data[name] = [r[k] for r in rows]
    return pl.DataFrame(
        data,
        schema={
            "ward_id": pl.String,
            "boundary_year": pl.Int16,
            **dict.fromkeys(INPUTS, pl.Float64),
        },
    )


def types_of(*rows: tuple[float | None, ...]) -> list[str]:
    return classify(features(*rows))["settlement_type"].to_list()


# --- each rule, by hand ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ((5000, 15.0, 0.1, 0.1, 0.0), "high_rise_apartment"),
        ((1000, 12.0, 0.1, 0.1, 0.0), "high_rise_apartment"),  # both marks are inclusive
        ((5000, 15.0, 0.6, 0.3, 0.0), "high_rise_apartment"),  # the first rule that holds wins
        ((5000, 4.0, 0.3, 0.3, 0.0), "dense_small_structure"),
        ((1000, 4.0, 0.25, 0.25, 0.0), "dense_small_structure"),  # exactly half under 60 m2
        ((1500, 5.0, 0.1, 0.2, 0.0), "suburban"),
        ((1500, 11.99, 0.2, 0.29, 0.0), "suburban"),
        ((999.9, 5.0, 0.6, 0.3, 0.5), "small_town"),  # below the urban mark, near a dense cell
        ((300, 5.0, 0.1, 0.1, 1.0), "small_town"),
        ((0.5, 5.0, 0.1, 0.1, 0.8), "small_town"),  # the town rule comes before sparse
        ((300, 5.0, 0.1, 0.1, 1.01), "farmland"),
        ((0.99, 5.0, 0.6, 0.3, 30.0), "sparse"),
        ((0.0, None, None, None, 30.0), "sparse"),
        ((50, 4.0, 0.4, 0.3, 10.0), "rural_village"),
        ((10, 4.0, 0.25, 0.25, 10.0), "rural_village"),
        ((50, 4.0, 0.2, 0.2, 10.0), "farmland"),
        ((9.9, 4.0, 0.6, 0.3, 10.0), "farmland"),  # mostly small, but under the village density
        ((1.0, 4.0, 0.1, 0.1, 10.0), "farmland"),
    ],
)
def test_each_rule_by_hand(row: tuple[float | None, ...], expected: str) -> None:
    assert types_of(row) == [expected]


def test_a_condition_on_an_empty_value_is_false() -> None:
    assert types_of(
        (5000, None, None, None, 0.0),  # no height, no polygons: neither urban sub-rule holds
        (50, 4.0, None, None, 10.0),  # no polygons: not a village
        (0.5, 4.0, 0.6, 0.3, None),  # no dense cell within reach: not a town
        (5000, 4.0, 0.6, None, 0.0),  # one empty part makes the share empty
    ) == ["suburban", "farmland", "sparse", "suburban"]


def test_every_ward_gets_exactly_one_type_from_the_list() -> None:
    rows = [
        (d, h, a, b, n)
        for d in (0.0, 0.5, 5.0, 50.0, 999.0, 1000.0, 8000.0)
        for h in (None, 3.0, 12.0, 30.0)
        for a, b in ((None, None), (0.1, 0.1), (0.3, 0.3))
        for n in (None, 0.0, 1.0, 40.0)
    ]
    out = classify(features(*rows))
    assert out.height == len(rows)
    assert set(out["settlement_type"].to_list()) == set(SETTLEMENT_TYPES)


# --- building features only ------------------------------------------------------------


def test_inputs_are_allow_listed_building_features() -> None:
    sources = feature_sources()
    derived = {f.name for f in DERIVED_FEATURES}
    for name in INPUTS:
        assert name in MODEL_FEATURES, name
        source = sources[name].lower()
        from_buildings = "open buildings" in source or "open-buildings" in source
        assert from_buildings or (name in derived and name.startswith("building_")), name
    for part in ("population", "pop", "province", "district", "municipality", "muni", "ward"):
        assert all(part not in name.split("_") for name in INPUTS)


def test_a_population_or_other_column_cannot_change_a_type() -> None:
    rows = [(5000, 4.0, 0.3, 0.3, 0.0), (50, 4.0, 0.2, 0.2, 10.0), (0.5, 4.0, 0.1, 0.1, 9.0)]
    plain = classify(features(*rows))
    noisy = features(*rows).with_columns(
        pl.Series("population", [1e9, 1.0, 5e4]),
        pl.Series("lights_mean", [0.0, 99.0, 7.0]),
        pl.Series("province_code", ["9", "1", "5"]),
    )
    assert classify(noisy).equals(plain)


def test_the_module_reads_no_population_folds_or_geometry() -> None:
    tree = ast.parse((SRC / "evaluate" / "typology.py").read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported |= {node.module, *(f"{node.module}.{a.name}" for a in node.names)}
    banned = ("baselines", "gbm", "tuning", "folds", "wards", "gridded", "geopandas", "metrics")
    assert not [m for m in imported if any(b in m for b in banned)]
    text = (SRC / "evaluate" / "typology.py").read_text(encoding="utf-8")
    assert "ward_population" not in text and "POPULATION_FILE" not in text


# --- the rules are fixed (M25) ------------------------------------------------------------


def test_the_rules_hash_is_pinned() -> None:
    assert typology.rules_sha256() == typology.RULES_SHA256 == PINNED


def test_urban_mark_is_the_f10_dense_mark() -> None:
    from wardpop.ee.context import DENSE_PER_KM2

    assert typology.URBAN_PER_KM2 == DENSE_PER_KM2 == 1_000.0


@pytest.mark.parametrize(
    "changed",
    [
        tuple(
            Rule(r.settlement_type, (Condition("height_mean_m", ">=", 10.0), *r.conditions[:1]))
            if r.settlement_type == "high_rise_apartment"
            else r
            for r in RULES
        ),
        (RULES[1], RULES[0], *RULES[2:]),  # the same rules in another order
    ],
)
def test_any_change_to_the_rules_changes_the_hash(
    monkeypatch: pytest.MonkeyPatch, changed: tuple[Rule, ...]
) -> None:
    monkeypatch.setattr(typology, "RULES", changed)
    assert typology.rules_sha256() != PINNED


def test_the_type_lists_agree() -> None:
    assert schemas.SETTLEMENT_TYPE_NAMES == SETTLEMENT_TYPES
    assert tuple(typology.TYPE_LABELS) == SETTLEMENT_TYPES


@pytest.mark.parametrize(
    "rules",
    [
        RULES[:-1],  # a type without a rule
        (*RULES[:-1], Rule("farmland", (Condition("building_count_per_km2", "<", 5.0),))),
        (Rule("sparse", ()), *RULES[1:-1], RULES[0]),  # a catch-all that is not last
        (
            *RULES[:-1][:-1],
            Rule("rural_village", (Condition("lights_mean", ">=", 1.0),)),
            RULES[-1],
        ),
        (
            *RULES[:-1][:-1],
            Rule("rural_village", (Condition("height_mean_m", ">", 1.0),)),
            RULES[-1],
        ),
    ],
)
def test_bad_rule_sets_are_refused(rules: tuple[Rule, ...]) -> None:
    with pytest.raises(TypologyError):
        classify(features((5.0, 4.0, 0.1, 0.1, 9.0)), rules)


def test_bad_inputs_are_refused() -> None:
    with pytest.raises(TypologyError, match="NaN"):
        types_of((float("nan"), 4.0, 0.1, 0.1, 9.0))
    with pytest.raises(TypologyError, match="negative"):
        types_of((5.0, 4.0, -0.1, 0.1, 9.0))
    with pytest.raises(TypologyError, match="empty"):
        types_of((None, 4.0, 0.1, 0.1, 9.0))
    with pytest.raises(TypologyError, match="lack"):
        classify(features((5.0, 4.0, 0.1, 0.1, 9.0)).drop("dense_distance_km"))


# --- run_typology on a synthetic features file -------------------------------------------


@pytest.fixture
def processed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    folder = tmp_path / "processed"
    folder.mkdir()
    monkeypatch.setattr(config, "PROCESSED_DIR", folder)
    rows = [(5000, 4.0, 0.3, 0.3, 0.0), (50, 4.0, 0.2, 0.2, 10.0), (0.5, 4.0, 0.1, 0.1, 9.0)]
    features(*rows).with_columns(pl.Series("population", [1.0, 2.0, 3.0])).write_parquet(
        folder / "features.parquet"
    )
    return folder


def test_run_typology_writes_types_and_meta(processed: Path) -> None:
    types, meta, path = typology.run_typology()
    assert path == processed / "settlement_types.parquet"
    schemas.SETTLEMENT_TYPES.validate(pl.read_parquet(path))
    assert types["settlement_type"].to_list() == ["dense_small_structure", "farmland", "sparse"]
    stored = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert stored["rules_sha256"] == PINNED
    assert stored["wards_per_type"]["farmland"] == 1
    assert sum(stored["wards_per_type"].values()) == 3
    assert meta["features_sha256"] == stored["features_sha256"]


def test_run_typology_refuses_changed_rules(
    processed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(typology, "RULES_SHA256", "0" * 64)
    with pytest.raises(TypologyError, match="M25"):
        typology.run_typology()
    assert not (processed / "settlement_types.parquet").exists()


def test_stored_types_from_other_features_or_rules_are_refused(
    processed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, meta, _ = typology.run_typology()
    sha = str(meta["features_sha256"])
    assert typology.load_types(sha).height == 3
    with pytest.raises(TypologyError, match="other features"):
        typology.load_types("older")
    monkeypatch.setattr(typology, "RULES_SHA256", "0" * 64)
    with pytest.raises(TypologyError, match="other rules"):
        typology.load_types(sha)


def test_load_types_without_a_file_says_what_to_run(processed: Path) -> None:
    with pytest.raises(TypologyError, match="evaluate --step types"):
        typology.load_types("x")
