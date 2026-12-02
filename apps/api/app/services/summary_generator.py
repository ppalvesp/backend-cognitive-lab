import asyncio
from collections import Counter
from datetime import datetime
import json
import logging
import re
from typing import Any, Callable

import httpx

from app.core.config import Settings, settings
from app.mcp_server import tool_get_summary_gold_playbook
from app.schemas.study_summary import (
    AreaColor,
    CoverageGapReport,
    DiscursivePoint,
    PriorityItem,
    QuestionAlternative,
    QuestionItem,
    RomanStatement,
    SlideDivergence,
    StudySummaryDocument,
    SummaryFigure,
    SummaryMetadata,
    SummarySection,
    SummarySubsection,
    SummaryTable,
)
from app.services.ollama_client import (
    ollama_chat_stream,
    parse_llm_json,
    resolve_ollama_chat_model,
    safe_int,
)
from app.services.pdf_extractor import (
    ExtractedFigure,
    ExtractedPdfBundle,
    TextChunk,
    is_likely_exam_file,
)
from app.services.rag_retriever import _normalize_text
from app.services.summary_rag import (
    SummaryVectorIndex,
    build_ordered_file_pages_context,
)

logger = logging.getLogger("bcl.summary_generator")

AREA_COLORS: tuple[AreaColor, ...] = (
    "area-red",
    "area-blue",
    "area-orange",
    "area-teal",
    "area-purple",
)

ProgressCallback = Callable[[str, int], None]


async def _call_llm_json(
    *,
    system_prompt: str,
    user_prompt: str,
    provider: str = "openrouter",
    cfg: Settings | None = None,
    max_retries: int = 2,
    max_tokens: int = 12000,
) -> tuple[dict[str, Any], str, str]:
    """Call OpenRouter (rich API mode) or Ollama (compact local mode) expecting valid JSON."""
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
                    timeout=httpx.Timeout(130.0, connect=10.0)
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
                            "temperature": 0.15,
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
            logger.warning(
                "LLM JSON attempt %d failed (%s): %s",
                attempt + 1,
                type(exc).__name__,
                exc,
            )

    err_detail = f"{type(last_error).__name__}: {last_error}" if last_error else "erro desconhecido"
    raise RuntimeError(f"Falha ao obter JSON válido do modelo ({provider}): {err_detail}")


async def _call_openrouter_agentic_auditor(
    *,
    system_prompt: str,
    user_prompt: str,
    bundle: ExtractedPdfBundle,
    index: SummaryVectorIndex,
    cfg: Settings,
    max_tool_rounds: int = 3,
) -> dict[str, Any]:
    """
    Agentic OpenRouter call with native tool-calling (search_source_chunks & read_exact_page)
    so the auditor can actively inspect missing formulas, tables, or gabaritos in the source PDFs!
    Falls back cleanly to _call_llm_json if the selected OpenRouter model rejects tool schemas.
    """
    api_key = cfg.openrouter_api_key.strip()
    if not api_key:
        return {}

    tools_schema = [
        {
            "type": "function",
            "function": {
                "name": "search_source_chunks",
                "description": "Busca híbrida (BM25 + semântica) nos arquivos originais para recuperar definições, valores numéricos, tabelas ou fórmulas faltantes.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Termos técnicos ou tópico a consultar nas fontes."},
                        "top_k": {"type": "integer", "description": "Quantidade de trechos (1 a 8)."},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_exact_page",
                "description": "Lê o texto integral extraído de uma página/slide específico de um arquivo enviado.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "filename": {"type": "string", "description": "Nome exato do arquivo."},
                        "page_number": {"type": "integer", "description": "Número da página (1-indexado)."},
                    },
                    "required": ["filename", "page_number"],
                },
            },
        },
    ]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
            for round_idx in range(max_tool_rounds + 1):
                allow_tools = round_idx < max_tool_rounds
                payload: dict[str, Any] = {
                    "model": cfg.openrouter_model,
                    "messages": messages,
                    "temperature": 0.15,
                    "max_tokens": 9000,
                }
                if allow_tools:
                    payload["tools"] = tools_schema
                    payload["tool_choice"] = "auto"
                else:
                    payload["response_format"] = {"type": "json_object"}

                resp = await client.post(
                    f"{cfg.openrouter_base_url.rstrip('/')}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]
                tool_calls = msg.get("tool_calls") or []

                if not tool_calls or not allow_tools:
                    content = msg.get("content") or ""
                    if content.strip():
                        return parse_llm_json(content)
                    break

                messages.append(msg)
                for tc in tool_calls[:6]:
                    fn_info = tc.get("function") or {}
                    fn_name = fn_info.get("name", "")
                    try:
                        args = json.loads(fn_info.get("arguments") or "{}")
                    except Exception:
                        args = {}

                    tool_result = ""
                    if fn_name == "search_source_chunks":
                        q_str = str(args.get("query") or "")
                        tk = safe_int(args.get("top_k"), 5, 1, 8)
                        found = await index.retrieve(q_str, top_k=tk, cfg=cfg)
                        tool_result = _format_chunks_context(found) or "Nenhum trecho encontrado."
                    elif fn_name == "read_exact_page":
                        fn_file = str(args.get("filename") or "")
                        p_no = safe_int(args.get("page_number"), 1, 1, 999)
                        matched = next(
                            (p.text for p in bundle.pages if p.filename == fn_file and p.page_number == p_no),
                            None,
                        )
                        tool_result = matched or f"Página {p_no} de '{fn_file}' não encontrada ou sem texto."
                    else:
                        tool_result = "Ferramenta desconhecida."

                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", "call_0"),
                            "content": tool_result[:6000],
                        }
                    )
    except Exception as exc:
        logger.info("Agentic tool-calling fallback to direct JSON (%s): %s", type(exc).__name__, exc)

    res, _, _ = await _call_llm_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        provider="openrouter",
        cfg=cfg,
        max_tokens=9000,
    )
    return res


