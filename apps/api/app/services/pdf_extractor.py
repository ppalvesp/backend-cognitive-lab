import asyncio
import base64
from dataclasses import dataclass, field
from io import BytesIO
import json
import logging
from pathlib import Path
import re
from typing import Callable
import unicodedata

from docx import Document as DocxDocument
import httpx
from PIL import Image, ImageDraw, ImageStat
from pptx import Presentation
import pymupdf
from pypdf import PdfReader

from app.core.config import Settings, settings
from app.schemas.study_summary import SourceFileReport
from app.services.ollama_client import parse_llm_json

logger = logging.getLogger("bcl.pdf_extractor")

IMAGE_EXTENSIONS: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

EXAM_FILENAME_KEYWORDS: tuple[str, ...] = (
    "prova",
    "simulado",
    "quest",
    "gabarito",
    "exame",
    "banco",
    "teste",
)


def is_likely_exam_file(filename: str, sample_text: str = "") -> bool:
    """Heuristic check for past exams / question banks by filename and text structure."""
    norm_name = unicodedata.normalize("NFKD", filename.lower())
    ascii_name = "".join(ch for ch in norm_name if not unicodedata.combining(ch))
    if any(kw in ascii_name for kw in EXAM_FILENAME_KEYWORDS):
        return True
    # Note: standalone n1/n2 in lecture names shouldn't misclassify slides unless question markers abound
    if sample_text:
        q_markers = len(
            re.findall(
                r"(?:^\s*\d{1,2}\s*[\.\-\)]\s+|\bassinale a alternativa\b|\bgabarito\b)",
                sample_text,
                flags=re.IGNORECASE | re.MULTILINE,
            )
        )
        if q_markers >= 4:
            return True
    return False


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
class ExtractedFigure:
    """Cropped JPEG figure extracted from an exam question or lecture slide."""

    figure_id: str
    filename: str
    page_number: int
    data_uri: str
    kind: str  # "exam" or "slide"
    nearby_text: str = ""
    width: int = 0
    height: int = 0


@dataclass(slots=True)
class ExtractedPdfBundle:
    """Aggregated extraction output across all uploaded study files."""

    pages: list[PdfPageText]
    chunks: list[TextChunk]
    reports: list[SourceFileReport]
    figures: list[ExtractedFigure] = field(default_factory=list)


def _clean_text(raw: str) -> str:
    normalized = unicodedata.normalize("NFC", raw or "")
    normalized = normalized.replace("\x00", "")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def _pil_to_jpeg_data_uri(img: Image.Image, *, max_width: int = 840, quality: int = 80) -> tuple[str, int, int]:
    rgb = img.convert("RGB")
    if rgb.width > max_width:
        ratio = max_width / rgb.width
        rgb = rgb.resize((max_width, max(1, int(rgb.height * ratio))), Image.Resampling.LANCZOS)
    buf = BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}", rgb.width, rgb.height


def _is_informative_image(img: Image.Image) -> bool:
    """Discard solid backgrounds, blank boxes, or ultra-low-variance decorative strips."""
    gray = img.convert("L")
    stat = ImageStat.Stat(gray)
    # Standard deviation < 8 means almost uniform flat color
    return bool(stat.stddev and stat.stddev[0] >= 8.5)


