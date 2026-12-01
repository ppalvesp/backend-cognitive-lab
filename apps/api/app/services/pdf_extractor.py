import base64
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import unicodedata

from docx import Document as DocxDocument
import httpx
from pptx import Presentation
import pymupdf
from pypdf import PdfReader

from app.core.config import Settings, settings
from app.schemas.study_summary import SourceFileReport

IMAGE_EXTENSIONS: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@dataclass(slots=True)
class PdfPageText:
    """Extracted text for a single document page or slide."""

    filename: str
    page_number: int
    text: str


@dataclass(slots=True)
class TextChunk:
    """Chunked segment of a document page ready for RAG indexing."""

    chunk_id: str
    filename: str
    page_number: int
    text: str


@dataclass(slots=True)
class ExtractedPdfBundle:
    """Aggregated extraction output across all uploaded study files."""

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


def extract_pptx_slides(filename: str, data: bytes) -> tuple[list[PdfPageText], SourceFileReport]:
    """Extract slide text, tables, and speaker notes from a .pptx deck."""
    prs = Presentation(BytesIO(data))
    pages: list[PdfPageText] = []
    low_text_pages: list[int] = []
    total_chars = 0

    for idx, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    parts.append(txt)
            if getattr(shape, "has_table", False) and shape.table:
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
        if getattr(slide, "has_notes_slide", False) and slide.notes_slide:
            notes_tf = slide.notes_slide.notes_text_frame
            if notes_tf and notes_tf.text.strip():
                parts.append(f"[Notas do slide] {notes_tf.text.strip()}")

        text = _clean_text("\n".join(parts))
        if len(text) < 20:
            low_text_pages.append(idx)
        total_chars += len(text)
        pages.append(PdfPageText(filename=filename, page_number=idx, text=text))

    report = SourceFileReport(
        filename=filename,
        pages=len(pages),
        extracted_chars=total_chars,
        low_text_pages=low_text_pages,
        notes="Slides PPTX extraídos integralmente.",
    )
    return pages, report


def extract_docx_pages(filename: str, data: bytes) -> tuple[list[PdfPageText], SourceFileReport]:
    """Extract paragraphs and tables from a .docx file into logical ~3000-char pages."""
    doc = DocxDocument(BytesIO(data))
    blocks: list[str] = []
    for p in doc.paragraphs:
        txt = p.text.strip()
        if txt:
            blocks.append(txt)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                blocks.append(" | ".join(cells))

    full_text = _clean_text("\n".join(blocks))
    pages: list[PdfPageText] = []
    if full_text:
        step = 3000
        for p_idx, start in enumerate(range(0, len(full_text), step), start=1):
            pages.append(
                PdfPageText(
                    filename=filename,
                    page_number=p_idx,
                    text=full_text[start : start + step].strip(),
                )
            )
    else:
        pages.append(PdfPageText(filename=filename, page_number=1, text=""))

    report = SourceFileReport(
        filename=filename,
        pages=len(pages),
        extracted_chars=len(full_text),
        low_text_pages=[1] if not full_text else [],
        notes="Documento DOCX extraído integralmente." if full_text else "DOCX sem texto extraível.",
    )
    return pages, report


def extract_plain_text_pages(filename: str, data: bytes) -> tuple[list[PdfPageText], SourceFileReport]:
    """Extract UTF-8 plain text / markdown files."""
    text = _clean_text(data.decode("utf-8", errors="replace"))
    pages = [
        PdfPageText(filename=filename, page_number=idx, text=text[s : s + 3000].strip())
        for idx, s in enumerate(range(0, max(1, len(text)), 3000), start=1)
    ]
    report = SourceFileReport(
        filename=filename,
        pages=len(pages),
        extracted_chars=len(text),
        low_text_pages=[],
        notes="Texto extraído integralmente.",
    )
    return pages, report


