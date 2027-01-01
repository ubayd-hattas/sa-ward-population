"""Make figure A and its range, and judge the pass marks (docs/notes/new-wards-method.md)."""

import json
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandera.polars as pa
import polars as pl

from wardpop import config, schemas
from wardpop.crosswalk.pieces import load_vintage
from wardpop.newwards import evaluate as ev
from wardpop.newwards import pieces as pc
from wardpop.newwards.boundaries import NAMES
from wardpop.newwards.carry import carry_figure, without_unchanged_slivers
from wardpop.newwards.ranges import Ranges, coverage, held_out
from wardpop.newwards.release import remove_release, write_release
from wardpop.wards import read_wards

TEST_PIECES = "new_wards_test_pieces_2011_2016.parquet"
TEST_UNCHANGED = "new_wards_test_unchanged_2011_2016.parquet"
FIGURES = "new_wards_carried_2022.parquet"
REPORT = "new_wards_report.txt"
WEIGHTS = "new_wards_weights.parquet"
FACTS = "new_wards_facts.json"  # weak provinces and transfers, for the model step
RUNS = "new_wards_runs.jsonl"
SLIVER_M2 = 10_000.0

FIGURES_SCHEMA = pa.DataFrameSchema(
    {
        "ward_id": pa.Column(pl.String, pa.Check.str_matches(schemas.WARD_ID_PATTERN), unique=True),
        "boundary_year": pa.Column(pl.Int16, pa.Check.isin([2026])),
        "muni_code": pa.Column(pl.String),
        "municipality_name": pa.Column(pl.String, pa.Check.str_length(min_value=1)),
        "province": pa.Column(pl.String),
        "area_km2": pa.Column(pl.Float64, pa.Check.gt(0)),
        "carried": pa.Column(pl.Float64, pa.Check.ge(0)),
        "carried_low": pa.Column(pl.Float64, pa.Check.ge(0), nullable=True),
        "carried_high": pa.Column(pl.Float64, pa.Check.ge(0), nullable=True),
        "basis": pa.Column(pl.String, pa.Check.isin(["unchanged", "moved_whole", "split"])),
        "very_uncertain": pa.Column(pl.Boolean),
        "stake": pa.Column(pl.Float64, pa.Check.in_range(0, 1 + 1e-9)),
    },
    strict=True,
    ordered=True,
    name="new_wards_carried_2022",
)


def cut_test(interim: Path) -> None:
    """The 2011 to 2016 pieces, cut the same way as the 2020 to 2026 ones."""
    pieces, matches, _ = pc.cut_vintages(load_vintage(2011), load_vintage(2016))
    pieces.write_parquet(interim / TEST_PIECES)
    matches.write_parquet(interim / TEST_UNCHANGED)


def stored_2016_counts(pieces: pl.DataFrame, interim: Path) -> pl.DataFrame:
    """The November counts, summed from three-vintage atoms to 2011 by 2016 pieces."""
    keys = ["ward_id_2011", "ward_id_2016"]
    dropped = pl.read_parquet(interim / "crosswalk_mislabelled_atoms.parquet")["atom_id"].to_list()
    summed = (
        pl.read_parquet(interim / "crosswalk_atoms.parquet", columns=["atom_id", *keys])
        .filter(~pl.col("atom_id").is_in(dropped))
        .join(pl.read_parquet(interim / "crosswalk_atom_counts_2016.parquet"), on="atom_id")
        .group_by(keys)
        .agg(pl.col("building_count").sum())
    )
    need = pieces.filter("needs_count").drop("geometry").join(summed, on=keys, how="left")
    lost = need.filter(pl.col("building_count").is_null() & (pl.col("area_m2") >= SLIVER_M2))
    if lost.height:
        raise ValueError(f"{lost.height} pieces of 1 ha or more have no stored 2016 count")
    return need.select("atom_id", pl.col("building_count").fill_null(0.0))


def _munis(year: int, by_prefix: bool = False) -> pl.DataFrame:
    code = pl.col("ward_id").str.slice(0, 5) if by_prefix else pl.col("muni_code")
    return read_wards(year).select("ward_id", code.alias("muni_code"))


