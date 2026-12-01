from dataclasses import dataclass
from io import BytesIO
import re
import unicodedata

import pymupdf
from pypdf import PdfReader

from app.schemas.study_summary import SourceFileReport


@dataclass(slots=True)
class PdfPageText:
    """Extracted text for a single PDF page."""

    filename: str
    page_number: int
    text: str


@dataclass(slots=True)
class TextChunk:
    """Chunked segment of a PDF page ready for RAG indexing."""

    chunk_id: str
    filename: str
    page_number: int
    text: str


@dataclass(slots=True)
class ExtractedPdfBundle:
    """Aggregated extraction output across all uploaded PDFs."""

    pages: list[PdfPageText]
    chunks: list[TextChunk]
    reports: list[SourceFileReport]


def _clean_text(raw: str) -> str:
    normalized = unicodedata.normalize("NFC", raw or "")
    normalized = normalized.replace("\x00", "")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_pdf_pages(filename: str, data: bytes) -> tuple[list[PdfPageText], SourceFileReport]:
    """Extract text page-by-page using PyMuPDF with pypdf fallback."""
    pages: list[PdfPageText] = []
    low_text_pages: list[int] = []
    total_chars = 0

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            for idx, page in enumerate(doc, start=1):
                text = _clean_text(page.get_text("text"))
                if len(text) < 30:
                    low_text_pages.append(idx)
                total_chars += len(text)
                pages.append(PdfPageText(filename=filename, page_number=idx, text=text))
        finally:
            doc.close()
    except Exception:
        reader = PdfReader(BytesIO(data))
        for idx, page in enumerate(reader.pages, start=1):
            text = _clean_text(page.extract_text() or "")
            if len(text) < 30:
                low_text_pages.append(idx)
            total_chars += len(text)
            pages.append(PdfPageText(filename=filename, page_number=idx, text=text))

    note = (
        f"{len(low_text_pages)} página(s) com pouco texto extraível (possível imagem/scan)."
        if low_text_pages
        else "Texto extraído integralmente."
    )
    report = SourceFileReport(
        filename=filename,
        pages=len(pages),
        extracted_chars=total_chars,
        low_text_pages=low_text_pages,
        notes=note,
    )
    return pages, report


def chunk_pages(
    pages: list[PdfPageText],
    *,
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> list[TextChunk]:
    """Split page text into overlapping chunks preserving source filename and page number."""
    chunks: list[TextChunk] = []
    for page in pages:
        text = page.text
        if not text:
            continue
        if len(text) <= max_chars:
            chunks.append(
                TextChunk(
                    chunk_id=f"{page.filename}:p{page.page_number}:c0",
                    filename=page.filename,
                    page_number=page.page_number,
                    text=text,
                )
            )
            continue

        start = 0
        chunk_idx = 0
        while start < len(text):
            end = min(len(text), start + max_chars)
            if end < len(text):
                split_at = text.rfind("\n", start + max_chars // 2, end)
                if split_at == -1:
                    split_at = text.rfind(" ", start + max_chars // 2, end)
                if split_at > start:
                    end = split_at
            piece = text[start:end].strip()
            if piece:
                chunks.append(
                    TextChunk(
                        chunk_id=f"{page.filename}:p{page.page_number}:c{chunk_idx}",
                        filename=page.filename,
                        page_number=page.page_number,
                        text=piece,
                    )
                )
                chunk_idx += 1
            if end >= len(text):
                break
            start = max(start + 1, end - overlap_chars)
    return chunks


def extract_pdf_bundle(files: list[tuple[str, bytes]]) -> ExtractedPdfBundle:
    """Extract and chunk all uploaded PDFs into a unified bundle."""
    all_pages: list[PdfPageText] = []
    reports: list[SourceFileReport] = []
    for filename, data in files:
        pages, report = extract_pdf_pages(filename, data)
        all_pages.extend(pages)
        reports.append(report)

    chunks = chunk_pages(all_pages)
    return ExtractedPdfBundle(pages=all_pages, chunks=chunks, reports=reports)
