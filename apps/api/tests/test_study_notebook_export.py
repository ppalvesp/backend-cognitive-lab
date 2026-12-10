from httpx import AsyncClient
import pymupdf
import pytest


@pytest.mark.asyncio
async def test_study_notebook_exports_markdown_and_pdf_with_real_learner_data(
    seeded_db: None,
    api_client: AsyncClient,
) -> None:
    reg = await api_client.post(
        "/api/v1/auth/register",
        json={
            "name": "Maria Backend",
            "email": "maria.notebook@example.com",
            "password": "Password123!",
            "experience_level": "zero",
        },
    )
    assert reg.status_code in (200, 201)
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Submit a Blind Summary on web-real-life
    eval_resp = await api_client.post(
        "/api/v1/study/evaluate-summary",
        headers=headers,
        json={
            "node_slug": "web-real-life",
            "summary_text": (
                "O Cliente no celular mostra a interface e envia o pedido. "
                "O Servidor Backend valida as regras na cozinha com seguranca, "
                "e o Banco de Dados salva o saldo permanentemente em disco."
            ),
            "confidence_level": "high",
        },
    )
    assert eval_resp.status_code == 200

    # 2. Record a manual doubt with personal note
    doubt_resp = await api_client.post(
        "/api/v1/doubts",
        headers=headers,
        json={
            "node_slug": "web-real-life",
            "unit_type": "worked_example",
            "concept_label": "Diferença entre RAM do servidor e Banco de Dados",
            "detail": "Fiquei em dúvida sobre quando o dado vai para o disco.",
            "personal_note": "Perguntar exemplo prático de falha de energia.",
        },
    )
    assert doubt_resp.status_code in (200, 201)

    # 3. Export Markdown Notebook
    md_resp = await api_client.get(
        "/api/v1/study/notebook/export?format=markdown",
        headers=headers,
    )
    assert md_resp.status_code == 200
    assert "text/markdown" in md_resp.headers["content-type"]
    assert "caderno-estudos-bcl" in md_resp.headers["content-disposition"]
    md_text = md_resp.text
    assert "Maria Backend" in md_text
    assert "Fundamentos do Zero" in md_text
    assert "Meu Resumo Cego" in md_text
    assert "valida as regras na cozinha" in md_text
    assert "Diferença entre RAM do servidor e Banco de Dados" in md_text
    assert "Perguntar exemplo prático de falha de energia." in md_text

    # 4. Export PDF Notebook (2-pass Playwright renderer or PyMuPDF fallback)
    pdf_resp = await api_client.get(
        "/api/v1/study/notebook/export?format=pdf",
        headers=headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")

    pdf_doc = pymupdf.open(stream=pdf_resp.content, filetype="pdf")
    try:
        assert len(pdf_doc) >= 1
        extracted_pdf_text = "\n".join(page.get_text("text") for page in pdf_doc)
    finally:
        pdf_doc.close()

    assert "Maria Backend" in extracted_pdf_text
    assert "Fundamentos do Zero" in extracted_pdf_text
    assert "valida as regras na cozinha" in extracted_pdf_text
    assert "Diferença entre RAM do servidor e Banco de Dados" in extracted_pdf_text
