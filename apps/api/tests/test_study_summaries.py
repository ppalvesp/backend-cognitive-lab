from io import BytesIO
from unittest.mock import AsyncMock, patch

from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from pptx import Presentation
import pymupdf
import pytest

from app.main import app
from app.schemas.study_summary import (
    PriorityItem,
    QuestionAlternative,
    QuestionItem,
    SlideDivergence,
    SourceFileReport,
    StudySummaryDocument,
    SummaryMetadata,
    SummarySection,
    SummaryTable,
)
from app.services.pdf_extractor import extract_pdf_bundle
from app.services.summary_renderer import render_summary_pdf_two_pass


def _make_sample_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Padroes de Heranca\nAutossomico dominante afeta homens e mulheres.")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Sistema ABO e Antigeno H\nFenotipo Bombay possui genotipo hh.")
    data = doc.tobytes()
    doc.close()
    return data


def test_extract_pdf_bundle_reads_pages_and_chunks() -> None:
    pdf_bytes = _make_sample_pdf_bytes()
    bundle = extract_pdf_bundle([("aula_genetica.pdf", pdf_bytes)])

    assert len(bundle.reports) == 1
    assert bundle.reports[0].pages == 2
    assert bundle.reports[0].extracted_chars > 40
    assert len(bundle.chunks) == 2
    assert "Autossomico dominante" in bundle.chunks[0].text


def test_extract_pptx_docx_and_txt_bundle() -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Bioeletrecidade Celular"
    slide.placeholders[1].text = "Potencial de repouso e bomba Na+/K+."
    pptx_buf = BytesIO()
    prs.save(pptx_buf)

    docx = DocxDocument()
    docx.add_paragraph("Eletrocardiograma: onda P representa despolarizacao atrial.")
    docx_buf = BytesIO()
    docx.save(docx_buf)

    bundle = extract_pdf_bundle([
        ("aula.pptx", pptx_buf.getvalue()),
        ("roteiro.docx", docx_buf.getvalue()),
        ("notas.txt", b"Hemodinamica: lei de Poiseuille."),
    ])

    assert len(bundle.reports) == 3
    joined = " ".join(c.text for c in bundle.chunks)
    assert "Bioeletrecidade Celular" in joined
    assert "despolarizacao atrial" in joined
    assert "Poiseuille" in joined


@pytest.mark.asyncio
async def test_render_summary_pdf_two_pass_resolves_page_numbers() -> None:
    doc = StudySummaryDocument(
        metadata=SummaryMetadata(
            institution="NECA",
            course_period="RESUMO PARA PROVA",
            discipline="Genética",
            exam_name="N2",
            description="Guia de revisão de padrões de herança.",
            date_str="30/11/2026",
        ),
        sections=[
            SummarySection(
                id="sec-1",
                number=1,
                title="Padrões de herança",
                source_note="Base: aula Padrões de herança (54 slides).",
                paragraphs=["Herança autossômica dominante aparece em gerações sucessivas."],
                bullets=["Complemento — dominância: descreve o fenótipo do heterozigoto."],
                tables=[
                    SummaryTable(
                        title="Comparação rápida",
                        headers=["Padrão", "Pista"],
                        rows=[["AD", "Transmissão pai-filho possível"]],
                    )
                ],
                warnings=["Confirmar legenda do heredograma antes de concluir."],
                what_usually_falls="Distinguir AD de AR e prever transmissão ligada ao X.",
            )
        ],
        divergences=[
            SlideDivergence(
                source_ref="Slide 4",
                caveat="Associa dominante a selvagem.",
                how_to_study="Separar dominância de normalidade.",
            )
        ],
        priorities=[
            PriorityItem(
                priority=1,
                theme="Padrões AD/AR",
                presence="Bloco dedicado",
                justification="Base para interpretar heredogramas.",
            )
        ],
        questions=[
            QuestionItem(
                id="q01",
                number=1,
                title="História familiar em gerações sucessivas",
                priority=1,
                area="Herança",
                area_color="area-blue",
                where_it_fell="Padrões de herança, slides 12-21",
                stars=5,
                badge="solved",
                review_section_id="sec-1",
                review_section_title="1. Padrões de herança",
                statement="Em um heredograma há transmissão de pai para filho em várias gerações. Qual padrão?",
                alternatives=[
                    QuestionAlternative(
                        letter="A",
                        text="Ligado ao X dominante.",
                        is_correct=False,
                        explanation="Errada. Pai não transmite X aos filhos homens.",
                    ),
                    QuestionAlternative(
                        letter="B",
                        text="Autossômico dominante.",
                        is_correct=True,
                        explanation="Correta. Compatível com ambos os sexos e transmissão pai-filho.",
                    ),
                ],
                correct_letter="B",
            )
        ],
        professor_checklist=["Confirmar limites do X frágil."],
        sources_report=[SourceFileReport(filename="aula.pdf", pages=54, extracted_chars=5000)],
        left_out_notes="Nenhuma aula descartada.",
    )

    final_html, final_pdf = await render_summary_pdf_two_pass(doc)

    assert final_pdf.startswith(b"%PDF-")
    assert "· p. 00" not in final_html
    assert '<span class="toc-page">00</span>' not in final_html

    rendered_pdf = pymupdf.open(stream=final_pdf, filetype="pdf")
    try:
        assert len(rendered_pdf) >= 3
        toc_text = rendered_pdf[1].get_text("text")
        assert "1. Padrões de herança" in toc_text
    finally:
        rendered_pdf.close()


