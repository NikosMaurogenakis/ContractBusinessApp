"""Small local/shared-filesystem utilities for PDF persistence.

Files appear at their final path only after writing finishes. Database commits
remain the authority for references to those files; a crash between filesystem
and database operations can still leave an orphan for later reconciliation.
"""

import os
import shutil
import tempfile
from collections.abc import Iterable


def _publish_temp_file(temp_path: str, destination: str) -> None:
    os.replace(temp_path, destination)


def atomic_write_bytes(destination: str, data: bytes) -> None:
    """Write a complete PDF before exposing its final filename."""
    temporary = None
    destination = os.fspath(destination)
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=os.path.dirname(os.path.abspath(destination)),
            prefix=".fastsign-upload-", suffix=".tmp", delete=False,
        ) as stream:
            temporary = stream.name
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _publish_temp_file(temporary, destination)
        temporary = None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


def atomic_copy_file(source: str, destination: str) -> None:
    """Copy files for document/template creation without partial targets."""
    temporary = None
    destination = os.fspath(destination)
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=os.path.dirname(os.path.abspath(destination)),
            prefix=".fastsign-copy-", suffix=".tmp", delete=False,
        ) as stream:
            temporary = stream.name
            with open(source, "rb") as original:
                shutil.copyfileobj(original, stream, length=1024 * 1024)
            stream.flush()
            os.fsync(stream.fileno())
        _publish_temp_file(temporary, destination)
        temporary = None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


def remove_files_best_effort(paths: Iterable[str | None]) -> None:
    """Only call after the related database deletion has committed.

    Failed removal leaves an orphan file, which is preferable to deleting a
    file still referenced by a live database row.
    """
    for path in dict.fromkeys(p for p in paths if p):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            print(f"FastSign storage cleanup deferred for {path}: {exc}", flush=True)
