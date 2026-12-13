"""Small shared single-file publication primitives.

Write a sibling temporary file, flush it, then atomically replace the target.
The caller still owns serialization and the order of multi-file publication.
This is not a multi-file transaction or a concurrent-writer lock.
"""
from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def atomic_path(destination: Path):
    """Yield a writable temporary path; publish only on successful exit."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    os.close(fd)
    temporary = Path(name)
    try:
        yield temporary
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def write_text_atomic(destination: Path, text: str) -> Path:
    with atomic_path(destination) as temporary:
        temporary.write_text(text, encoding="utf-8")
    return destination


def write_json_atomic(destination: Path, payload, **options) -> Path:
    # Stream serialization, preserving each caller's explicit JSON format.
    with atomic_path(destination) as temporary:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, **options)
            handle.write("\n")
    return destination
