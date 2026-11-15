"""What an ingest run found: the files it read, the tables it built and every check it ran."""

from dataclasses import dataclass, field

import geopandas as gpd
import polars as pl

from wardpop.ingest.raw import RawFile


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


@dataclass
class IngestResult:
    files: list[RawFile] = field(default_factory=list)
    tables: dict[str, pl.DataFrame] = field(default_factory=dict)
    geo_tables: dict[str, gpd.GeoDataFrame] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # facts worth knowing that are not pass/fail

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)

    def check(self, name: str, ok: bool, detail: str) -> None:
        self.checks.append(Check(name, ok, detail))


def people(x: float) -> str:
    return f"{x:,.2f}"


def gap(x: float) -> str:
    return f"{x:.1e}"


def sample(codes: list[str] | set[str], n: int = 5) -> str:
    """At most n codes, sorted, for a report line."""
    ordered = sorted(codes)
    more = f" and {len(ordered) - n} more" if len(ordered) > n else ""
    return f"[{', '.join(ordered[:n])}]{more}" if ordered else "none"
