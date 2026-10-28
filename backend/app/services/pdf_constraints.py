"""Backend validation of PDF upload metadata and document page references."""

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


def require_existing_pdf_pages(file_path: str, pages) -> None:
    """The client may submit coordinates, but cannot invent pages that do not exist."""
    page_numbers = list(pages)
    if not page_numbers:
        return
    try:
        with fitz.open(file_path) as pdf:
            total_pages = len(pdf)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Source PDF is unavailable") from exc

    if any(page < 1 or page > total_pages for page in page_numbers):
        raise HTTPException(status_code=400, detail="PDF page number is out of range")
