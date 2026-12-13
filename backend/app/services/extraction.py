"""Text extraction and validation for uploaded documents (FR-01).

Supported: PDF (pypdf), TXT, Markdown, CSV. Extraction failures raise
ExtractionError with a user-presentable message (SRS §9.3–9.6).
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from app.core.errors import AppError


class ExtractionError(AppError):
    status_code = 422
    code = "extraction_error"


ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv"}

_SAFE_FILENAME = re.compile(r"[^A-Za-z0-9._ -]")


def sanitize_filename(name: str) -> str:
    """Strip path components and unsafe characters from an uploaded filename."""
    base = name.replace("\\", "/").split("/")[-1].strip()
    base = _SAFE_FILENAME.sub("_", base)
    base = re.sub(r"\s+", " ", base).strip(" .")
    return base or "unnamed"


def file_extension(filename: str) -> str:
    lowered = filename.lower()
    dot = lowered.rfind(".")
    return lowered[dot:] if dot != -1 else ""


def validate_upload(filename: str, data: bytes, max_bytes: int) -> str:
    """Validate extension and size; returns the sanitized filename."""
    sanitized = sanitize_filename(filename)
    ext = file_extension(sanitized)
    if ext not in ALLOWED_EXTENSIONS:
        raise ExtractionError(
            f"Unsupported file type: '{ext or '(none)'}'",
            detail=f"Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )
    if len(data) > max_bytes:
        raise ExtractionError(
            f"File exceeds the size limit ({len(data)} bytes > {max_bytes})"
        )
    if not data:
        raise ExtractionError("Uploaded file is empty")
    return sanitized


def _decode_text(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _extract_csv(text: str) -> str:
    reader = csv.DictReader(io.StringIO(text))
    rows: list[str] = []
    for row in reader:
        cells = [f"{key}: {value}" for key, value in row.items() if value]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # pypdf raises several unrelated types
        raise ExtractionError("Could not extract text from PDF", detail=str(exc)) from exc
    return "\n".join(pages)


def extract_text(filename: str, data: bytes, max_bytes: int) -> tuple[str, str]:
    """Validate and extract; returns (sanitized_filename, extracted_text).

    Raises ExtractionError for unsupported/oversized/empty files and failed
    extraction.
    """
    sanitized = validate_upload(filename, data, max_bytes)
    ext = file_extension(sanitized)
    if ext == ".pdf":
        text = _extract_pdf(data)
    else:
        text = _decode_text(data)
        if ext == ".csv":
            text = _extract_csv(text)
    if not text.strip():
        raise ExtractionError("Document contains no extractable text")
    return sanitized, text


def document_title(filename: str) -> str:
    """Human title from a filename: stem, dashes/underscores to spaces."""
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = re.sub(r"[-_]+", " ", stem).strip()
    return stem or filename


def extraction_dependencies() -> dict[str, Any]:
    """Introspection helper for tests/docs: external libraries used here."""
    return {"pypdf": "pypdf"}
