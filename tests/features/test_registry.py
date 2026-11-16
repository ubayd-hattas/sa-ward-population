import re
from pathlib import Path

from wardpop.ee.feature_groups import (
    DERIVED_FEATURES,
    ID_COLUMNS,
    MODEL_FEATURES,
    NOT_MODEL_FEATURES,
    all_features,
    feature_sources,
    registry,
    table_features,
)
from wardpop.features.dictionary import DICTIONARY_PATH, render_dictionary, write_dictionary

# Name parts that mark an identifier, a population figure, a region or a coordinate. None of
# these may appear in a model feature name (decision M5).
FORBIDDEN_PARTS = {
    "id",
    "population",
    "pop",
    "province",
    "district",
    "municipality",
    "lat",
    "lon",
    "latitude",
    "longitude",
    "coverage",
    "valid",
}


def test_every_registered_feature_is_classified_exactly_once() -> None:
    names = [f.name for f in table_features()]
    assert len(names) == len(set(names))
    assert set(MODEL_FEATURES).isdisjoint(NOT_MODEL_FEATURES)
    assert set(MODEL_FEATURES) | set(NOT_MODEL_FEATURES) == set(names)


def test_the_allow_list_is_explicit_and_has_no_duplicates() -> None:
    assert len(MODEL_FEATURES) == len(set(MODEL_FEATURES))
    assert set(MODEL_FEATURES) <= set(all_features()) | {f.name for f in DERIVED_FEATURES}


def test_checks_and_the_reference_class_stay_off_the_allow_list() -> None:
    for name in ("valid_area_m2", "coverage", "lc_other_share"):
        assert name not in MODEL_FEATURES
        assert name in NOT_MODEL_FEATURES


def test_no_identifier_or_population_name_is_on_the_allow_list() -> None:
    for name in MODEL_FEATURES:
        assert name not in ID_COLUMNS
        assert not set(name.split("_")) & FORBIDDEN_PARTS, name


def test_the_registry_covers_the_table_in_order() -> None:
    assert [e.name for e in registry()] == [f.name for f in table_features()]
    assert set(feature_sources()) == {f.name for f in table_features()}
    for entry in registry():
        assert entry.model_use == (entry.name in MODEL_FEATURES)
        assert entry.model_use or entry.reason


def test_derived_features_are_registered_last() -> None:
    names = [f.name for f in table_features()]
    assert names[-len(DERIVED_FEATURES) :] == [f.name for f in DERIVED_FEATURES]


def test_committed_dictionary_matches_the_registry() -> None:
    assert DICTIONARY_PATH.read_text(encoding="utf-8") == render_dictionary()


def test_dictionary_lists_every_column_and_says_what_a_model_may_use() -> None:
    text = render_dictionary()
    for name in (*ID_COLUMNS, *(f.name for f in table_features())):
        assert re.search(rf"^\| `{name}` \|", text, flags=re.MULTILINE), name
    assert text.count("| Yes |") == len(MODEL_FEATURES)
    assert "No population figure of any kind" in text
    assert "—" not in text


def test_write_dictionary_writes_the_rendered_text(tmp_path: Path) -> None:
    path = write_dictionary(tmp_path / "dictionary.md")
    assert path.read_text(encoding="utf-8") == render_dictionary()
