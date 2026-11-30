import json
import logging
import re
import unicodedata
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings, settings

logger = logging.getLogger("bcl.grader")


class OllamaUnavailableError(RuntimeError):
    """Raised when local Ollama is required for discursive grading but is unreachable or fails."""

GraderMode = Literal[
    "ollama_local_rag",
    "openrouter_llm",
    "deterministic_rubric_fallback",
]
AnchorSourceMode = Literal["openrouter_llm", "deterministic_anchor_fallback"]
TutorTone = Literal["patient_mentor", "standard_technical"]

CAUSAL_CONNECTORS: tuple[str, ...] = (
    "porque",
    "por que",
    "pois",
    "portanto",
    "logo",
    "quando",
    "enquanto",
    "gera",
    "causa",
    "evita",
    "permite",
    "impede",
    "forca",
    "obriga",
    "devolve",
    "responde",
    "encaminha",
    "como se",
    "entao",
)

# Curated non-spoiling real-world analogies for Phase 1 & general pretest concepts
CURATED_QUESTION_ANCHORS: dict[str, tuple[str, str]] = {
    "ib_q1": (
        "Imagine o interfone interno de um apartamento (`127.0.0.1`): ele só toca se alguém ligar de dentro do próprio apartamento. Para atender entregadores que chegam pela portaria do prédio (rede externa/container), você precisa ligar a campainha que escuta todas as entradas (`0.0.0.0`).",
        "Com essa imagem do interfone interno versus campainha do prédio, o que acontece quando alguém de fora tenta chamar um serviço restrito ao circuito interno?",
    ),
    "ib_q2": (
        "Pense na diferença entre enviar páginas de um contrato numeradas com aviso de recebimento (onde qualquer página extraviada é reenviada na ordem certa) versus falar no rádio amador sem confirmar se o outro lado ouviu cada palavra.",
        "Para salvar dinheiro ou pedidos em um banco de dados sem perder nenhuma linha, qual desses dois comportamentos de entrega faz sentido?",
    ),
    "ib_q3": (
        "Em uma central telefônica com um único número principal de atendimento, a telefonista não confunde mil ligações simultâneas porque cada chamada combina o número de quem ligou + ramal de origem com o número + ramal de destino.",
        "Qual combinação de informações permite ao sistema diferenciar vários clientes conversando com a mesma porta do servidor?",
    ),
    "http_q1": (
        "Apertar o botão 'Fechar porta' do elevador 3 vezes seguidas deixa a porta fechada uma única vez; já clicar 3 vezes em 'Fazer novo pedido de pizza' sem número de controle pode mandar 3 entregadores para sua casa.",
        "Qual das ações da lista representa 'criar uma nova operação' a cada tentativa em vez de apenas consultar ou definir um estado fixo?",
    ),
    "http_q2": (
        "Enviar uma carta dentro de uma maleta trancada com cadeado combinado previamente impede que qualquer pessoa no caminho veja o endereço da sala interna, os documentos ou o crachá lá dentro — quem olha de fora só vê de qual prédio para qual prédio a maleta está indo.",
        "Se a maleta trancada é fechada antes de colocar a mensagem lá dentro, o que alguém observando a rua consegue ou não ler?",
    ),
    "http_q3": (
        "Em um prédio comercial, ser barrado na catraca porque você está sem crachá ('não sei quem é você') é diferente de passar o crachá, ser reconhecido como visitante, mas a porta da sala do cofre recusar sua entrada ('sei quem é você, mas seu perfil não entra aqui').",
        "Qual par de códigos separa 'falta de identificação' de 'identificado, porém sem permissão'?",
    ),
    "dns_q1": (
        "Na agenda de contatos, você pode salvar o número de telefone direto da sede principal de uma empresa, enquanto para o ramal de atendimento móvel você salva 'ligar para o mesmo destino atual da central de plantão' (um apelido que aponta para outro nome).",
        "Qual tipo de registro aponta direto para um endereço numérico fixo na raiz e qual funciona como apelido para outro nome?",
    ),
    "dns_q2": (
        "Imagine avisar aos correios: 'Não decorem meu endereço antigo por 24 horas; a partir de hoje, confiram meu endereço novo a cada 1 minuto', fazendo esse aviso na véspera da sua mudança de casa.",
        "O que aconteceria com quem anotou seu endereço antigo por 24 horas se você mudasse de casa sem avisar antes para diminuírem o tempo de memória?",
    ),
    "dns_q3": (
        "A placa da rua leva o táxi apenas até a fachada do edifício empresarial; chegando na recepção principal do térreo, é a recepcionista quem olha para qual empresa você veio e encaminha você até a sala 8000 no oitavo andar.",
        "Se a lista de endereços da cidade só informa o prédio e não o andar interno, quem recebe você na entrada padrão e redireciona lá dentro?",
    ),
}


