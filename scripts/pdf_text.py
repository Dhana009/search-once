"""A PDF as two texts, with pdfplumber (installed with the plugin): one for sentences, one keeping the page layout
so table rows stay on one line. The same tool on every machine, so a saved paper reads the same everywhere.

x_tolerance (settings: pdf.x_tolerance) is the gap, in points, that counts as a space between letters; pdfplumber's
default (3) runs words together on some papers ("trainingfor3.5days"), 1 keeps them apart (tested 2026-12-05 on
arXiv 1706.03762 against Poppler's pdftotext: the same sentences, and table rows on one line).
"""

import pathlib

import settings


def write_texts(pdf: pathlib.Path, plain: pathlib.Path, layout: pathlib.Path) -> bool:
    """Writes the sentence text and the layout text of pdf; False when it cannot be read."""
    import pdfplumber  # noqa: PLC0415 - only in the plugin's own venv; the other scripts need nothing installed.

    tolerance = settings.load()["pdf"]["x_tolerance"]
    try:
        with pdfplumber.open(pdf) as document:
            pages = list(document.pages)
            plain.write_text("\n\f".join(page.extract_text(x_tolerance=tolerance) or "" for page in pages),
                             encoding="utf-8")
            layout.write_text("\n\f".join(page.extract_text(layout=True, x_tolerance=tolerance) or ""
                                            for page in pages), encoding="utf-8")
    except Exception:  # noqa: BLE001 - a broken or encrypted PDF is a failed save, never a crash.
        return False
    return plain.stat().st_size > 0
