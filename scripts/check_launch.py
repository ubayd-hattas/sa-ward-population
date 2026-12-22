"""Check web/out against the release files before a production deploy (deploy.md, step 7).

Usage: uv run python scripts/check_launch.py [--expect TREE_HASH]

It reads the release files itself and shares no code with the site build, so a mistake in the
build cannot hide here. It writes nothing. The last lines give one SHA-256 over every file in
web/out. With --expect, the run fails when web/out is not the folder that hash came from.
"""

import argparse
import csv
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.test_copy import banned_phrases  # noqa: E402

VERSION = "1.0.0"
RELEASE = ROOT / "data" / "release" / f"v{VERSION}"
OUT = ROOT / "web" / "out"
DOWNLOADS = f"https://github.com/ubayd-hattas/sa-ward-population/releases/download/v{VERSION}/"
ASSETS = [
    "ward_estimates_2022.csv",
    "ward_estimates_2022.parquet",
    "municipality_estimates_2022.csv",
    "municipality_estimates_2022.parquet",
    "schema.json",
    "manifest.json",
    "LICENSE-DATA.md",
]
PROVINCES = ["EC", "FS", "GT", "KZN", "LIM", "MP", "NC", "NW", "WC"]
GEOMETRY = re.compile(
    r"\.(geojson\w*|topojson|pmtiles|mbtiles|shp|shx|dbf|fgb|gpkg|gml|wkt|kml|kmz|zip|gz)$", re.I
)
PRIVATE = re.compile(
    r"ward_residuals|residual-map|private-map|PRIVATE_MAP|release-private|estimate_constrained"
    r"|log_error|held-out log error",
    re.I,
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(name: str) -> list[dict[str, str]]:
    with (RELEASE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def same(shown: Any, released: str) -> bool:
    if isinstance(shown, (int, float)):
        return float(released) == shown
    return bool(shown == released)


def cells_that_differ(site_file: str, rows: list[dict[str, str]]) -> int:
    """Cells in a site index that differ from the release CSV, or -1 when the row counts do."""
    site = json.loads((OUT / "data" / site_file).read_text(encoding="utf-8"))
    if len(site["rows"]) != len(rows):
        return -1
    differ = 0
    for shown, released in zip(site["rows"], rows, strict=True):
        pairs = zip(site["columns"], shown, strict=True)
        differ += sum(not same(value, released[column]) for column, value in pairs)
        names = site.get("municipalities")
        if names:
            differ += names[released["municipality_code"]] != released["municipality_name"]
    return differ


def run(expect: str | None) -> list[str]:
    failed: list[str] = []

    def check(name: str, passed: bool, detail: object = "") -> None:
        print("PASS" if passed else "FAIL", name, detail)
        if not passed:
            failed.append(name)

    files = {p.relative_to(OUT).as_posix(): p for p in sorted(OUT.rglob("*")) if p.is_file()}
    texts = {
        name: path.read_text(encoding="utf-8")
        for name, path in files.items()
        if path.suffix in {".html", ".txt", ".json", ".js", ".mjs", ".css"}
    }
    pages = {name: text for name, text in texts.items() if name.endswith(".html")}
    manifest = json.loads((RELEASE / "manifest.json").read_text(encoding="utf-8"))
    hashes: dict[str, str] = manifest["files"]

    check("the release is " + VERSION, manifest["release_version"] == VERSION)
    check("manifest hashes match the files", all(sha(RELEASE / n) == h for n, h in hashes.items()))

    downloads = re.sub(r"<script.*?</script>", "", pages["downloads/index.html"], flags=re.S)
    links = re.findall(r'href="(https://github\.com/[^"]+/releases/download/[^"]+)"', downloads)
    check("the downloads page links the seven files", links == [DOWNLOADS + a for a in ASSETS])
    shown = {
        asset: digest
        for row in re.findall(r"<tr>.*?</tr>", downloads, flags=re.S)
        for asset in ASSETS
        if f">{asset}</a>" in row
        for digest in re.findall(r"\b[0-9a-f]{64}\b", row)
    }
    check("the hashes it shows match the manifest", shown == hashes, len(shown))

    wards = table("ward_estimates_2022.csv")
    municipalities = table("municipality_estimates_2022.csv")
    check("wards.json equals the CSV", cells_that_differ("wards.json", wards) == 0, len(wards))
    check(
        "municipalities.json equals the CSV",
        cells_that_differ("municipalities.json", municipalities) == 0,
        len(municipalities),
    )

    phrases = banned_phrases((ROOT / "docs" / "responsible-ai.md").read_text(encoding="utf-8"))
    # Library code uses single words such as "wrong". In scripts only the longer phrases count; the
    # single words in our own components are covered by tests/test_copy.py, which reads web/src.
    hits = [
        (name, phrase)
        for name, text in texts.items()
        if not name.endswith((".mjs", ".css"))
        for phrase in phrases
        if (" " in phrase or not name.endswith(".js"))
        and re.search(rf"\b{re.escape(phrase)}\b", html.unescape(text), re.I)
    ]
    check("no banned phrase", bool(phrases) and not hits, hits[:5] or f"{len(phrases)} phrases")

    geometry = [name for name in files if GEOMETRY.search(name)]
    check(
        "the only geometry is nine outline files",
        geometry == [f"outlines/{p}.geojson" for p in PROVINCES],
    )
    drawn = [
        feature["properties"]["ward_id"]
        for name in geometry
        for feature in json.loads(files[name].read_text(encoding="utf-8")).get("features", [])
    ]
    check(
        "the outlines cover exactly the released wards",
        sorted(drawn) == sorted(row["ward_id"] for row in wards),
        len(drawn),
    )
    release_files = [p for p in RELEASE.rglob("*") if p.is_file()]
    check(
        "the release folder holds no geometry",
        not any(
            GEOMETRY.search(p.name)
            or (p.suffix in {".json", ".csv"} and '"coordinates"' in p.read_text(encoding="utf-8"))
            for p in release_files
        ),
        len(release_files),
    )

    private = [name for name, text in texts.items() if PRIVATE.search(name + "\n" + text)]
    check("no trace of the private view or files", not private, private[:5])
    # Next's own scripts hold the word for its not-found pages, so pages and headers are what count.
    noindex = [n for n, t in texts.items() if "noindex" in t.lower() and not n.endswith(".js")]
    wanted = {"404.html", "404/index.html", "_not-found/index.html"}
    unexpected = [n for n in noindex if n not in wanted and not n.startswith("_not-found/")]
    check("noindex only on the not-found pages", not unexpected, unexpected)
    check("no synthetic data", not any("synthetic" in text.lower() for text in pages.values()))
    stale = [
        n
        for n, t in pages.items()
        if "0.9.0" in t or f"Release {VERSION}." not in t.replace("<!-- -->", "")
    ]
    check(f"every page names release {VERSION}", not stale, stale)
    check("the licence texts ship", "MapLibre contributors" in texts["third-party-notices.txt"])

    listing = "".join(f"{sha(path)}  {name}\n" for name, path in files.items())
    tree = hashlib.sha256(listing.encode()).hexdigest()
    print(f"files {len(files)}, bytes {sum(p.stat().st_size for p in files.values())}")
    print("tree hash", tree)
    if expect:
        check("web/out is the folder that was reviewed", tree == expect)
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description="Check web/out before a production deploy.")
    parser.add_argument("--expect", help="the tree hash recorded at the review")
    failed = run(parser.parse_args().expect)
    print(f"{len(failed)} CHECKS FAILED: DO NOT DEPLOY" if failed else "ALL CHECKS PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