class ConceptBreakdownItem(BaseModel):
    concept_id: str
    label: str
    covered: bool
    evidence_or_gap: str


class BlindSummaryEvaluationResult(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    grader_mode: GraderMode
    model_used: str
    tutor_tone: TutorTone = "standard_technical"
    concept_breakdown: list[ConceptBreakdownItem]
    conceptual_gaps: list[str]
    detected_misconceptions: list[str]
    elaborative_follow_up: str
    mcp_tools_used: list[str] = Field(default_factory=list)
    rag_citations: list[dict[str, Any]] = Field(default_factory=list)


class ConceptualAnchorResult(BaseModel):
    question_id: str
    analogy: str
    guiding_question: str
    source_mode: AnchorSourceMode
    model_used: str


class _LLMStructuredPayload(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    concept_breakdown: list[ConceptBreakdownItem]
    conceptual_gaps: list[str]
    detected_misconceptions: list[str]
    elaborative_follow_up: str

    @field_validator("score", mode="before")
    @classmethod
    def _normalize_score_scale(cls, value: Any) -> float:
        """Normalize local LLM scores if the model replies on a 0-5, 0-10, or 0-100 scale."""
        raw = float(value)
        if raw < 0.0:
            return 0.0
        if raw <= 1.0:
            return round(raw, 4)
        if raw <= 5.0:
            return round(raw / 5.0, 4)
        if raw <= 10.0:
            return round(raw / 10.0, 4)
        if raw <= 100.0:
            return round(raw / 100.0, 4)
        return 1.0


class _LLMAnchorPayload(BaseModel):
    analogy: str
    guiding_question: str


OPENROUTER_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "blind_summary_evaluation",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "score",
                "concept_breakdown",
                "conceptual_gaps",
                "detected_misconceptions",
                "elaborative_follow_up",
            ],
            "properties": {
                "score": {"type": "number", "minimum": 0, "maximum": 1},
                "concept_breakdown": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": [
                            "concept_id",
                            "label",
                            "covered",
                            "evidence_or_gap",
                        ],
                        "properties": {
                            "concept_id": {"type": "string"},
                            "label": {"type": "string"},
                            "covered": {"type": "boolean"},
                            "evidence_or_gap": {"type": "string"},
                        },
                    },
                },
                "conceptual_gaps": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "detected_misconceptions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "elaborative_follow_up": {"type": "string"},
            },
        },
    },
}

OPENROUTER_ANCHOR_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "pretest_conceptual_anchor",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["analogy", "guiding_question"],
            "properties": {
                "analogy": {"type": "string"},
                "guiding_question": {"type": "string"},
            },
        },
    },
}


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    return re.sub(r"\s+", " ", without_accents).strip()


def _reconcile_llm_score(
    structured: _LLMStructuredPayload,
    rubric_json: dict[str, Any],
) -> float:
    """
    Keep numeric score mathematically consistent with concept_breakdown returned by the LLM.
    """
    raw_score = round(min(1.0, max(0.0, structured.score)), 4)
    breakdown = structured.concept_breakdown
    if not breakdown:
        return raw_score

    covered_ids = {item.concept_id for item in breakdown if item.covered}
    if not covered_ids:
        return 0.0

    required_concepts: list[dict[str, Any]] = rubric_json.get(
        "required_concepts", []
    )
    if required_concepts:
        total_weight = sum(float(c.get("weight", 1.0)) for c in required_concepts)
        matched_in_rubric = [
            c for c in required_concepts if str(c.get("concept_id")) in covered_ids
        ]
        rubric_ids = {str(c.get("concept_id")) for c in required_concepts}
        if any(item.concept_id in rubric_ids for item in breakdown):
            covered_weight = sum(
                float(c.get("weight", 1.0)) for c in matched_in_rubric
            )
            ratio = covered_weight / max(total_weight, 1e-6)
            if (
                len(matched_in_rubric) == len(required_concepts)
                and not structured.conceptual_gaps
                and not structured.detected_misconceptions
            ):
                return 1.0
            return round(min(raw_score, min(1.0, ratio + 0.05)), 4)

    ratio = len(covered_ids) / len(breakdown)
    if (
        len(covered_ids) == len(breakdown)
        and not structured.conceptual_gaps
        and not structured.detected_misconceptions
    ):
        return 1.0
    return round(min(raw_score, min(1.0, ratio + 0.05)), 4)