def extract_figures_from_pdf(
    filename: str,
    data: bytes,
    *,
    is_exam: bool,
    page_texts: dict[int, str] | None = None,
    max_slide_figs: int = 4,
) -> list[ExtractedFigure]:
    """Extract clean JPEG crops from exam pages (ECGs/graphs) or key lecture slides."""
    figures: list[ExtractedFigure] = []
    safe_stem = re.sub(r"[^a-zA-Z0-9]+", "_", Path(filename).stem)[:24].strip("_") or "doc"

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        return figures

    try:
        full_slide_candidates: list[tuple[float, int]] = []
        for idx, page in enumerate(doc, start=1):
            p_rect = page.rect
            p_area = max(1.0, p_rect.width * p_rect.height)
            try:
                img_infos = page.get_image_info(xrefs=True)
            except Exception:
                img_infos = []

            if is_exam:
                # Extract every genuine embedded question figure (ECG trace, diagram, chart)
                seen_rects: list[pymupdf.Rect] = []
                for img_i, info in enumerate(img_infos, start=1):
                    bbox = pymupdf.Rect(info.get("bbox", (0, 0, 0, 0))) & p_rect
                    if bbox.width < 55 or bbox.height < 40:
                        continue
                    frac = (bbox.width * bbox.height) / p_area
                    if frac > 0.90:
                        continue
                    if any(abs(bbox.x0 - r.x0) < 8 and abs(bbox.y0 - r.y0) < 8 for r in seen_rects):
                        continue
                    seen_rects.append(bbox)

                    clip = pymupdf.Rect(
                        max(0, bbox.x0 - 4),
                        max(0, bbox.y0 - 4),
                        min(p_rect.width, bbox.x1 + 4),
                        min(p_rect.height, bbox.y1 + 4),
                    )
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72), clip=clip, alpha=False)
                    im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    if not _is_informative_image(im):
                        continue

                    # Grab text right above and right below the figure on the same page to match question number!
                    above_rect = pymupdf.Rect(0, max(0, bbox.y0 - 135), p_rect.width, bbox.y0)
                    below_rect = pymupdf.Rect(0, bbox.y1, p_rect.width, min(p_rect.height, bbox.y1 + 110))
                    above_txt = _clean_text(page.get_text("text", clip=above_rect))
                    below_txt = _clean_text(page.get_text("text", clip=below_rect))
                    nearby = f"[Acima da figura] {above_txt}\n[Abaixo da figura] {below_txt}".strip()

                    uri, w, h = _pil_to_jpeg_data_uri(im, max_width=860, quality=82)
                    figures.append(
                        ExtractedFigure(
                            figure_id=f"{safe_stem}_p{idx:02d}_fig{img_i}",
                            filename=filename,
                            page_number=idx,
                            data_uri=uri,
                            kind="exam",
                            nearby_text=nearby[:700],
                            width=w,
                            height=h,
                        )
                    )
            else:
                # Lecture slides: check for distinct embedded diagram sub-figures first
                if idx == 1:
                    continue  # skip cover slide
                p_txt = (page_texts or {}).get(idx, "") or _clean_text(page.get_text("text"))
                found_subfig = False
                for img_i, info in enumerate(img_infos, start=1):
                    bbox = pymupdf.Rect(info.get("bbox", (0, 0, 0, 0))) & p_rect
                    frac = (bbox.width * bbox.height) / p_area
                    aspect = bbox.width / max(1.0, bbox.height)
                    if 0.12 <= frac <= 0.78 and 0.35 <= aspect <= 3.5 and bbox.width >= 110 and bbox.height >= 85:
                        clip = pymupdf.Rect(bbox.x0, bbox.y0, bbox.x1, bbox.y1)
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(165 / 72, 165 / 72), clip=clip, alpha=False)
                        im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                        if not _is_informative_image(im):
                            continue
                        uri, w, h = _pil_to_jpeg_data_uri(im, max_width=800, quality=78)
                        figures.append(
                            ExtractedFigure(
                                figure_id=f"{safe_stem}_p{idx:02d}_fig{img_i}",
                                filename=filename,
                                page_number=idx,
                                data_uri=uri,
                                kind="slide",
                                nearby_text=p_txt[:500],
                                width=w,
                                height=h,
                            )
                        )
                        found_subfig = True
                        break
                    if frac > 0.80:
                        # Rasterized full-page slide (e.g. NotebookLM): score by visual/diagram keywords in transcribed text
                        score = 1.0
                        if any(
                            kw in p_txt.lower()
                            for kw in (
                                "grafico", "gráfico", "curva", "esquema", "diagrama", "onda",
                                "potencial", "derivac", "derivaç", "tubo", "fluxo", "ciclo",
                                "foco", "valva", "eletroforese", "absorv", "hipotalamo", "hipotálamo",
                            )
                        ):
                            score += 3.0
                        full_slide_candidates.append((score, idx))

                if len(figures) >= max_slide_figs and found_subfig:
                    break

        # If a lecture deck had fewer than 2 sub-figures (e.g., all rasterized full-page slides), sample evenly spaced top candidates
        if not is_exam and len(figures) < 2 and full_slide_candidates:
            needed = max(0, min(3, max_slide_figs - len(figures)))
            full_slide_candidates.sort(key=lambda pair: (-pair[0], pair[1]))
            top_pool = sorted(pno for _, pno in full_slide_candidates[: max(needed * 3, 6)])
            step = max(1, len(top_pool) // max(1, needed))
            chosen = top_pool[::step][:needed]
            for pno in chosen:
                page = doc[pno - 1]
                r = page.rect
                clip = pymupdf.Rect(r.width * 0.02, r.height * 0.04, r.width * 0.98, r.height * 0.95)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(150 / 72, 150 / 72), clip=clip, alpha=False)
                im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                if not _is_informative_image(im):
                    continue
                p_txt = (page_texts or {}).get(pno, "")
                uri, w, h = _pil_to_jpeg_data_uri(im, max_width=820, quality=78)
                figures.append(
                    ExtractedFigure(
                        figure_id=f"{safe_stem}_p{pno:02d}_slide",
                        filename=filename,
                        page_number=pno,
                        data_uri=uri,
                        kind="slide",
                        nearby_text=p_txt[:500],
                        width=w,
                        height=h,
                    )
                )
    finally:
        doc.close()

    return figures[:max_slide_figs] if not is_exam else figures


