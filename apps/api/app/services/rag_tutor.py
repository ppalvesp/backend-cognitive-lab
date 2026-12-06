from collections.abc import AsyncIterator
import json
import logging
import re
import unicodedata
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, settings
from app.mcp_server import (
    tool_get_active_study_context,
    tool_get_allowed_vocabulary,
    tool_search_official_docs,
)
from app.models.rag import OfficialDocChunk
from app.schemas.tutor import (
    TutorChatRequest,
    TutorChatResponse,
    TutorCitationRead,
    TutorProvider,
    TutorRuntimeStatusResponse,
)
from app.services.ollama_client import (
    ollama_chat_iter_deltas,
    ollama_chat_stream,
    resolve_ollama_chat_model,
)
from app.services.rag_retriever import ensure_official_docs_seeded

logger = logging.getLogger("bcl.tutor")

_GREETING_PATTERN = re.compile(
    r"^(ola|oi|eae|e ai|fala|salve|bom dia|boa tarde|boa noite|hello|hi|hey|tudo bem|td bem|beleza|obrigado|obrigada|valeu)[!.,? ]*$"
)


class TutorUnavailableError(RuntimeError):
    """Raised in desktop mode when no LLM provider (Ollama/OpenRouter) responds."""


def _is_short_greeting(text: str) -> bool:
    norm = unicodedata.normalize("NFKD", text.strip().lower())
    ascii_text = "".join(ch for ch in norm if not unicodedata.combining(ch))
    ascii_text = re.sub(r"\s+", " ", ascii_text).strip()
    return bool(_GREETING_PATTERN.match(ascii_text))


def _build_follow_up_suggestions(
    focus_term: str | None,
    socratic_mode: bool,
) -> list[str]:
    label = focus_term or "esse conceito"
    if socratic_mode:
        return [
            f"Qual é a regra principal de `{label}` na documentação oficial?",
            f"Me dê um exemplo mínimo de 3 linhas usando `{label}` em outro contexto.",
            f"Qual erro mais comum um iniciante comete com `{label}`?",
        ]
    return [
        f"Me explique `{label}` com outra analogia do cotidiano.",
        f"Mostre um exemplo mínimo de 3 linhas só com `{label}`.",
        f"O que aconteceria se eu removesse ou trocasse `{label}` neste código?",
    ]


