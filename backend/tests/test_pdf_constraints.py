"""Run with: cd backend && python -m pytest tests/test_pdf_constraints.py -q"""

import pytest
from fastapi import HTTPException
import pymupdf as fitz

from app.services.pdf_constraints import validated_pdf_filename, require_existing_pdf_pages


@pytest.mark.parametrize("filename, expected", [
    ("Contract.pdf", ("Contract.pdf", "Contract")),
    ("C:\\fakepath\\Invoice.PDF", ("Invoice.PDF", "Invoice")),
    ("../../uploads/Agreement.pdf", ("Agreement.pdf", "Agreement")),
    ("Σύμβαση.pdf", ("Σύμβαση.pdf", "Σύμβαση")),
])
def test_valid_pdf_names_are_safely_reduced_to_basename(filename, expected):
    assert validated_pdf_filename(filename) == expected


@pytest.mark.parametrize("filename", [
    None, "", ".pdf", "untitled.txt", "hello.pdf\nmalicious", "x" * 201 + ".pdf",
])
def test_invalid_pdf_names_rejected(filename):
    with pytest.raises(HTTPException) as caught:
        validated_pdf_filename(filename)
    assert caught.value.status_code == 400


def test_existing_pdf_page_references(tmp_path):
    filename = tmp_path / "two-page.pdf"
    with fitz.open() as pdf:
        pdf.new_page()
        pdf.new_page()
        pdf.save(filename)

    require_existing_pdf_pages(str(filename), [1, 2])
    require_existing_pdf_pages(str(filename), [])
    for pages in ([0], [3], [1, 10000]):
        with pytest.raises(HTTPException) as caught:
            require_existing_pdf_pages(str(filename), pages)
        assert caught.value.status_code == 400


def test_invalid_pdf_file_path_is_rejected(tmp_path):
    with pytest.raises(HTTPException) as caught:
        require_existing_pdf_pages(str(tmp_path / "missing.pdf"), [1])
    assert caught.value.status_code == 409
