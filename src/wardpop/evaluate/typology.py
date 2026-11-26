"""Settlement types from building features only (task T3.5, decision M25).

Each 2020 ward gets one of the seven types in method.md section 8, from fixed rules on five
building columns of the features table. The rules are data (`RULES`), checked in order; the
first rule whose conditions all hold gives the type, and the last rule has no condition, so
every ward gets exactly one type. A condition on an empty value is false; an empty
building density (D) is refused and stops the run.

Inputs, all on the model allow-list and all from Open Buildings:

- `building_count_per_km2` (D): buildings per km² of ward (2022 temporal layer, F16).
- `height_mean_m` (H): mean modelled height of built pixels; empty with no built area (F5).
- `v3_share_lt60`: share of the ward's V3 polygons under 60 m², the sum of the two smallest
  size bins of decision F10 (`v3_share_lt20` + `v3_share_20_60`); empty with no polygons.
- `dense_distance_km`: distance from a point inside the ward to the nearest 1 km cell with at
  least 1,000 buildings (F10, F11).

No population figure, no fitted value, no region identifier and no census figure of any year
is read: the loader reads these columns from the features table and nothing else. The
thresholds are first guesses from prior reasoning and the fixed values of F10, set before any
per-type error table existed and never tuned against population, errors or pilot scores.
Their reasons are in `docs/decisions.md` (M25). `RULES_SHA256` pins them: a changed rule
stops the run.
"""

import datetime
import hashlib
import json
import operator
from dataclasses import dataclass
from functools import reduce
from pathlib import Path

import polars as pl

from wardpop import config, schemas

# Display order, from method.md section 8. Tables follow this order, never an error order.
SETTLEMENT_TYPES: tuple[str, ...] = (
    "dense_small_structure",
    "suburban",
    "high_rise_apartment",
    "small_town",
    "rural_village",
    "farmland",
    "sparse",
)
TYPE_LABELS: dict[str, str] = {
    "dense_small_structure": "Dense small-structure",
    "suburban": "Suburban",
    "high_rise_apartment": "High-rise or apartment",
    "small_town": "Small town",
    "rural_village": "Rural village",
    "farmland": "Farmland",
    "sparse": "Sparse",
}

# Columns read from the features table.
INPUTS: tuple[str, ...] = (
    "building_count_per_km2",
    "height_mean_m",
    "v3_share_lt20",
    "v3_share_20_60",
    "dense_distance_km",
)
# Columns the rules use that are sums of inputs. Empty if any part is empty.
SUMS: dict[str, tuple[str, ...]] = {"v3_share_lt60": ("v3_share_lt20", "v3_share_20_60")}

# The thresholds (decision M25). Reasons in full in docs/decisions.md.
URBAN_PER_KM2 = 1_000.0  # F10's dense mark (`ee.context.DENSE_PER_KM2`), applied to the ward
HIGH_RISE_MEAN_HEIGHT_M = 12.0  # four storeys of about 3 m
SMALL_MAJORITY = 0.5  # most V3 footprints under 60 m² (F10 bin edge)
TOWN_DISTANCE_KM = 1.0  # within one cell of F10's 1 km dense grid
SPARSE_PER_KM2 = 1.0  # fewer than one building per km²
VILLAGE_PER_KM2 = 10.0  # a decade above sparse

OPERATORS = (">=", "<", "<=")


@dataclass(frozen=True)
class Condition:
    column: str
    op: str
    value: float


@dataclass(frozen=True)
class Rule:
    settlement_type: str
    conditions: tuple[Condition, ...]


D, H, SMALL, NEAR = "building_count_per_km2", "height_mean_m", "v3_share_lt60", "dense_distance_km"
RULES: tuple[Rule, ...] = (
    Rule(
        "high_rise_apartment",
        (Condition(D, ">=", URBAN_PER_KM2), Condition(H, ">=", HIGH_RISE_MEAN_HEIGHT_M)),
    ),
    Rule(
        "dense_small_structure",
        (Condition(D, ">=", URBAN_PER_KM2), Condition(SMALL, ">=", SMALL_MAJORITY)),
    ),
    Rule("suburban", (Condition(D, ">=", URBAN_PER_KM2),)),
    Rule("small_town", (Condition(NEAR, "<=", TOWN_DISTANCE_KM),)),
    Rule("sparse", (Condition(D, "<", SPARSE_PER_KM2),)),
    Rule(
        "rural_village",
        (Condition(D, ">=", VILLAGE_PER_KM2), Condition(SMALL, ">=", SMALL_MAJORITY)),
    ),
    Rule("farmland", ()),
)
# The empty-value rule is part of what the hash covers.
EMPTY_VALUE_RULE = "a condition on an empty value is false"
# SHA-256 of `rules_document()` as canonical JSON. Pinned on 26 November 2026 in the code-only
# PR, before any per-type error table existed (decision M25). A test pins it as well.
RULES_SHA256 = "a6319ac4115c6f39f329c4e17e73fbce296728ff1d8b8f082beda1d3c9999a37"
OUTPUT_FILE = "settlement_types.parquet"


class TypologyError(ValueError):
    """The rules or the features cannot give a settlement type."""