def _build_outline_sample(bundle: ExtractedPdfBundle, max_chars: int = 9000) -> str:
    """Create a rich, balanced overview across ALL uploaded files with doc_role labels."""
    num_files = max(1, len(bundle.reports))
    per_file_budget = max(550, max_chars // num_files)
    parts: list[str] = []

    for report in bundle.reports:
        file_pages = [p for p in bundle.pages if p.filename == report.filename and p.text]
        role_tag = "PROVA / SIMULADO ANTIGO" if report.doc_role == "exam" else "AULA / SLIDES / APOSTILA"
        header = (
            f"=== ARQUIVO [{role_tag}]: {report.filename} "
            f"({report.pages} páginas, {report.extracted_chars} chars, {report.extracted_figures} figuras) ===\n"
        )
        body_budget = max(300, per_file_budget - len(header))
        if not file_pages:
            parts.append(header + "[Sem texto extraível]")
            continue

        # Sample up to 6 spread pages for rich mode so multi-topic PDFs/exams reveal all topics!
        n_pages = len(file_pages)
        if max_chars >= 20000 and n_pages > 3:
            step = max(1, (n_pages - 1) // 5)
            sample_indices = sorted(set(list(range(0, n_pages, step))[:5] + [n_pages - 1]))
        else:
            sample_indices = sorted({0, n_pages // 2, n_pages - 1})

        snippet_limit = max(120, body_budget // len(sample_indices))
        snippets = [
            f"[p.{file_pages[i].page_number}] {file_pages[i].text[:snippet_limit]}"
            for i in sample_indices
        ]
        parts.append((header + "\n".join(snippets))[:per_file_budget])

    return "\n\n".join(parts)


def _format_chunks_context(chunks: list[TextChunk]) -> str:
    return "\n\n".join(
        f"[{c.filename} · p.{c.page_number}]\n{c.text}" for c in chunks
    )


def _format_gold_exemplars(exemplars: list[dict[str, Any]]) -> str:
    if not exemplars:
        return ""
    blocks = [
        f"--- EXEMPLO PADRÃO-OURO CARBON MEDIUM ({ex.get('title', '')}) ---\n{ex.get('content', '')}"
        for ex in exemplars
    ]
    return "\n\n".join(blocks)


def _extract_candidate_terms(bundle: ExtractedPdfBundle, limit: int = 60) -> list[str]:
    """Extract high-signal technical domain terms, acronyms, laws, and constants from lecture files."""
    stopwords = {
        "para", "como", "mais", "pode", "podem", "entre", "sobre", "quando",
        "cada", "essa", "esse", "esta", "este", "pelo", "pela", "pelos",
        "slide", "aula", "slides", "figura", "exemplo", "exemplos", "pagina",
        "questao", "alternativa", "correta", "incorreta", "assinale", "abaixo",
        "acima", "durante", "através", "atraves", "maior", "menor", "sendo",
        "forma", "formas", "sistema", "processo", "efeito", "valores", "relação",
    }
    lecture_files = {r.filename for r in bundle.reports if r.doc_role != "exam"}
    target_pages = [
        p for p in bundle.pages
        if (not lecture_files or p.filename in lecture_files) and p.text
    ]

    counter: Counter[str] = Counter()
    for page in target_pages:
        # Boost capitalized proper nouns/laws/acronyms (e.g. Poiseuille, Einthoven, SERCA, Nernst, Ashman)
        for cap in re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿA-ZÀ-Ý0-9\-]{3,}\b", page.text):
            low = cap.lower()
            if low not in stopwords and not low.isdigit():
                counter[low] += 2
        for tok in re.findall(r"\b[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\-]{5,}\b", page.text):
            low = tok.lower()
            if low not in stopwords:
                counter[low] += 1
    return [term for term, _ in counter.most_common(limit)]


def _compute_coverage_report(
    bundle: ExtractedPdfBundle,
    sections: list[SummarySection],
    *,
    gap_fills_applied: int = 0,
) -> CoverageGapReport:
    terms = _extract_candidate_terms(bundle)
    if not terms:
        return CoverageGapReport(gap_fills_applied=gap_fills_applied)

    parts_blob: list[str] = []
    for s in sections:
        parts_blob.extend([s.title, s.what_usually_falls, *s.paragraphs, *s.bullets, *s.warnings])
        for sub in s.subsections:
            parts_blob.extend([sub.title, *sub.paragraphs, *sub.bullets])
        for t in s.tables:
            parts_blob.append(" ".join(t.headers + [cell for row in t.rows for cell in row]))

    summary_blob = _normalize_text(" ".join(parts_blob))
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
        missing_terms=missing[:18],
        coverage_ratio=ratio,
        gap_fills_applied=gap_fills_applied,
    )


def _extract_exam_answer_key_tail(exam_pages_text: list[tuple[int, str]]) -> str:
    """Detect official answer key ('GABARITO') typically placed on the final page(s) of an exam."""
    tail_candidates: list[str] = []
    for pno, txt in exam_pages_text[-3:]:
        if re.search(r"\bgabarito\b|\b1\s*[\)\-\.]\s*[A-Ea-e]\b", txt, flags=re.IGNORECASE):
            tail_candidates.append(f"[Gabarito detectado na p.{pno}]:\n{txt}")
    return "\n\n".join(tail_candidates)


def _sanitize_spoiler_title(title: str, correct_answer_text: str) -> str:
    """Deterministic safety net: strip accidental answer leaks if a title echoes the exact short answer."""
    clean_title = (title or "").strip()
    ans_norm = _normalize_text(correct_answer_text or "").strip()
    title_norm = _normalize_text(clean_title)
    # If the answer is a short specific term (4..28 chars) and literally appears inside the title, neutralize it!
    if 4 <= len(ans_norm) <= 28 and ans_norm in title_norm and len(title_norm) < 70:
        return "Análise conceitual e resolução do caso apresentado"
    return clean_title


async def _extract_real_exam_questions_openrouter(
    *,
    bundle: ExtractedPdfBundle,
    exam_filenames: list[str],
    sections: list[SummarySection],
    section_areas: dict[str, tuple[str, AreaColor, int]],
    cfg: Settings,
    notify: Callable[[str, int], None],
) -> list[QuestionItem]:
    """
    Exhaustively extract, solve/audit, and deduplicate ALL questions from uploaded past exams/simulados,
    linking embedded exam figures (ECGs, graphs) and checking official answer keys for discrepancies!
    """
    gold_q = tool_get_summary_gold_playbook(
        topic_query="questão gabarito divergência afirmativas discursiva anti-spoiler",
        stage="question",
        top_k=2,
    )
    exemplars_str = _format_gold_exemplars(gold_q.get("matched_exemplars") or [])
    rules = gold_q.get("playbook_rules") or {}

    sections_catalog = "\n".join(
        f"- id='{s.id}' | título='{s.number}. {s.title}' | área='{section_areas[s.id][0]}' | prioridade={section_areas[s.id][2]}"
        for s in sections
    )

    exam_figs_by_file_page: dict[tuple[str, int], list[ExtractedFigure]] = {}
    for fig in bundle.figures:
        if fig.kind == "exam":
            exam_figs_by_file_page.setdefault((fig.filename, fig.page_number), []).append(fig)
    fig_lookup: dict[str, ExtractedFigure] = {f.figure_id: f for f in bundle.figures if f.kind == "exam"}

    # Build page windows (~13,500 chars per window) per exam file, always attaching that exam's GABARITO tail!
    batches: list[tuple[str, str, str]] = []
    for ef in exam_filenames:
        ef_pages = [(p.page_number, p.text) for p in bundle.pages if p.filename == ef and p.text.strip()]
        if not ef_pages:
            continue
        gab_tail = _extract_exam_answer_key_tail(ef_pages)

        cur_blocks: list[str] = []
        cur_figs_desc: list[str] = []
        cur_len = 0
        for pno, ptxt in ef_pages:
            # Skip standalone pure-gabarito final page if already attached in gab_tail
            if len(ef_pages) > 2 and pno == ef_pages[-1][0] and ptxt.strip().upper().startswith("SIMULADO") and "GABARITO" in ptxt.upper() and len(ptxt) < 900:
                continue
            if ptxt.strip().upper().startswith("GABARITO") and len(ptxt) < 900:
                continue

            block = f"=== [{ef} · Página {pno}] ===\n{ptxt}"
            page_figs = exam_figs_by_file_page.get((ef, pno), [])
            for fg in page_figs:
                cur_figs_desc.append(
                    f"- figure_id='{fg.figure_id}' (Página {pno} de {ef}):\n  {fg.nearby_text}"
                )

            if cur_blocks and (cur_len + len(block) > 13000):
                batches.append((ef, "\n\n".join(cur_blocks), "\n".join(cur_figs_desc) + (f"\n\n{gab_tail}" if gab_tail else "")))
                cur_blocks = [block]
                cur_figs_desc = [
                    f"- figure_id='{fg.figure_id}' (Página {pno} de {ef}):\n  {fg.nearby_text}"
                    for fg in page_figs
                ]
                cur_len = len(block)
            else:
                cur_blocks.append(block)
                cur_len += len(block)

        if cur_blocks:
            batches.append((ef, "\n\n".join(cur_blocks), "\n".join(cur_figs_desc) + (f"\n\n{gab_tail}" if gab_tail else "")))

    if not batches:
        return []

    sem = asyncio.Semaphore(3)
    raw_extracted_batches: list[list[dict[str, Any]]] = [[] for _ in batches]

    q_extract_sys = (
        "Você é um professor titular de Medicina especialista em resolução comentada e auditoria de provas (pt-BR).\n"
        f"REGRA ANTI-SPOILER OBRIGATÓRIA: {rules.get('anti_spoiler_rule', '')}\n"
        f"REGRA DE AUDITORIA DE GABARITO: {rules.get('honesty_and_gabarito_audit_rule', '')}\n"
        "Extraia TODAS as questões presentes nas páginas de prova fornecidas neste lote (sem pular nenhuma!), "
        "tanto objetivas quanto de afirmativas (I, II, III) e discursivas. Retorne APENAS JSON válido."
    )

    async def _run_batch(b_idx: int, ef_name: str, pages_blob: str, figs_and_gab: str) -> None:
        async with sem:
            notify(
                f"Extraindo e comentando questões reais ({b_idx + 1}/{len(batches)}): {ef_name}",
                62 + int(((b_idx + 1) / max(1, len(batches))) * 16),
            )
            u_prompt = f"""
Seções disponíveis no resumo (escolha o `review_section_id` mais pertinente para cada questão):
{sections_catalog}

{exemplars_str}

Figuras recortadas disponíveis neste lote e Gabarito Oficial detectado no fim da prova (se houver):
{figs_and_gab or "Nenhuma figura recortada / sem folha de gabarito separada."}

Texto das páginas da prova "{ef_name}":
{pages_blob}

Extraia e comente TODAS as questões deste trecho retornando o seguinte JSON:
{{
  "questions": [
    {{
      "orig_number": "Número original na prova (ex.: '4' ou '21')",
      "title": "Rótulo neutro do cenário/tema SEM SPOILER (jamais revele a resposta, diagnóstico, íon ou eixo!)",
      "where_it_fell": "{ef_name} (Q4)",
      "stars": 4,
      "has_official_key": true,
      "review_section_id": "sec-1",
      "secondary_review_section_id": null,
      "statement": "Enunciado completo e fiel à prova (corrija apenas erros graves de OCR mantendo o sentido original).",
      "figure_id": "ID exato da figura correspondente (ex.: 'SIMULADO_p01_fig1') se a questão depender de imagem deste lote, ou null",
      "figure_caption": "Legenda neutra descritiva da figura SEM entregar a resposta, ou null",
      "is_discursive": false,
      "statements": [
        {{"numeral": "I", "text": "Apenas se a questão tiver itens I, II, III...", "is_true": false, "explanation": "Por que I é verdadeira ou falsa."}}
      ],
      "alternatives": [
        {{"letter": "A", "text": "Texto da alternativa A", "is_correct": false, "explanation": "Explicação científica detalhada."}},
        {{"letter": "B", "text": "Texto da alternativa B", "is_correct": true, "explanation": "Explicação científica detalhada com fórmula/cálculo."}}
      ],
      "discursive_items": [
        {{"label": "(a) Tópico cobrado", "explanation": "Apenas se is_discursive=true: resposta completa."}}
      ],
      "correct_letter": "Letra do gabarito (ex.: 'B') ou síntese curta se discursiva",
      "caveat": "Preencha se o gabarito oficial contradizer o cálculo/slide/física ou se houve falha de OCR na prova original, ou null",
      "dedup_signature": "frase curta normalizada de 6 palavras resumindo a pergunta exata para detectar repetidas"
    }}
  ]
}}
"""
            res, _, _ = await _call_llm_json(
                system_prompt=q_extract_sys,
                user_prompt=u_prompt,
                provider="openrouter",
                cfg=cfg,
                max_tokens=14000,
            )
            q_list = [q for q in (res.get("questions") or []) if isinstance(q, dict)]
            raw_extracted_batches[b_idx] = q_list

    await asyncio.gather(*(_run_batch(i, ef, pb, fg) for i, (ef, pb, fg) in enumerate(batches)))

    # Flatten & deduplicate identical repeated questions across batches/exams (boosting stars & merging where_it_fell!)
    merged_raw: list[dict[str, Any]] = []
    seen_stems: dict[str, dict[str, Any]] = {}

    for batch_qs in raw_extracted_batches:
        for rq in batch_qs:
            stem_txt = str(rq.get("statement") or "").strip()
            if len(stem_txt) < 12:
                continue
            # Canonical fingerprint combining stem + alternative texts (merges true duplicates, preserves distinct ECG cases!)
            alt_blob = "|".join(
                str(a.get("text") or "")
                for a in (rq.get("alternatives") or [])
                if isinstance(a, dict)
            )
            fp = re.sub(r"[^a-z0-9]+", "", _normalize_text(f"{stem_txt}|{alt_blob}"))[:160]
            if len(fp) >= 20 and fp in seen_stems:
                existing = seen_stems[fp]
                new_where = str(rq.get("where_it_fell") or "").strip()
                if new_where and new_where not in existing.get("where_it_fell", ""):
                    prev_var = str(existing.get("variations") or "")
                    existing["where_it_fell"] = f"{existing.get('where_it_fell', '')} e {new_where}".strip(" e")
                    existing["stars"] = 5
                    existing["variations"] = (
                        f"{prev_var} Questão repetida em múltiplas avaliações ({existing['where_it_fell']}).".strip()
                    )
                continue
            if len(fp) >= 20:
                seen_stems[fp] = rq
            merged_raw.append(rq)

    sec_title_lookup = {s.id: f"{s.number}. {s.title}" for s in sections}
    default_sec_id = sections[0].id if sections else "sec-1"

    built_questions: list[QuestionItem] = []
    for q_idx, rq in enumerate(merged_raw, start=1):
        rev_id = str(rq.get("review_section_id") or default_sec_id)
        if rev_id not in sec_title_lookup:
            rev_id = default_sec_id
        area_name, area_color, prio = section_areas.get(rev_id, ("Geral", "area-blue", 1))

        sec2_id = rq.get("secondary_review_section_id")
        sec2_title = sec_title_lookup.get(str(sec2_id)) if sec2_id else None
        if not sec2_title:
            sec2_id = None

        is_disc = bool(rq.get("is_discursive"))
        corr_letter = str(rq.get("correct_letter") or ("Discursiva" if is_disc else "A")).strip()
        if not is_disc and corr_letter:
            corr_letter = corr_letter[0].upper()

        alts: list[QuestionAlternative] = []
        correct_text_for_spoiler = ""
        for a in rq.get("alternatives") or []:
            if not isinstance(a, dict):
                continue
            let = str(a.get("letter") or "").strip().upper()[:1]
            if not let:
                continue
            is_c = (let == corr_letter) if not is_disc else bool(a.get("is_correct"))
            a_txt = str(a.get("text") or "").strip()
            if is_c:
                correct_text_for_spoiler = a_txt
            alts.append(
                QuestionAlternative(
                    letter=let,
                    text=a_txt,
                    is_correct=is_c,
                    explanation=str(a.get("explanation") or "").strip(),
                )
            )

        if not is_disc and len(alts) < 2:
            continue

        stmts: list[RomanStatement] = []
        for st in rq.get("statements") or []:
            if isinstance(st, dict) and st.get("text"):
                stmts.append(
                    RomanStatement(
                        numeral=str(st.get("numeral") or ""),
                        text=str(st.get("text") or "").strip(),
                        is_true=bool(st.get("is_true")),
                        explanation=str(st.get("explanation") or "").strip(),
                    )
                )

        disc_items: list[DiscursivePoint] = []
        for di in rq.get("discursive_items") or []:
            if isinstance(di, dict) and di.get("explanation"):
                disc_items.append(
                    DiscursivePoint(
                        label=str(di.get("label") or "Item").strip(),
                        explanation=str(di.get("explanation") or "").strip(),
                    )
                )

        fig_id = str(rq.get("figure_id") or "").strip()
        fig_uri: str | None = None
        fig_cap: str | None = None
        if fig_id and fig_id in fig_lookup:
            fig_uri = fig_lookup[fig_id].data_uri
            fig_cap = str(rq.get("figure_caption") or f"Figura referente à questão ({fig_lookup[fig_id].filename}).").strip()

        has_key = bool(rq.get("has_official_key", True))
        raw_title = str(rq.get("title") or f"Análise de questão sobre {area_name}")
        safe_title = _sanitize_spoiler_title(raw_title, correct_text_for_spoiler)

        built_questions.append(
            QuestionItem(
                id=f"q{q_idx:02d}",
                number=q_idx,
                title=safe_title,
                priority=prio,
                area=area_name,
                area_color=area_color,
                where_it_fell=str(rq.get("where_it_fell") or "Prova antiga"),
                stars=safe_int(rq.get("stars"), 4, 1, 5),
                badge=None if has_key else "solved",
                review_section_id=rev_id,
                review_section_title=sec_title_lookup[rev_id],
                secondary_review_section_id=str(sec2_id) if sec2_id else None,
                secondary_review_section_title=sec2_title,
                statement=str(rq.get("statement") or "").strip(),
                statements=stmts,
                figure_data_uri=fig_uri,
                figure_caption=fig_cap,
                is_discursive=is_disc,
                discursive_items=disc_items,
                alternatives=alts,
                correct_letter=corr_letter,
                caveat=str(rq["caveat"]).strip() if rq.get("caveat") else None,
                variations=str(rq["variations"]).strip() if rq.get("variations") else None,
            )
        )

    # Sort questions cleanly by (priority, area, original order) and renumber 1..N!
    built_questions.sort(key=lambda q: (q.priority, q.area, q.number))
    for new_num, q in enumerate(built_questions, start=1):
        q.number = new_num
        q.id = f"q{new_num:02d}"

    return built_questions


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
    """
    Build a StudySummaryDocument:
    - provider == 'openrouter': Carbon Medium Multi-Stage RAG + Vision + MCP Playbook + Agentic Auditor pipeline.
    - provider != 'openrouter': Preserved compact sequential pipeline optimized for local Ollama VRAM/latency.
    """
    active_cfg = cfg or settings
    is_rich_api = provider == "openrouter"

    def notify(step: str, pct: int) -> None:
        if on_progress:
            on_progress(step, pct)

    notify("Indexando trechos dos documentos (RAG Híbrido BM25 + Vetorial)", 18)
    index = await SummaryVectorIndex.build(bundle.chunks, active_cfg, provider=provider)

    # Identify lecture files vs past exam files
    exam_filenames = [
        r.filename for r in bundle.reports
        if r.doc_role == "exam" or is_likely_exam_file(r.filename)
    ]
    lecture_filenames = [
        r.filename for r in bundle.reports
        if r.filename not in set(exam_filenames)
    ]

    playbook_bundle = tool_get_summary_gold_playbook(
        topic_query=f"{metadata.discipline} {themes_hint}",
        stage=None,
        top_k=2,
    )
    playbook_rules = playbook_bundle.get("playbook_rules") or {}

    notify("Mapeando escopo, arquivos de aula vs provas e prioridades", 25)
    outline_sample = _build_outline_sample(
        bundle,
        max_chars=30000 if is_rich_api else 9000,
    )

    if is_rich_api:
        outline_sys = (
            "Você é um coordenador pedagógico de Medicina em português do Brasil seguindo o padrão-ouro Carbon Medium.\n"
            f"FILOSOFIA CENTRAL: {playbook_rules.get('core_philosophy', '')}\n"
            f"ALINHAMENTO DE ESCOPO: {playbook_rules.get('scope_alignment_rule', '')}\n"
            "Estruture o plano completo do resumo mapeando CADA arquivo de aula (`primary_files`) para sua seção temática "
            "dedicada e, se houver temas cobrados em PROVAS ANTIGAS sem arquivo de aula correspondente, adicione uma seção "
            "suplementar ao final (`is_supplement: true`, `priority: 3`). Retorne APENAS JSON válido."
        )
        section_count_rule = (
            f"Arquivos de AULA identificados: {lecture_filenames or ['Todos os arquivos']}.\n"
            f"Arquivos de PROVA/SIMULADO identificados: {exam_filenames or ['Nenhum arquivo separado de prova']}.\n"
            "Crie 1 seção dedicada e aprofundada para CADA apostila/aula temática distinta (entre 1 e 10 seções, "
            "cobrindo 100% dos arquivos de aula na sequência didática ideal) + 1 seção suplementar se as provas antigas "
            "cobrarem assuntos sem slides na pasta."
        )
    else:
        outline_sys = (
            "Você é um assistente especialista em educação médica (pt-BR). "
            "Sua tarefa é estruturar um resumo completo para prova a partir de slides, capítulos e provas antigas. "
            "Retorne APENAS JSON válido, sem texto fora do JSON."
        )
        section_count_rule = (
            "Gere entre 2 e 6 itens em sections_plan cobrindo TODOS os capítulos/arquivos enviados de forma equilibrada "
            "(não concentre tudo em apenas parte dos arquivos)."
        )

    outline_user = f"""
Disciplina: {metadata.discipline}
Prova: {metadata.exam_name}
Temas informados pelo aluno: {themes_hint or "Extrair integralmente dos arquivos enviados"}

Amostra panorâmica de todos os arquivos enviados:
{outline_sample}

Retorne um JSON com exatamente estas chaves:
{{
  "description": "Descrição densa e precisa do escopo das aulas, suplementos e provas comentadas.",
  "sections_plan": [
    {{
      "id": "sec-1",
      "title": "Nome claro e completo do bloco temático",
      "area": "Nome curto da área sem parênteses (ex.: Eletrocardiograma)",
      "primary_files": ["nome_exato_do_arquivo_desta_aula.pdf"],
      "is_supplement": false,
      "supplement_notice": "",
      "source_note": "Ex.: Base: Aula de Eletrocardiograma (57 páginas)",
      "query": "termos-chave detalhados para busca cruzada no RAG",
      "priority": 1
    }}
  ],
  "priorities": [
    {{
      "priority": 1,
      "theme": "Tema central",
      "presence": "Quantidade de slides e frequência nas provas enviadas (ex.: 57 slides · ★★★★★ nas provas)",
      "justification": "Por que merece prioridade máxima/intermediária/suplementar"
    }}
  ],
  "divergences": [
    {{
      "source_ref": "Arquivo / slide / questão",
      "caveat": "Erro tipográfico de slide, divergência frente à literatura médica ou conflito de gabarito",
      "how_to_study": "Qual versão usar e o que confirmar com o professor"
    }}
  ],
  "professor_checklist": ["Pergunta objetiva e prática para confirmar com o professor antes da prova"]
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
            or f"Guia completo de revisão e banco de questões para {metadata.discipline} ({metadata.exam_name})."
        )
    if not metadata.date_str:
        metadata.date_str = datetime.now().strftime("%d/%m/%Y")

    raw_plan = [p for p in (outline_json.get("sections_plan") or []) if isinstance(p, dict)]
    if not raw_plan:
        raw_plan = [
            {
                "id": "sec-1",
                "title": metadata.discipline,
                "area": metadata.discipline[:35],
                "primary_files": lecture_filenames or [r.filename for r in bundle.reports],
                "source_note": "Material enviado pelo aluno",
                "query": f"{metadata.discipline} {themes_hint}".strip(),
                "priority": 1,
            }
        ]

    # Ensure every lecture file is assigned to at least one non-supplement section in rich mode!
    if is_rich_api and lecture_filenames:
        if len(lecture_filenames) == 1 and raw_plan and not raw_plan[0].get("primary_files"):
            raw_plan[0]["primary_files"] = list(lecture_filenames)

        assigned: set[str] = set()
        for p in raw_plan:
            p_files = [fn for fn in (p.get("primary_files") or []) if isinstance(fn, str)]
            src_note_low = str(p.get("source_note") or "").lower()
            for fn in lecture_filenames:
                if fn in p_files or fn.lower() in src_note_low:
                    assigned.add(fn)
                    if fn not in p_files:
                        p_files.append(fn)
            p["primary_files"] = p_files

        unassigned = [fn for fn in lecture_filenames if fn not in assigned]
        for extra_fn in unassigned:
            next_num = len(raw_plan) + 1
            clean_stem = re.sub(r"[_0-9]{6,}", "", extra_fn.rsplit(".", 1)[0]).replace("_", " ").strip()
            raw_plan.append(
                {
                    "id": f"sec-{next_num}",
                    "title": clean_stem or f"Bloco Complementar {next_num}",
                    "area": (clean_stem or "Complementar")[:38],
                    "primary_files": [extra_fn],
                    "is_supplement": False,
                    "source_note": f"Base: {extra_fn}",
                    "query": clean_stem,
                    "priority": 2,
                }
            )

    total_blocks = len(raw_plan)

    # ==================== COMPACT PATH (PRESERVED EXCLUSIVELY FOR LOCAL OLLAMA) ====================
    if not is_rich_api:
        sections: list[SummarySection] = []
        questions: list[QuestionItem] = []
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

            rag_chunks = await index.retrieve(sec_query, top_k=7, cfg=active_cfg)
            rag_context = _format_chunks_context(rag_chunks)

            sec_sys = (
                "Você escreve resumos didáticos de Medicina em português do Brasil seguindo rigorosamente "
                "as fontes fornecidas. Não invente números, sinais ou condutas. Retorne APENAS JSON válido."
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

            tables = [
                SummaryTable(
                    title=str(t.get("title") or ""),
                    headers=[str(h) for h in t.get("headers", [])],
                    rows=[[str(c) for c in r] for r in t.get("rows", []) if isinstance(r, list)],
                )
                for t in (sec_json.get("tables") or [])
                if isinstance(t, dict) and t.get("headers") and t.get("rows")
            ]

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
            q_sys = (
                "Você elabora questões comentadas de Medicina no padrão de prova em pt-BR. "
                "O título NUNCA pode entregar a resposta. Justifique todas as alternativas. Retorne APENAS JSON válido."
            )
            q_user = f"""
Crie {questions_per_section} questões de revisão baseadas nestas fontes sobre "{sec_title}":
{rag_context}

Retorne um JSON com:
{{
  "questions": [
    {{
      "title": "Rótulo neutro sem spoiler",
      "where_it_fell": "Bloco {sec_title}",
      "stars": 4,
      "statement": "Enunciado completo.",
      "correct_letter": "B",
      "alternatives": [
        {{"letter": "A", "text": "Texto A", "is_correct": false, "explanation": "Motivo pelo qual está errada."}},
        {{"letter": "B", "text": "Texto B", "is_correct": true, "explanation": "Motivo pelo qual está correta."}},
        {{"letter": "C", "text": "Texto C", "is_correct": false, "explanation": "Motivo pelo qual está errada."}},
        {{"letter": "D", "text": "Texto D", "is_correct": false, "explanation": "Motivo pelo qual está errada."}}
      ]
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
                if not isinstance(raw_q, dict) or len(raw_q.get("alternatives") or []) < 2:
                    continue
                correct_letter = str(raw_q.get("correct_letter") or "A").strip().upper()[:1]
                alts = [
                    QuestionAlternative(
                        letter=str(a.get("letter") or "").strip().upper()[:1],
                        text=str(a.get("text") or ""),
                        is_correct=(str(a.get("letter") or "").strip().upper()[:1] == correct_letter) or bool(a.get("is_correct")),
                        explanation=str(a.get("explanation") or ""),
                    )
                    for a in (raw_q.get("alternatives") or [])
                    if isinstance(a, dict)
                ]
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
                    )
                )
                question_counter += 1

        coverage = _compute_coverage_report(bundle, sections)
        return (
            StudySummaryDocument(
                metadata=metadata,
                sections=sections,
                divergences=[
                    SlideDivergence(
                        source_ref=str(d.get("source_ref") or ""),
                        caveat=str(d.get("caveat") or ""),
                        how_to_study=str(d.get("how_to_study") or ""),
                    )
                    for d in (outline_json.get("divergences") or [])
                    if isinstance(d, dict) and d.get("caveat")
                ],
                priorities=[
                    PriorityItem(
                        priority=safe_int(p.get("priority"), 1, 1, 3),
                        theme=str(p.get("theme") or ""),
                        presence=str(p.get("presence") or ""),
                        justification=str(p.get("justification") or ""),
                    )
                    for p in (outline_json.get("priorities") or [])
                    if isinstance(p, dict) and p.get("theme")
                ],
                questions=questions,
                professor_checklist=[
                    str(it) for it in (outline_json.get("professor_checklist") or []) if str(it).strip()
                ],
                sources_report=bundle.reports,
                coverage_report=coverage,
                left_out_notes=(
                    f"Modo compacto Ollama ({used_model}). Índice RAG: {index.embed_model}. "
                    f"Cobertura: {coverage.covered_terms}/{coverage.total_terms_checked} ({int(coverage.coverage_ratio * 100)}%)."
                ),
            ),
            used_provider,
            used_model,
        )

    # ==================== CARBON MEDIUM GOLD PIPELINE (OPENROUTER) ====================
    slide_figs_by_file: dict[str, list[ExtractedFigure]] = {}
    for fig in bundle.figures:
        if fig.kind == "slide":
            slide_figs_by_file.setdefault(fig.filename, []).append(fig)
    slide_fig_lookup: dict[str, ExtractedFigure] = {f.figure_id: f for f in bundle.figures if f.kind == "slide"}

    section_areas: dict[str, tuple[str, AreaColor, int]] = {}
    area_color_cache: dict[str, AreaColor] = {}
    ordered_sections: list[SummarySection | None] = [None] * total_blocks
    sec_sem = asyncio.Semaphore(3)

    async def _generate_rich_section(idx: int, plan: dict[str, Any]) -> str:
        sec_id = str(plan.get("id") or f"sec-{idx}")
        sec_title = str(plan.get("title") or f"Bloco {idx}")
        sec_area = re.sub(r"\([^)]*\)", "", str(plan.get("area") or sec_title)).strip()[:42] or f"Bloco {idx}"
        sec_query = str(plan.get("query") or sec_title)
        is_supp = bool(plan.get("is_supplement"))
        sec_priority = 3 if is_supp else safe_int(plan.get("priority"), 1, 1, 3)

        if sec_area not in area_color_cache:
            area_color_cache[sec_area] = (
                "area-purple" if is_supp else AREA_COLORS[len(area_color_cache) % len(AREA_COLORS)]
            )
        section_areas[sec_id] = (sec_area, area_color_cache[sec_area], sec_priority)

        primary_files = [
            str(fn) for fn in (plan.get("primary_files") or [])
            if isinstance(fn, str) and any(r.filename == fn for r in bundle.reports)
        ]

        async with sec_sem:
            pct = 32 + int((idx / max(1, total_blocks)) * 28)
            notify(f"Redigindo seção aprofundada {idx}/{total_blocks}: {sec_title}", pct)

            # 1) Full ordered slide/page transcript of primary file(s) so ZERO slides are skipped!
            full_primary_ctx = build_ordered_file_pages_context(
                bundle,
                primary_files,
                max_chars=38000,
            )
            # 2) Cross-file hybrid RAG (other lectures + past exam questions on this topic!)
            rag_chunks = await index.retrieve(
                f"{sec_title} {sec_query}",
                top_k=14 if full_primary_ctx else 26,
                cfg=active_cfg,
                exclude_filenames=set(primary_files) if full_primary_ctx else None,
            )
            rag_cross_ctx = _format_chunks_context(rag_chunks)
            combined_ctx = (
                f"=== CONTEÚDO INTEGRAL ORDENADO DA AULA ({', '.join(primary_files)}) ===\n{full_primary_ctx}\n\n"
                f"=== CONEXÕES CRUZADAS E QUESTÕES DE PROVAS (RAG HÍBRIDO) ===\n{rag_cross_ctx}"
                if full_primary_ctx
                else rag_cross_ctx
            )

            # 3) Retrieve best Carbon Medium Gold Section Exemplar via MCP Playbook
            gold_sec = tool_get_summary_gold_playbook(
                topic_query=f"{sec_title} {sec_query}",
                stage="section",
                top_k=1,
            )
            gold_exemplar_txt = _format_gold_exemplars(gold_sec.get("matched_exemplars") or [])

            # 4) Candidate slide figures from primary_files
            cand_figs = [fg for fn in primary_files for fg in slide_figs_by_file.get(fn, [])][:4]
            figs_prompt_block = ""
            if cand_figs:
                figs_lines = [
                    f"- figure_id='{fg.figure_id}' ({fg.filename}, slide {fg.page_number}): {fg.nearby_text[:240]}"
                    for fg in cand_figs
                ]
                figs_prompt_block = (
                    "\nFiguras extraídas dos slides desta seção (gere legendas descritivas e neutras em `figure_captions`):\n"
                    + "\n".join(figs_lines)
                )

            sec_sys = (
                "Você é um professor titular redigindo um guia de estudo médico DEFINITIVO em português do Brasil "
                "no padrão-ouro Carbon Medium.\n"
                f"{playbook_rules.get('core_philosophy', '')}\n"
                "REGRAS DE OURO:\n"
                "1) Cubra 100% dos slides/páginas fornecidos na ordem lógica, dividindo em subseções (`subsections`, ex.: '1.1 ...', '1.2 ...').\n"
                "2) Inclua TODAS as fórmulas com significado das variáveis, TODAS as faixas numéricas, unidades, classificações, "
                "estudos/autores/anos citados, indicações/contraindicações e anotações manuscritas.\n"
                "3) Construa pelo menos 1 a 3 tabelas comparativas ricas (3 a 4 colunas) sintetizando valores, fases, diagnósticos ou mecanismos.\n"
                "4) Adicione bullets 'Complemento — [subtema]: ...' para detalhes finos cobráveis e feche com 'what_usually_falls' destacando armadilhas de prova.\n"
                "5) NUNCA invente dados fora das fontes; se um slide divergir da literatura clássica, explique ambos em `warnings`.\n"
                "Retorne APENAS JSON válido."
            )
            sec_user = f"""
Escreva a Seção {idx}: "{sec_title}" {"(Bloco Suplementar de temas exclusivos das provas antigas)" if is_supp else ""}.

{gold_exemplar_txt}
{figs_prompt_block}

Fontes completas desta seção:
{combined_ctx}

Retorne um JSON com esta estrutura:
{{
  "paragraphs": [
    "1 a 2 parágrafos introdutórios densos contextualizando a base física/fisiológica/clínica da seção."
  ],
  "subsections": [
    {{
      "title": "{idx}.1 Subtítulo temático claro",
      "paragraphs": ["Explicação completa e didática dos mecanismos, equações e correlações clínicas."],
      "bullets": ["Detalhamento ponto a ponto com números exatos, unidades, exceções e mnemônicos."]
    }}
  ],
  "tables": [
    {{
      "title": "Título descritivo da tabela comparativa",
      "headers": ["Conceito / Parâmetro", "Valores / Fórmulas dos Slides", "Mecanismo / Aplicação Clínica"],
      "rows": [["Item", "Valor exato", "Relevância"]]
    }}
  ],
  "bullets": [
    "Complemento — subtema específico: detalhe adicional, tabela secundária, autor/ano ou nota de aula."
  ],
  "figure_captions": [
    {{"figure_id": "ID_da_figura", "caption": "Legenda descritiva fiel ao slide (p. N)."}}
  ],
  "warnings": ["Divergência entre slide e literatura ou texto truncado na fonte (ou lista vazia)"],
  "what_usually_falls": "Síntese cirúrgica dos pontos mais cobrados em prova e pegadinhas recorrentes deste bloco."
}}
"""
            sec_json, _, _ = await _call_llm_json(
                system_prompt=sec_sys,
                user_prompt=sec_user,
                provider="openrouter",
                cfg=active_cfg,
                max_tokens=13000,
            )

            subsections: list[SummarySubsection] = []
            for sub in sec_json.get("subsections") or []:
                if isinstance(sub, dict) and sub.get("title"):
                    subsections.append(
                        SummarySubsection(
                            title=str(sub.get("title") or "").strip(),
                            paragraphs=[str(p) for p in (sub.get("paragraphs") or []) if str(p).strip()],
                            bullets=[str(b) for b in (sub.get("bullets") or []) if str(b).strip()],
                        )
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

            sec_figs: list[SummaryFigure] = []
            cap_map = {
                str(fc.get("figure_id") or ""): str(fc.get("caption") or "").strip()
                for fc in (sec_json.get("figure_captions") or [])
                if isinstance(fc, dict)
            }
            for fg in cand_figs:
                if fg.figure_id in slide_fig_lookup:
                    cap = cap_map.get(fg.figure_id) or f"Esquema ilustrativo extraído de {fg.filename} (p. {fg.page_number})."
                    sec_figs.append(
                        SummaryFigure(
                            figure_id=fg.figure_id,
                            data_uri=fg.data_uri,
                            caption=cap,
                            source_filename=fg.filename,
                            page_number=fg.page_number,
                        )
                    )

            supp_notice = str(plan.get("supplement_notice") or "").strip()
            if is_supp and not supp_notice:
                supp_notice = (
                    "Aviso de escopo: este bloco reúne temas cobrados nas provas/simulados antigos enviados que não "
                    "possuíam slides próprios na pasta atual. Confirme com o professor se permanecem nesta avaliação."
                )

            ordered_sections[idx - 1] = SummarySection(
                id=sec_id,
                number=idx,
                title=sec_title,
                source_note=str(plan.get("source_note") or (", ".join(primary_files) if primary_files else "")),
                is_supplement=is_supp,
                supplement_notice=supp_notice,
                paragraphs=[str(p) for p in (sec_json.get("paragraphs") or []) if str(p).strip()],
                subsections=subsections,
                bullets=[str(b) for b in (sec_json.get("bullets") or []) if str(b).strip()],
                tables=tables,
                figures=sec_figs,
                warnings=[str(w) for w in (sec_json.get("warnings") or []) if str(w).strip()],
                what_usually_falls=str(sec_json.get("what_usually_falls") or ""),
            )
            return rag_cross_ctx

    cross_contexts = await asyncio.gather(
        *(_generate_rich_section(idx, plan) for idx, plan in enumerate(raw_plan, start=1))
    )
    sections = [s for s in ordered_sections if s is not None]

    # ==================== STAGE 3: REAL EXAM QUESTIONS + GAP-TOPIC AUTHORING ====================
    questions: list[QuestionItem] = []
    if exam_filenames:
        questions = await _extract_real_exam_questions_openrouter(
            bundle=bundle,
            exam_filenames=exam_filenames,
            sections=sections,
            section_areas=section_areas,
            cfg=active_cfg,
            notify=notify,
        )

    # Identify sections that still have 0 questions (either because no exam files were uploaded,
    # or because a new 2026 lecture deck like Biotermologia wasn't in older exams!)
    covered_sec_ids = {q.review_section_id for q in questions}
    untested_sections = [
        (s, cross_contexts[s.number - 1])
        for s in sections
        if s.id not in covered_sec_ids and not s.is_supplement
    ]

    if untested_sections:
        gold_q_ex = _format_gold_exemplars(
            tool_get_summary_gold_playbook(topic_query=metadata.discipline, stage="question", top_k=1).get("matched_exemplars") or []
        )
        # If NO exam files existed at all, generate questions_per_section (min 4 in rich mode unless caller asked 1 in unit test)
        per_sec_target = (
            questions_per_section
            if not exam_filenames and questions_per_section <= 2
            else (2 if exam_filenames else max(questions_per_section, 4))
        )

        async def _gen_authored_questions_for_sec(sec: SummarySection, extra_ctx: str) -> list[QuestionItem]:
            async with sec_sem:
                notify(f"Elaborando questões inéditas de fixação: {sec.title}", 78)
                sec_summary_digest = "\n".join(
                    [*sec.paragraphs[:2], *(sub.title for sub in sec.subsections), *sec.bullets[:6], sec.what_usually_falls]
                )
                q_sys = (
                    "Você elabora questões comentadas de Medicina em pt-BR no padrão-ouro Carbon Medium.\n"
                    f"REGRA ANTI-SPOILER: {playbook_rules.get('anti_spoiler_rule', '')}\n"
                    "Confira cálculos passo a passo. Apenas UMA alternativa tem is_correct=true e deve coincidir com correct_letter. "
                    "Justifique TODAS as alternativas com rigor científico. Retorne APENAS JSON válido."
                )
                q_user = f"""
Crie {per_sec_target} questões de alto rendimento baseadas exclusivamente nesta seção ("{sec.title}"):
{sec_summary_digest}

{extra_ctx[:4000]}

{gold_q_ex}

Retorne um JSON com:
{{
  "questions": [
    {{
      "title": "Rótulo neutro e único do cenário clínico/experimental (ZERO SPOILER)",
      "where_it_fell": "Questão inédita de revisão — {sec.title}",
      "stars": 3,
      "statement": "Enunciado clínico/conceitual completo e fiel às fontes.",
      "correct_letter": "B",
      "alternatives": [
        {{"letter": "A", "text": "Texto A", "is_correct": false, "explanation": "Motivo pelo qual está errada."}},
        {{"letter": "B", "text": "Texto B", "is_correct": true, "explanation": "Motivo pelo qual está correta."}},
        {{"letter": "C", "text": "Texto C", "is_correct": false, "explanation": "Motivo pelo qual está errada."}},
        {{"letter": "D", "text": "Texto D", "is_correct": false, "explanation": "Motivo pelo qual está errada."}}
      ],
      "variations": null,
      "caveat": null
    }}
  ]
}}
"""
                q_json, _, _ = await _call_llm_json(
                    system_prompt=q_sys,
                    user_prompt=q_user,
                    provider="openrouter",
                    cfg=active_cfg,
                    max_tokens=7000,
                )
                area_name, area_color, prio = section_areas.get(sec.id, (sec.title[:35], "area-blue", 2))
                local_qs: list[QuestionItem] = []
                for rq in q_json.get("questions") or []:
                    if not isinstance(rq, dict) or len(rq.get("alternatives") or []) < 2:
                        continue
                    c_let = str(rq.get("correct_letter") or "A").strip().upper()[:1]
                    c_txt = ""
                    alts: list[QuestionAlternative] = []
                    for a in rq.get("alternatives") or []:
                        if not isinstance(a, dict):
                            continue
                        let = str(a.get("letter") or "").strip().upper()[:1]
                        is_c = (let == c_let) or bool(a.get("is_correct"))
                        atxt = str(a.get("text") or "").strip()
                        if is_c:
                            c_txt = atxt
                        alts.append(
                            QuestionAlternative(
                                letter=let,
                                text=atxt,
                                is_correct=is_c,
                                explanation=str(a.get("explanation") or "").strip(),
                            )
                        )
                    local_qs.append(
                        QuestionItem(
                            id="q00",
                            number=0,
                            title=_sanitize_spoiler_title(str(rq.get("title") or f"Revisão de {area_name}"), c_txt),
                            priority=prio,
                            area=area_name,
                            area_color=area_color,
                            where_it_fell=str(rq.get("where_it_fell") or f"Revisão — {sec.title}"),
                            stars=safe_int(rq.get("stars"), 3, 1, 5),
                            badge="solved",
                            review_section_id=sec.id,
                            review_section_title=f"{sec.number}. {sec.title}",
                            statement=str(rq.get("statement") or "").strip(),
                            alternatives=alts,
                            correct_letter=c_let,
                            caveat=str(rq["caveat"]).strip() if rq.get("caveat") else None,
                            variations=str(rq["variations"]).strip() if rq.get("variations") else None,
                        )
                    )
                return local_qs

        authored_lists = await asyncio.gather(
            *(_gen_authored_questions_for_sec(s, ctx) for s, ctx in untested_sections)
        )
        for a_list in authored_lists:
            questions.extend(a_list)

        questions.sort(key=lambda q: (q.priority, q.area, 0 if q.badge is None else 1))
        for new_num, q in enumerate(questions, start=1):
            q.number = new_num
            q.id = f"q{new_num:02d}"

    # ==================== STAGE 4: AGENTIC COVERAGE AUDITOR (GAPS + ANTI-SPOILER) ====================
    notify("Auditando cobertura integral (gaps) e títulos sem spoiler", 86)
    initial_coverage = _compute_coverage_report(bundle, sections)
    gap_fills_count = 0
    extra_divergences: list[SlideDivergence] = []

    if initial_coverage.missing_terms and len(bundle.chunks) >= 3:
        gold_audit = _format_gold_exemplars(
            tool_get_summary_gold_playbook(topic_query="auditoria cobertura lacunas", stage="audit", top_k=1).get("matched_exemplars") or []
        )
        titles_for_review = "\n".join(
            f"- {q.id}: título='{q.title}' | gabarito='{q.correct_letter}'"
            for q in questions[:75]
        )
        sec_ids_desc = "\n".join(f"- {s.id}: {s.number}. {s.title}" for s in sections)

        audit_sys = (
            "Você é o Auditor Final de Qualidade Padrão-Ouro Carbon Medium (pt-BR).\n"
            "Use as ferramentas disponíveis (`search_source_chunks`, `read_exact_page`) sempre que precisar consultar "
            "o contexto exato dos termos faltantes nos arquivos originais, e retorne APENAS JSON válido fechando as lacunas "
            "com bullets 'Complemento — ...' e reescrevendo qualquer título de questão que entregue a resposta."
        )
        audit_user = f"""
Seções do resumo:
{sec_ids_desc}

Termos/conceitos presentes nos arquivos originais que ainda não apareceram literalmente no resumo:
{", ".join(initial_coverage.missing_terms)}

Títulos atuais das questões (verifique se algum entrega o diagnóstico/resposta!):
{titles_for_review or "Nenhuma questão."}

{gold_audit}

Consulte os termos relevantes nas fontes (se forem conceitos técnicos cobráveis, e não ruído de rodapé) e retorne APENAS este JSON:
{{
  "gap_fills": [
    {{
      "section_id": "sec-1",
      "complement_bullet": "Complemento — [Nome do subtema]: explicação fiel com os números/fórmulas/autores encontrados nas fontes."
    }}
  ],
  "rewritten_titles": [
    {{
      "question_id": "q01",
      "safe_title": "Novo título neutro sem spoiler (inclua APENAS questões cujo título atual entregava pista da resposta)"
    }}
  ],
  "extra_divergences": [
    {{
      "source_ref": "Arquivo / página",
      "caveat": "Erro de slide ou divergência adicional detectada",
      "how_to_study": "Orientação prática"
    }}
  ]
}}
"""
        try:
            audit_json = await _call_openrouter_agentic_auditor(
                system_prompt=audit_sys,
                user_prompt=audit_user,
                bundle=bundle,
                index=index,
                cfg=active_cfg,
            )
            sec_by_id = {s.id: s for s in sections}
            for gf in audit_json.get("gap_fills") or []:
                if isinstance(gf, dict) and gf.get("complement_bullet"):
                    target_sec = sec_by_id.get(str(gf.get("section_id") or "")) or sections[-1]
                    bullet_txt = str(gf["complement_bullet"]).strip()
                    if bullet_txt and bullet_txt not in target_sec.bullets:
                        target_sec.bullets.append(bullet_txt)
                        gap_fills_count += 1

            q_by_id = {q.id: q for q in questions}
            for rt in audit_json.get("rewritten_titles") or []:
                if isinstance(rt, dict) and rt.get("question_id") in q_by_id and rt.get("safe_title"):
                    q_by_id[rt["question_id"]].title = str(rt["safe_title"]).strip()

            for ed in audit_json.get("extra_divergences") or []:
                if isinstance(ed, dict) and ed.get("caveat"):
                    extra_divergences.append(
                        SlideDivergence(
                            source_ref=str(ed.get("source_ref") or ""),
                            caveat=str(ed.get("caveat") or ""),
                            how_to_study=str(ed.get("how_to_study") or ""),
                        )
                    )
        except Exception as exc:
            logger.warning("Coverage auditor skipped cleanly: %s", exc)

    final_coverage = _compute_coverage_report(bundle, sections, gap_fills_applied=gap_fills_count)

    # Also promote any question-level gabarito caveats into the master 'Atenção' divergences table!
    divergences = [
        SlideDivergence(
            source_ref=str(d.get("source_ref") or ""),
            caveat=str(d.get("caveat") or ""),
            how_to_study=str(d.get("how_to_study") or ""),
        )
        for d in (outline_json.get("divergences") or [])
        if isinstance(d, dict) and d.get("caveat")
    ] + extra_divergences

    seen_caveats = {d.caveat[:60].lower() for d in divergences}
    for q in questions:
        if q.caveat and q.caveat[:60].lower() not in seen_caveats:
            divergences.append(
                SlideDivergence(
                    source_ref=f"{q.where_it_fell} (Questão {q.number} deste banco)",
                    caveat=q.caveat,
                    how_to_study="Confira o cálculo/conceito demonstrado na justificativa e confirme o critério com o professor.",
                )
            )
            seen_caveats.add(q.caveat[:60].lower())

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

    checklist = [
        str(item)
        for item in (outline_json.get("professor_checklist") or [])
        if str(item).strip()
    ]

    total_vision_pages = sum(r.vision_transcribed_pages for r in bundle.reports)
    total_figs = sum(len(s.figures) for s in sections) + sum(1 for q in questions if q.figure_data_uri)
    fig_disclaimer = (
        f" {total_figs} figura(s) foram extraídas na resolução nativa dos slides/provas originais com legendas descritivas neutras."
        if total_figs > 0
        else ""
    )

    doc = StudySummaryDocument(
        metadata=metadata,
        sections=sections,
        divergences=divergences,
        priorities=priorities,
        questions=questions,
        professor_checklist=checklist,
        sources_report=bundle.reports,
        coverage_report=final_coverage,
        left_out_notes=(
            f"Pipeline Padrão-Ouro OpenRouter ({used_model}) + RAG Híbrido ({index.embed_model}) + MCP Playbook. "
            f"Páginas em imagem transcritas via Vision OCR: {total_vision_pages}. "
            f"Complementos inseridos na auditoria de lacunas: {gap_fills_count}. "
            f"Cobertura final de termos técnicos: {final_coverage.covered_terms}/{final_coverage.total_terms_checked} "
            f"({int(final_coverage.coverage_ratio * 100)}%).{fig_disclaimer}"
        ),
    )
    return doc, used_provider, used_model
