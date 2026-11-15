"""Find raw files through `data/raw-manifest.json` and refuse any whose bytes have changed.

Each file is read once. The SHA-256 is computed on those bytes and the same bytes are
handed to the parser, so what is checked is exactly what is parsed.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class IngestError(Exception):
    """A raw file is missing, changed, or not in the shape the reader expects."""


@dataclass(frozen=True)
class ManifestEntry:
    file: str
    logical_name: str
    sha256: str
    fields: dict[str, Any]  # the whole manifest record, for rows, totals and other expectations


@dataclass(frozen=True)
class RawFile:
    entry: ManifestEntry
    path: Path
    data: bytes


def load_manifest(path: Path) -> dict[str, ManifestEntry]:
    """Manifest records keyed by logical name."""
    if not path.is_file():
        raise IngestError(f"Manifest not found: {path}")
    records = json.loads(path.read_text(encoding="utf-8"))["files"]
    entries: dict[str, ManifestEntry] = {}
    for record in records:
        name = record["logical_name"]
        if name in entries:
            raise IngestError(f"Logical name {name!r} appears twice in {path}")
        entries[name] = ManifestEntry(
            file=record["file"], logical_name=name, sha256=record["sha256"], fields=record
        )
    return entries


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_raw(manifest: dict[str, ManifestEntry], raw_dir: Path, logical_name: str) -> RawFile:
    """Read one raw file by logical name. Raises if it is missing or its SHA-256 differs."""
    entry = manifest.get(logical_name)
    if entry is None:
        raise IngestError(f"{logical_name!r} is not in the raw manifest")
    path = raw_dir / entry.file
    if not path.is_file():
        raise IngestError(
            f"{entry.file} ({logical_name}) is not in {raw_dir}. "
            "Stats SA files are downloaded by hand; see docs/data-sources.md."
        )
    data = path.read_bytes()
    actual = sha256_hex(data)
    if actual != entry.sha256:
        raise IngestError(
            f"{entry.file} has SHA-256 {actual}, but the manifest records {entry.sha256}. "
            "The file changed since it was checked. Refusing to read it."
        )
    return RawFile(entry=entry, path=path, data=data)
