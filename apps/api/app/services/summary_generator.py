from collections import Counter
from datetime import datetime
import json
import logging
import re
from typing import Any, Callable

import httpx

from app.core.config import Settings, settings
from app.schemas.study_summary import (
    AreaColor,
    CoverageGapReport,
    PriorityItem,
    QuestionAlternative,
    QuestionItem,
    SlideDivergence,
    StudySummaryDocument,
    SummaryMetadata,
    SummarySection,
    SummaryTable,
)
from app.services.ollama_client import (
    ollama_chat_stream,
    parse_llm_json,
    resolve_ollama_chat_model,
    safe_int,
)
from app.services.pdf_extractor import ExtractedPdfBundle, TextChunk
from app.services.rag_retriever import _normalize_text
from app.services.summary_rag import SummaryVectorIndex

logger = logging.getLogger("bcl.summary_generator")

AREA_COLORS: tuple[AreaColor, ...] = (
    "area-blue",
    "area-teal",
    "area-orange",
    "area-purple",
    "area-red",
)

ProgressCallback = Callable[[str, int], None]


def _strip_think_and_fences(raw: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_json_object(raw: str) -> dict[str, Any]:
    cleaned = _strip_think_and_fences(raw)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON object.")


async def _call_llm_json(
    *,
    system_prompt: str,
    user_prompt: str,
    provider: str = "openrouter",
    cfg: Settings | None = None,
    max_retries: int = 2,
    max_tokens: int = 8192,
) -> tuple[dict[str, Any], str, str]:
    """Call OpenRouter (default fast API) or Ollama expecting a strict JSON object response."""
    active_cfg = cfg or settings
    last_error: Exception | None = None

    if provider == "openrouter" and not active_cfg.openrouter_api_key.strip():
        raise RuntimeError(
            "Chave da API OpenRouter não configurada. Adicione sua API Key nas Configurações do app."
        )

    resolved_ollama_model: str | None = None
    if provider != "openrouter":
        try:
            resolved_ollama_model = await resolve_ollama_chat_model(
                active_cfg.ollama_base_url,
                active_cfg.ollama_summary_model,
            )
        except Exception as exc:
            last_error = exc

    for attempt in range(max_retries + 1):
        try:
            if provider == "openrouter":
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(90.0, connect=10.0)
                ) as client:
                    resp = await client.post(
                        f"{active_cfg.openrouter_base_url.rstrip('/')}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {active_cfg.openrouter_api_key.strip()}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": active_cfg.openrouter_model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            "temperature": 0.2,
                            "max_tokens": max_tokens,
                            "response_format": {"type": "json_object"},
                        },
                    )
                    resp.raise_for_status()
                    content = resp.json()["choices"][0]["message"]["content"]
                    return (
                        parse_llm_json(content),
                        "openrouter",
                        active_cfg.openrouter_model,
                    )

            target_model = resolved_ollama_model or active_cfg.ollama_summary_model
            content = await ollama_chat_stream(
                base_url=active_cfg.ollama_base_url,
                model=target_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                num_ctx=8192,
                num_predict=2500,
                response_format="json",
                read_timeout_seconds=120.0,
            )
            return (
                parse_llm_json(content),
                "ollama",
                target_model,
            )
        except Exception as exc:
            last_error = exc
            logger.warning("LLM JSON attempt %d failed (%s): %s", attempt + 1, type(exc).__name__, exc)

    err_detail = f"{type(last_error).__name__}: {last_error}" if last_error else "erro desconhecido"
    raise RuntimeError(f"Falha ao obter JSON válido do modelo ({provider}): {err_detail}")


