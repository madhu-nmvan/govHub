"""Raw text extraction from the three doc types this flow accepts
(docx/pptx/pdf). Deliberately dumb and literal — no OCR, no layout
reasoning, just "get every word out of the file" — because all the actual
reasoning (does this text answer question X?) happens downstream, in the
LLM extraction graph (app/ai/extraction_graph.py). Keeping this step dumb
means it's cheap to test and its failure modes are obvious (empty string
in, empty string out) rather than silently wrong.
"""
from __future__ import annotations

from pathlib import Path


def extract_text(file_path: str, doc_type: str) -> str:
    """Best-effort plain-text extraction. Never raises for a well-formed
    file of the declared type; returns "" if the file has no extractable
    text (e.g. an image-only/scanned PDF — there is no OCR step in this
    local build)."""
    path = Path(file_path)
    if not path.exists():
        return ""
    if doc_type == "docx":
        return _extract_docx(path)
    if doc_type == "pptx":
        return _extract_pptx(path)
    if doc_type == "pdf":
        return _extract_pdf(path)
    return ""


def _extract_docx(path: Path) -> str:
    import docx  # python-docx

    doc = docx.Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _extract_pptx(path: Path) -> str:
    from pptx import Presentation  # python-pptx

    prs = Presentation(str(path))
    parts = []
    for i, slide in enumerate(prs.slides, start=1):
        slide_lines = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                slide_lines.append(shape.text_frame.text.strip())
            if shape.has_table:
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        slide_lines.append(" | ".join(cells))
        if slide_lines:
            parts.append(f"[Slide {i}]\n" + "\n".join(slide_lines))
    return "\n\n".join(parts)


def _extract_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            parts.append(f"[Page {i}]\n{text}")
    return "\n\n".join(parts)