def _build_system_prompt(
    *,
    experience_level: str,
    study_ctx: dict[str, Any],
    vocab_ctx: dict[str, Any],
    rag_docs: list[dict[str, Any]],
) -> str:
    socratic = bool(study_ctx.get("evaluative_stage"))
    level_instruction = {
        "zero": (
            "O aluno está PARTINDO DO ZERO ABSOLUTO. Use linguagem acolhedora, frases curtas, "
            "analogias concretas do mundo real e NUNCA assuma jargão não explicado."
        ),
        "beginner": (
            "O aluno é INICIANTE em programação. Seja direto, didático e conecte a sintaxe ao efeito prático."
        ),
        "intermediate": (
            "O aluno já tem base intermediária. Seja preciso sobre comportamento em runtime, "
            "casos de borda e implicações em produção."
        ),
    }.get(experience_level, "Seja claro, didático e objetivo.")

    anti_spoiler = (
        "MODO SOCRÁTICO ATIVO (etapa avaliativa): explique o conceito técnico e a sintaxe com clareza, "
        "mas NUNCA entregue a resposta literal da lacuna, resumo ou alternativa correta do exercício."
        if socratic
        else "Você pode explicar diretamente a linha do código `worked_solution.py` e mostrar mini-exemplos curtos."
    )

    docs_block = "\n\n".join(
        f"[FONTE {idx + 1}: {doc['source_name']} ({doc['title']})]\n{doc['content']}"
        for idx, doc in enumerate(rag_docs)
    )
    matching_lines = "\n".join(study_ctx.get("matching_lines") or []) or "Nenhuma linha específica filtrada."
    card_info = study_ctx.get("glossary_card")
    card_summary = (
        f"Termo: {card_info.get('term')} — {card_info.get('title')}\n"
        f"Resumo atual no card: {card_info.get('explanation')}\n"
        f"Analogia atual: {card_info.get('analogy')}"
        if isinstance(card_info, dict)
        else "Pergunta geral sobre a etapa atual."
    )
    taught_terms = ", ".join(vocab_ctx.get("taught_terms") or []) or "Fundamentos básicos da Fase 0"
    foundations_list = study_ctx.get("foundations") or []
    foundations_text = (
        "\n".join(
            f"- {f.get('concept')}: {f.get('what_is_it')}"
            for f in foundations_list
            if isinstance(f, dict) and f.get("concept")
        )
        or "Consulte o código e as fontes abaixo."
    )

    return (
        "Você é o Tutor Técnico Incisivo do Backend Cognitive Lab.\n"
        "REGRAS ESTRITAS ANTI-ALUCINAÇÃO (RAG + MCP):\n"
        "0. Se o aluno enviar uma saudação ou mensagem conversacional curta (ex.: 'olá', 'oi', 'tudo bem', 'obrigado'), "
        "responda de forma natural, acolhedora e breve em 1–3 frases, mencionando o módulo atual e perguntando qual dúvida ele tem — "
        "NÃO despeje documentação técnica sem que ele tenha perguntado.\n"
        "1. Para dúvidas técnicas, baseie TODAS as afirmações exclusivamente nas [FONTES] da documentação oficial abaixo, nos fundamentos da etapa e no código da etapa.\n"
        "2. Se o aluno perguntar algo fora da documentação recuperada ou que você não possa confirmar pelas fontes, diga isso com transparência.\n"
        "3. Responda sempre em Português do Brasil, em até 150–320 palavras, bem formatado em Markdown (use blocos ```python curtos quando útil) e conclua todas as frases e seções iniciadas.\n"
        f"4. Nível do aluno ({experience_level}): {level_instruction}\n"
        f"5. Vocabulário já ensinado até a Fase {study_ctx.get('phase', 0)}: {taught_terms}. Evite exigir conceitos de fases futuras.\n"
        f"6. {anti_spoiler}\n\n"
        f"=== CONTEXTO MCP DA TELA ===\n"
        f"Módulo: {study_ctx.get('node_title', study_ctx.get('node_slug'))} (Fase {study_ctx.get('phase', 0)})\n"
        f"Etapa: {study_ctx.get('unit_type')}\n"
        f"{card_summary}\n"
        f"Fundamentos ensinados nesta subfase:\n{foundations_text}\n"
        f"Linhas em foco:\n{matching_lines}\n"
        f"Código visível na tela:\n```python\n{study_ctx.get('code_excerpt', '')}\n```\n\n"
        f"=== DOCUMENTAÇÃO OFICIAL RECUPERADA (RAG) ===\n{docs_block or 'Nenhuma documentação necessária para saudação inicial.'}"
    )


async def _try_ollama_chat(
    messages: list[dict[str, str]],
    cfg: Settings,
) -> tuple[str, str] | None:
    if not cfg.prefer_local_ollama or not cfg.ollama_base_url:
        return None
    try:
        chosen_model = await resolve_ollama_chat_model(
            cfg.ollama_base_url,
            cfg.ollama_chat_model,
        )
        if not chosen_model:
            return None

        content = await ollama_chat_stream(
            base_url=cfg.ollama_base_url,
            model=chosen_model,
            messages=messages,
            temperature=0.2,
            num_ctx=8192,
            num_predict=1200,
            read_timeout_seconds=max(float(cfg.ollama_timeout_seconds), 90.0),
        )
        if content:
            return content, chosen_model
        logger.warning("Ollama tutor /api/chat returned empty content for model %s", chosen_model)
    except Exception as exc:
        logger.warning("Ollama tutor /api/chat error (%s): %s", type(exc).__name__, exc)
        return None
    return None


async def _try_openrouter_chat(
    messages: list[dict[str, str]],
    cfg: Settings,
) -> tuple[str, str] | None:
    if not cfg.openrouter_api_key.strip():
        return None
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{cfg.openrouter_base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {cfg.openrouter_api_key.strip()}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": cfg.openrouter_model,
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 1200,
                },
            )
            if resp.status_code != 200:
                return None
            choices = resp.json().get("choices") or []
            if not choices:
                return None
            content = (
                choices[0].get("message", {}).get("content", "").strip()
            )
            if content:
                return content, cfg.openrouter_model
    except Exception:
        return None
    return None