def test_summaries_endpoints_end_to_end() -> None:
    pdf_bytes = _make_sample_pdf_bytes()

    async def fake_llm_json(*, system_prompt: str, user_prompt: str, **_kwargs):
        if "sections_plan" in user_prompt:
            return (
                {
                    "description": "Resumo de genética.",
                    "sections_plan": [
                        {
                            "id": "sec-1",
                            "title": "Padrões de herança",
                            "area": "Herança",
                            "source_note": "aula_genetica.pdf",
                            "query": "heranca autossomico dominante",
                            "priority": 1,
                        }
                    ],
                    "priorities": [
                        {
                            "priority": 1,
                            "theme": "Padrões de herança",
                            "presence": "Slide 1",
                            "justification": "Tema central.",
                        }
                    ],
                    "divergences": [],
                    "professor_checklist": ["Confirmar nomenclatura."],
                },
                "ollama",
                "qwen3:8b",
            )
        if "what_usually_falls" in user_prompt:
            return (
                {
                    "paragraphs": ["Herança autossômica dominante afeta homens e mulheres."],
                    "bullets": ["Complemento — Bombay: genótipo hh impede antígeno H."],
                    "tables": [],
                    "warnings": [],
                    "what_usually_falls": "Diferenciar AD de AR.",
                },
                "ollama",
                "qwen3:8b",
            )
        return (
            {
                "questions": [
                    {
                        "title": "Transmissão em gerações sucessivas",
                        "where_it_fell": "Slide 1",
                        "stars": 5,
                        "statement": "Condição afeta ambos os sexos e ocorre em todas as gerações.",
                        "correct_letter": "A",
                        "alternatives": [
                            {"letter": "A", "text": "Autossômico dominante.", "is_correct": True, "explanation": "Correta. Padrão clássico."},
                            {"letter": "B", "text": "Ligado ao Y.", "is_correct": False, "explanation": "Errada. Afeta mulheres."},
                        ],
                    }
                ]
            },
            "ollama",
            "qwen3:8b",
        )

    with (
        patch("app.services.summary_generator._call_llm_json", side_effect=fake_llm_json),
        patch(
            "app.services.summary_rag.compute_embedding",
            new=AsyncMock(return_value=([0.1] * 1024, "bge-m3")),
        ),
        patch("app.services.summary_rag._is_ollama_online", new=AsyncMock(return_value=False)),
    ):
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/summaries/generate",
                files=[("files", ("aula_genetica.pdf", pdf_bytes, "application/pdf"))],
                data={"discipline": "Genética", "exam_name": "N2", "questions_per_section": "1"},
            )
            assert resp.status_code == 202
            job_id = resp.json()["job_id"]

            status_resp = client.get(f"/api/v1/summaries/jobs/{job_id}")
            assert status_resp.status_code == 200
            body = status_resp.json()
            assert body["status"] == "completed"
            assert body["sections_count"] == 1
            assert body["questions_count"] == 1
            assert body["pdf_ready"] is True
            assert body["html_ready"] is True

            pdf_resp = client.get(f"/api/v1/summaries/jobs/{job_id}/pdf")
            assert pdf_resp.status_code == 200
            assert pdf_resp.content.startswith(b"%PDF-")

            html_resp = client.get(f"/api/v1/summaries/jobs/{job_id}/html")
            assert html_resp.status_code == 200
            assert "Padrões de herança" in html_resp.text