def rules_document() -> dict[str, object]:
    """Everything that decides a type: inputs, sums, the rules in order, empty values."""
    return {
        "inputs": list(INPUTS),
        "sums": {name: list(parts) for name, parts in SUMS.items()},
        "rules": [
            {
                "type": r.settlement_type,
                "all": [[c.column, c.op, c.value] for c in r.conditions],
            }
            for r in RULES
        ],
        "empty_values": EMPTY_VALUE_RULE,
    }


def rules_sha256() -> str:
    text = json.dumps(rules_document(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def check_rules(rules: tuple[Rule, ...] = RULES) -> None:
    """Every type has one rule, the last rule catches the rest, every column is known."""
    known = set(INPUTS) | set(SUMS)
    if sorted(r.settlement_type for r in rules) != sorted(SETTLEMENT_TYPES):
        raise TypologyError("every settlement type needs exactly one rule")
    if rules[-1].conditions or any(not r.conditions for r in rules[:-1]):
        raise TypologyError("only the last rule may have no condition")
    for rule in rules:
        for c in rule.conditions:
            if c.column not in known or c.op not in OPERATORS:
                raise TypologyError(f"{rule.settlement_type}: unknown condition {c}")


def _condition(c: Condition) -> pl.Expr:
    column = pl.col(c.column)
    held = {">=": column >= c.value, "<": column < c.value, "<=": column <= c.value}[c.op]
    return held.fill_null(False)


def classify(features: pl.DataFrame, rules: tuple[Rule, ...] = RULES) -> pl.DataFrame:
    """`ward_id`, `boundary_year` and `settlement_type` for each row of `features`.

    Only `INPUTS` are read. Any other column, a population among them, cannot change a type.
    """
    check_rules(rules)
    missing = [c for c in ("ward_id", "boundary_year", *INPUTS) if c not in features.columns]
    if missing:
        raise TypologyError(f"the features lack {', '.join(missing)}")
    rows = features.select(
        "ward_id", "boundary_year", *(pl.col(c).cast(pl.Float64) for c in INPUTS)
    )
    for column in INPUTS:
        if rows[column].is_nan().any():
            raise TypologyError(f"{column} holds NaN; empty values must be null")
        if (rows[column] < 0).any():
            raise TypologyError(f"{column} holds a negative value")
    if rows[D].null_count():
        raise TypologyError(f"{D} is empty for {rows[D].null_count()} wards")
    # Plain addition: an empty part makes the sum empty.
    rows = rows.with_columns(
        reduce(operator.add, [pl.col(p) for p in parts]).alias(name) for name, parts in SUMS.items()
    )
    # Built from the last rule backwards, so the first rule that holds wins.
    expr: pl.Expr = pl.lit(rules[-1].settlement_type)
    for rule in reversed(rules[:-1]):
        held = pl.all_horizontal(_condition(c) for c in rule.conditions)
        expr = pl.when(held).then(pl.lit(rule.settlement_type)).otherwise(expr)
    typed = rows.select(
        "ward_id",
        pl.col("boundary_year").cast(pl.Int16),
        expr.alias("settlement_type"),
    )
    validated: pl.DataFrame = schemas.SETTLEMENT_TYPES.validate(typed)
    return validated


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_sha256() -> str:
    """Hash of this file, so stored types can be matched to the code that made them."""
    return _sha256(Path(__file__))


def types_path() -> Path:
    return config.PROCESSED_DIR / OUTPUT_FILE


def run_typology() -> tuple[pl.DataFrame, dict[str, object], Path]:
    """Type every ward of the features table and write the types with a meta file."""
    sha = rules_sha256()
    if sha != RULES_SHA256:
        raise TypologyError(
            f"the settlement-type rules changed (hash {sha[:12]}, fixed {RULES_SHA256[:12]}). "
            "They were fixed before any per-type error table (decision M25); a change is "
            "Ubayd's decision and must be logged in docs/notes/leakage-check.md."
        )
    features_file = config.PROCESSED_DIR / "features.parquet"
    if not features_file.is_file():
        raise TypologyError("missing features.parquet: run the features stage first")
    features = pl.read_parquet(features_file, columns=["ward_id", "boundary_year", *INPUTS])
    types = classify(features)
    counts = {t: int((types["settlement_type"] == t).sum()) for t in SETTLEMENT_TYPES}
    meta: dict[str, object] = {
        "written": datetime.date.today().isoformat(),
        "task": "T3.5",
        "wards": types.height,
        "rules_sha256": sha,
        "rules": rules_document(),
        "features_sha256": _sha256(features_file),
        "typology_code_sha256": code_sha256(),
        "wards_per_type": counts,
    }
    path = types_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    types.write_parquet(path)
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return types, meta, path


def load_types(features_sha256: str) -> pl.DataFrame:
    """The stored types, refused if they came from other features or other rules."""
    path = types_path()
    meta_path = path.with_suffix(".meta.json")
    if not path.is_file() or not meta_path.is_file():
        raise TypologyError("no settlement types: run `uv run wardpop evaluate --step types`")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("rules_sha256") != RULES_SHA256:
        raise TypologyError("the stored settlement types come from other rules: rerun them")
    if meta.get("features_sha256") != features_sha256:
        raise TypologyError("the stored settlement types come from other features: rerun them")
    if meta.get("typology_code_sha256") != code_sha256():
        raise TypologyError("the stored settlement types come from other code: rerun them")
    validated: pl.DataFrame = schemas.SETTLEMENT_TYPES.validate(pl.read_parquet(path))
    return validated