@dataclass
class Built:
    figures: pl.DataFrame
    tested: pl.DataFrame
    marks: ev.Marks
    text: str
    weights: pl.DataFrame
    population: pl.DataFrame
    weak: dict[str, float]
    small: float | None  # coverage of small wards, when it needs a note
    left_out: set[str]  # municipalities in a real transfer, for N2 and N8


def _transfer_lines(label: str, transfers: pl.DataFrame) -> list[str]:
    noise = transfers.filter(~pl.col("real"))
    lines = [f"{label}: {transfers.filter('real').height} real transfers, {noise.height} dropped"]
    return lines + [
        f"  dropped {a} to {b}: {area / 1e6:.3f} km2, {count:.1f} buildings"
        for a, b, area, count in noise.select(
            "muni_old", "muni_new", "area_m2", "building_count"
        ).iter_rows()
    ]


def building_losses(
    pieces: pl.DataFrame,
    counts: pl.DataFrame,
    transfers: pl.DataFrame,
    matches: pl.DataFrame,
    old_year: int,
    new_year: int,
) -> pl.DataFrame:
    """Old wards that lose over 1% of their buildings to dropped pieces of either kind."""
    kept = without_unchanged_slivers(pieces, matches, old_year, new_year)["atom_id"]
    noise = transfers.filter(~pl.col("real")).explode("atom_id")["atom_id"].to_list()
    noise += sorted(set(pieces["atom_id"]) - set(kept))
    old = next(c for c in pieces.columns if c.startswith("ward_id_"))
    return (
        pieces.join(counts.select("atom_id", "building_count"), on="atom_id")
        .group_by(old)
        .agg(
            (
                pl.col("building_count").filter(pl.col("atom_id").is_in(noise)).sum()
                / pl.col("building_count").sum()
            ).alias("lost")
        )
        .filter(pl.col("lost") > 0.01)
        .sort("lost", descending=True)
    )


@dataclass
class Calibration:
    """The 2011 to 2016 rerun: marks N2b, N9, N4 and N5, and the limits for the new wards."""

    marks: ev.Marks
    lines: list[str]
    fitted: pl.DataFrame
    tested: pl.DataFrame
    ranges: Ranges
    weak: list[str]
    use_label: bool

    @property
    def text(self) -> str:
        return "\n".join([*self.marks.lines, "", *self.lines])


def calibrate(interim: Path) -> Calibration:
    marks = ev.Marks()
    lines: list[str] = []
    test_pieces = pl.read_parquet(interim / TEST_PIECES)
    test_counts = stored_2016_counts(test_pieces, interim)
    census_2011 = pl.read_parquet(interim / "census_1996_2011_on_2011wards.parquet")
    census_2016 = pl.read_parquet(interim / "census2011_on_2016wards.parquet").select(
        "ward_id", pl.col("persons_2011").alias("population")
    )
    munis_2016 = _munis(2016, by_prefix=True)
    test, _, test_transfers = carry_figure(
        test_pieces,
        test_counts,
        pl.read_parquet(interim / TEST_UNCHANGED),
        census_2011.select("ward_id", pl.col("persons_2011").alias("population")),
        _munis(2011, by_prefix=True),
        munis_2016,
        2011,
        2016,
    )
    lines += _transfer_lines("2011 to 2016", test_transfers)
    for ward, lost in building_losses(
        test_pieces,
        test_counts,
        test_transfers,
        pl.read_parquet(interim / TEST_UNCHANGED),
        2011,
        2016,
    ).iter_rows():
        lines.append(f"  2011 ward {ward} loses {lost:.1%} of its buildings to dropped pieces")
    official = (
        census_2016.join(munis_2016, on="ward_id")
        .group_by("muni_code")
        .agg(pl.col("population").sum())
    )
    # A municipality that sent land away is short in its main partner too, so both are left out.
    left_out = _touched(test_transfers, test_pieces, _munis(2011, by_prefix=True), munis_2016)
    gaps = ev.municipal_gaps(test, munis_2016, official, left_out)
    within = float((gaps["gap"] <= ev.MUNICIPAL_MAX).mean())  # type: ignore[arg-type]
    marks.add(
        "N2b",
        within >= ev.MUNICIPAL_SHARE_MIN,
        f"{within:.1%} of {gaps.height} municipalities within 0.1%; {len(left_out)} left out",
    )
    wards_2016 = read_wards(2016).select(
        "ward_id", "province", pl.col("district_code").alias("district"), "area_km2"
    )
    calibration, zero = ev.calibration_wards(test, census_2016, wards_2016)
    lines.append(f"{zero} changed 2016 wards with an official figure of 0 left out")
    use_label = ev.judge_whole(marks, calibration)
    fitted = calibration.filter(~pl.col("moved_whole")) if use_label else calibration
    ranges, weak, tested = ev.judge_ranges(marks, fitted)
    lines.append(
        "Bins (upper edge, limit, wards): "
        + "; ".join(
            f"{e:.4f}, x{2.718281828459045**q:.3f}, {n}"
            for e, q, n in zip((*ranges.edges, 1.0), ranges.limits, ranges.sizes, strict=True)
        )
    )

    for title, by in (
        ("all", None),
        ("province", "province"),
        ("bin", "bin"),
        ("density third", "density_third"),
    ):
        for row in coverage(tested, by).iter_rows():
            lines.append(f"Coverage by {title}: {row}")
    districts = held_out(fitted, "district")
    lines.append(f"Districts held out, no mark: {float(districts['covered'].mean()):.1%}")  # type: ignore[arg-type]
    return Calibration(marks, lines, fitted, tested, ranges, weak, use_label)