async def extract_image_via_vision(
    filename: str,
    data: bytes,
    mime_type: str,
    cfg: Settings | None = None,
) -> tuple[list[PdfPageText], SourceFileReport]:
    """Transcribe text, tables, and diagram labels from PNG/JPG/WEBP using OpenRouter Vision."""
    active_cfg = cfg or settings
    api_key = active_cfg.openrouter_api_key.strip()
    if not api_key:
        return (
            [PdfPageText(filename=filename, page_number=1, text="")],
            SourceFileReport(
                filename=filename,
                pages=1,
                extracted_chars=0,
                low_text_pages=[1],
                notes="Imagem não transcrita: chave OpenRouter não configurada.",
            ),
        )

    b64 = base64.b64encode(data).decode("ascii")
    data_uri = f"data:{mime_type};base64,{b64}"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            resp = await client.post(
                f"{active_cfg.openrouter_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": active_cfg.openrouter_model,
                    "temperature": 0.1,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": (
                                        "Transcreva fielmente em português do Brasil TODO o conteúdo "
                                        "desta imagem de estudo (títulos, textos, tabelas, fórmulas, "
                                        "valores numéricos e rótulos de esquemas/figuras). "
                                        "Não invente informações que não estejam visíveis."
                                    ),
                                },
                                {"type": "image_url", "image_url": {"url": data_uri}},
                            ],
                        }
                    ],
                },
            )
            resp.raise_for_status()
            text = _clean_text(resp.json()["choices"][0]["message"]["content"] or "")
    except Exception as exc:
        return (
            [PdfPageText(filename=filename, page_number=1, text="")],
            SourceFileReport(
                filename=filename,
                pages=1,
                extracted_chars=0,
                low_text_pages=[1],
                notes=f"Falha ao transcrever imagem ({type(exc).__name__}).",
            ),
        )

    return (
        [PdfPageText(filename=filename, page_number=1, text=text)],
        SourceFileReport(
            filename=filename,
            pages=1,
            extracted_chars=len(text),
            low_text_pages=[] if text else [1],
            notes="Imagem transcrita via API Vision.",
        ),
    )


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
    """Synchronous extraction helper for PDF/PPTX/DOCX/TXT bundles."""
    all_pages: list[PdfPageText] = []
    reports: list[SourceFileReport] = []
    for filename, data in files:
        ext = Path(filename).suffix.lower()
        if ext == ".pptx":
            pages, report = extract_pptx_slides(filename, data)
        elif ext == ".docx":
            pages, report = extract_docx_pages(filename, data)
        elif ext in (".txt", ".md", ".csv"):
            pages, report = extract_plain_text_pages(filename, data)
        else:
            pages, report = extract_pdf_pages(filename, data)
        all_pages.extend(pages)
        reports.append(report)

    chunks = chunk_pages(all_pages)
    return ExtractedPdfBundle(pages=all_pages, chunks=chunks, reports=reports)


async def extract_documents_bundle(
    files: list[tuple[str, bytes]],
    cfg: Settings | None = None,
) -> ExtractedPdfBundle:
    """Extract PDF, PPTX, DOCX, TXT/MD, and PNG/JPG/WEBP files into a unified bundle."""
    all_pages: list[PdfPageText] = []
    reports: list[SourceFileReport] = []

    for filename, data in files:
        ext = Path(filename).suffix.lower()
        if ext in IMAGE_EXTENSIONS:
            pages, report = await extract_image_via_vision(
                filename,
                data,
                IMAGE_EXTENSIONS[ext],
                cfg=cfg,
            )
        elif ext == ".pptx":
            pages, report = extract_pptx_slides(filename, data)
        elif ext == ".docx":
            pages, report = extract_docx_pages(filename, data)
        elif ext in (".txt", ".md", ".csv"):
            pages, report = extract_plain_text_pages(filename, data)
        else:
            pages, report = extract_pdf_pages(filename, data)
        all_pages.extend(pages)
        reports.append(report)

    chunks = chunk_pages(all_pages)
    return ExtractedPdfBundle(pages=all_pages, chunks=chunks, reports=reports)
