import base64
import hashlib
import hmac
import json
import random
import uuid
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, settings
from app.mcp_server import (
    tool_get_active_study_context,
    tool_get_allowed_vocabulary,
    tool_search_official_docs,
)

PretestGenProvider = Literal[
    "ollama_local",
    "openrouter_rag",
    "shuffled_seed_fallback",
]

OPTION_LETTERS = ("a", "b", "c", "d")


class GeneratedOption(BaseModel):
    id: str
    text: str


class GeneratedPretestQuestion(BaseModel):
    id: str
    prompt: str
    options: list[GeneratedOption]
    correct_option_id: str
    explanation: str


class _RawAIQuestion(BaseModel):
    prompt: str = Field(min_length=12)
    correct_answer: str = Field(min_length=4)
    distractors: list[str] = Field(min_length=3, max_length=3)
    explanation: str = Field(min_length=10)


class _RawAIPretestPayload(BaseModel):
    questions: list[_RawAIQuestion] = Field(min_length=3, max_length=3)


PRETEST_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["questions"],
    "properties": {
        "questions": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "prompt",
                    "correct_answer",
                    "distractors",
                    "explanation",
                ],
                "properties": {
                    "prompt": {"type": "string"},
                    "correct_answer": {"type": "string"},
                    "distractors": {
                        "type": "array",
                        "minItems": 3,
                        "maxItems": 3,
                        "items": {"type": "string"},
                    },
                    "explanation": {"type": "string"},
                },
            },
        }
    },
}


