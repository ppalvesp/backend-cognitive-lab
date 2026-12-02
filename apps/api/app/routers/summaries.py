import asyncio
from dataclasses import dataclass, field
import logging
from pathlib import Path
import unicodedata
import uuid

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel

from app.schemas.study_summary import (
    CoverageGapReport,
    SummaryJobStatus,
    SummaryJobStatusResponse,
    SummaryMetadata,
)
from app.services.pdf_extractor import extract_documents_bundle
from app.services.summary_generator import generate_study_summary
from app.services.summary_renderer import render_summary_pdf_two_pass

logger = logging.getLogger("bcl.summaries")

router = APIRouter(prefix="/summaries", tags=["summaries"])


@dataclass
class _SummaryJobState:
    job_id: str
    status: SummaryJobStatus = "queued"
    step: str = "Aguardando início"
    progress_pct: int = 0
    provider_used: str | None = None
    model_used: str | None = None
    error: str | None = None
    sections_count: int = 0
    questions_count: int = 0
    coverage_report: CoverageGapReport | None = None
    html_content: str | None = None
    pdf_bytes: bytes | None = None
    filename_slug: str = "resumo-prova"


_JOBS: dict[str, _SummaryJobState] = {}


def _slugify(value: str) -> str:
    norm = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    clean = "".join(c.lower() if c.isalnum() else "-" for c in norm)
    while "--" in clean:
        clean = clean.replace("--", "-")
    return clean.strip("-") or "resumo-prova"


async def _run_summary_job(
    job_id: str,
    files: list[tuple[str, bytes]],
    metadata: SummaryMetadata,
    themes_hint: str,
    questions_per_section: int,
    provider: str,
) -> None:
    job = _JOBS[job_id]
    job.status = "running"

    def _on_progress(step: str, pct: int) -> None:
        job.step = step
        job.progress_pct = pct

    try:
        _on_progress("Extraindo conteúdo e figuras dos arquivos enviados", 6)
        bundle = await extract_documents_bundle(
            files,
            provider=provider,
            on_progress=_on_progress,
        )
        if not bundle.chunks:
            raise ValueError("Nenhum texto legível foi extraído dos arquivos enviados.")

        doc, used_provider, used_model = await generate_study_summary(
            bundle=bundle,
            metadata=metadata,
            themes_hint=themes_hint,
            questions_per_section=questions_per_section,
            provider=provider,
            on_progress=_on_progress,
        )
        job.provider_used = used_provider
        job.model_used = used_model
        job.sections_count = len(doc.sections)
        job.questions_count = len(doc.questions)
        job.coverage_report = doc.coverage_report

        _on_progress("Formatando HTML e gerando PDF em 2 passadas", 92)
        final_html, final_pdf = await render_summary_pdf_two_pass(doc)
        job.html_content = final_html
        job.pdf_bytes = final_pdf
        job.status = "completed"
        job.step = "Concluído"
        job.progress_pct = 100
    except Exception as exc:
        logger.exception("Summary generation job %s failed", job_id)
        job.status = "failed"
        job.step = "Erro na geração"
        job.error = str(exc)


@router.post(
    "/generate",
    response_model=SummaryJobStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload study PDFs and start a RAG + Ollama summary & question bank job",
)
async def start_summary_generation(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    discipline: str = Form(...),
    exam_name: str = Form("N1"),
    themes_hint: str = Form(""),
    institution: str = Form("Faculdade de Medicina"),
    course_period: str = Form("RESUMO PARA PROVA"),
    author_name: str = Form("Pedro Paulo"),
    author_group: str = Form("Turma 34"),
    ordered_by: str = Form(""),
    questions_per_section: int = Form(3),
    provider: str = Form("openrouter"),
) -> SummaryJobStatusResponse:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Envie pelo menos um arquivo (PDF, PPTX, DOCX, PNG/JPG ou TXT).",
        )

    loaded_files: list[tuple[str, bytes]] = []
    for upload in files:
        raw = await upload.read()
        if not raw:
            continue
        loaded_files.append((upload.filename or "documento.pdf", raw))

    if not loaded_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Os arquivos enviados estão vazios.",
        )

    job_id = uuid.uuid4().hex[:12]
    meta = SummaryMetadata(
        institution=institution,
        course_period=course_period,
        discipline=discipline,
        exam_name=exam_name,
        author_name=author_name,
        author_group=author_group,
        ordered_by=ordered_by.strip() or None,
    )
    job = _SummaryJobState(
        job_id=job_id,
        filename_slug=_slugify(f"{discipline}-{exam_name}"),
    )
    _JOBS[job_id] = job

    background_tasks.add_task(
        _run_summary_job,
        job_id,
        loaded_files,
        meta,
        themes_hint,
        max(1, min(6, questions_per_section)),
        provider,
    )

    return SummaryJobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        step=job.step,
        progress_pct=job.progress_pct,
    )


@router.get(
    "/jobs/{job_id}",
    response_model=SummaryJobStatusResponse,
    summary="Check status and progress of a summary generation job",
)
async def get_summary_job_status(job_id: str) -> SummaryJobStatusResponse:
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job não encontrado.")

    return SummaryJobStatusResponse(
        job_id=job.job_id,
        status=job.status,
        step=job.step,
        progress_pct=job.progress_pct,
        provider_used=job.provider_used,
        model_used=job.model_used,
        error=job.error,
        sections_count=job.sections_count,
        questions_count=job.questions_count,
        coverage_report=job.coverage_report,
        pdf_ready=job.pdf_bytes is not None,
        html_ready=job.html_content is not None,
    )


@router.get("/jobs/{job_id}/html", summary="Download or view generated HTML")
async def get_summary_job_html(job_id: str) -> Response:
    job = _JOBS.get(job_id)
    if job is None or job.html_content is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="HTML ainda não disponível.")
    return Response(
        content=job.html_content,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'inline; filename="{job.filename_slug}.html"'
        },
    )


@router.get("/jobs/{job_id}/pdf", summary="Download generated 2-pass PDF")
async def get_summary_job_pdf(job_id: str) -> Response:
    job = _JOBS.get(job_id)
    if job is None or job.pdf_bytes is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PDF ainda não disponível.")
    return Response(
        content=job.pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{job.filename_slug}.pdf"'
        },
    )


class _SaveArtifactRequest(BaseModel):
    kind: str
    path: str


@router.post("/jobs/{job_id}/save", summary="Save generated PDF or HTML directly to a chosen local path (Desktop)")
async def save_summary_job_artifact(job_id: str, payload: _SaveArtifactRequest) -> dict[str, str]:
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job não encontrado.")
    target = Path(payload.path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if payload.kind == "pdf":
        if job.pdf_bytes is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PDF ainda não disponível.")
        target.write_bytes(job.pdf_bytes)
    elif payload.kind == "html":
        if job.html_content is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="HTML ainda não disponível.")
        target.write_text(job.html_content, encoding="utf-8")
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tipo inválido (use pdf ou html).")
    return {"saved_path": str(target)}
