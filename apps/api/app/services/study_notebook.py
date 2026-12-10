"""
Exportable Personal Study Notebook (Markdown & PDF) for Backend Cognitive Lab.

Consolidates studied Foundations from Zero, engineering invariants, the learner's
own Blind Summaries written from memory, and mapped LearnerDoubt items grouped by
Phase and Subphase. Reuses `summary_renderer.py` for 2-pass editorial PDF layout.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
import re
from typing import Any
import uuid

import pymupdf
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.progress import AttemptLog, LearnerDoubt, UserCardState
from app.models.roadmap import LearningUnit, RoadmapNode
from app.models.user import User
from app.schemas.study_summary import (
    CoverageGapReport,
    PriorityItem,
    QuestionAlternative,
    QuestionItem,
    SlideDivergence,
    SourceFileReport,
    StudySummaryDocument,
    SummaryMetadata,
    SummarySection,
    SummarySubsection,
)
from app.services.summary_renderer import (
    render_summary_html,
    render_summary_pdf_two_pass,
)

PHASE_TITLES: dict[int, str] = {
    0: "Fase 0 — Fundações Mentais (Ponto de Partida Zero)",
    1: "Fase 1 — Web, Redes e Fundamentos Backend",
    2: "Fase 2 — Persistência Relacional, SQL e Performance",
    3: "Fase 3 — APIs Seguras, Testes, Containers e Observabilidade",
    4: "Fase 4 — Sistemas Distribuídos, Mensageria e Resiliência",
    5: "Fase 5 — Engenharia de IA, RAG, Agentes e MCP",
}


def _plain_pdf_text(text: str) -> str:
    """Strip inline Markdown markers (`**bold**` and `` `code` ``) for HTML-escaped PDF output."""
    if not text:
        return ""
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", str(text))
    return cleaned.replace("`", "").strip()


def _fallback_pdf_from_markdown(markdown_text: str) -> bytes:
    """Pure-PyMuPDF fallback in case headless Chromium is unavailable on a host."""
    pdf = pymupdf.open()
    try:
        lines = markdown_text.splitlines()
        chunk_size = 46
        for start in range(0, max(1, len(lines)), chunk_size):
            page = pdf.new_page(width=595, height=842)
            block = "\n".join(lines[start : start + chunk_size])
            rect = pymupdf.Rect(42, 42, 553, 800)
            page.insert_textbox(
                rect,
                block,
                fontsize=9.5,
                fontname="helv",
                color=(0.09, 0.14, 0.23),
            )
        return pdf.tobytes()
    finally:
        pdf.close()


async def build_learner_notebook_bundle(
    session: AsyncSession,
    user: User,
) -> tuple[str, StudySummaryDocument]:
    """Build both the Markdown text and the structured `StudySummaryDocument` for `user`."""
    nodes_res = await session.execute(
        select(RoadmapNode)
        .options(selectinload(RoadmapNode.learning_units))
        .order_by(
            RoadmapNode.phase.asc(),
            RoadmapNode.position_y.asc(),
            RoadmapNode.position_x.asc(),
        )
    )
    all_nodes = list(nodes_res.scalars().all())

    attempts_res = await session.execute(
        select(AttemptLog)
        .where(AttemptLog.user_id == user.id)
        .order_by(AttemptLog.created_at.desc())
    )
    attempts = list(attempts_res.scalars().all())

    cards_res = await session.execute(
        select(UserCardState).where(UserCardState.user_id == user.id)
    )
    card_states = list(cards_res.scalars().all())

    doubts_res = await session.execute(
        select(LearnerDoubt)
        .where(LearnerDoubt.user_id == user.id)
        .order_by(
            LearnerDoubt.phase.asc(),
            LearnerDoubt.occurrences.desc(),
            LearnerDoubt.last_seen_at.desc(),
        )
    )
    doubts = list(doubts_res.scalars().all())

    unit_to_node_id: dict[uuid.UUID, uuid.UUID] = {}
    for node in all_nodes:
        for u in node.learning_units:
            unit_to_node_id[u.id] = node.id

    studied_node_ids: set[uuid.UUID] = set()
    attempts_by_unit: dict[uuid.UUID, list[AttemptLog]] = defaultdict(list)
    for att in attempts:
        attempts_by_unit[att.unit_id].append(att)
        nid = unit_to_node_id.get(att.unit_id)
        if nid is not None:
            studied_node_ids.add(nid)

    for cs in card_states:
        nid = unit_to_node_id.get(cs.unit_id)
        if nid is not None:
            studied_node_ids.add(nid)

    doubts_by_slug: dict[str, list[LearnerDoubt]] = defaultdict(list)
    for d in doubts:
        doubts_by_slug[d.node_slug].append(d)

    for node in all_nodes:
        if node.slug in doubts_by_slug:
            studied_node_ids.add(node.id)

    is_starter_fallback = False
    target_nodes = [n for n in all_nodes if n.id in studied_node_ids]
    if not target_nodes and all_nodes:
        is_starter_fallback = True
        preferred_slug = (
            "web-real-life" if user.experience_level == "zero" else "internet-basics"
        )
        starter = next((n for n in all_nodes if n.slug == preferred_slug), all_nodes[0])
        target_nodes = [starter]

    now_str = datetime.now(UTC).strftime("%d/%m/%Y")
    open_doubts = [d for d in doubts if d.status == "open"]
    resolved_doubts = [d for d in doubts if d.status == "resolved"]

    blind_summaries_count = 0
    for node in target_nodes:
        blind_u = next(
            (u for u in node.learning_units if u.unit_type == "blind_summary"),
            None,
        )
        if blind_u and attempts_by_unit.get(blind_u.id):
            blind_summaries_count += 1

    # ── Build Markdown + PDF SummarySections simultaneously ─────────────
    md_lines: list[str] = [
        "# Caderno de Estudos — Backend Cognitive Lab",
        "",
        f"- **Estudante:** {user.name} (`{user.experience_level}`)",
        f"- **Exportado em:** {now_str}",
        f"- **Subfases consolidadas:** {0 if is_starter_fallback else len(target_nodes)}",
        f"- **Resumos Cegos registrados:** {blind_summaries_count}",
        f"- **Dúvidas mapeadas:** {len(open_doubts)} em aberto · {len(resolved_doubts)} resolvidas",
        "",
    ]
    if is_starter_fallback:
        md_lines.extend(
            [
                "> **Nota:** Você ainda não concluiu exercícios avaliados. Abaixo está o guia inicial de Fundamentos da sua primeira subfase recomendada!",
                "",
            ]
        )

    sections: list[SummarySection] = []
    priorities: list[PriorityItem] = []
    divergences: list[SlideDivergence] = []
    questions: list[QuestionItem] = []
    q_counter = 1

    current_phase: int | None = None
    for idx, node in enumerate(target_nodes, start=1):
        if node.phase != current_phase:
            current_phase = node.phase
            phase_heading = PHASE_TITLES.get(node.phase, f"Fase {node.phase}")
            md_lines.extend([f"## {phase_heading}", ""])

        md_lines.extend([f"### {idx}. {node.title} (`{node.slug}`)", ""])
        md_lines.extend([node.description, ""])

        units_by_type: dict[str, LearningUnit] = {
            u.unit_type: u for u in node.learning_units
        }
        worked = units_by_type.get("worked_example")
        blind = units_by_type.get("blind_summary")
        debug_u = units_by_type.get("debug_challenge")
        pretest_u = units_by_type.get("pretest")

        foundations: list[dict[str, Any]] = (
            list(worked.content_json.get("foundations") or []) if worked else []
        )
        invariants: list[str] = (
            list(worked.content_json.get("key_invariants") or []) if worked else []
        )
        node_doubts = doubts_by_slug.get(node.slug, [])
        node_open_doubts = [d for d in node_doubts if d.status == "open"]

        subsections: list[SummarySubsection] = []

        # 1. Foundations from Zero
        if foundations:
            md_lines.append("#### Fundamentos do Zero")
            f_bullets_pdf: list[str] = []
            for f_item in foundations:
                concept = str(f_item.get("concept") or "").strip()
                what = str(f_item.get("what_is_it") or "").strip()
                analogy = str(f_item.get("everyday_analogy") or "").strip()
                md_lines.append(f"- **{concept}:** {what}")
                if analogy:
                    md_lines.append(f"  - *Analogia:* {analogy}")
                pdf_bullet = f"{_plain_pdf_text(concept)}: {_plain_pdf_text(what)}"
                if analogy:
                    pdf_bullet += f" (Analogia: {_plain_pdf_text(analogy)})"
                f_bullets_pdf.append(pdf_bullet)
            md_lines.append("")
            subsections.append(
                SummarySubsection(
                    title="Fundamentos do Zero",
                    bullets=f_bullets_pdf,
                )
            )

        # 2. Engineering Invariants
        if invariants:
            md_lines.append("#### Invariantes de Engenharia")
            for inv in invariants:
                md_lines.append(f"- {inv}")
            md_lines.append("")
            subsections.append(
                SummarySubsection(
                    title="Invariantes de Engenharia",
                    bullets=[_plain_pdf_text(inv) for inv in invariants],
                )
            )

        # 3. Learner's Blind Summary (Self-Explanation from memory)
        blind_attempts = attempts_by_unit.get(blind.id, []) if blind else []
        latest_blind = blind_attempts[0] if blind_attempts else None
        best_blind = (
            max(blind_attempts, key=lambda a: a.score) if blind_attempts else None
        )
        chosen_blind = best_blind or latest_blind
        if chosen_blind is not None:
            summary_txt = str(
                chosen_blind.user_answer.get("summary_text") or ""
            ).strip()
            score_pct = round(chosen_blind.score * 100)
            status_lbl = "Aprovado" if chosen_blind.is_correct else "Em evolução"
            fb = chosen_blind.ai_feedback or {}
            gaps = [str(g) for g in (fb.get("conceptual_gaps") or []) if g]

            md_lines.append(
                f"#### Meu Resumo Cego ({score_pct}% · {status_lbl})"
            )
            if summary_txt:
                md_lines.append(f"> {summary_txt}")
            if gaps:
                md_lines.append("")
                md_lines.append("**Lacunas apontadas para reforçar:**")
                for g in gaps:
                    md_lines.append(f"- {g}")
            md_lines.append("")

            subsections.append(
                SummarySubsection(
                    title=f"Meu Resumo Cego ({score_pct}% · {status_lbl})",
                    paragraphs=(
                        [_plain_pdf_text(summary_txt)] if summary_txt else []
                    ),
                    bullets=[
                        f"Reforçar: {_plain_pdf_text(g)}" for g in gaps
                    ],
                )
            )

        # 4. Learner Doubts & Personal Notes on this Subphase
        warnings_pdf: list[str] = []
        if node_doubts:
            md_lines.append("#### Dúvidas e Pontos de Atenção")
            d_bullets_pdf: list[str] = []
            for d in node_doubts:
                st_tag = "EM ABERTO" if d.status == "open" else "RESOLVIDA"
                line = f"- **[{st_tag}] {d.concept_label}** ({d.exercise_label} · {d.occurrences}x): {d.detail}"
                md_lines.append(line)
                if d.personal_note:
                    md_lines.append(f"  - *Minha anotação:* {d.personal_note}")

                pdf_line = (
                    f"[{st_tag}] {_plain_pdf_text(d.concept_label)} "
                    f"({d.occurrences}x em {_plain_pdf_text(d.exercise_label)}): "
                    f"{_plain_pdf_text(d.detail)}"
                )
                if d.personal_note:
                    pdf_line += f" — Nota pessoal: {_plain_pdf_text(d.personal_note)}"
                d_bullets_pdf.append(pdf_line)

                if d.status == "open":
                    warnings_pdf.append(
                        f"{_plain_pdf_text(d.concept_label)}: {_plain_pdf_text(d.detail)}"
                    )
                    divergences.append(
                        SlideDivergence(
                            source_ref=f"Fase {node.phase} · {node.title}",
                            caveat=_plain_pdf_text(d.concept_label),
                            how_to_study=_plain_pdf_text(
                                d.personal_note or d.detail
                            ),
                        )
                    )
            md_lines.append("")
            subsections.append(
                SummarySubsection(
                    title="Dúvidas e Pontos de Atenção Mapeados",
                    bullets=d_bullets_pdf,
                )
            )

        sec_id = f"sec-{node.slug}"
        prio_level = (
            1
            if any(d.occurrences >= 2 for d in node_open_doubts)
            else (2 if node_open_doubts else 3)
        )
        priorities.append(
            PriorityItem(
                priority=prio_level,
                theme=f"Fase {node.phase} · {node.title}",
                presence=(
                    f"{len(node_open_doubts)} dúvida(s) aberta(s)"
                    if node_open_doubts
                    else "Subfase estudada"
                ),
                justification=(
                    "Revisar lacunas recorrentes antes de avançar."
                    if prio_level == 1
                    else (
                        "Consolidar pontos em aberto na fila FSRS."
                        if prio_level == 2
                        else "Manter retenção espaçada em dia."
                    )
                ),
            )
        )

        source_note_parts = [
            PHASE_TITLES.get(node.phase, f"Fase {node.phase}"),
            f"Slug: {node.slug}",
        ]
        if chosen_blind is not None:
            source_note_parts.append(
                f"Resumo Cego: {round(chosen_blind.score * 100)}%"
            )
        if node_open_doubts:
            source_note_parts.append(
                f"{len(node_open_doubts)} dúvida(s) em aberto"
            )

        sections.append(
            SummarySection(
                id=sec_id,
                number=idx,
                title=f"Fase {node.phase} · {node.title}",
                source_note=" · ".join(source_note_parts),
                paragraphs=[_plain_pdf_text(node.description)],
                subsections=subsections,
                warnings=warnings_pdf[:3],
                what_usually_falls=(
                    _plain_pdf_text(invariants[0]) if invariants else ""
                ),
            )
        )

        # Add 1 commented review question from Debug Challenge or Pretest for Part 2 of PDF
        if debug_u and debug_u.content_json.get("options"):
            opts = list(debug_u.content_json.get("options") or [])
            correct_id = str(
                debug_u.content_json.get("correct_option_id") or ""
            ).strip()
            fix_exp = _plain_pdf_text(
                str(debug_u.content_json.get("fix_explanation") or "")
            )
            alts: list[QuestionAlternative] = []
            correct_letter = "A"
            for o_idx, opt in enumerate(opts[:4]):
                letter = ["A", "B", "C", "D"][o_idx]
                oid = str(opt.get("id") or "").strip()
                is_corr = oid == correct_id
                if is_corr:
                    correct_letter = letter
                alts.append(
                    QuestionAlternative(
                        letter=letter,
                        text=_plain_pdf_text(str(opt.get("diagnosis") or "")),
                        is_correct=is_corr,
                        explanation=(
                            fix_exp
                            if is_corr
                            else "Diagnóstico não ataca a causa-raiz estrutural do incidente."
                        ),
                    )
                )
            if alts:
                questions.append(
                    QuestionItem(
                        id=f"q-debug-{node.slug}",
                        number=q_counter,
                        title=_plain_pdf_text(
                            str(debug_u.content_json.get("title") or node.title)
                        ),
                        priority=prio_level,
                        area=PHASE_TITLES.get(node.phase, f"Fase {node.phase}"),
                        area_color=(
                            "area-red"
                            if prio_level == 1
                            else ("area-orange" if prio_level == 2 else "area-teal")
                        ),
                        where_it_fell=f"Desafio de Debug · {node.title}",
                        stars=5 if prio_level == 1 else 4,
                        badge=(
                            "solved"
                            if attempts_by_unit.get(debug_u.id)
                            else None
                        ),
                        review_section_id=sec_id,
                        review_section_title=node.title,
                        statement=_plain_pdf_text(
                            str(
                                debug_u.content_json.get("incident_context")
                                or node.description
                            )
                        ),
                        alternatives=alts,
                        correct_letter=correct_letter,
                    )
                )
                q_counter += 1
        elif pretest_u and pretest_u.content_json.get("questions"):
            q0 = (pretest_u.content_json.get("questions") or [])[0]
            opts = list(q0.get("options") or [])
            correct_id = str(q0.get("correct_option_id") or "").strip()
            exp_txt = _plain_pdf_text(str(q0.get("explanation") or ""))
            alts = []
            correct_letter = "A"
            for o_idx, opt in enumerate(opts[:4]):
                letter = ["A", "B", "C", "D"][o_idx]
                oid = str(opt.get("id") or "").strip()
                is_corr = oid == correct_id
                if is_corr:
                    correct_letter = letter
                alts.append(
                    QuestionAlternative(
                        letter=letter,
                        text=_plain_pdf_text(str(opt.get("text") or "")),
                        is_correct=is_corr,
                        explanation=(
                            exp_txt
                            if is_corr
                            else "Alternativa incorreta frente ao mecanismo real."
                        ),
                    )
                )
            if alts:
                questions.append(
                    QuestionItem(
                        id=f"q-pre-{node.slug}",
                        number=q_counter,
                        title=f"Diagnóstico · {node.title}",
                        priority=prio_level,
                        area=PHASE_TITLES.get(node.phase, f"Fase {node.phase}"),
                        area_color="area-blue",
                        where_it_fell=f"Pré-teste · {node.title}",
                        stars=4,
                        review_section_id=sec_id,
                        review_section_title=node.title,
                        statement=_plain_pdf_text(str(q0.get("prompt") or "")),
                        alternatives=alts,
                        correct_letter=correct_letter,
                    )
                )
                q_counter += 1

    checklist = [
        f"[{d.node_title}] {_plain_pdf_text(d.concept_label)} — {_plain_pdf_text(d.personal_note or d.detail)}"
        for d in open_doubts[:12]
    ]
    if not checklist:
        checklist = [
            "Nenhuma dúvida crítica aberta no momento — continue praticando na Fila Intercalada (/review)!"
        ]

    doc = StudySummaryDocument(
        metadata=SummaryMetadata(
            institution="Backend Cognitive Lab",
            course_period=f"Perfil: {user.experience_level} · Exportado em {now_str}",
            discipline="Engenharia de Backend & Arquitetura",
            exam_name="Caderno de Estudos",
            title="Caderno Pessoal: Fundamentos, Resumos Cegos e Mapa de Dúvidas",
            description=(
                "Consolidação personalizada dos Fundamentos do Zero, invariantes de engenharia, "
                "autoexplicações escritas de memória e pontos de atenção registrados na sua jornada."
            ),
            author_name=user.name,
            author_group=(
                f"{0 if is_starter_fallback else len(target_nodes)} subfase(s) estudada(s) · "
                f"{len(open_doubts)} dúvida(s) em aberto"
            ),
            date_str=now_str,
        ),
        sections=sections,
        divergences=divergences,
        priorities=priorities,
        questions=questions,
        professor_checklist=checklist,
        sources_report=[
            SourceFileReport(
                filename="roadmap_seed.json + histórico FSRS",
                pages=max(1, len(sections)),
                extracted_chars=sum(len(line) for line in md_lines),
                doc_role="notebook",
                notes="Consolidado automaticamente a partir do seu progresso local.",
            )
        ],
        coverage_report=CoverageGapReport(
            total_terms_checked=len(sections),
            covered_terms=len(sections),
            coverage_ratio=1.0,
        ),
        left_out_notes=(
            "Subfases ainda não iniciadas ficam fora deste caderno para manter o foco na sua retenção ativa."
        ),
    )

    markdown_output = "\n".join(md_lines).strip() + "\n"
    return markdown_output, doc


async def export_learner_study_notebook(
    session: AsyncSession,
    user: User,
    *,
    export_format: str = "markdown",
) -> tuple[bytes, str, str]:
    """
    Return `(payload_bytes, media_type, download_filename)` for `markdown` or `pdf`.
    """
    date_tag = datetime.now(UTC).strftime("%Y-%m-%d")
    markdown_text, doc = await build_learner_notebook_bundle(session, user)

    if export_format == "pdf":
        try:
            _, pdf_bytes = await render_summary_pdf_two_pass(doc)
        except Exception:
            # Ensure PDF export always works even on minimal environments without Chromium
            _ = render_summary_html(doc)
            pdf_bytes = _fallback_pdf_from_markdown(markdown_text)
        return (
            pdf_bytes,
            "application/pdf",
            f"caderno-estudos-bcl-{date_tag}.pdf",
        )

    return (
        markdown_text.encode("utf-8"),
        "text/markdown; charset=utf-8",
        f"caderno-estudos-bcl-{date_tag}.md",
    )
