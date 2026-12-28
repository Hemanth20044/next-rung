"""Reads text from PDF files with PyMuPDF."""

import pymupdf

from settings import MAX_PDF_PAGES


class PDFError(Exception):
    """A PDF problem, explained in words the user can act on."""


def read_pdf(data: bytes) -> str:
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass:
                raise PDFError("This PDF has a password. Upload a copy without one.")
            if document.page_count > MAX_PDF_PAGES:
                raise PDFError(f"This PDF has more than {MAX_PDF_PAGES} pages. Upload only your resume.")
            text = "\n".join(page.get_text() for page in document).strip()
    except (RuntimeError, ValueError) as error:
        raise PDFError("This file could not be opened as a PDF.") from error

    if not text:
        raise PDFError(
            "No text found. This PDF may be a scanned picture. "
            "Export it again from Word or Google Docs."
        )
    return text
