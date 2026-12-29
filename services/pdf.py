"""Reads text from PDF files with PyMuPDF."""

from settings import MAX_PDF_PAGES


MAX_LINKS = 50


class PDFError(Exception):
    """A PDF problem, explained in words the user can act on."""


def read_pdf(data: bytes) -> str:
    import pymupdf  # Loaded on first use, so other pages open faster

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


def read_links(data: bytes) -> list[str]:
    """Return the web links behind the words, each after the line it sits on.

    Resumes often show only "GitHub" or "Live", with the address hidden behind it.
    """
    import pymupdf

    found = {}
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            for page in document:
                for link in page.get_links():
                    url = link.get("uri") or ""
                    if not url.lower().startswith(("https://", "http://")):
                        continue
                    area = link["from"]
                    row = (page.rect.x0, area.y0, page.rect.x1, area.y1)
                    words = " ".join(page.get_textbox(row).split())
                    found.setdefault(f"{words[:150]} -> {url}")
    except (RuntimeError, ValueError):
        return []  # The links are a bonus. The text is read separately.
    return list(found)[:MAX_LINKS]
