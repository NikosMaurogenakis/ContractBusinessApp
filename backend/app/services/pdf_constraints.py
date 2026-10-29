"""Backend validation of PDF upload metadata and document page references."""

from functools import lru_cache
import os

from fastapi import HTTPException
import pymupdf as fitz


def validated_pdf_filename(raw_name: str | None) -> tuple[str, str]:
    """Ignore client-provided directories; bound the filename used on disk and in DB."""
    filename = str(raw_name or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if (
        not filename.lower().endswith(".pdf")
        or len(filename.encode("utf-8")) > 200
        or any(ord(char) < 32 or ord(char) == 127 for char in filename)
    ):
        raise HTTPException(status_code=400, detail="Invalid PDF filename")
    title = filename[:-4].strip()
    if not title or title in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid PDF filename")
    return filename, title


@lru_cache(maxsize=512)
def _cached_pdf_page_count(
    path: str, modified_ns: int, size: int, inode: int
) -> int:
    # Only a page count (integer) is cached, never document contents.
    # File metadata in the key invalidates counts for replaced PDFs.
    with fitz.open(path) as pdf:
        return len(pdf)


def pdf_page_count(file_path: str) -> int:
    metadata = os.stat(file_path)
    return _cached_pdf_page_count(
        os.path.realpath(file_path),
        metadata.st_mtime_ns,
        metadata.st_size,
        metadata.st_ino,
    )


def require_existing_pdf_pages(file_path: str, pages) -> None:
    """The client may submit coordinates, but cannot invent pages that do not exist."""
    page_numbers = list(pages)
    if not page_numbers:
        return
    try:
        total_pages = pdf_page_count(file_path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Source PDF is unavailable") from exc

    if any(page < 1 or page > total_pages for page in page_numbers):
        raise HTTPException(status_code=400, detail="PDF page number is out of range")
