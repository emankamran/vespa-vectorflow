"""Text extraction and validation unit tests."""

from __future__ import annotations

import pytest

from app.core.errors import AppError
from app.services.extraction import (
    document_title,
    extract_text,
    sanitize_filename,
)

MAX_BYTES = 10 * 1024 * 1024


def test_sanitize_filename_strips_paths() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename("C:\\Users\\DELL\\my doc.txt") == "my doc.txt"
    assert sanitize_filename("weird<>|file?.md") == "weird___file_.md"
    assert sanitize_filename("") == "unnamed"


def test_extract_txt() -> None:
    filename, text = extract_text("notes.txt", b"hello search world", MAX_BYTES)
    assert filename == "notes.txt"
    assert text == "hello search world"


def test_extract_markdown_keeps_raw_text() -> None:
    _, text = extract_text(
        "guide.md", "# Heading\n\nSome **bold** text".encode(), MAX_BYTES
    )
    assert "Heading" in text and "bold" in text


def test_extract_csv_renders_rows() -> None:
    data = "name,role\nalice,engineer\nbob,search engineer\n".encode()
    _, text = extract_text("people.csv", data, MAX_BYTES)
    assert "name: alice | role: engineer" in text
    assert "role: search engineer" in text


def test_extract_invalid_pdf_raises_extraction_error() -> None:
    with pytest.raises(AppError) as exc_info:
        extract_text("broken.pdf", b"not a pdf at all", MAX_BYTES)
    assert exc_info.value.code == "extraction_error"
    assert "PDF" in exc_info.value.message


def test_unsupported_extension_rejected() -> None:
    with pytest.raises(AppError) as exc_info:
        extract_text("malware.exe", b"MZ...", MAX_BYTES)
    assert exc_info.value.status_code == 422
    assert "Unsupported file type" in exc_info.value.message


def test_oversized_file_rejected() -> None:
    with pytest.raises(AppError, match="size limit"):
        extract_text("big.txt", b"x" * 11, max_bytes=10)


def test_empty_file_rejected() -> None:
    with pytest.raises(AppError, match="empty"):
        extract_text("empty.txt", b"", MAX_BYTES)


def test_whitespace_only_text_rejected() -> None:
    with pytest.raises(AppError, match="no extractable text"):
        extract_text("blank.txt", b"   \n\t  ", MAX_BYTES)


def test_document_title() -> None:
    assert document_title("distributed-systems_notes.txt") == "distributed systems notes"
    assert document_title("noext") == "noext"
