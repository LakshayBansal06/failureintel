"""Upload validation: extension allow-list, magic-byte sniffing, size and page limits."""

from __future__ import annotations

import io
from dataclasses import dataclass

from services.core.config import get_settings

ALLOWED = {
    ".pdf": ("pdf", "application/pdf"),
    ".docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".txt": ("text", "text/plain"),
    ".md": ("text", "text/markdown"),
    ".csv": ("csv", "text/csv"),
}


class UploadRejected(ValueError):
    pass


@dataclass
class ValidatedUpload:
    filename: str
    source_type: str
    mime_type: str
    data: bytes


def _looks_text(data: bytes) -> bool:
    sample = data[:4096]
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError:
        try:
            sample.decode("latin-1")
        except UnicodeDecodeError:  # pragma: no cover - latin-1 decodes everything
            return False
    return True


def validate_upload(filename: str, data: bytes) -> ValidatedUpload:
    s = get_settings()
    name = (filename or "").replace("\\", "/").split("/")[-1].strip()
    if not name or name.startswith("."):
        raise UploadRejected("Missing or hidden filename")
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise UploadRejected(f"File type '{ext or 'none'}' is not allowed. Allowed: {', '.join(sorted(ALLOWED))}")
    if not data:
        raise UploadRejected("File is empty")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UploadRejected(f"File exceeds {s.max_upload_mb} MB limit")
    source_type, mime = ALLOWED[ext]
    if source_type == "pdf":
        if not data.startswith(b"%PDF-"):
            raise UploadRejected("Content is not a PDF (magic bytes mismatch)")
        from pypdf import PdfReader

        try:
            n = len(PdfReader(io.BytesIO(data)).pages)
        except Exception as exc:  # noqa: BLE001
            raise UploadRejected(f"PDF could not be opened: {type(exc).__name__}") from exc
        if n > s.max_pdf_pages:
            raise UploadRejected(f"PDF has {n} pages; limit is {s.max_pdf_pages}")
    elif source_type == "docx":
        if not data.startswith(b"PK\x03\x04"):
            raise UploadRejected("Content is not a DOCX (zip magic bytes mismatch)")
        import zipfile

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
                if "word/document.xml" not in names:
                    raise UploadRejected("DOCX is missing word/document.xml")
                total = sum(i.file_size for i in z.infolist())
                if total > 200 * 1024 * 1024:
                    raise UploadRejected("DOCX expands beyond 200 MB (possible zip bomb)")
        except zipfile.BadZipFile as exc:
            raise UploadRejected("DOCX archive is corrupt") from exc
    else:
        if not _looks_text(data):
            raise UploadRejected("Text file contains binary content")
    return ValidatedUpload(name, source_type, mime, data)
