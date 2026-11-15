"""Paths and constants. One place, so no stage hard-codes a location."""

from pathlib import Path

from wardpop import __version__

VERSION: str = __version__

# src/wardpop/config.py -> repository root
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

DATA_DIR: Path = REPO_ROOT / "data"
RAW_DIR: Path = DATA_DIR / "raw"  # downloaded by hand, never committed
RAW_MANIFEST: Path = DATA_DIR / "raw-manifest.json"  # committed: names, sources, SHA-256
INTERIM_DIR: Path = DATA_DIR / "interim"  # canonical tables, crosswalks, Earth Engine exports
PROCESSED_DIR: Path = DATA_DIR / "processed"  # feature table, folds, predictions
RELEASE_DIR: Path = DATA_DIR / "release" / f"v{VERSION}"