def _build_deterministic_rag_answer(
    *,
    question: str,
    study_ctx: dict[str, Any],
    rag_docs: list[dict[str, Any]],
) -> str:
    """Zero-hallucination offline fallback grounded strictly on retrieved official doc chunks."""
    if _is_short_greeting(question):
        module_label = study_ctx.get("node_title") or study_ctx.get("node_slug") or "este módulo"
        return (
            f"Olá! 👋 Estou acompanhando você em **{module_label}**. "
            "Qual conceito, termo ou linha de código você gostaria de entender agora?"
        )

    parts: list[str] = []
    card = study_ctx.get("glossary_card")
    matching_lines = study_ctx.get("matching_lines") or []

    if isinstance(card, dict) and card.get("term"):
        parts.append(
            f"### Sobre `{card['term']}` ({card.get('title', 'Conceito em foco')})\n"
            f"{card.get('explanation', '')}"
        )
        if matching_lines and not study_ctx.get("evaluative_stage"):
            parts.append(
                f"**Onde aparece neste código:**\n```python\n{matching_lines[0]}\n```"
            )

    if rag_docs:
        top_doc = rag_docs[0]
        parts.append(
            f"**O que diz a documentação oficial ({top_doc['source_name']}):**\n"
            f"{top_doc['content']}"
        )
    else:
        parts.append(
            f"Para a sua pergunta (*\"{question}\"*), consulte os termos destacados do módulo atual."
        )

    if isinstance(card, dict) and card.get("analogy"):
        parts.append(f"💡 **Âncora mental:** {card['analogy']}")

    return "\n\n".join(parts)


async def answer_tutor_question(
    session: AsyncSession,
    *,
    payload: TutorChatRequest,
    experience_level: str = "zero",
    cfg: Settings | None = None,
) -> TutorChatResponse:
    active_cfg = cfg or settings
    mcp_tools_used: list[str] = []

    # 1. MCP Tool: Active Study Context
    study_ctx = await tool_get_active_study_context(
        session,
        node_slug=payload.node_slug,
        unit_type=payload.unit_type,
        focus_term=payload.focus_term,
    )
    mcp_tools_used.append("get_active_study_context")

    # 2. MCP Tool: Allowed Vocabulary up to current subphase prerequisites
    phase = int(study_ctx.get("phase", 0))
    vocab_ctx = await tool_get_allowed_vocabulary(
        session,
        max_phase=phase,
        node_slug=payload.node_slug,
    )
    mcp_tools_used.append("get_allowed_vocabulary")

    # 3. MCP Tool: Hybrid pgvector Official Docs Retrieval (skip unnecessary VRAM swap on pure greetings)
    is_greeting = _is_short_greeting(payload.question) and not payload.focus_term
    if is_greeting:
        rag_docs: list[dict[str, Any]] = []
    else:
        rag_docs = await tool_search_official_docs(
            session,
            query=payload.question,
            focus_term=payload.focus_term,
            max_phase=phase,
            allowed_node_slugs=vocab_ctx.get("allowed_node_slugs"),
            top_k=3,
        )
        mcp_tools_used.append("search_official_docs")

    system_prompt = _build_system_prompt(
        experience_level=experience_level,
        study_ctx=study_ctx,
        vocab_ctx=vocab_ctx,
        rag_docs=rag_docs,
    )

    chat_messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt}
    ]
    for turn in payload.history[-6:]:
        chat_messages.append({"role": turn.role, "content": turn.content})
    chat_messages.append({"role": "user", "content": payload.question})

    provider: TutorProvider = "deterministic_rag"
    model_used = "pgvector-grounded-synthesis"
    answer_text = ""

    # Priority 1: Local Ollama (Qwen3 8B)
    ollama_res = await _try_ollama_chat(chat_messages, active_cfg)
    if ollama_res is not None:
        answer_text, model_used = ollama_res
        provider = "ollama_local"
    else:
        # Priority 2: OpenRouter + Local RAG + MCP Grounding
        or_res = await _try_openrouter_chat(chat_messages, active_cfg)
        if or_res is not None:
            answer_text, model_used = or_res
            provider = "openrouter_rag"
        elif active_cfg.bcl_desktop_mode:
            raise TutorUnavailableError(
                f"O modelo local Ollama ({active_cfg.ollama_chat_model}) não respondeu a tempo ou está offline. "
                "Verifique se o Ollama está rodando na aba de Desenvolvedor (>_) ou tente enviar novamente."
            )
        else:
            # Priority 3: Deterministic Offline RAG Synthesis (non-desktop / tests)
            answer_text = _build_deterministic_rag_answer(
                question=payload.question,
                study_ctx=study_ctx,
                rag_docs=rag_docs,
            )

    socratic = bool(study_ctx.get("evaluative_stage"))
    citations = [
        TutorCitationRead(
            slug=str(doc["slug"]),
            stack=str(doc["stack"]),
            title=str(doc["title"]),
            source_name=str(doc["source_name"]),
            source_url=str(doc["source_url"]),
            score=float(doc["score"]),
        )
        for doc in rag_docs
    ]

    return TutorChatResponse(
        answer=answer_text,
        provider=provider,
        model_used=model_used,
        socratic_mode=socratic,
        mcp_tools_used=mcp_tools_used,
        citations=citations,
        follow_up_suggestions=_build_follow_up_suggestions(
            payload.focus_term, socratic
        ),
    )