def _make_raster_slide_and_exam_pdfs() -> tuple[bytes, bytes]:
    from PIL import Image, ImageDraw

    # 1. Rasterized image-only slide PDF (0 native chars on slide 2, like NotebookLM exports)
    im = Image.new("RGB", (640, 360), (245, 248, 252))
    draw = ImageDraw.Draw(im)
    draw.rectangle([20, 20, 620, 100], fill=(18, 52, 87))
    draw.ellipse([80, 140, 260, 320], fill=(220, 60, 60), outline=(20, 20, 20), width=4)
    draw.line([300, 300, 580, 150], fill=(20, 120, 80), width=6)
    img_buf = BytesIO()
    im.save(img_buf, format="JPEG", quality=85)
    img_bytes = img_buf.getvalue()

    slide_doc = pymupdf.open()
    sp1 = slide_doc.new_page(width=640, height=360)
    sp1.insert_text((40, 60), "Capa Bioeletricidade")
    sp2 = slide_doc.new_page(width=640, height=360)
    sp2.insert_image(pymupdf.Rect(0, 0, 640, 360), stream=img_bytes)
    slide_pdf = slide_doc.tobytes()
    slide_doc.close()

    # 2. Past exam PDF with embedded ECG figure + official GABARITO on page 2
    exam_doc = pymupdf.open()
    ep1 = exam_doc.new_page(width=595, height=842)
    ep1.insert_text(
        (50, 70),
        "SIMULADO DE BIOFISICA\n1. Observe o ECG abaixo e indique o eixo:\nA) 0 graus\nB) +60 graus\nC) -30 graus\nD) +90 graus",
    )
    ep1.insert_image(pymupdf.Rect(60, 160, 420, 340), stream=img_bytes)
    ep2 = exam_doc.new_page(width=595, height=842)
    ep2.insert_text((50, 70), "GABARITO\n1) B")
    exam_pdf = exam_doc.tobytes()
    exam_doc.close()
    return slide_pdf, exam_pdf


def test_mcp_gold_playbook_and_exemplar_rag() -> None:
    from app.mcp_server import tool_get_summary_gold_playbook

    res = tool_get_summary_gold_playbook(
        topic_query="eletrocardiograma potencial de ação canais",
        stage="section",
        top_k=2,
    )
    assert "anti_spoiler_rule" in res["playbook_rules"]
    assert len(res["matched_exemplars"]) >= 1
    assert res["matched_exemplars"][0]["stage"] == "section"


