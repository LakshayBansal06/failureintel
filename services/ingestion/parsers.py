"""Document parsing with an OCR fallback.

Parser chain (first success wins, recorded in `documents.parser`):
  PDF:  pypdf text layer + pdfplumber tables → if a page has no text layer, render with pypdfium2
        and OCR it with RapidOCR (ONNX, CPU). Docling is used instead when installed and FI_PARSER=docling.
  DOCX: python-docx paragraphs and tables (one logical page).
  TXT/MD: UTF-8 text split on form feeds.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from functools import lru_cache

log = logging.getLogger(__name__)


@dataclass
class ParsedPage:
    page_no: int
    text: str
    method: str
    tables: list[list[list[str]]] = field(default_factory=list)


@dataclass
class ParsedDocument:
    pages: list[ParsedPage]
    parser: str
    title: str = ""
    warnings: list[str] = field(default_factory=list)


@lru_cache(maxsize=1)
def _ocr_engine():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception:  # noqa: BLE001
        return None
    return RapidOCR()


def ocr_available() -> bool:
    return _ocr_engine() is not None


def _ocr_pdf_page(data: bytes, index: int) -> str:
    import numpy as np
    import pypdfium2 as pdfium

    engine = _ocr_engine()
    if engine is None:
        return ""
    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[index]
        img = page.render(scale=2.0).to_pil().convert("RGB")
        result, _ = engine(np.array(img))
    finally:
        pdf.close()
    if not result:
        return ""
    # result: [box, text, score]; sort top-to-bottom, left-to-right
    lines = sorted(result, key=lambda r: (round(r[0][0][1] / 20), r[0][0][0]))
    return "\n".join(r[1] for r in lines if r[2] > 0.5)


def parse_pdf(data: bytes) -> ParsedDocument:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages: list[ParsedPage] = []
    warnings: list[str] = []
    tables_by_page: dict[int, list] = {}
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pl:
            for i, p in enumerate(pl.pages):
                tbls = p.extract_tables() or []
                tables_by_page[i] = [[[c or "" for c in row] for row in t] for t in tbls]
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"table extraction failed: {type(exc).__name__}")
    used_ocr = False
    for i, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        method = "text"
        if len(text) < 20:
            ocr_text = _ocr_pdf_page(data, i)
            if ocr_text:
                text, method, used_ocr = ocr_text, "ocr", True
            elif not ocr_available():
                warnings.append(f"page {i + 1}: no text layer and OCR engine unavailable")
        pages.append(ParsedPage(i + 1, text, method, tables_by_page.get(i, [])))
    title = (reader.metadata.title if reader.metadata and reader.metadata.title else "") or ""
    return ParsedDocument(pages, "pypdf+pdfplumber" + ("+rapidocr" if used_ocr else ""), title, warnings)


def parse_docx(data: bytes) -> ParsedDocument:
    import docx

    d = docx.Document(io.BytesIO(data))
    parts: list[str] = []
    tables = []
    for block in d.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            txt = "".join(n.text or "" for n in block.iter() if n.tag.endswith("}t")).strip()
            if txt:
                parts.append(txt)
        elif tag == "tbl":
            rows = []
            for tr in block.iter():
                if tr.tag.endswith("}tr"):
                    cells = []
                    for tc in tr.iterchildren():
                        if tc.tag.endswith("}tc"):
                            cells.append("".join(n.text or "" for n in tc.iter() if n.tag.endswith("}t")).strip())
                    rows.append(cells)
            tables.append(rows)
            parts.extend(": ".join(c for c in r if c) for r in rows)
    title = d.core_properties.title or ""
    return ParsedDocument([ParsedPage(1, "\n".join(parts), "docx", tables)], "python-docx", title)


def parse_text(data: bytes) -> ParsedDocument:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    chunks = text.split("\f")
    return ParsedDocument([ParsedPage(i + 1, c.strip(), "text") for i, c in enumerate(chunks)], "plain-text")


def parse(source_type: str, data: bytes) -> ParsedDocument:
    if source_type == "pdf":
        return parse_pdf(data)
    if source_type == "docx":
        return parse_docx(data)
    return parse_text(data)