def build(interim: Path) -> Built:
    calibration = calibrate(interim)
    marks, lines = calibration.marks, calibration.lines
    fitted, use_label, weak = calibration.fitted, calibration.use_label, calibration.weak
    pieces = pl.read_parquet(interim / pc.ATOMS)
    counts = pc.check_counts(pieces, pl.read_parquet(interim / pc.COUNTS))
    people = pl.read_parquet(interim / "ward_population_2022.parquet").select(
        "ward_id", "population"
    )
    munis_2020, munis_2026 = _munis(2020), _munis(2026)
    if set(munis_2020["muni_code"]) != set(munis_2026["muni_code"]):
        raise ValueError("municipality codes changed between 2020 and 2026: N2 cannot join on them")
    figures, weights, transfers = carry_figure(
        pieces,
        counts,
        pl.read_parquet(interim / pc.UNCHANGED),
        people,
        munis_2020,
        munis_2026,
        pc.OLD,
        pc.NEW,
    )
    lines += _transfer_lines("2020 to 2026", transfers)
    for ward, lost in building_losses(
        pieces, counts, transfers, pl.read_parquet(interim / pc.UNCHANGED), pc.OLD, pc.NEW
    ).iter_rows():
        lines.append(f"  2020 ward {ward} loses {lost:.1%} of its buildings to dropped pieces")
    total, source = float(figures["carried"].sum()), float(people["population"].sum())
    marks.add("N1", abs(total / source - 1) <= ev.NATIONAL_MAX, f"{total:,.2f} of {source:,.2f}")
    official = (
        people.join(munis_2020, on="ward_id").group_by("muni_code").agg(pl.col("population").sum())
    )
    left_out = _touched(transfers, pieces, munis_2020, munis_2026)
    gaps = ev.municipal_gaps(figures, munis_2026, official, left_out)
    worst = float(gaps["gap"].max())  # type: ignore[arg-type]
    marks.add(
        "N2",
        worst <= ev.MUNICIPAL_MAX,
        f"worst gap {worst:.4%} of {gaps.height} municipalities; {len(left_out)} left out",
    )
    covered = float(counts["valid_area_m2"].sum()) / float(counts["area_m2"].sum())
    # Each chunk was held to 98% when it was counted (wardpop.ee.pieces); this is the total.
    marks.add("N3", covered >= 0.98, f"each chunk held to 98% when counted; {covered:.4f} overall")

    wards = read_wards(2026).select("ward_id", "boundary_year", "muni_code", "province", "area_km2")
    names = pl.read_parquet(interim / NAMES)
    new = figures.join(wards.join(names, on="muni_code", how="left"), on="ward_id", validate="1:1")
    new = new.with_columns(
        (pl.col("carried") / pl.col("area_km2")).alias("density"),
        (
            ~pl.col("unchanged")
            & ~(pl.col("moved_whole") & pl.lit(use_label))
            & (pl.col("carried") > 0)
        ).alias("has_range"),
    )
    new = new.with_columns(ev.judge_outside(marks, new, fitted))
    out = (
        ev.with_ranges(new, calibration.ranges, weak)
        .with_columns(
            pl.when("unchanged")
            .then(pl.lit("unchanged"))
            .when(pl.col("moved_whole") & pl.lit(use_label))
            .then(pl.lit("moved_whole"))
            .otherwise(pl.lit("split"))
            .alias("basis")
        )
        .select(list(FIGURES_SCHEMA.columns))
        .sort("ward_id")
    )
    FIGURES_SCHEMA.validate(out)
    lines.append(f"Wards by basis: {dict(out.group_by('basis').len().sort('basis').iter_rows())}")
    lines.append(f"Very uncertain: {int(out['very_uncertain'].sum())}")
    lines.append(f"Carried figure of 0: {out.filter(pl.col('carried') == 0)['ward_id'].to_list()}")
    small = ev.small_ward_coverage(calibration.tested, weak)
    if small is not None:
        lines.append(
            f"Outside the weak provinces, wards under {ev.SMALL_WARD:,}: {small:.1%} inside"
        )
    text = "\n".join([*marks.lines, "", *lines])
    shares = dict(
        coverage(calibration.tested, "province")
        .filter(pl.col("province").is_in(weak))
        .select("province", "coverage")
        .iter_rows()
    )
    return Built(out, calibration.tested, marks, text, weights, people, shares, small, left_out)