def _format_sse_event(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def _iter_ollama_tutor_deltas(
    messages: list[dict[str, str]],
    model_name: str,
    cfg: Settings,
) -> AsyncIterator[str]:
    async for delta in ollama_chat_iter_deltas(
        base_url=cfg.ollama_base_url,
        model=model_name,
        messages=messages,
        temperature=0.2,
        num_ctx=8192,
        num_predict=1200,
        read_timeout_seconds=max(float(cfg.ollama_timeout_seconds), 90.0),
    ):
        if delta:
            yield delta


async def _iter_openrouter_tutor_deltas(
    messages: list[dict[str, str]],
    cfg: Settings,
) -> AsyncIterator[str]:
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=8.0)) as client:
        async with client.stream(
            "POST",
            f"{cfg.openrouter_base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {cfg.openrouter_api_key.strip()}",
                "Content-Type": "application/json",
            },
            json={
                "model": cfg.openrouter_model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 1200,
                "stream": True,
            },
        ) as resp:
            resp.raise_for_status()
            async for raw_line in resp.aiter_lines():
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                piece = json.loads(data_str)
                choices = piece.get("choices") or []
                if choices:
                    delta_txt = (choices[0].get("delta") or {}).get("content")
                    if delta_txt:
                        yield str(delta_txt)


async def prepare_tutor_sse_stream(
    session: AsyncSession,
    *,
    payload: TutorChatRequest,
    experience_level: str = "zero",
    cfg: Settings | None = None,
) -> AsyncIterator[str]:
    """
    Gather MCP + RAG context, verify provider availability upfront (raising
    TutorUnavailableError -> HTTP 503 in desktop mode when offline), and return
    an SSE event generator yielding `meta`, `delta`, and `done` events.
    """
    active_cfg = cfg or settings
    mcp_tools_used: list[str] = []

    study_ctx = await tool_get_active_study_context(
        session,
        node_slug=payload.node_slug,
        unit_type=payload.unit_type,
        focus_term=payload.focus_term,
    )
    mcp_tools_used.append("get_active_study_context")

    phase = int(study_ctx.get("phase", 0))
    vocab_ctx = await tool_get_allowed_vocabulary(
        session,
        max_phase=phase,
        node_slug=payload.node_slug,
    )
    mcp_tools_used.append("get_allowed_vocabulary")

    is_greeting = _is_short_greeting(payload.question) and not payload.focus_term
    if is_greeting:
        rag_docs: list[dict[str, Any]] = []
    else:
        rag_docs = await tool_search_official_docs(
            session,
            query=payload.question,
            focus_term=payload.focus_term,
            max_phase=phase,
            allowed_node_slugs=vocab_ctx.get("allowed_node_slugs"),
            top_k=3,
        )
        mcp_tools_used.append("search_official_docs")

    system_prompt = _build_system_prompt(
        experience_level=experience_level,
        study_ctx=study_ctx,
        vocab_ctx=vocab_ctx,
        rag_docs=rag_docs,
    )

    chat_messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt}
    ]
    for turn in payload.history[-6:]:
        chat_messages.append({"role": turn.role, "content": turn.content})
    chat_messages.append({"role": "user", "content": payload.question})

    socratic = bool(study_ctx.get("evaluative_stage"))
    citations = [
        TutorCitationRead(
            slug=str(doc["slug"]),
            stack=str(doc["stack"]),
            title=str(doc["title"]),
            source_name=str(doc["source_name"]),
            source_url=str(doc["source_url"]),
            score=float(doc["score"]),
        )
        for doc in rag_docs
    ]
    suggestions = _build_follow_up_suggestions(payload.focus_term, socratic)

    chosen_provider: TutorProvider = "deterministic_rag"
    chosen_model = "pgvector-grounded-synthesis"
    first_delta = ""
    live_gen: AsyncIterator[str] | None = None

    # 1. Try local Ollama streaming (prime first delta to confirm health)
    if active_cfg.prefer_local_ollama and active_cfg.ollama_base_url:
        try:
            resolved_model = await resolve_ollama_chat_model(
                active_cfg.ollama_base_url,
                active_cfg.ollama_chat_model,
            )
            if resolved_model:
                candidate = _iter_ollama_tutor_deltas(
                    chat_messages, resolved_model, active_cfg
                )
                try:
                    first_delta = await anext(candidate)
                    live_gen = candidate
                    chosen_provider = "ollama_local"
                    chosen_model = resolved_model
                except Exception:
                    await candidate.aclose()  # type: ignore[attr-defined]
        except Exception as exc:
            logger.warning("Ollama SSE tutor init failed (%s): %s", type(exc).__name__, exc)

    # 2. Try OpenRouter SSE streaming
    if live_gen is None and active_cfg.openrouter_api_key.strip():
        candidate_or = _iter_openrouter_tutor_deltas(chat_messages, active_cfg)
        try:
            first_delta = await anext(candidate_or)
            live_gen = candidate_or
            chosen_provider = "openrouter_rag"
            chosen_model = active_cfg.openrouter_model
        except Exception:
            await candidate_or.aclose()  # type: ignore[attr-defined]

    # 3. Desktop mode surfaces 503 if neither live provider is reachable
    if live_gen is None and active_cfg.bcl_desktop_mode:
        raise TutorUnavailableError(
            f"O modelo local Ollama ({active_cfg.ollama_chat_model}) não respondeu a tempo ou está offline. "
            "Verifique se o Ollama está rodando na aba de Desenvolvedor (>_) ou tente enviar novamente."
        )

    fallback_text = (
        ""
        if live_gen is not None
        else _build_deterministic_rag_answer(
            question=payload.question,
            study_ctx=study_ctx,
            rag_docs=rag_docs,
        )
    )

    citations_json = [c.model_dump() for c in citations]

    async def _event_generator() -> AsyncIterator[str]:
        yield _format_sse_event(
            {
                "type": "meta",
                "provider": chosen_provider,
                "model_used": chosen_model,
                "socratic_mode": socratic,
                "mcp_tools_used": mcp_tools_used,
                "citations": citations_json,
                "follow_up_suggestions": suggestions,
            }
        )

        collected: list[str] = []
        if live_gen is not None:
            try:
                if first_delta:
                    collected.append(first_delta)
                    yield _format_sse_event({"type": "delta", "content": first_delta})
                async for delta in live_gen:
                    collected.append(delta)
                    yield _format_sse_event({"type": "delta", "content": delta})
            except Exception as exc:
                logger.warning("Tutor SSE mid-stream interruption: %s", exc)
            finally:
                await live_gen.aclose()  # type: ignore[attr-defined]
        else:
            # Emit deterministic RAG answer in smooth paragraphs/chunks
            paragraphs = fallback_text.split("\n\n")
            for idx, para in enumerate(paragraphs):
                piece = para if idx == 0 else f"\n\n{para}"
                collected.append(piece)
                yield _format_sse_event({"type": "delta", "content": piece})

        final_answer = "".join(collected).strip()
        yield _format_sse_event(
            {
                "type": "done",
                "answer": final_answer,
                "provider": chosen_provider,
                "model_used": chosen_model,
                "socratic_mode": socratic,
                "mcp_tools_used": mcp_tools_used,
                "citations": citations_json,
                "follow_up_suggestions": suggestions,
            }
        )

    return _event_generator()


