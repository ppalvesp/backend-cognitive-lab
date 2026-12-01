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
