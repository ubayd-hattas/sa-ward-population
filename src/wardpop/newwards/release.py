"""Write the public files of the 2026-ward product (docs/notes/new-wards-files.md)."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pandera.polars as pa
import polars as pl

from wardpop import schemas
from wardpop.newwards.evaluate import SMALL_WARD

VERSION = "0.1.0"
WARDS_CSV = "new_wards_2022.csv"
SOURCES_CSV = "new_wards_sources.csv"
README = "README.txt"
WARD_ID = pa.Check.str_matches(schemas.WARD_ID_PATTERN)


def _count(nullable: bool = False) -> pa.Column:
    return pa.Column(pl.Int64, pa.Check.ge(0), nullable=nullable)


WARDS_SCHEMA = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, WARD_ID, unique=True),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([2026])),
        "ward_number": pa.Column(pl.Int64, pa.Check.in_range(1, 999)),
        "municipality_code": pa.Column(pl.String),
        "municipality_name": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "province_code": pa.Column(pl.String, pa.Check.isin(list(schemas.PROVINCES))),
        "carried_2022": _count(),
        "carried_low": _count(nullable=True),
        "carried_high": _count(nullable=True),
        "basis": pa.Column(pl.String, pa.Check.isin(["unchanged", "moved_whole", "split"])),
        "very_uncertain": pa.Column(pl.Boolean),
        "model_estimate": _count(nullable=True),
        "model_low": _count(nullable=True),
        "model_high": _count(nullable=True),
        "model_note": pa.Column(
            pl.String, pa.Check.isin(["not_run", "spans_folds", "withheld"]), nullable=True
        ),
    },
    strict=True,
    ordered=True,
    name="new_wards_2022",
)
SOURCES_SCHEMA = pa.DataFrameSchema(
    {
        "ward_id_2026": pa.Column(pl.String, WARD_ID),
        "ward_id_2020": pa.Column(pl.String, WARD_ID),
        "share_of_old_ward": pa.Column(pl.Float64, pa.Check.in_range(0, 1)),
        "people": _count(),
    },
    strict=True,
    ordered=True,
    unique=["ward_id_2026", "ward_id_2020"],
    name="new_wards_sources",
)


class ReleaseError(ValueError):
    """The files would break the contract."""


MODEL_COLUMNS = ("model_estimate", "model_low", "model_high", "model_note")


def ward_file(
    figures: pl.DataFrame, model: pl.DataFrame | None = None, note: str = "not_run"
) -> pl.DataFrame:
    """The public ward table. Ranges are rounded outward, so they are never narrower.

    `model` holds ward_id and the four model columns for every ward; without it they are empty,
    with `note` as the reason.
    """
    integer = pl.Int64
    empty = pl.lit(None, dtype=integer)
    if model is None:
        model = figures.select(
            "ward_id",
            *(empty.alias(c) for c in MODEL_COLUMNS[:3]),
            pl.lit(note).alias("model_note"),
        )
    if set(model["ward_id"]) != set(figures["ward_id"]) or model.height != figures.height:
        raise ReleaseError("the model table does not hold every ward once")
    shown = pl.col("carried").round() > 0  # a figure of 0 has no range
    table = (
        figures.join(model, on="ward_id", validate="1:1")
        .select(
            "ward_id",
            "boundary_year",
            pl.col("ward_id").str.slice(5).cast(integer).alias("ward_number"),
            pl.col("muni_code").alias("municipality_code"),
            "municipality_name",
            pl.col("province").alias("province_code"),
            pl.col("carried").round().cast(integer).alias("carried_2022"),
            pl.when(shown).then(pl.col("carried_low").floor()).cast(integer).alias("carried_low"),
            pl.when(shown).then(pl.col("carried_high").ceil()).cast(integer).alias("carried_high"),
            "basis",
            "very_uncertain",
            *MODEL_COLUMNS,
        )
        .sort("ward_id")
    )
    checked: pl.DataFrame = WARDS_SCHEMA.validate(table)
    ranged = pl.col("carried_low").is_not_null()
    wrong = checked.filter(
        (ranged != pl.col("carried_high").is_not_null())
        | (ranged & (pl.col("basis") != "split"))
        | (~ranged & (pl.col("basis") == "split") & (pl.col("carried_2022") > 0))
        | (ranged & (pl.col("carried_2022") == 0))
        | (ranged & (pl.col("carried_low") > pl.col("carried_2022")))
        | (ranged & (pl.col("carried_high") < pl.col("carried_2022")))
    )
    if wrong.height:
        raise ReleaseError(
            f"{wrong.height} wards break the range rules, e.g. {wrong['ward_id'][0]}"
        )
    given = [pl.col(c).is_not_null() for c in MODEL_COLUMNS[:3]]
    broken = checked.filter(
        (pl.any_horizontal(given) != pl.all_horizontal(given))
        | (pl.col("model_note").is_null() != given[0])
        | (pl.col("model_low") > pl.col("model_estimate"))
        | (pl.col("model_high") < pl.col("model_estimate"))
    )
    if broken.height:
        raise ReleaseError(
            f"{broken.height} wards break the model rules, e.g. {broken['ward_id'][0]}"
        )
    return checked


def sources_file(weights: pl.DataFrame, population: pl.DataFrame) -> pl.DataFrame:
    table = (
        weights.join(
            population.select(pl.col("ward_id").alias("ward_id_2020"), "population"),
            on="ward_id_2020",
        )
        .select(
            "ward_id_2026",
            "ward_id_2020",
            pl.col("weight").round(4).alias("share_of_old_ward"),
            (pl.col("weight") * pl.col("population")).round().cast(pl.Int64).alias("people"),
        )
        .filter(pl.col("people") > 0)
        .sort("ward_id_2026", "ward_id_2020")
    )
    checked: pl.DataFrame = SOURCES_SCHEMA.validate(table)
    return checked


def remove_release(release_dir: Path) -> None:
    folder = release_dir / f"new-wards-v{VERSION}"
    for name in (WARDS_CSV, SOURCES_CSV, README, "manifest.json"):
        (folder / name).unlink(missing_ok=True)


def readme_text(weak_provinces: dict[str, float], small_wards: float | None) -> str:
    """What the page says beside the figures, for someone who only has the downloaded files."""
    narrow = [f"  {p}: {c:.1%} of its wards" for p, c in sorted(weak_provinces.items())]
    if small_wards is not None:
        narrow.append(
            f"  Wards with a figure under {SMALL_WARD:,}, in the other provinces: {small_wards:.1%}"
        )
    return "\n".join(
        [
            f"2022 population figures on South Africa's 2026 wards, version {VERSION}",
            "",
            "An independent student project. Not an official statistic, and not affiliated with",
            "Stats SA or the Municipal Demarcation Board.",
            "",
            "WHAT THE FIGURES ARE",
            "carried_2022 is Stats SA's 2022 ward figure, carried from the 2020 wards to the 2026",
            "wards by where the buildings are. They are 2022 people on 2026 boundaries. Areas that",
            "have grown since will be too low. Where a 2020 ward's figure looks too low or too",
            "high for the area, the 2026 figure will too.",
            "model_estimate is the project's own model. It was trained on Stats SA figures from",
            "other districts, so agreement between the two is not independent confirmation. A",
            "difference shows that two methods disagree. It does not show which is closer.",
            "model_low and model_high are its 90% interval. It covers model error only, and not",
            "uncertainty in Stats SA's ward figures or in the census itself. On the 2020 wards, in",
            "districts the model had not seen, it held Stats SA's figure for 90.9% of wards (NC",
            "84.9%, GT 87.3%). How often it holds on the changed 2026 wards cannot be measured.",
            "model_note says why an estimate is empty. spans_folds: the ward spans areas the model",
            "was trained on, so no fair estimate can be made.",
            "",
            "HOW FAR TO TRUST THE RANGE",
            "carried_low and carried_high come from a test on the 2011 to 2016 ward changes, where",
            "about 90% of wards fell inside the range. The range leaves out errors in the 2022",
            "source figures. We do not know that 90% of 2026 wards fall inside it. In the test it",
            "was too narrow, with fewer wards than that inside, for:",
            *narrow,
            "very_uncertain is about the carried figure. It describes wards of a kind, and says",
            "nothing about one ward alone.",
            "",
            "READING THE FILES",
            f"{WARDS_CSV} has one row per 2026 ward. {SOURCES_CSV} has the 2020 wards behind each.",
            "Ward codes are text. Never join a 2026 code to a 2020 code: codes are reused for",
            "different areas. People are rounded, so the rows behind a ward can add up to 1 or 2",
            "more or fewer than its figure. A share of 0.0 means under 0.01%.",
            "",
            "USE",
            "For planning services, read beside official figures. Not for deciding on their own",
            "how funds or services are allocated, and not for ward delimitation, election results",
            "or claims about a party.",
            "",
            "TERMS",
            "The carried and people columns stay under Stats SA's terms: credit Stats SA, say the",
            "analysis is your own processing, and get its written permission before selling them.",
            "What this project computed (the model columns, basis, very_uncertain and",
            (
                "share_of_old_ward) is under CC BY-NC 4.0: credit Ubayd Hattas, "
                "sa-ward-population, and"
            ),
            "no commercial use. https://creativecommons.org/licenses/by-nc/4.0/",
            "Full text: LICENSE-NEW-WARDS.md in",
            "https://github.com/ubayd-hattas/sa-ward-population",
            "",
            "CREDITS",
            "Stats SA (Ward Level Small Area Population Estimates, 2022), Municipal Demarcation",
            "Board (2026 ward boundaries), Google Open Buildings 2.5D Temporal. Prior work: Daniel",
            "de Kadt and Lethokuhle Sikosana, https://ddekadt.com/elections/sa-2026/",
            "",
        ]
    )


def write_release(
    figures: pl.DataFrame,
    weights: pl.DataFrame,
    population: pl.DataFrame,
    weak_provinces: dict[str, float],
    small_wards: float | None,
    release_dir: Path,
    model: pl.DataFrame | None = None,
    note: str = "not_run",
) -> Path:
    folder = release_dir / f"new-wards-v{VERSION}"
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    tables = {
        WARDS_CSV: ward_file(figures, model, note),
        SOURCES_CSV: sources_file(weights, population),
    }
    for name, table in tables.items():
        data = table.write_csv().encode()
        (folder / name).write_bytes(data)
        files[name] = {"rows": table.height, "sha256": hashlib.sha256(data).hexdigest()}
    readme = readme_text(weak_provinces, small_wards).encode()
    (folder / README).write_bytes(readme)
    manifest = {
        "version": VERSION,
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "rows": tables[WARDS_CSV].height,
        "files": files,
        "weak_provinces": sorted(weak_provinces),
        "weak_province_coverage": {p: round(c, 3) for p, c in sorted(weak_provinces.items())},
        "small_wards": small_wards
        and {"under": SMALL_WARD, "coverage": round(small_wards, 3)},  # null when none is needed
        "readme_sha256": hashlib.sha256(readme).hexdigest(),
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return folder