def _build_outline_sample(bundle: ExtractedPdfBundle, max_chars: int = 9000) -> str:
    """Create a balanced overview across ALL uploaded files so later PDFs are never truncated out."""
    num_files = max(1, len(bundle.reports))
    per_file_budget = max(450, max_chars // num_files)
    parts: list[str] = []

    for report in bundle.reports:
        file_pages = [p for p in bundle.pages if p.filename == report.filename and p.text]
        header = f"=== ARQUIVO: {report.filename} ({report.pages} páginas) ===\n"
        body_budget = max(250, per_file_budget - len(header))
        if not file_pages:
            parts.append(header + "[Sem texto extraível]")
            continue

        sample_indices = sorted({0, len(file_pages) // 2, len(file_pages) - 1})
        snippet_limit = max(100, body_budget // len(sample_indices))
        snippets = [
            f"[p.{file_pages[i].page_number}] {file_pages[i].text[:snippet_limit]}"
            for i in sample_indices
        ]
        parts.append((header + "\n".join(snippets))[:per_file_budget])

    return "\n\n".join(parts)


def _is_exam_filename(filename: str) -> bool:
    low = _normalize_text(filename)
    return any(
        kw in low
        for kw in ("prova", "n1", "n2", "n3", "simulado", "quest", "gabarito", "exame")
    )


def _format_chunks_context(chunks: list[TextChunk]) -> str:
    return "\n\n".join(
        f"[{c.filename} · p.{c.page_number}]\n{c.text}" for c in chunks
    )


def _extract_candidate_terms(bundle: ExtractedPdfBundle, limit: int = 35) -> list[str]:
    """Extract frequent domain terms/acronyms from the source PDFs for coverage audit."""
    stopwords = {
        "para", "como", "mais", "pode", "podem", "entre", "sobre", "quando",
        "cada", "essa", "esse", "esta", "este", "pelo", "pela", "pelos",
        "slide", "aula", "slides", "figura", "exemplo", "exemplos",
    }
    counter: Counter[str] = Counter()
    for page in bundle.pages:
        for tok in re.findall(r"\b[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\-]{4,}\b", page.text):
            low = tok.lower()
            if low not in stopwords:
                counter[low] += 1
    return [term for term, _ in counter.most_common(limit)]


def _compute_coverage_report(
    bundle: ExtractedPdfBundle,
    sections: list[SummarySection],
) -> CoverageGapReport:
    terms = _extract_candidate_terms(bundle)
    if not terms:
        return CoverageGapReport()

    summary_blob = _normalize_text(
        " ".join(
            " ".join(
                [s.title, s.what_usually_falls, *s.paragraphs, *s.bullets, *s.warnings]
                + [" ".join(t.headers + [cell for row in t.rows for cell in row]) for t in s.tables]
            )
            for s in sections
        )
    )
    covered = 0
    missing: list[str] = []
    for term in terms:
        if _normalize_text(term) in summary_blob:
            covered += 1
        else:
            missing.append(term)

    ratio = round(covered / len(terms), 2) if terms else 1.0
    return CoverageGapReport(
        total_terms_checked=len(terms),
        covered_terms=covered,
        missing_terms=missing[:12],
        coverage_ratio=ratio,
    )


async def generate_study_summary(
    *,
    bundle: ExtractedPdfBundle,
    metadata: SummaryMetadata,
    themes_hint: str = "",
    questions_per_section: int = 3,
    provider: str = "openrouter",
    cfg: Settings | None = None,
    on_progress: ProgressCallback | None = None,
) -> tuple[StudySummaryDocument, str, str]:
    """Run the multi-step RAG + Ollama pipeline to build a StudySummaryDocument."""
    active_cfg = cfg or settings

    def notify(step: str, pct: int) -> None:
        if on_progress:
            on_progress(step, pct)

    notify("Indexando trechos dos PDFs (RAG)", 15)
    index = await SummaryVectorIndex.build(bundle.chunks, active_cfg)

    is_rich_api = provider == "openrouter"
    notify("Planejando blocos temáticos e prioridades", 28)
    outline_sample = _build_outline_sample(
        bundle,
        max_chars=24000 if is_rich_api else 9000,
    )
    outline_sys = (
        "Você é um assistente especialista em educação médica (pt-BR). "
        "Sua tarefa é estruturar um resumo completo para prova a partir de slides, capítulos e provas antigas. "
        "Retorne APENAS JSON válido, sem texto fora do JSON."
    )
    section_count_rule = (
        "Gere 1 seção detalhada por capítulo/aula principal (entre 4 e 12 itens em sections_plan), "
        "cobrindo TODOS os capítulos/arquivos enviados na ordem lógica."
        if is_rich_api
        else "Gere entre 2 e 6 itens em sections_plan cobrindo TODOS os capítulos/arquivos enviados de forma equilibrada (não concentre tudo em apenas parte dos arquivos)."
    )
    outline_user = f"""
Disciplina: {metadata.discipline}
Prova: {metadata.exam_name}
Temas informados pelo aluno: {themes_hint or "Extrair dos arquivos"}

Amostra dos arquivos:
{outline_sample}

Retorne um JSON com exatamente estas chaves:
{{
  "description": "Frase descrevendo o escopo completo das aulas e fontes.",
  "sections_plan": [
    {{
      "id": "sec-1",
      "title": "Nome claro do capítulo ou bloco temático",
      "area": "Nome curto da área para agrupar questões",
      "source_note": "Ex.: Base: Capítulo 38 (37 páginas)",
      "query": "termos-chave detalhados para buscar no RAG",
      "priority": 1
    }}
  ],
  "priorities": [
    {{
      "priority": 1,
      "theme": "Tema central",
      "presence": "Onde e quantas vezes aparece nas fontes/provas",
      "justification": "Por que merece prioridade"
    }}
  ],
  "divergences": [
    {{
      "source_ref": "Arquivo / questão / trecho",
      "caveat": "Divergência entre prova/gabarito e livro, erro de slide ou dado sem fonte",
      "how_to_study": "Como o aluno deve confirmar ou o que marcar na prova"
    }}
  ],
  "professor_checklist": ["Ponto objetivo para confirmar com o professor"]
}}
{section_count_rule}
"""
    outline_json, used_provider, used_model = await _call_llm_json(
        system_prompt=outline_sys,
        user_prompt=outline_user,
        provider=provider,
        cfg=active_cfg,
    )

    if not metadata.description:
        metadata.description = str(
            outline_json.get("description")
            or f"Guia de revisão para {metadata.discipline} ({metadata.exam_name})."
        )
    if not metadata.date_str:
        metadata.date_str = datetime.now().strftime("%d/%m/%Y")

    raw_plan = [p for p in (outline_json.get("sections_plan") or []) if isinstance(p, dict)]
    if not raw_plan:
        raw_plan = [
            {
                "id": "sec-1",
                "title": metadata.discipline,
                "area": metadata.discipline,
                "source_note": "Material enviado pelo aluno",
                "query": f"{metadata.discipline} {themes_hint}".strip(),
                "priority": 1,
            }
        ]

    sections: list[SummarySection] = []
    questions: list[QuestionItem] = []
    total_blocks = len(raw_plan)
    question_counter = 1

    for idx, plan in enumerate(raw_plan, start=1):
        sec_id = str(plan.get("id") or f"sec-{idx}")
        sec_title = str(plan.get("title") or f"Bloco {idx}")
        sec_area = str(plan.get("area") or sec_title)[:45]
        sec_query = str(plan.get("query") or sec_title)
        sec_priority = safe_int(plan.get("priority"), 1, 1, 3)
        area_color = AREA_COLORS[(idx - 1) % len(AREA_COLORS)]

        pct_base = 35 + int(((idx - 1) / max(1, total_blocks)) * 45)
        notify(f"Gerando resumo do bloco {idx}/{total_blocks}: {sec_title}", pct_base)

        rag_chunks = await index.retrieve(
            sec_query,
            top_k=20 if is_rich_api else 7,
            cfg=active_cfg,
        )
        rag_context = _format_chunks_context(rag_chunks)

        if is_rich_api:
            sec_sys = (
                "Você escreve guias de estudo aprofundados de Medicina em português do Brasil seguindo "
                "rigorosamente as fontes fornecidas. O resumo deve bastar para o aluno APRENDER TODO o conteúdo "
                "cobrável do capítulo/aula, não apenas tópicos superficiais. Inclua definições, números exatos, "
                "faixas, fórmulas, mecanismos passo a passo, classificações, tabelas comparativas ricas e "
                "bullets 'Complemento — tema'. Não invente dados ausentes nas fontes. Retorne APENAS JSON válido."
            )
            sec_user = f"""
Escreva a seção {idx} do resumo com MÁXIMO detalhamento didático: "{sec_title}".
Fontes recuperadas:
{rag_context}

Retorne um JSON com:
{{
  "paragraphs": [
    "3 a 6 parágrafos densos e bem estruturados explicando conceitos, mecanismos fisiopatológicos/celulares, valores de referência, pressões/doses e fórmulas das fontes (cite páginas quando útil)."
  ],
  "bullets": [
    "6 a 12 bullets detalhados cobrindo subtópicos, exceções, mnemônicos e itens 'Complemento — tema: explicação completa'."
  ],
  "tables": [
    {{
      "title": "Tabela comparativa / resumo numérico",
      "headers": ["Parâmetro / Conceito", "Valores / Características", "Mecanismo / Relevância Clínica"],
      "rows": [["Exemplo", "Valor", "Detalhe"]]
    }}
  ],
  "warnings": ["Ressalva importante caso haja dúvida, divergência ou limitação nas fontes (ou lista vazia)"],
  "what_usually_falls": "Lista detalhada do que costuma cair em prova neste tema e armadilhas clássicas."
}}
"""
        else:
            sec_sys = (
                "Você escreve resumos didáticos de Medicina em português do Brasil seguindo rigorosamente "
                "as fontes fornecidas. Não invente números, sinais ou condutas. "
                "Retorne APENAS JSON válido."
            )
            sec_user = f"""
Escreva a seção {idx} do resumo: "{sec_title}".
Fontes recuperadas via RAG:
{rag_context}

Retorne um JSON com:
{{
  "paragraphs": ["Explicação clara e completa com definições, mecanismos e números das fontes."],
  "bullets": ["Complemento — tema: detalhe cobrável importante das fontes."],
  "tables": [
    {{
      "title": "Tabela comparativa (se aplicável)",
      "headers": ["Coluna 1", "Coluna 2"],
      "rows": [["Valor 1", "Valor 2"]]
    }}
  ],
  "warnings": ["Ressalva importante caso haja dúvida ou limitação nas fontes (ou lista vazia)"],
  "what_usually_falls": "Resumo objetivo do que costuma cair em prova neste tema."
}}
"""
        sec_json, _, _ = await _call_llm_json(
            system_prompt=sec_sys,
            user_prompt=sec_user,
            provider=provider,
            cfg=active_cfg,
        )

        tables: list[SummaryTable] = []
        for t in sec_json.get("tables") or []:
            if isinstance(t, dict) and t.get("headers") and t.get("rows"):
                tables.append(
                    SummaryTable(
                        title=str(t.get("title") or ""),
                        headers=[str(h) for h in t.get("headers", [])],
                        rows=[[str(c) for c in r] for r in t.get("rows", []) if isinstance(r, list)],
                    )
                )

        sections.append(
            SummarySection(
                id=sec_id,
                number=idx,
                title=sec_title,
                source_note=str(plan.get("source_note") or ""),
                paragraphs=[str(p) for p in (sec_json.get("paragraphs") or []) if str(p).strip()],
                bullets=[str(b) for b in (sec_json.get("bullets") or []) if str(b).strip()],
                tables=tables,
                warnings=[str(w) for w in (sec_json.get("warnings") or []) if str(w).strip()],
                what_usually_falls=str(sec_json.get("what_usually_falls") or ""),
            )
        )

        notify(f"Gerando questões do bloco {idx}/{total_blocks}: {sec_title}", pct_base + 10)
        exam_chunks = [c for c in bundle.chunks if _is_exam_filename(c.filename)]
        exam_context = ""
        if exam_chunks:
            exam_rag = await index.retrieve(
                f"questao prova {sec_title} {sec_query}",
                top_k=8 if is_rich_api else 4,
                cfg=active_cfg,
            )
            exam_only = [c for c in exam_rag if _is_exam_filename(c.filename)]
            if not exam_only:
                exam_only = exam_chunks[: (6 if is_rich_api else 3)]
            exam_context = (
                "\n\nTrechos de PROVAS ANTIGAS enviadas (priorize adaptar/comentar questões reais desses arquivos e cite o nome do arquivo/prova em where_it_fell):\n"
                + _format_chunks_context(exam_only)
            )

        target_q_count = (
            max(questions_per_section, 4) if is_rich_api else questions_per_section
        )
        q_sys = (
            "Você elabora questões comentadas de Medicina no padrão de prova em pt-BR. "
            "REGRAS CRÍTICAS:\n"
            "1) O título da questão NUNCA pode entregar a resposta ou o diagnóstico, e deve ser ÚNICO "
            "(não repita títulos já usados e não copie exemplos).\n"
            "2) Se houver trechos de PROVAS ANTIGAS, priorize questões reais deles (citando o arquivo/prova em where_it_fell).\n"
            "3) Se houver cálculo numérico, confira a aritmética passo a passo antes de preencher correct_letter.\n"
            "4) Apenas UMA alternativa tem is_correct=true e deve corresponder exatamente a correct_letter.\n"
            "5) Justifique TODAS as 4 alternativas (A, B, C, D) com precisão científica baseada nas fontes.\n"
            + (
                "6) Quando aplicável, preencha 'variations' com variações que já caíram e 'caveat' se algum gabarito divergir da literatura.\n"
                if is_rich_api
                else ""
            )
            + "Retorne APENAS JSON válido."
        )
        used_titles_note = (
            f"Títulos já usados (NÃO repita): {', '.join(q.title for q in questions)}\n"
            if questions
            else ""
        )
        extra_fields = (
            ',\n      "variations": "Opcional: variações que já caíram ou null",\n      "caveat": "Opcional: conflito entre gabarito e livro ou null"'
            if is_rich_api
            else ""
        )
        q_user = f"""
Crie {target_q_count} questões de revisão baseadas nestas fontes sobre "{sec_title}":
{rag_context}{exam_context}

{used_titles_note}Retorne um JSON com:
{{
  "questions": [
    {{
      "title": "Rótulo neutro e único do cenário clínico/tema (sem entregar resposta)",
      "where_it_fell": "Bloco {sec_title} / Prova",
      "stars": 4,
      "statement": "Enunciado clínico/conceitual completo e fiel às fontes.",
      "correct_letter": "B",
      "alternatives": [
        {{"letter": "A", "text": "Texto A", "is_correct": false, "explanation": "Motivo pelo qual está errada."}},
        {{"letter": "B", "text": "Texto B", "is_correct": true, "explanation": "Motivo pelo qual está correta."}},
        {{"letter": "C", "text": "Texto C", "is_correct": false, "explanation": "Motivo pelo qual está errada."}},
        {{"letter": "D", "text": "Texto D", "is_correct": false, "explanation": "Motivo pelo qual está errada."}}
      ]{extra_fields}
    }}
  ]
}}
"""
        q_json, _, _ = await _call_llm_json(
            system_prompt=q_sys,
            user_prompt=q_user,
            provider=provider,
            cfg=active_cfg,
        )

        for raw_q in q_json.get("questions") or []:
            if not isinstance(raw_q, dict):
                continue
            alts_raw = raw_q.get("alternatives") or []
            if len(alts_raw) < 2:
                continue
            correct_letter = str(raw_q.get("correct_letter") or "A").strip().upper()[:1]
            alts: list[QuestionAlternative] = []
            for a in alts_raw:
                if not isinstance(a, dict):
                    continue
                letter = str(a.get("letter") or "").strip().upper()[:1]
                alts.append(
                    QuestionAlternative(
                        letter=letter,
                        text=str(a.get("text") or ""),
                        is_correct=(letter == correct_letter) or bool(a.get("is_correct")),
                        explanation=str(a.get("explanation") or ""),
                    )
                )

            questions.append(
                QuestionItem(
                    id=f"q{question_counter:02d}",
                    number=question_counter,
                    title=str(raw_q.get("title") or f"Questão {question_counter}"),
                    priority=sec_priority,
                    area=sec_area,
                    area_color=area_color,
                    where_it_fell=str(raw_q.get("where_it_fell") or sec_title),
                    stars=safe_int(raw_q.get("stars"), 4, 1, 5),
                    badge="solved",
                    review_section_id=sec_id,
                    review_section_title=f"{idx}. {sec_title}",
                    statement=str(raw_q.get("statement") or ""),
                    alternatives=alts,
                    correct_letter=correct_letter,
                    caveat=str(raw_q["caveat"]).strip() if raw_q.get("caveat") else None,
                    variations=str(raw_q["variations"]).strip() if raw_q.get("variations") else None,
                )
            )
            question_counter += 1

    notify("Executando conferência de cobertura", 85)
    coverage = _compute_coverage_report(bundle, sections)

    priorities = [
        PriorityItem(
            priority=safe_int(p.get("priority"), 1, 1, 3),
            theme=str(p.get("theme") or ""),
            presence=str(p.get("presence") or ""),
            justification=str(p.get("justification") or ""),
        )
        for p in (outline_json.get("priorities") or [])
        if isinstance(p, dict) and p.get("theme")
    ]

    divergences = [
        SlideDivergence(
            source_ref=str(d.get("source_ref") or ""),
            caveat=str(d.get("caveat") or ""),
            how_to_study=str(d.get("how_to_study") or ""),
        )
        for d in (outline_json.get("divergences") or [])
        if isinstance(d, dict) and d.get("caveat")
    ]

    checklist = [
        str(item)
        for item in (outline_json.get("professor_checklist") or [])
        if str(item).strip()
    ]

    doc = StudySummaryDocument(
        metadata=metadata,
        sections=sections,
        divergences=divergences,
        priorities=priorities,
        questions=questions,
        professor_checklist=checklist,
        sources_report=bundle.reports,
        coverage_report=coverage,
        left_out_notes=(
            f"Índice RAG utilizado: {index.embed_model}. "
            f"Cobertura automática de termos-chave: {coverage.covered_terms}/{coverage.total_terms_checked} "
            f"({int(coverage.coverage_ratio * 100)}%)."
        ),
    )
    return doc, used_provider, used_model