def _touched(
    transfers: pl.DataFrame, pieces: pl.DataFrame, old_munis: pl.DataFrame, new_munis: pl.DataFrame
) -> set[str]:
    """New municipalities whose total cannot be compared: any that got land in a real transfer,
    and the main partner of any that sent it."""
    senders, receivers = ev.exchanging(transfers)
    old, new = (c for c in pieces.columns if c.startswith("ward_id_"))
    main = (
        pieces.join(old_munis.select(pl.col("ward_id").alias(old), a="muni_code"), on=old)
        .join(new_munis.select(pl.col("ward_id").alias(new), b="muni_code"), on=new)
        .group_by("a", "b")
        .agg(pl.col("area_m2").sum())
        .sort(["a", "area_m2", "b"], descending=[False, True, False])
        .unique("a", keep="first")
    )
    return receivers | set(main.filter(pl.col("a").is_in(sorted(senders)))["b"])


def write(built: Built, interim: Path, release_dir: Path) -> Path | None:
    """The report and marks are always kept; the figures only when nothing says stop."""
    (interim / REPORT).write_text(built.text + "\n", encoding="utf-8")
    (interim / "new_wards_marks.json").write_text(json.dumps(built.marks.passed), encoding="utf-8")
    if not built.marks.stop:
        built.figures.write_parquet(interim / FIGURES)
        built.weights.write_parquet(interim / WEIGHTS)
        facts = {"weak": built.weak, "small": built.small, "left_out": sorted(built.left_out)}
        (interim / FACTS).write_text(json.dumps(facts), encoding="utf-8")
        return write_release(
            built.figures, built.weights, built.population, built.weak, built.small, release_dir
        )
    # A failed mark also withdraws what an earlier run wrote.
    for name in (FIGURES, WEIGHTS, FACTS, "new_wards_model_2022.parquet"):
        (interim / name).unlink(missing_ok=True)
    remove_release(release_dir)
    return None


def log_run(command: str, marks: ev.Marks, interim: Path) -> None:
    """One line per run, never overwritten: the marks are judged once and reruns are visible."""
    commit = subprocess.run(
        ["git", "describe", "--always", "--dirty"],
        cwd=config.REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    row = {
        "time_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "command": command,
        "commit": commit,
        "marks": marks.lines,
    }
    with (interim / RUNS).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