@pytest.mark.asyncio
async def test_contact_sheet_ocr_and_openrouter_gold_pipeline() -> None:
    from app.core.config import Settings
    from app.schemas.study_summary import DiscursivePoint, RomanStatement, SummarySubsection
    from app.services.pdf_extractor import extract_documents_bundle
    from app.services.summary_generator import generate_study_summary

    slide_pdf, exam_pdf = _make_raster_slide_and_exam_pdfs()
    cfg = Settings(openrouter_api_key="sk-or-test-key", prefer_local_ollama=False)

    async def fake_vision_ocr(filename, data, page_numbers, _cfg):
        return {
            pno: "Equação de Nernst: E = -61 log(Ci/Ce). Potencial de repouso -90 mV e canais de sódio."
            for pno in page_numbers
        }

    with patch(
        "app.services.pdf_extractor._transcribe_pdf_low_text_pages_via_vision",
        side_effect=fake_vision_ocr,
    ):
        bundle = await extract_documents_bundle(
            [
                ("2Bioeletricidade.pdf", slide_pdf),
                ("SIMULADO BIOFISICA 2024.pdf", exam_pdf),
            ],
            cfg=cfg,
            provider="openrouter",
        )

    slide_rep = next(r for r in bundle.reports if r.filename == "2Bioeletricidade.pdf")
    exam_rep = next(r for r in bundle.reports if r.filename == "SIMULADO BIOFISICA 2024.pdf")
    assert slide_rep.vision_transcribed_pages >= 1
    assert slide_rep.doc_role == "lecture"
    assert exam_rep.doc_role == "exam"
    assert any(f.kind == "exam" for f in bundle.figures)

    exam_fig_id = next(f.figure_id for f in bundle.figures if f.kind == "exam")

    async def fake_openrouter_llm(*, system_prompt: str, user_prompt: str, **_kwargs):
        if "sections_plan" in user_prompt:
            return (
                {
                    "description": "Guia padrão Carbon Medium.",
                    "sections_plan": [
                        {
                            "id": "sec-1",
                            "title": "Bioeletricidade e ECG",
                            "area": "Eletrofisiologia",
                            "primary_files": ["2Bioeletricidade.pdf"],
                            "is_supplement": False,
                            "source_note": "2Bioeletricidade.pdf",
                            "query": "Nernst repouso sódio ECG",
                            "priority": 1,
                        }
                    ],
                    "priorities": [
                        {
                            "priority": 1,
                            "theme": "Bioeletricidade e ECG",
                            "presence": "★★★★★",
                            "justification": "Tema campeão de prova.",
                        }
                    ],
                    "divergences": [],
                    "professor_checklist": ["Confirmar escopo da prova."],
                },
                "openrouter",
                "google/gemini-2.5-flash",
            )
        if "subsections" in user_prompt:
            return (
                {
                    "paragraphs": ["O potencial de repouso vale -90 mV."],
                    "subsections": [
                        {
                            "title": "1.1 Equação de Nernst",
                            "paragraphs": ["Calcula o equilíbrio eletroquímico isolado."],
                            "bullets": ["EK = -94 mV e ENa = +61 mV."],
                        }
                    ],
                    "tables": [
                        {
                            "title": "Íons principais",
                            "headers": ["Íon", "LEC", "LIC"],
                            "rows": [["Na+", "142 mEq/L", "10 mEq/L"]],
                        }
                    ],
                    "bullets": ["Complemento — Lidocaína: bloqueia canais rápidos de Na+."],
                    "figure_captions": [],
                    "warnings": [],
                    "what_usually_falls": "Equilíbrio eletroquímico e eixo do QRS.",
                },
                "openrouter",
                "google/gemini-2.5-flash",
            )
        if "orig_number" in user_prompt:
            return (
                {
                    "questions": [
                        {
                            "orig_number": "1",
                            "title": "Determinação do eixo elétrico em traçado",
                            "where_it_fell": "SIMULADO BIOFISICA 2024 (Q1)",
                            "stars": 5,
                            "has_official_key": True,
                            "review_section_id": "sec-1",
                            "statement": "Observe o ECG abaixo e indique o eixo:",
                            "figure_id": exam_fig_id,
                            "figure_caption": "Traçado referente à questão 1.",
                            "is_discursive": False,
                            "statements": [
                                {"numeral": "I", "text": "aVL é isoelétrico.", "is_true": True, "explanation": "Perpendicular a D2 (+60°)."}
                            ],
                            "alternatives": [
                                {"letter": "A", "text": "0 graus", "is_correct": False, "explanation": "Exigiria aVF isoelétrico."},
                                {"letter": "B", "text": "+60 graus", "is_correct": True, "explanation": "D2 positivo máximo com aVL nulo."},
                            ],
                            "correct_letter": "B",
                            "caveat": "Conferir calibração de 25 mm/s.",
                        },
                        # Intentional duplicate to verify automatic deduplication!
                        {
                            "orig_number": "22",
                            "title": "Determinação do eixo elétrico em traçado",
                            "where_it_fell": "SIMULADO BIOFISICA 2024 (Q22)",
                            "stars": 4,
                            "has_official_key": True,
                            "review_section_id": "sec-1",
                            "statement": "Observe o ECG abaixo e indique o eixo:",
                            "is_discursive": False,
                            "alternatives": [
                                {"letter": "A", "text": "0 graus", "is_correct": False, "explanation": "Errada."},
                                {"letter": "B", "text": "+60 graus", "is_correct": True, "explanation": "Correta."},
                            ],
                            "correct_letter": "B",
                        },
                    ]
                },
                "openrouter",
                "google/gemini-2.5-flash",
            )
        return (
            {
                "gap_fills": [
                    {
                        "section_id": "sec-1",
                        "complement_bullet": "Complemento — Bomba Na+/K+: ejeta 3 Na+ e internaliza 2 K+.",
                    }
                ],
                "rewritten_titles": [],
                "extra_divergences": [],
            },
            "openrouter",
            "google/gemini-2.5-flash",
        )

    with (
        patch("app.services.summary_generator._call_llm_json", side_effect=fake_openrouter_llm),
        patch(
            "app.services.summary_generator._call_openrouter_agentic_auditor",
            new=AsyncMock(
                return_value={
                    "gap_fills": [
                        {
                            "section_id": "sec-1",
                            "complement_bullet": "Complemento — Bomba Na+/K+: ejeta 3 Na+ e internaliza 2 K+.",
                        }
                    ],
                    "rewritten_titles": [],
                    "extra_divergences": [],
                }
            ),
        ),
    ):
        doc, used_prov, _ = await generate_study_summary(
            bundle=bundle,
            metadata=SummaryMetadata(discipline="Biofísica", exam_name="N1"),
            provider="openrouter",
            cfg=cfg,
        )

    assert used_prov == "openrouter"
    assert len(doc.sections) == 1
    assert isinstance(doc.sections[0].subsections[0], SummarySubsection)
    # Duplicate question Q1 == Q22 was merged into 1 card with both sources!
    assert len(doc.questions) == 1
    assert "Q1" in doc.questions[0].where_it_fell and "Q22" in doc.questions[0].where_it_fell
    assert doc.questions[0].figure_data_uri is not None
    assert isinstance(doc.questions[0].statements[0], RomanStatement)
    # Question caveat was promoted into the master divergences ('Atenção') table!
    assert any("25 mm/s" in d.caveat for d in doc.divergences)

    # Also append a discursive question and verify 2-pass PDF renders figures, V/F, and discursive rubric cleanly!
    doc.questions.append(
        QuestionItem(
            id="q02",
            number=2,
            title="Dedução laboratorial da Lei de Beer",
            priority=2,
            area="Biofísica Analítica",
            area_color="area-teal",
            where_it_fell="Prova 2010-2 (Q21)",
            stars=4,
            badge="solved",
            review_section_id="sec-1",
            review_section_title="1. Bioeletricidade e ECG",
            statement="Explique a relação de (At/Ap) x 200 com A = abc.",
            is_discursive=True,
            discursive_items=[
                DiscursivePoint(label="1. Constantes", explanation="Mesmo caminho óptico b e absortividade a."),
            ],
            correct_letter="cp = 200 mg/dL",
        )
    )
    final_html, final_pdf = await render_summary_pdf_two_pass(doc)
    assert final_pdf.startswith(b"%PDF-")
    assert "· p. 00" not in final_html
    assert '<span class="toc-page">00</span>' not in final_html
    assert "Verdadeira." in final_html
    assert "Gabarito comentado:" in final_html