def grade_with_deterministic_rubric(
    *,
    summary_text: str,
    content_json: dict[str, Any],
    rubric_json: dict[str, Any],
    experience_level: str = "beginner",
) -> BlindSummaryEvaluationResult:
    """Evaluate learner self-explanation deterministically against rubric concepts."""
    is_zero = experience_level == "zero"
    tone: TutorTone = "patient_mentor" if is_zero else "standard_technical"
    normalized_summary = _normalize_text(summary_text)
    words = [w for w in normalized_summary.split(" ") if w]
    min_words = int(content_json.get("min_words", 20))
    passing_threshold = float(rubric_json.get("minimum_passing_score", 0.70))
    concepts: list[dict[str, Any]] = rubric_json.get("required_concepts", [])

    if not concepts:
        sufficient = len(words) >= (max(10, min_words // 2) if is_zero else min_words)
        score = 1.0 if sufficient else round(len(words) / max(1, min_words), 4)
        return BlindSummaryEvaluationResult(
            score=score,
            passed=score >= passing_threshold,
            grader_mode="deterministic_rubric_fallback",
            model_used="deterministic-rubric-v1",
            tutor_tone=tone,
            concept_breakdown=[],
            conceptual_gaps=(
                []
                if sufficient
                else [
                    "Você está no caminho certo! Tente contar um pouquinho mais sobre o passo a passo com um exemplo do dia a dia."
                    if is_zero
                    else "Desenvolva a explicação causal com mais profundidade e exemplos concretos."
                ]
            ),
            detected_misconceptions=[],
            elaborative_follow_up=(
                "Pensando no seu cotidiano, o que aconteceria se essa etapa não existisse?"
                if is_zero
                else "Qual falha em produção ocorreria se essa propriedade fosse violada?"
            ),
        )

    earned_weight = 0.0
    total_weight = 0.0
    breakdown: list[ConceptBreakdownItem] = []
    conceptual_gaps: list[str] = []
    missing_labels: list[str] = []

    for concept in concepts:
        weight = float(concept.get("weight", 1.0))
        total_weight += weight
        keywords = [
            _normalize_text(str(kw)) for kw in concept.get("keywords", []) if kw
        ]
        matched_keywords = [
            kw for kw in keywords if kw and kw in normalized_summary
        ]
        covered = len(matched_keywords) > 0

        if covered:
            earned_weight += weight
            breakdown.append(
                ConceptBreakdownItem(
                    concept_id=str(concept["concept_id"]),
                    label=str(concept["label"]),
                    covered=True,
                    evidence_or_gap=(
                        f"Muito bem! Você conectou essa ideia com clareza ({', '.join(matched_keywords[:3])})."
                        if is_zero
                        else f"Conceito articulado (termos identificados: {', '.join(matched_keywords[:3])})."
                    ),
                )
            )
        else:
            gap_desc = str(
                concept.get(
                    "description",
                    f"Faltou explicar: {concept['label']}.",
                )
            )
            friendly_gap = (
                f"Quase lá! Vale acrescentar com suas palavras: {gap_desc}"
                if is_zero
                else gap_desc
            )
            conceptual_gaps.append(friendly_gap)
            missing_labels.append(str(concept["label"]))
            breakdown.append(
                ConceptBreakdownItem(
                    concept_id=str(concept["concept_id"]),
                    label=str(concept["label"]),
                    covered=False,
                    evidence_or_gap=(
                        f"Ponto para explorar sem pressa: {gap_desc}"
                        if is_zero
                        else f"Lacuna conceitual: {gap_desc}"
                    ),
                )
            )

    raw_score = earned_weight / max(total_weight, 1e-6)

    has_causal_link = any(
        conn in normalized_summary for conn in CAUSAL_CONNECTORS
    )
    min_len_floor = max(8, int(min_words * (0.45 if is_zero else 0.6)))
    if len(words) < min_len_floor:
        raw_score *= 0.82 if is_zero else 0.72
        conceptual_gaps.append(
            f"Ótimo rascunho inicial ({len(words)} palavras)! Tente expandir mais uma frase contando o 'porquê' com calma."
            if is_zero
            else f"A explicação está muito telegráfica ({len(words)} palavras); conecte causa e efeito com suas palavras."
        )
    elif not has_causal_link and raw_score > 0.5 and not is_zero:
        raw_score *= 0.88
        conceptual_gaps.append(
            "Explicite os elos de causa e efeito ('por que' / 'como' um mecanismo leva ao resultado)."
        )

    final_score = round(min(1.0, max(0.0, raw_score)), 4)
    passed = final_score >= passing_threshold

    if missing_labels:
        follow_up = (
            f"Você já construiu uma ótima base! Usando uma comparação simples do dia a dia, como '{missing_labels[0]}' ajuda todo esse processo a funcionar?"
            if is_zero
            else f"Por que '{missing_labels[0]}' é indispensável nesse fluxo e o que acontece em produção quando esse ponto falha?"
        )
    else:
        follow_up = (
            "Parabéns! Você explicou todas as peças fundamentais com clareza. Onde você já viu algo parecido acontecendo em um aplicativo que você usa todo dia?"
            if is_zero
            else "Excelente cobertura conceitual. Como você diagnosticaria em logs ou métricas se um desses invariantes quebrasse sob alto tráfego?"
        )

    return BlindSummaryEvaluationResult(
        score=final_score,
        passed=passed,
        grader_mode="deterministic_rubric_fallback",
        model_used="deterministic-rubric-v1",
        tutor_tone=tone,
        concept_breakdown=breakdown,
        conceptual_gaps=conceptual_gaps,
        detected_misconceptions=[],
        elaborative_follow_up=follow_up,
    )


def _build_rag_grading_prompts(
    *,
    summary_text: str,
    node_title: str,
    content_json: dict[str, Any],
    rubric_json: dict[str, Any],
    experience_level: str,
    rag_docs: list[dict[str, Any]] | None = None,
    vocab_ctx: dict[str, Any] | None = None,
) -> tuple[str, str]:
    is_zero = experience_level == "zero"
    prompt_question = str(content_json.get("elaborative_prompt", ""))
    concepts = rubric_json.get("required_concepts", [])
    misconceptions = rubric_json.get("common_misconceptions", [])

    persona_instruction = (
        "IMPORTANTE — MODO PONTO DE PARTIDA ZERO ATIVO: O estudante é iniciante absoluto "
        "(nunca programou antes). Adote um tom de tutor extremamente paciente, acolhedor, "
        "encorajador e livre de jargão intimidador. Valorize genuinamente a intuição cotidiana "
        "que ele acertou, explique eventuais lacunas usando analogias simples da vida real e "
        "faça uma pergunta final gentil que estimule a curiosidade sem assustar.\n"
        if is_zero
        else "Você é um avaliador técnico sênior de Engenharia Backend aplicando o protocolo "
        "de Autoexplicação e Interrogação Elaborativa (Chi et al., 1994).\n"
    )

    rag_block = ""
    if rag_docs:
        formatted_docs = "\n\n".join(
            f"[FONTE OFICIAL {i + 1}: {d.get('source_name', '')} — {d.get('title', '')}]\n{d.get('content', '')}"
            for i, d in enumerate(rag_docs)
        )
        rag_block = (
            "\n\nDOCUMENTAÇÃO OFICIAL RECUPERADA (RAG pgvector) — use para validar precisão técnica sem alucinar:\n"
            f"{formatted_docs}"
        )

    vocab_block = ""
    if vocab_ctx and vocab_ctx.get("taught_terms"):
        vocab_block = (
            f"\nVocabulário já ensinado até a Fase {vocab_ctx.get('max_phase', 0)}: "
            f"{', '.join(str(t) for t in vocab_ctx['taught_terms'][:20])}. "
            "NÃO cobre conceitos de fases futuras que ainda não foram ensinados."
        )

    system_prompt = (
        f"{persona_instruction}"
        "Avalie a resposta aberta do estudante com base na rubrica, no vocabulário já ensinado (MCP) "
        "e na documentação oficial recuperada (RAG). Regras obrigatórias:\n"
        "1. RIGOR ANTI-ALUCINAÇÃO: Se a resposta do estudante for texto aleatório, sem sentido, muito vaga, fora do tema ou não mencionar o mecanismo pedido, atribua OBRIGATORIAMENTE score = 0.0 e covered = false em TODOS os conceitos. NUNCA dê crédito por algo que o aluno não escreveu.\n"
        "2. EVIDÊNCIA CONCRETA: Só marque covered = true quando o texto em learner_blind_summary demonstrar o conceito de fato; cite brevemente o trecho do aluno em evidence_or_gap. Mesmo no Modo Zero (tom acolhedor), seja 100% honesto na nota — gentileza não significa aprovar resposta errada ou vazia.\n"
        "3. NÃO compare por decoreba literal: se o aluno explicou o mecanismo certo com suas próprias palavras ou analogias corretas, dê crédito total.\n"
        "4. NÃO reescreva um texto-padrão idealizado pelo aluno.\n"
        "5. Aponte apenas lacunas conceituais reais em conceptual_gaps e equívocos ou erros técnicos reais em detected_misconceptions (verificados contra a documentação oficial). NUNCA coloque elogios, confirmações de acerto ou observações positivas (ex.: 'O aluno não caiu na armadilha...') em detected_misconceptions; se não houver erro técnico, retorne detected_misconceptions como [].\n"
        "6. Preencha cada item de concept_breakdown (mantendo os mesmos concept_id da rubrica) em português claro.\n"
        "7. Gere uma única pergunta socrática em elaborative_follow_up ('Por que...' ou 'Como...').\n"
        "8. ESCALA E CONSISTÊNCIA DA NOTA: O campo score DEVE ser obrigatoriamente um número decimal entre 0.0 e 1.0 (ex.: 0.0 = sem domínio, 0.5 = parcial, 0.85 = bom, 1.0 = completo). Nunca use escala 0–5, 0–10 ou 0–100. Se todos os conceitos estiverem com covered = true e não houver lacunas nem imprecisões, atribua score = 1.0; se atribuir score < 1.0, explique objetivamente o que faltou ou precisa ser aprofundado em conceptual_gaps (e/ou marque covered = false no conceito correspondente)."
        f"{vocab_block}{rag_block}"
    )

    user_prompt = json.dumps(
        {
            "learner_experience_level": experience_level,
            "node_title": node_title,
            "elaborative_prompt": prompt_question,
            "rubric_required_concepts": concepts,
            "common_misconceptions_to_watch": misconceptions,
            "learner_blind_summary": summary_text,
        },
        ensure_ascii=False,
    )
    return system_prompt, user_prompt


async def _grade_via_ollama_rag(
    *,
    summary_text: str,
    node_title: str,
    content_json: dict[str, Any],
    rubric_json: dict[str, Any],
    experience_level: str,
    active_settings: Settings,
    rag_docs: list[dict[str, Any]] | None = None,
    vocab_ctx: dict[str, Any] | None = None,
    mcp_tools_used: list[str] | None = None,
) -> BlindSummaryEvaluationResult | None:
    """Evaluate open-ended summary using local Ollama (Qwen3 8B) + JSON Schema + RAG + MCP."""
    if not active_settings.prefer_local_ollama or not active_settings.ollama_base_url:
        return None
    base = active_settings.ollama_base_url.rstrip("/")
    is_zero = experience_level == "zero"
    tone: TutorTone = "patient_mentor" if is_zero else "standard_technical"
    passing_threshold = float(rubric_json.get("minimum_passing_score", 0.70))

    try:
        probe_timeout = httpx.Timeout(2.5, connect=0.5)
        chat_timeout = max(float(active_settings.ollama_timeout_seconds), 90.0)
        async with httpx.AsyncClient(timeout=chat_timeout) as client:
            tags_resp = await client.get(f"{base}/api/tags", timeout=probe_timeout)
            if tags_resp.status_code != 200:
                logger.warning("Ollama /api/tags returned HTTP %s", tags_resp.status_code)
                return None
            installed = [
                str(m.get("name", ""))
                for m in (tags_resp.json().get("models") or [])
                if isinstance(m, dict)
            ]
            chosen_model = active_settings.ollama_chat_model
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
                    logger.warning("No chat model installed in Ollama: %s", installed)
                    return None

            system_prompt, user_prompt = _build_rag_grading_prompts(
                summary_text=summary_text,
                node_title=node_title,
                content_json=content_json,
                rubric_json=rubric_json,
                experience_level=experience_level,
                rag_docs=rag_docs,
                vocab_ctx=vocab_ctx,
            )

            chat_resp = await client.post(
                f"{base}/api/chat",
                json={
                    "model": chosen_model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "think": False,
                    "format": OPENROUTER_RESPONSE_SCHEMA["json_schema"]["schema"],
                    "options": {
                        "temperature": 0.0,
                        "num_ctx": 4096,
                    },
                },
            )
            if chat_resp.status_code != 200:
                logger.warning("Ollama /api/chat failed with HTTP %s", chat_resp.status_code)
                return None
            raw_content = chat_resp.json().get("message", {}).get("content", "")
            if not raw_content:
                logger.warning("Ollama returned empty content for grading.")
                return None
            parsed = (
                json.loads(raw_content)
                if isinstance(raw_content, str)
                else raw_content
            )
            structured = _LLMStructuredPayload.model_validate(parsed)
            clamped_score = _reconcile_llm_score(structured, rubric_json)

            return BlindSummaryEvaluationResult(
                score=clamped_score,
                passed=clamped_score >= passing_threshold,
                grader_mode="ollama_local_rag",
                model_used=chosen_model,
                tutor_tone=tone,
                concept_breakdown=structured.concept_breakdown,
                conceptual_gaps=structured.conceptual_gaps,
                detected_misconceptions=structured.detected_misconceptions,
                elaborative_follow_up=structured.elaborative_follow_up,
                mcp_tools_used=list(mcp_tools_used or []),
                rag_citations=_format_rag_citations(rag_docs),
            )
    except Exception as exc:
        logger.warning("Ollama local grading error: %s", exc)
        return None


def _format_rag_citations(
    rag_docs: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    if not rag_docs:
        return []
    return [
        {
            "slug": str(d.get("slug", "")),
            "stack": str(d.get("stack", "")),
            "title": str(d.get("title", "")),
            "source_name": str(d.get("source_name", "")),
            "source_url": str(d.get("source_url", "")),
            "score": float(d.get("score", 0.0)),
        }
        for d in rag_docs
    ]


async def _grade_via_openrouter(
    *,
    summary_text: str,
    node_title: str,
    content_json: dict[str, Any],
    rubric_json: dict[str, Any],
    experience_level: str,
    active_settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    rag_docs: list[dict[str, Any]] | None = None,
    vocab_ctx: dict[str, Any] | None = None,
    mcp_tools_used: list[str] | None = None,
) -> BlindSummaryEvaluationResult:
    """Call OpenRouter Chat Completions API using strict JSON Schema Structured Outputs."""
    is_zero = experience_level == "zero"
    tone: TutorTone = "patient_mentor" if is_zero else "standard_technical"
    passing_threshold = float(rubric_json.get("minimum_passing_score", 0.70))

    system_prompt, user_prompt = _build_rag_grading_prompts(
        summary_text=summary_text,
        node_title=node_title,
        content_json=content_json,
        rubric_json=rubric_json,
        experience_level=experience_level,
        rag_docs=rag_docs,
        vocab_ctx=vocab_ctx,
    )

    request_body: dict[str, Any] = {
        "model": active_settings.openrouter_model,
        "temperature": 0.2 if is_zero else 0.1,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": OPENROUTER_RESPONSE_SCHEMA,
    }

    headers = {
        "Authorization": f"Bearer {active_settings.openrouter_api_key.strip()}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost:3000",
        "X-Title": "Backend Cognitive Lab",
    }
    endpoint = (
        f"{active_settings.openrouter_base_url.rstrip('/')}/chat/completions"
    )

    if http_client is not None:
        resp = await http_client.post(
            endpoint, json=request_body, headers=headers
        )
    else:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                endpoint, json=request_body, headers=headers
            )

    resp.raise_for_status()
    raw_data = resp.json()
    raw_content = raw_data["choices"][0]["message"]["content"]
    parsed_json = (
        json.loads(raw_content) if isinstance(raw_content, str) else raw_content
    )
    structured = _LLMStructuredPayload.model_validate(parsed_json)
    clamped_score = _reconcile_llm_score(structured, rubric_json)

    return BlindSummaryEvaluationResult(
        score=clamped_score,
        passed=clamped_score >= passing_threshold,
        grader_mode="openrouter_llm",
        model_used=str(raw_data.get("model") or active_settings.openrouter_model),
        tutor_tone=tone,
        concept_breakdown=structured.concept_breakdown,
        conceptual_gaps=structured.conceptual_gaps,
        detected_misconceptions=structured.detected_misconceptions,
        elaborative_follow_up=structured.elaborative_follow_up,
        mcp_tools_used=list(mcp_tools_used or []),
        rag_citations=_format_rag_citations(rag_docs),
    )


async def grade_blind_summary(
    *,
    summary_text: str,
    node_title: str,
    content_json: dict[str, Any],
    rubric_json: dict[str, Any],
    experience_level: str = "beginner",
    active_settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
    rag_docs: list[dict[str, Any]] | None = None,
    vocab_ctx: dict[str, Any] | None = None,
    mcp_tools_used: list[str] | None = None,
) -> BlindSummaryEvaluationResult:
    """
    Evaluate a discursive response strictly via Local Ollama + RAG + MCP:
    1. Local Ollama (e.g. qwen3:8b) grounded in RAG + MCP (no keyword-script shortcuts)
    2. OpenRouter Structured Outputs + RAG/MCP (only if user configured an API key)
    3. If prefer_local_ollama is enabled in Desktop/App mode and Ollama is unreachable,
       raise OllamaUnavailableError instead of silently falling back to a keyword script.
    """
    cfg = active_settings or settings

    if http_client is None and cfg.prefer_local_ollama:
        ollama_result = await _grade_via_ollama_rag(
            summary_text=summary_text,
            node_title=node_title,
            content_json=content_json,
            rubric_json=rubric_json,
            experience_level=experience_level,
            active_settings=cfg,
            rag_docs=rag_docs,
            vocab_ctx=vocab_ctx,
            mcp_tools_used=mcp_tools_used,
        )
        if ollama_result is not None:
            return ollama_result

    if cfg.openrouter_api_key.strip():
        try:
            return await _grade_via_openrouter(
                summary_text=summary_text,
                node_title=node_title,
                content_json=content_json,
                rubric_json=rubric_json,
                experience_level=experience_level,
                active_settings=cfg,
                http_client=http_client,
                rag_docs=rag_docs,
                vocab_ctx=vocab_ctx,
                mcp_tools_used=mcp_tools_used,
            )
        except (httpx.HTTPError, KeyError, ValueError):
            pass

    if http_client is None and cfg.prefer_local_ollama and cfg.bcl_desktop_mode:
        raise OllamaUnavailableError(
            f"O modelo local Ollama ({cfg.ollama_chat_model}) não respondeu em {cfg.ollama_base_url}. "
            "Abra o Ollama em Ferramentas do Desenvolvedor (>_) para avaliar respostas discursivas com IA + RAG/MCP "
            "(ou configure uma chave OpenRouter na mesma aba)."
        )

    fallback = grade_with_deterministic_rubric(
        summary_text=summary_text,
        content_json=content_json,
        rubric_json=rubric_json,
        experience_level=experience_level,
    )
    fallback.mcp_tools_used = list(mcp_tools_used or [])
    fallback.rag_citations = _format_rag_citations(rag_docs)
    return fallback


def generate_deterministic_anchor(
    *,
    question_id: str,
    node_title: str,
    question_data: dict[str, Any],
) -> ConceptualAnchorResult:
    """Produce a short, non-spoiling everyday analogy when offline or without LLM."""
    embedded_analogy = question_data.get("anchor_analogy")
    embedded_guiding = question_data.get("anchor_guiding_question")

    if embedded_analogy and embedded_guiding:
        return ConceptualAnchorResult(
            question_id=question_id,
            analogy=str(embedded_analogy),
            guiding_question=str(embedded_guiding),
            source_mode="deterministic_anchor_fallback",
            model_used="deterministic-anchor-v1",
        )

    if question_id in CURATED_QUESTION_ANCHORS:
        analogy, guiding = CURATED_QUESTION_ANCHORS[question_id]
        return ConceptualAnchorResult(
            question_id=question_id,
            analogy=analogy,
            guiding_question=guiding,
            source_mode="deterministic_anchor_fallback",
            model_used="deterministic-anchor-v1",
        )

    return ConceptualAnchorResult(
        question_id=question_id,
        analogy=(
            f"Pense em '{node_title}' como a rotina de um restaurante organizado: "
            "há quem faz o pedido no salão, quem coordena as regras na cozinha e "
            "onde as informações ficam anotadas com segurança para ninguém se perder."
        ),
        guiding_question=(
            "Olhando para as opções com essa cena do restaurante em mente, qual alternativa "
            "descreve melhor onde o problema ou responsabilidade está acontecendo?"
        ),
        source_mode="deterministic_anchor_fallback",
        model_used="deterministic-anchor-v1",
    )


async def generate_conceptual_anchor(
    *,
    question_id: str,
    node_title: str,
    question_data: dict[str, Any],
    active_settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> ConceptualAnchorResult:
    """
    Generate a short real-world analogy for a pretest question without giving away
    the final answer, allowing the learner to still perform active retrieval.
    """
    cfg = active_settings or settings
    if cfg.openrouter_api_key.strip():
        try:
            system_prompt = (
                "Você é um mentor pedagógico especialista em ensinar iniciantes por analogias "
                "(Pretesting Scaffolding). O estudante clicou em 'Não tenho base nisso ainda — me dê uma analogia'.\n"
                "Regras estritas:\n"
                "1. Crie uma analogia curta (2 a 3 frases) do cotidiano (restaurante, correios, prédio, trânsito, caderno) "
                "que explique a intuição por trás do problema.\n"
                "2. PROIBIDO revelar qual alternativa (a, b, c ou d) está certa ou copiar o texto da resposta correta.\n"
                "3. Em guiding_question, faça 1 pergunta curta ajudando o aluno a escolher uma opção por conta própria."
            )
            safe_options = [
                {"text": str(opt.get("text", ""))}
                for opt in question_data.get("options", [])
            ]
            user_prompt = json.dumps(
                {
                    "topic": node_title,
                    "question_prompt": question_data.get("prompt", ""),
                    "concepts_in_options": safe_options,
                },
                ensure_ascii=False,
            )
            request_body: dict[str, Any] = {
                "model": cfg.openrouter_model,
                "temperature": 0.3,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "response_format": OPENROUTER_ANCHOR_SCHEMA,
            }
            headers = {
                "Authorization": f"Bearer {cfg.openrouter_api_key.strip()}",
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost:3000",
                "X-Title": "Backend Cognitive Lab",
            }
            endpoint = f"{cfg.openrouter_base_url.rstrip('/')}/chat/completions"

            if http_client is not None:
                resp = await http_client.post(
                    endpoint, json=request_body, headers=headers
                )
            else:
                async with httpx.AsyncClient(timeout=15.0) as client:
                    resp = await client.post(
                        endpoint, json=request_body, headers=headers
                    )

            resp.raise_for_status()
            raw_data = resp.json()
            raw_content = raw_data["choices"][0]["message"]["content"]
            parsed = (
                json.loads(raw_content)
                if isinstance(raw_content, str)
                else raw_content
            )
            validated = _LLMAnchorPayload.model_validate(parsed)

            # Anti-spoiler check: reject if LLM explicitly names "alternativa X" or "opção X"
            spoiler_pattern = re.compile(
                r"\b(alternativa|opcao|opção)\s+[abcd]\b", re.IGNORECASE
            )
            if not spoiler_pattern.search(validated.analogy):
                return ConceptualAnchorResult(
                    question_id=question_id,
                    analogy=validated.analogy.strip(),
                    guiding_question=validated.guiding_question.strip(),
                    source_mode="openrouter_llm",
                    model_used=str(raw_data.get("model") or cfg.openrouter_model),
                )
        except (httpx.HTTPError, KeyError, ValueError):
            pass

    return generate_deterministic_anchor(
        question_id=question_id,
        node_title=node_title,
        question_data=question_data,
    )
