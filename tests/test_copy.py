"""Banned-phrase check for public copy (decisions W1 and W9).

The banned phrases are read from the right-hand column of the wording table in
docs/responsible-ai.md, so the table stays the single source of truth.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORDING_FILE = ROOT / "docs" / "responsible-ai.md"

# Public copy per decision W9. Paths that do not exist yet are skipped.
PUBLIC_COPY: tuple[str, ...] = (
    "web",
    "README.md",
    "docs/results.md",
    "docs/model-card.md",
    "docs/data-card.md",
    "docs/report.md",
    "docs/blog-post.md",
)
SCANNED_SUFFIXES = {".md", ".mdx", ".txt", ".html", ".ts", ".tsx", ".js", ".jsx", ".json"}
# `npm run build` writes web/out and web/.next. They hold the Next.js runtime, not our copy.
SKIPPED_DIRS = {
    "node_modules",
    ".next",
    "out",
    "out-private",
    "public-private",
    "dist",
    "build",
    ".git",
}

# Quoted entries in the right-hand column that describe a pattern, not a phrase.
PLACEHOLDER = re.compile(r"\bward X\b")


def banned_phrases(wording_text: str) -> list[str]:
    """Quoted phrases from the 'Do not write' column of the wording table."""
    phrases: list[str] = []
    in_table = False
    for line in wording_text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and cells[:2] == ["Write", "Do not write"]:
            in_table = True
            continue
        if not in_table:
            continue
        if not line.startswith("|"):
            break
        if len(cells) < 2 or set(cells[0]) <= {"-"}:
            continue
        for quoted in re.findall(r'"([^"]+)"', cells[1]):
            if not PLACEHOLDER.search(quoted):
                phrases.append(quoted)
    return phrases


def public_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for entry in PUBLIC_COPY:
        path = root / entry
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files.extend(
                p
                for p in sorted(path.rglob("*"))
                if p.is_file()
                and p.suffix in SCANNED_SUFFIXES
                and not SKIPPED_DIRS & set(p.relative_to(path).parts)
            )
    return files


def find_banned(files: list[Path], phrases: list[str], root: Path | None = None) -> list[str]:
    """One 'path:line: phrase' entry per hit. Whole words, any case.

    The path is relative to `root` when given, else the bare file name.
    """
    patterns = [(p, re.compile(rf"\b{re.escape(p)}\b", re.IGNORECASE)) for p in phrases]
    hits: list[str] = []
    for file in files:
        text = file.read_text(encoding="utf-8")
        shown = file.relative_to(root).as_posix() if root else file.name
        for number, line in enumerate(text.splitlines(), start=1):
            hits.extend(
                f"{shown}:{number}: {phrase}"
                for phrase, pattern in patterns
                if pattern.search(line)
            )
    return hits


def test_phrase_list_is_read_from_the_wording_table() -> None:
    phrases = banned_phrases(WORDING_FILE.read_text(encoding="utf-8"))
    assert "ground truth" in phrases
    assert "more accurate than" in phrases
    assert "validated against the census" in phrases
    assert len(phrases) >= 15
    assert not any("ward X" in p for p in phrases)


def test_public_copy_has_no_banned_phrase() -> None:
    phrases = banned_phrases(WORDING_FILE.read_text(encoding="utf-8"))
    assert phrases, "no banned phrases were read from the wording table"
    assert find_banned(public_files(ROOT), phrases, ROOT) == []


def test_scanner_catches_a_banned_phrase(tmp_path: Path) -> None:
    phrases = banned_phrases(WORDING_FILE.read_text(encoding="utf-8"))
    bad = tmp_path / "README.md"
    bad.write_text("Fine line.\nThis is our Ground Truth for wards.\n", encoding="utf-8")
    assert find_banned([bad], phrases) == ["README.md:2: ground truth"]


def test_scanner_passes_clean_copy(tmp_path: Path) -> None:
    phrases = banned_phrases(WORDING_FILE.read_text(encoding="utf-8"))
    clean = tmp_path / "README.md"
    clean.write_text("Areas where independent estimates differ.\n", encoding="utf-8")
    assert find_banned([clean], phrases) == []


def test_missing_paths_are_skipped(tmp_path: Path) -> None:
    assert public_files(tmp_path) == []


def test_web_directory_is_scanned(tmp_path: Path) -> None:
    page = tmp_path / "web" / "app" / "page.tsx"
    page.parent.mkdir(parents=True)
    page.write_text("<p>The census was wrong</p>", encoding="utf-8")
    ignored = tmp_path / "web" / "node_modules" / "x.js"
    ignored.parent.mkdir(parents=True)
    ignored.write_text("wrong", encoding="utf-8")
    assert public_files(tmp_path) == [page]
    phrases = banned_phrases(WORDING_FILE.read_text(encoding="utf-8"))
    assert find_banned(public_files(tmp_path), phrases, tmp_path) == ["web/app/page.tsx:1: wrong"]


def test_banned_phrase_in_web_src_is_still_caught(tmp_path: Path) -> None:
    page = tmp_path / "web" / "src" / "app" / "page.tsx"
    page.parent.mkdir(parents=True)
    page.write_text("<p>This is the ground truth</p>", encoding="utf-8")
    phrases = banned_phrases(WORDING_FILE.read_text(encoding="utf-8"))
    hits = find_banned(public_files(tmp_path), phrases, tmp_path)
    assert hits == ["web/src/app/page.tsx:1: ground truth"]


def test_build_folders_in_web_are_skipped(tmp_path: Path) -> None:
    page = tmp_path / "web" / "src" / "page.tsx"
    page.parent.mkdir(parents=True)
    page.write_text("<p>Fine</p>", encoding="utf-8")
    for folder in ("out", ".next", "node_modules"):
        built = tmp_path / "web" / folder / "chunk.js"
        built.parent.mkdir(parents=True)
        built.write_text("var x = 'wrong'", encoding="utf-8")
    assert public_files(tmp_path) == [page]


@pytest.mark.parametrize("word", ["wrong", "replacement"])
def test_bare_words_match_whole_words_only(tmp_path: Path, word: str) -> None:
    f = tmp_path / "a.md"
    f.write_text(f"{word}ly and un{word}\n", encoding="utf-8")
    assert find_banned([f], [word]) == []
