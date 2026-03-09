"""Split documents into overlapping text chunks for storage and extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

CHUNK_SIZE = 1200       # target characters per chunk
CHUNK_OVERLAP = 200     # overlap between consecutive chunks


@dataclass
class RawChunk:
    text: str
    chunk_index: int
    page_number: int | None = None
    section: str | None = None


def load_text(file_path: str) -> list[RawChunk]:
    """Load a document and return raw chunks.  Supports .pdf and plain-text formats."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return _chunk_pdf(path)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
        return _chunk_text(text)


def chunk_text_string(text: str) -> list[RawChunk]:
    """Chunk an already-loaded text string."""
    return _chunk_text(text)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _chunk_pdf(path: Path) -> list[RawChunk]:
    try:
        import pdfplumber
    except ImportError as exc:
        raise ImportError("pdfplumber is required for PDF ingestion: pip install pdfplumber") from exc

    chunks: list[RawChunk] = []
    chunk_index = 0
    with pdfplumber.open(str(path)) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            page_text = page.extract_text() or ""
            page_text = _clean(page_text)
            if not page_text.strip():
                continue
            for raw_chunk in _split_text(page_text, CHUNK_SIZE, CHUNK_OVERLAP):
                chunks.append(RawChunk(
                    text=raw_chunk,
                    chunk_index=chunk_index,
                    page_number=page_num,
                ))
                chunk_index += 1
    return chunks


def _chunk_text(text: str) -> list[RawChunk]:
    text = _clean(text)
    parts = _split_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
    return [RawChunk(text=p, chunk_index=i) for i, p in enumerate(parts)]


def _clean(text: str) -> str:
    """Remove excessive whitespace and normalise newlines."""
    text = re.sub(r"\r\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def _split_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Sliding-window split on sentence boundaries where possible."""
    if len(text) <= chunk_size:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        # Try to break on sentence end (. ! ?) or paragraph
        if end < len(text):
            for sep in ["\n\n", ". ", "! ", "? ", "\n", " "]:
                idx = text.rfind(sep, start + chunk_size // 2, end)
                if idx != -1:
                    end = idx + len(sep)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - overlap
    return chunks