def sign_pretest_variant_token(
    *,
    unit_id: str,
    answer_key: dict[str, dict[str, str]],
    secret: str | None = None,
) -> str:
    """Create a compact HMAC-signed token so dynamic AI pretest answers can be graded statelessly."""
    key = (secret or settings.jwt_secret_key).encode("utf-8")
    payload_bytes = json.dumps(
        {"unit_id": unit_id, "answer_key": answer_key},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    encoded = base64.urlsafe_b64encode(payload_bytes).decode("ascii")
    sig = hmac.new(key, encoded.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    return f"{encoded}.{sig}"


def verify_pretest_variant_token(
    *,
    token: str,
    expected_unit_id: str,
    secret: str | None = None,
) -> dict[str, dict[str, str]] | None:
    """Verify HMAC signature and return the answer key mapping if valid."""
    if not token or "." not in token:
        return None
    encoded, provided_sig = token.rsplit(".", 1)
    key = (secret or settings.jwt_secret_key).encode("utf-8")
    expected_sig = hmac.new(
        key, encoded.encode("ascii"), hashlib.sha256
    ).hexdigest()[:32]
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    try:
        raw = base64.urlsafe_b64decode(encoded.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        if str(data.get("unit_id")) != str(expected_unit_id):
            return None
        answer_key = data.get("answer_key")
        if not isinstance(answer_key, dict):
            return None
        return answer_key
    except Exception:
        return None


def _randomize_options_for_question(
    *,
    qid: str,
    prompt: str,
    correct_text: str,
    distractor_texts: list[str],
    explanation: str,
    rng: random.Random,
) -> GeneratedPretestQuestion:
    tagged = [(correct_text.strip(), True)] + [
        (d.strip(), False) for d in distractor_texts[:3]
    ]
    rng.shuffle(tagged)
    options: list[GeneratedOption] = []
    correct_letter = "a"
    for idx, (text, is_correct) in enumerate(tagged):
        letter = OPTION_LETTERS[idx]
        options.append(GeneratedOption(id=letter, text=text))
        if is_correct:
            correct_letter = letter
    return GeneratedPretestQuestion(
        id=qid,
        prompt=prompt.strip(),
        options=options,
        correct_option_id=correct_letter,
        explanation=explanation.strip(),
    )


def shuffle_seed_questions(
    seed_questions: list[dict[str, Any]],
) -> list[GeneratedPretestQuestion]:
    """Shuffle both question order and A/B/C/D option positions so the correct letter varies."""
    rng = random.Random()
    copied = list(seed_questions)
    rng.shuffle(copied)
    result: list[GeneratedPretestQuestion] = []
    for q in copied:
        correct_id = str(q.get("correct_option_id", "a"))
        raw_opts = list(q.get("options") or [])
        correct_text = ""
        distractors: list[str] = []
        for opt in raw_opts:
            text = str(opt.get("text", ""))
            if str(opt.get("id")) == correct_id:
                correct_text = text
            else:
                distractors.append(text)
        if not correct_text and raw_opts:
            correct_text = str(raw_opts[0].get("text", ""))
            distractors = [str(o.get("text", "")) for o in raw_opts[1:4]]
        result.append(
            _randomize_options_for_question(
                qid=f"shuf_{uuid.uuid4().hex[:6]}",
                prompt=str(q.get("prompt", "")),
                correct_text=correct_text,
                distractor_texts=distractors,
                explanation=str(q.get("explanation", "")),
                rng=rng,
            )
        )
    return result


async def _generate_via_ollama(
    messages: list[dict[str, str]],
    cfg: Settings,
) -> tuple[_RawAIPretestPayload, str] | None:
    if not cfg.prefer_local_ollama or not cfg.ollama_base_url:
        return None
    base = cfg.ollama_base_url.rstrip("/")
    try:
        probe_timeout = httpx.Timeout(2.0, connect=0.25)
        async with httpx.AsyncClient(timeout=cfg.ollama_timeout_seconds) as client:
            tags_resp = await client.get(f"{base}/api/tags", timeout=probe_timeout)
            if tags_resp.status_code != 200:
                return None
            installed = [
                str(m.get("name", ""))
                for m in (tags_resp.json().get("models") or [])
                if isinstance(m, dict)
            ]
            chosen_model = cfg.ollama_chat_model
            if installed and chosen_model not in installed:
                qwen_match = next(
                    (
                        m
                        for m in installed
                        if "qwen" in m.lower() and "embed" not in m.lower()
                    ),
                    None,
                )
                non_embed = next(
                    (
                        m
                        for m in installed
                        if "embed" not in m.lower() and "bge" not in m.lower()
                    ),
                    None,
                )
                chosen_model = qwen_match or non_embed or ""
                if not chosen_model:
                    return None

            resp = await client.post(
                f"{base}/api/chat",
                json={
                    "model": chosen_model,
                    "messages": messages,
                    "stream": False,
                    "think": False,
                    "format": PRETEST_JSON_SCHEMA,
                    "options": {
                        "temperature": 0.75,
                        "num_ctx": 8192,
                    },
                },
            )
            if resp.status_code != 200:
                return None
            raw = resp.json().get("message", {}).get("content", "")
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            return _RawAIPretestPayload.model_validate(parsed), chosen_model
    except Exception:
        return None


async def _generate_via_openrouter(
    messages: list[dict[str, str]],
    cfg: Settings,
) -> tuple[_RawAIPretestPayload, str] | None:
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
                    "temperature": 0.75,
                    "messages": messages,
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {
                            "name": "pretest_variant_generation",
                            "strict": True,
                            "schema": PRETEST_JSON_SCHEMA,
                        },
                    },
                },
            )
            if resp.status_code != 200:
                return None
            raw = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            return (
                _RawAIPretestPayload.model_validate(parsed),
                cfg.openrouter_model,
            )
    except Exception:
        return None