def _build_pdf_contact_sheets(
    filename: str,
    data: bytes,
    page_numbers: list[int],
    *,
    per_sheet: int = 4,
    tile_width: int = 840,
) -> list[tuple[list[int], str]]:
    """Render up to 4 low-text PDF pages per 2x2 JPEG contact sheet for Vision OCR (cuts API calls by 4x)."""
    sheets: list[tuple[list[int], str]] = []
    if not page_numbers:
        return sheets

    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        total_pages = len(doc)
        rendered_tiles: list[tuple[int, Image.Image]] = []
        for pno in page_numbers:
            if pno < 1 or pno > total_pages:
                continue
            page = doc[pno - 1]
            pix = page.get_pixmap(matrix=pymupdf.Matrix(130 / 72, 130 / 72), alpha=False)
            im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            ratio = tile_width / max(1, im.width)
            nh = max(1, int(im.height * ratio))
            im = im.resize((tile_width, nh), Image.Resampling.LANCZOS)

            banner_h = 28
            canvas = Image.new("RGB", (tile_width, nh + banner_h), (20, 32, 52))
            canvas.paste(im, (0, banner_h))
            draw = ImageDraw.Draw(canvas)
            draw.text((10, 6), f"PAGINA {pno} DE {total_pages} ({filename[:38]})", fill=(255, 255, 255))
            rendered_tiles.append((pno, canvas))

        for start in range(0, len(rendered_tiles), per_sheet):
            batch = rendered_tiles[start : start + per_sheet]
            cols = 2 if len(batch) > 1 else 1
            rows = (len(batch) + cols - 1) // cols
            max_h = max(tile.height for _, tile in batch)
            sheet_w = cols * tile_width + (cols + 1) * 8
            sheet_h = rows * max_h + (rows + 1) * 8
            sheet = Image.new("RGB", (sheet_w, sheet_h), (210, 216, 224))
            pnos: list[int] = []
            for idx, (pno, tile) in enumerate(batch):
                r = idx // cols
                c = idx % cols
                sheet.paste(tile, (8 + c * (tile_width + 8), 8 + r * (max_h + 8)))
                pnos.append(pno)
            buf = BytesIO()
            sheet.save(buf, format="JPEG", quality=82, optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            sheets.append((pnos, f"data:image/jpeg;base64,{b64}"))
    finally:
        doc.close()

    return sheets


async def _transcribe_pdf_low_text_pages_via_vision(
    filename: str,
    data: bytes,
    page_numbers: list[int],
    cfg: Settings,
) -> dict[int, str]:
    """Send 2x2 contact sheets of scanned/image PDF pages to OpenRouter Vision in parallel."""
    api_key = cfg.openrouter_api_key.strip()
    if not api_key or not page_numbers:
        return {}

    sheets = await asyncio.to_thread(_build_pdf_contact_sheets, filename, data, page_numbers)
    if not sheets:
        return {}

    sem = asyncio.Semaphore(4)
    results: dict[int, str] = {}

    async def _process_sheet(pnos: list[int], data_uri: str, client: httpx.AsyncClient) -> None:
        async with sem:
            prompt = (
                f"Esta prancha contém {len(pnos)} página(s)/slide(s) do arquivo '{filename}': "
                f"páginas {', '.join(map(str, pnos))} (identificadas na faixa escura no topo de cada quadro).\n"
                "Transcreva FIELMENTE em português do Brasil TODO o conteúdo visível de cada página: "
                "títulos, subtítulos, bullets, TODAS as linhas e colunas de tabelas escaneadas, fórmulas matemáticas, "
                "unidades, legendas de gráficos/esquemas e eventuais ANOTAÇÕES MANUSCRITAS de aula (sinalize-as como '[Nota manuscrita: ...]').\n"
                "Retorne APENAS um JSON válido no formato:\n"
                '{"pages": [{"page_number": 1, "text": "transcrição completa da página"}]}'
            )
            for attempt in range(2):
                try:
                    resp = await client.post(
                        f"{cfg.openrouter_base_url.rstrip('/')}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": cfg.openrouter_model,
                            "temperature": 0.1,
                            "max_tokens": 6000,
                            "response_format": {"type": "json_object"},
                            "messages": [
                                {
                                    "role": "user",
                                    "content": [
                                        {"type": "text", "text": prompt},
                                        {"type": "image_url", "image_url": {"url": data_uri}},
                                    ],
                                }
                            ],
                        },
                    )
                    resp.raise_for_status()
                    raw_content = resp.json()["choices"][0]["message"]["content"] or ""
                    parsed = parse_llm_json(raw_content)
                    for item in parsed.get("pages") or []:
                        if isinstance(item, dict) and "page_number" in item:
                            p_num = int(item["page_number"])
                            txt = _clean_text(str(item.get("text") or ""))
                            if p_num in pnos and txt:
                                results[p_num] = txt
                    return
                except Exception as exc:
                    if attempt == 1:
                        logger.warning(
                            "Vision contact-sheet OCR failed for %s pages %s: %s",
                            filename,
                            pnos,
                            exc,
                        )

    timeout = httpx.Timeout(95.0, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        await asyncio.gather(*(_process_sheet(pnos, uri, client) for pnos, uri in sheets))

    return results


def extract_pdf_pages(filename: str, data: bytes) -> tuple[list[PdfPageText], SourceFileReport]:
    """Extract text page-by-page using PyMuPDF with pypdf fallback (identifies image/low-text pages)."""
    pages: list[PdfPageText] = []
    low_text_pages: list[int] = []
    total_chars = 0

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            for idx, page in enumerate(doc, start=1):
                text = _clean_text(page.get_text("text"))
                has_images = bool(page.get_images(full=False))
                # Flag pages with < 65 chars, OR pages with a large image/scanned table and < 140 chars
                if len(text) < 65 or (has_images and len(text) < 140):
                    low_text_pages.append(idx)
                total_chars += len(text)
                pages.append(PdfPageText(filename=filename, page_number=idx, text=text))
        finally:
            doc.close()
    except Exception:
        reader = PdfReader(BytesIO(data))
        for idx, page in enumerate(reader.pages, start=1):
            text = _clean_text(page.extract_text() or "")
            if len(text) < 65:
                low_text_pages.append(idx)
            total_chars += len(text)
            pages.append(PdfPageText(filename=filename, page_number=idx, text=text))

    sample = "\n".join(p.text for p in pages[:5])
    role = "exam" if is_likely_exam_file(filename, sample) else "lecture"
    note = (
        f"{len(low_text_pages)} página(s) com pouco texto extraível (slides em imagem ou tabelas escaneadas)."
        if low_text_pages
        else "Texto extraído integralmente."
    )
    report = SourceFileReport(
        filename=filename,
        pages=len(pages),
        extracted_chars=total_chars,
        low_text_pages=low_text_pages,
        doc_role=role,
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
        doc_role="exam" if is_likely_exam_file(filename) else "lecture",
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
        doc_role="exam" if is_likely_exam_file(filename, full_text[:2000]) else "lecture",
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
        doc_role="exam" if is_likely_exam_file(filename, text[:2000]) else "lecture",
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
                                        "valores numéricos, anotações manuscritas e rótulos de figuras). "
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
            vision_transcribed_pages=1 if text else 0,
            doc_role="exam" if is_likely_exam_file(filename, text[:1500]) else "lecture",
            notes="Imagem transcrita via API Vision.",
        ),
    )


