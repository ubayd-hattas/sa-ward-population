"""Counting buildings per crosswalk atom: chunking, empty slivers, coverage, concurrency."""

from pathlib import Path

import polars as pl
import pytest
import shapely
from conftest import FakeEe

from wardpop.crosswalk.pieces import area_m2
from wardpop.ee.pieces import COUNT_PARAMS, PiecesError, chunk_atoms, count_atoms
from wardpop.ee.tasks import ExportSpec, run_exports


def quiet(_: str) -> None:
    pass


def nosleep(_: float) -> None:
    pass


def atoms_frame(n: int = 6, sliver: bool = True) -> pl.DataFrame:
    geoms = [shapely.box(18.40 + i * 0.01, -33.95, 18.41 + i * 0.01, -33.94) for i in range(n)]
    if sliver:  # a 1 m wide strip: under 1 ha
        geoms[-1] = shapely.box(18.40, -33.96, 18.40001, -33.95)
    import numpy as np

    arr = np.array(geoms, dtype=object)
    return pl.DataFrame(
        {
            "atom_id": [f"a{i}" for i in range(n)],
            "ward_id_2011": ["10101001"] * n,
            "ward_id_2016": ["19100001"] * n,
            "ward_id_2020": [f"1910000{i % 3}" for i in range(n)],
            "area_m2": area_m2(arr),
            "geometry": pl.Series(list(shapely.to_wkb(arr)), dtype=pl.Binary),
        }
    )


def test_chunks_respect_byte_and_feature_limits() -> None:
    atoms = atoms_frame(7)
    chunks = chunk_atoms(atoms, max_features=3)
    assert [len(c.atom_ids) for c in chunks] == [3, 3, 1]
    assert sorted(a for c in chunks for a in c.atom_ids) == sorted(atoms["atom_id"])
    assert all(c.crs == "EPSG:32734" for c in chunks)
    small = chunk_atoms(atoms, max_bytes=250)
    assert len(small) == 7


def test_count_uses_the_2016_layer_and_reads_every_atom(fake: FakeEe, tmp_path: Path) -> None:
    counts, outcomes = count_atoms(
        fake, atoms_frame(), tmp_path / "log.csv", echo=quiet, sleep=nosleep
    )
    assert fake.atom_params.year == 2016 == COUNT_PARAMS.year
    assert counts.height == 6
    assert counts["building_count"].to_list() == [2.5] * 6
    assert all(o.state == "COMPLETED" for o in outcomes)


def test_empty_sliver_counts_as_zero(fake: FakeEe, tmp_path: Path) -> None:
    fake.empty_atoms = {"a5"}  # the sliver
    counts, _ = count_atoms(fake, atoms_frame(), tmp_path / "log.csv", echo=quiet, sleep=nosleep)
    assert counts.filter(pl.col("atom_id") == "a5")["building_count"].item() == 0.0


def test_empty_large_atom_stops(fake: FakeEe, tmp_path: Path) -> None:
    fake.empty_atoms = {"a0"}  # about 1 km2
    with pytest.raises(PiecesError, match="no count"):
        count_atoms(fake, atoms_frame(), tmp_path / "log.csv", echo=quiet, sleep=nosleep)


def test_low_layer_coverage_stops(fake: FakeEe, tmp_path: Path) -> None:
    fake.coverage = 0.9
    with pytest.raises(PiecesError, match="covers under"):
        count_atoms(fake, atoms_frame(), tmp_path / "log.csv", echo=quiet, sleep=nosleep)


def test_run_exports_starts_everything_before_waiting(fake: FakeEe, tmp_path: Path) -> None:
    order: list[str] = []

    def start(name: str) -> str:
        order.append(f"start {name}")
        return fake._start(name, f"out/{name}", [])

    fake.assets["out/done"] = []
    specs = [ExportSpec(n, f"out/{n}", lambda n=n: start(n)) for n in ("done", "x", "y")]
    outcomes = run_exports(
        fake, specs, tmp_path / "log.csv", sleep=lambda _: order.append("sleep"), echo=quiet
    )
    assert order[:2] == ["start x", "start y"]  # both started before the first wait
    assert [o.state for o in outcomes] == ["SKIPPED", "COMPLETED", "COMPLETED"]


def test_run_exports_raises_after_all_tasks_end(fake: FakeEe, tmp_path: Path) -> None:
    fake.fail_tasks = True
    specs = [
        ExportSpec(n, f"out/{n}", lambda n=n: fake._start(n, f"out/{n}", [])) for n in ("x", "y")
    ]
    from wardpop.ee.tasks import EeTaskError

    with pytest.raises(EeTaskError, match=r"x ended FAILED.*y ended FAILED"):
        run_exports(fake, specs, tmp_path / "log.csv", sleep=nosleep, echo=quiet)


def test_row_point_handles_zero_area_atoms() -> None:
    from wardpop.ee.pieces import row_point

    normal = shapely.geometry.mapping(shapely.box(18.4, -33.95, 18.41, -33.94))
    x, y = row_point(normal)
    assert shapely.box(18.4, -33.95, 18.41, -33.94).contains(shapely.Point(x, y))
    flat = {"type": "Polygon", "coordinates": [[[18.4, -33.9], [18.5, -33.9], [18.4, -33.9]]]}
    x, y = row_point(flat)  # zero area: the case that broke Earth Engine's centroid
    assert (x, y) == pytest.approx((18.4, -33.9), abs=0.11)


def test_atom_digests_do_not_follow_the_buildings_method_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Buildings version 3 only added bands, so cached atom counts keep their asset names."""
    import wardpop.ee.buildings as buildings

    monkeypatch.setattr(buildings, "METHOD_VERSION", "test-only")
    digests = [c.digest for c in chunk_atoms(atoms_frame(7), max_features=3)]
    assert digests == ["8bf1e1d2", "3dfe4460", "08962168"]  # as made under method version 2