async def inspect_tutor_runtime_status(
    session: AsyncSession,
    cfg: Settings | None = None,
) -> TutorRuntimeStatusResponse:
    active_cfg = cfg or settings
    await ensure_official_docs_seeded(session)
    chunk_count = int(
        (await session.execute(select(func.count(OfficialDocChunk.id)))).scalar_one()
    )

    installed_models: list[str] = []
    ollama_reachable = False
    if active_cfg.ollama_base_url:
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(2.0, connect=0.25)
            ) as client:
                resp = await client.get(
                    f"{active_cfg.ollama_base_url.rstrip('/')}/api/tags"
                )
                if resp.status_code == 200:
                    ollama_reachable = True
                    installed_models = [
                        str(m.get("name", ""))
                        for m in (resp.json().get("models") or [])
                        if isinstance(m, dict) and m.get("name")
                    ]
        except Exception:
            ollama_reachable = False

    if ollama_reachable and installed_models:
        active_provider: TutorProvider = "ollama_local"
    elif active_cfg.openrouter_api_key.strip():
        active_provider = "openrouter_rag"
    else:
        active_provider = "deterministic_rag"

    return TutorRuntimeStatusResponse(
        ollama_reachable=ollama_reachable,
        ollama_base_url=active_cfg.ollama_base_url,
        configured_chat_model=active_cfg.ollama_chat_model,
        configured_embed_model=active_cfg.ollama_embed_model,
        installed_ollama_models=installed_models,
        active_provider=active_provider,
        indexed_doc_chunks=chunk_count,
        mcp_server_name="backend-cognitive-lab-mcp",
        mcp_tools=[
            "get_active_study_context",
            "get_allowed_vocabulary",
            "search_official_docs",
        ],
    )