def chunk_pages(
    pages: list[PdfPageText],
    *,
    max_chars: int = 1400,
    overlap_chars: int = 180,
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
    all_figures: list[ExtractedFigure] = []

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
            figs = extract_figures_from_pdf(
                filename,
                data,
                is_exam=(report.doc_role == "exam"),
                page_texts={p.page_number: p.text for p in pages},
            )
            report.extracted_figures = len(figs)
            all_figures.extend(figs)
        all_pages.extend(pages)
        reports.append(report)

    chunks = chunk_pages(all_pages)
    return ExtractedPdfBundle(pages=all_pages, chunks=chunks, reports=reports, figures=all_figures)


async def extract_documents_bundle(
    files: list[tuple[str, bytes]],
    cfg: Settings | None = None,
    *,
    provider: str = "openrouter",
    on_progress: Callable[[str, int], None] | None = None,
) -> ExtractedPdfBundle:
    """
    Extract PDF, PPTX, DOCX, TXT/MD, and PNG/JPG/WEBP files into a unified bundle.
    When provider == 'openrouter' and an API key is configured, automatically runs
    2x2 Contact-Sheet Vision OCR on scanned/rasterized PDF pages and extracts JPEG figures!
    """
    active_cfg = cfg or settings
    use_vision_ocr = (provider == "openrouter") and bool(active_cfg.openrouter_api_key.strip())

    all_pages: list[PdfPageText] = []
    reports: list[SourceFileReport] = []
    all_figures: list[ExtractedFigure] = []

    total_files = max(1, len(files))
    for f_idx, (filename, data) in enumerate(files, start=1):
        ext = Path(filename).suffix.lower()
        if on_progress:
            pct = 5 + int(((f_idx - 1) / total_files) * 12)
            on_progress(f"Lendo arquivo {f_idx}/{total_files}: {filename}", pct)

        if ext in IMAGE_EXTENSIONS:
            pages, report = await extract_image_via_vision(
                filename,
                data,
                IMAGE_EXTENSIONS[ext],
                cfg=active_cfg,
            )
        elif ext == ".pptx":
            pages, report = await asyncio.to_thread(extract_pptx_slides, filename, data)
        elif ext == ".docx":
            pages, report = await asyncio.to_thread(extract_docx_pages, filename, data)
        elif ext in (".txt", ".md", ".csv"):
            pages, report = await asyncio.to_thread(extract_plain_text_pages, filename, data)
        else:
            pages, report = await asyncio.to_thread(extract_pdf_pages, filename, data)

            # Run 2x2 Contact-Sheet Vision OCR on image-based / low-text PDF pages when using OpenRouter!
            if use_vision_ocr and report.low_text_pages:
                if on_progress:
                    on_progress(
                        f"Lendo {len(report.low_text_pages)} slides/páginas em imagem via Vision: {filename}",
                        6 + int((f_idx / total_files) * 12),
                    )
                ocr_map = await _transcribe_pdf_low_text_pages_via_vision(
                    filename,
                    data,
                    report.low_text_pages,
                    active_cfg,
                )
                if ocr_map:
                    transcribed_count = 0
                    for p in pages:
                        ocr_txt = ocr_map.get(p.page_number)
                        if ocr_txt:
                            p.text = f"{p.text}\n{ocr_txt}".strip() if p.text else ocr_txt
                            transcribed_count += 1
                    report.vision_transcribed_pages = transcribed_count
                    report.extracted_chars = sum(len(p.text) for p in pages)
                    remaining_low = [p.page_number for p in pages if len(p.text) < 25]
                    report.low_text_pages = remaining_low
                    sample_after = "\n".join(p.text for p in pages[:5])
                    report.doc_role = "exam" if is_likely_exam_file(filename, sample_after) else "lecture"
                    report.notes = (
                        f"Leitura integral: texto nativo + {transcribed_count} página(s) em imagem transcrita(s) via Vision OCR."
                    )

            if use_vision_ocr:
                figs = await asyncio.to_thread(
                    extract_figures_from_pdf,
                    filename,
                    data,
                    is_exam=(report.doc_role == "exam"),
                    page_texts={p.page_number: p.text for p in pages},
                )
                report.extracted_figures = len(figs)
                all_figures.extend(figs)

        all_pages.extend(pages)
        reports.append(report)

    chunks = chunk_pages(all_pages)
    return ExtractedPdfBundle(pages=all_pages, chunks=chunks, reports=reports, figures=all_figures)