async def generate_dynamic_pretest_variant(
    session: AsyncSession,
    *,
    unit_id: str,
    node_slug: str,
    node_title: str,
    phase: int,
    seed_questions: list[dict[str, Any]],
    experience_level: str = "zero",
    avoid_prompts: list[str] | None = None,
    cfg: Settings | None = None,
) -> dict[str, Any]:
    """
    Generate 3 fresh, RAG+MCP-grounded pretest questions with randomized A/B/C/D positions.
    Priority: Local Ollama (Qwen3 8B) -> OpenRouter + RAG -> Shuffled seed questions.
    """
    active_cfg = cfg or settings

    # MCP + RAG grounding
    await tool_get_active_study_context(
        session, node_slug=node_slug, unit_type="pretest"
    )
    vocab_ctx = await tool_get_allowed_vocabulary(session, max_phase=phase)
    rag_docs = await tool_search_official_docs(
        session,
        query=f"{node_title} conceitos fundamentais",
        max_phase=phase,
        top_k=3,
    )
    mcp_tools_used = [
        "get_active_study_context",
        "get_allowed_vocabulary",
        "search_official_docs",
    ]

    level_rule = (
        "FASE 0 / INICIANTE DO ZERO: crie situações cotidianas intuitivas (ex.: cinema, banco, loja, aplicativo de música, farmácia, viagem) "
        "SEM exigir jargão técnico prévio. O aluno deve conseguir raciocinar pela intuição."
        if (experience_level == "zero" or phase == 0)
        else "Crie cenários práticos de engenharia backend (produção, APIs, redes) testando intuição causal antes da teoria."
    )

    docs_block = "\n\n".join(
        f"[FONTE {i + 1}: {d['source_name']}]\n{d['content']}"
        for i, d in enumerate(rag_docs)
    )
    avoid_list = [p.strip() for p in (avoid_prompts or []) if p.strip()]
    if not avoid_list:
        avoid_list = [str(q.get("prompt", "")) for q in seed_questions]

    system_prompt = (
        "Você é um designer instrucional criando 3 perguntas INÉDITAS de Pré-teste Diagnóstico em Português do Brasil.\n"
        f"{level_rule}\n"
        "REGRAS OBRIGATÓRIAS:\n"
        "1. NÃO repita nem parafraseie de forma idêntica as perguntas em `avoid_prompts`; mude o cenário/exemplo do mundo real.\n"
        "2. Baseie os conceitos estritamente nas [FONTES OFICIAIS] abaixo e no vocabulário da fase (zero alucinação).\n"
        "3. Para cada pergunta, forneça 1 `correct_answer` clara e 3 `distractors` plausíveis mas claramente incorretos.\n"
        "4. Inclua `explanation` curta explicando o porquê da resposta certa.\n\n"
        f"Vocabulário permitido até a Fase {phase}: {', '.join(vocab_ctx.get('taught_terms', [])[:15])}\n\n"
        f"=== FONTES OFICIAIS (RAG pgvector) ===\n{docs_block}"
    )

    user_prompt = json.dumps(
        {
            "module_title": node_title,
            "phase": phase,
            "experience_level": experience_level,
            "avoid_prompts": avoid_list[:6],
            "seed_topics_reference": [
                str(q.get("prompt", "")) for q in seed_questions
            ],
        },
        ensure_ascii=False,
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    provider: PretestGenProvider = "shuffled_seed_fallback"
    model_used = "shuffled-seed-v1"
    generated: list[GeneratedPretestQuestion] = []

    ollama_res = await _generate_via_ollama(messages, active_cfg)
    raw_payload: _RawAIPretestPayload | None = None
    if ollama_res is not None:
        raw_payload, model_used = ollama_res
        provider = "ollama_local"
    else:
        or_res = await _generate_via_openrouter(messages, active_cfg)
        if or_res is not None:
            raw_payload, model_used = or_res
            provider = "openrouter_rag"

    if raw_payload is not None:
        rng = random.Random()
        for idx, q in enumerate(raw_payload.questions, start=1):
            generated.append(
                _randomize_options_for_question(
                    qid=f"ai_{uuid.uuid4().hex[:6]}_{idx}",
                    prompt=q.prompt,
                    correct_text=q.correct_answer,
                    distractor_texts=q.distractors,
                    explanation=q.explanation,
                    rng=rng,
                )
            )
    else:
        generated = shuffle_seed_questions(seed_questions)

    answer_key = {
        q.id: {
            "prompt": q.prompt,
            "correct_option_id": q.correct_option_id,
            "explanation": q.explanation,
        }
        for q in generated
    }
    variant_token = sign_pretest_variant_token(
        unit_id=unit_id,
        answer_key=answer_key,
        secret=active_cfg.jwt_secret_key,
    )

    # Return public questions (without leaking correct_option_id in the prompt UI, though schema mirrors seed)
    public_questions = [
        {
            "id": q.id,
            "prompt": q.prompt,
            "options": [{"id": o.id, "text": o.text} for o in q.options],
        }
        for q in generated
    ]

    return {
        "unit_id": unit_id,
        "provider": provider,
        "model_used": model_used,
        "mcp_tools_used": mcp_tools_used,
        "variant_token": variant_token,
        "questions": public_questions,
    }
