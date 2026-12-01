import asyncio
from collections import defaultdict
import html
from pathlib import Path
import re

from playwright.sync_api import Browser, sync_playwright
import pymupdf

from app.core.config import API_DIR, MEIPASS_DIR
from app.schemas.study_summary import (
    QuestionItem,
    StudySummaryDocument,
    SummarySection,
)

TEMPLATE_DIR = (
    (MEIPASS_DIR / "app" / "templates" / "resumo")
    if MEIPASS_DIR is not None and (MEIPASS_DIR / "app" / "templates" / "resumo").exists()
    else (API_DIR / "app" / "templates" / "resumo")
)


def _esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def _load_base_css() -> str:
    css_path = TEMPLATE_DIR / "modelo-resumo.css"
    base_css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    # Ensure question-heading uses block+float layout for reliable Chromium print pagination
    print_patch = """
@media print {
  .question-heading { display: block; overflow: hidden; }
  .question-number { float: left; margin-right: 2.2mm; }
  .question-heading h4 { padding-top: 1mm; }
}
"""
    return base_css + "\n" + print_patch


def _stars_str(stars: int) -> str:
    clamped = min(5, max(1, stars))
    return "★" * clamped + "☆" * (5 - clamped)


def _render_section_html(section: SummarySection) -> str:
    parts: list[str] = [
        f'<section id="{_esc(section.id)}">',
        f'  <h2 class="section-title">{section.number}. {_esc(section.title)}</h2>',
    ]
    if section.source_note:
        parts.append(f'  <p class="source-note">{_esc(section.source_note)}</p>')
    for p in section.paragraphs:
        parts.append(f"  <p>{_esc(p)}</p>")
    if section.bullets:
        parts.append("  <ul>")
        for b in section.bullets:
            parts.append(f"    <li>{_esc(b)}</li>")
        parts.append("  </ul>")
    for tbl in section.tables:
        if tbl.title:
            parts.append(f"  <h3>{_esc(tbl.title)}</h3>")
        parts.append("  <table>")
        if tbl.headers:
            ths = "".join(f"<th>{_esc(h)}</th>" for h in tbl.headers)
            parts.append(f"    <thead><tr>{ths}</tr></thead>")
        parts.append("    <tbody>")
        for row in tbl.rows:
            tds = "".join(f"<td>{_esc(c)}</td>" for c in row)
            parts.append(f"      <tr>{tds}</tr>")
        parts.append("    </tbody>")
        parts.append("  </table>")
    for w in section.warnings:
        parts.append(f'  <p class="warning"><strong>Atenção:</strong> {_esc(w)}</p>')
    if section.what_usually_falls:
        parts.append(
            f"  <p><strong>O que costuma cair:</strong> {_esc(section.what_usually_falls)}</p>"
        )
    parts.append("</section>")
    return "\n".join(parts)


def _render_question_html(q: QuestionItem, page_map: dict[str, int]) -> str:
    badge_html = ""
    if q.badge == "rebuilt":
        badge_html = ' <span class="badge-rebuilt">[reconstruída]</span>'
    elif q.badge == "solved":
        badge_html = ' <span class="badge-solved">[resolvida por mim]</span>'

    sec_page = page_map.get(q.review_section_id, 0)
    sec_page_str = f"{sec_page}" if sec_page > 0 else "00"

    alts_html = "\n".join(
        f"      <li>({_esc(a.letter)}) {_esc(a.text)}</li>" for a in q.alternatives
    )
    just_html = "\n".join(
        f'    <p class="{"correct" if a.is_correct else "incorrect"}">'
        f"<strong>({_esc(a.letter)}) {'Correta' if a.is_correct else 'Errada'}.</strong> "
        f"{_esc(re.sub(r'^(Correta|Errada)\.?\\s*', '', a.explanation, flags=re.IGNORECASE))}</p>"
        for a in q.alternatives
    )
    caveat_html = (
        f'\n    <p class="uncertain"><strong>⚠️ Ressalva:</strong> {_esc(q.caveat)}</p>'
        if q.caveat
        else ""
    )
    variations_html = (
        f'\n    <p class="source-note"><strong>Variações que já caíram:</strong> {_esc(q.variations)}</p>'
        if q.variations
        else ""
    )

    return f"""  <article class="question" id="{_esc(q.id)}">
    <div class="question-heading"><span class="question-number">{q.number}</span><h4>{_esc(q.title)}</h4></div>
    <p class="where"><strong>Onde caiu:</strong> {_esc(q.where_it_fell)}. <strong>Peso:</strong> {_stars_str(q.stars)}.{badge_html}</p>
    <p><a class="review-link" href="#{_esc(q.review_section_id)}">↩ Rever no resumo: {_esc(q.review_section_title)} · p. {sec_page_str}</a></p>
    <p><strong>Enunciado:</strong> {_esc(q.statement)}</p>
    <ul class="alternatives">
{alts_html}
    </ul>
    <p class="gabarito">Gabarito: {_esc(q.correct_letter)}</p>
{just_html}{caveat_html}{variations_html}
  </article>"""


def render_summary_html(
    doc: StudySummaryDocument,
    page_map: dict[str, int] | None = None,
) -> str:
    """Render a StudySummaryDocument into a self-contained HTML5 string."""
    pages = page_map or {}
    meta = doc.metadata
    css = _load_base_css()

    def _pnum(target_id: str) -> str:
        val = pages.get(target_id, 0)
        return str(val) if val > 0 else "00"

    toc_sections = [
        f'      <li><a href="#{_esc(s.id)}"><span class="toc-title">{s.number}. {_esc(s.title)}</span><span class="toc-page">{_pnum(s.id)}</span></a></li>'
        for s in doc.sections
    ]
    toc_sections.extend([
        f'      <li><a href="#atencao"><span class="toc-title">Atenção: erros dos slides e gabaritos duvidosos</span><span class="toc-page">{_pnum("atencao")}</span></a></li>',
        f'      <li><a href="#prioridades"><span class="toc-title">Mapa de prioridades</span><span class="toc-page">{_pnum("prioridades")}</span></a></li>',
        f'      <li><a href="#banco"><span class="toc-title">Banco de questões comentadas</span><span class="toc-page">{_pnum("banco")}</span></a></li>',
        f'      <li><a href="#gabarito-rapido"><span class="toc-title">Gabarito rápido</span><span class="toc-page">{_pnum("gabarito-rapido")}</span></a></li>',
        f'      <li><a href="#conferir-professor"><span class="toc-title">Onde conferir com o professor</span><span class="toc-page">{_pnum("conferir-professor")}</span></a></li>',
        f'      <li><a href="#fontes"><span class="toc-title">Fontes e o que ficou de fora</span><span class="toc-page">{_pnum("fontes")}</span></a></li>',
    ])

    questions_by_area: dict[str, list[QuestionItem]] = defaultdict(list)
    for q in doc.questions:
        questions_by_area[q.area].append(q)

    toc_questions_parts: list[str] = []
    for area, q_list in questions_by_area.items():
        toc_questions_parts.append(f'    <p class="toc-group">{_esc(area)}</p>')
        toc_questions_parts.append('    <ul class="toc-list">')
        for q in q_list:
            toc_questions_parts.append(
                f'      <li><a href="#{_esc(q.id)}"><span class="toc-title">{q.number}. {_esc(q.title)}</span><span class="toc-page">{_pnum(q.id)}</span></a></li>'
            )
        toc_questions_parts.append("    </ul>")

    sections_html = "\n".join(_render_section_html(s) for s in doc.sections)

    div_rows = "\n".join(
        f"        <tr><td>{_esc(d.source_ref)}</td><td>{_esc(d.caveat)}</td><td>{_esc(d.how_to_study)}</td></tr>"
        for d in doc.divergences
    ) or '        <tr><td colspan="3">Nenhuma divergência crítica registrada nos arquivos enviados.</td></tr>'

    prio_rows = "\n".join(
        f"        <tr><td>{p.priority}</td><td>{_esc(p.theme)}</td><td>{_esc(p.presence)}</td><td>{_esc(p.justification)}</td></tr>"
        for p in sorted(doc.priorities, key=lambda x: x.priority)
    ) or '        <tr><td colspan="4">Prioridades organizadas conforme a sequência das aulas.</td></tr>'

    # Group questions by priority then area
    banco_parts: list[str] = ['    <section id="banco">', "      <h2>Banco de questões comentadas</h2>"]
    for prio in (1, 2, 3):
        prio_qs = [q for q in doc.questions if q.priority == prio]
        if not prio_qs:
            continue
        banco_parts.append(f"      <h3>Prioridade {prio}</h3>")
        by_area: dict[str, list[QuestionItem]] = defaultdict(list)
        for q in prio_qs:
            by_area[q.area].append(q)
        for area, area_qs in by_area.items():
            color = area_qs[0].area_color
            banco_parts.append(f'      <div class="area-group {color}">')
            banco_parts.append(f'        <p class="area-title">Área: {_esc(area)}</p>')
            for q in area_qs:
                banco_parts.append(_render_question_html(q, pages))
            banco_parts.append("      </div>")
    banco_parts.append("    </section>")

    # Gabarito rápido
    quick_lines: list[str] = []
    for prio in (1, 2, 3):
        prio_qs = [q for q in doc.questions if q.priority == prio]
        if not prio_qs:
            continue
        items = ", ".join(f"{q.number}-{_esc(q.correct_letter)}" for q in prio_qs)
        quick_lines.append(f"        <li><strong>Prioridade {prio}:</strong> {items}.</li>")

    prof_lines = "\n".join(
        f"        <li>{_esc(item)}</li>" for item in doc.professor_checklist
    ) or "        <li>Confirmar eventuais atualizações de diretrizes ou escalas usadas em aula.</li>"

    src_lines = "\n".join(
        f"        <li><strong>{_esc(s.filename)}</strong> — {s.pages} página(s). {_esc(s.notes)}</li>"
        for s in doc.sources_report
    )

    ordered_by_html = (
        f'<p class="author"><span class="author-label">RESUMO ENCOMENDADO POR</span><br>'
        f"<strong>{_esc(meta.ordered_by)}</strong></p>"
        if meta.ordered_by
        else ""
    )

    return f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(meta.discipline)} · {_esc(meta.exam_name)} — {_esc(meta.title)}</title>
  <style>
{css}
  </style>
</head>
<body>
  <header class="cover">
    <p class="institution">{_esc(meta.institution)} · {_esc(meta.discipline)} · {_esc(meta.exam_name)}</p>
    <p class="kicker">{_esc(meta.course_period)}</p>
    <h1>{_esc(meta.title)}</h1>
    <p class="description">{_esc(meta.description)}</p>
    <p class="author"><span class="author-label">RESUMO ELABORADO POR</span><br><strong>{_esc(meta.author_name)}</strong><br>{_esc(meta.author_group)}</p>
    {ordered_by_html}
    <div class="cover-bottom"><span>{_esc(meta.date_str)}</span><span>Verde: correta · vermelho: incorreta · âmbar: ressalva</span></div>
  </header>
  <nav aria-label="Índice">
    <h2>Índice</h2>
    <p class="toc-group">Seções</p>
    <ul class="toc-list">
{chr(10).join(toc_sections)}
    </ul>
    <p class="toc-group">Questões por área</p>
{chr(10).join(toc_questions_parts)}
  </nav>
  <main>
{sections_html}
    <section id="atencao">
      <h2 class="section-title">Atenção: erros dos slides e gabaritos duvidosos</h2>
      <table>
        <thead><tr><th>Fonte / trecho</th><th>Ressalva</th><th>Como usar no estudo</th></tr></thead>
        <tbody>
{div_rows}
        </tbody>
      </table>
    </section>
    <section id="prioridades">
      <h2 class="section-title">Mapa de prioridades</h2>
      <table>
        <thead><tr><th>Prioridade</th><th>Tema</th><th>Presença nas fontes</th><th>Justificativa</th></tr></thead>
        <tbody>
{prio_rows}
        </tbody>
      </table>
    </section>
{chr(10).join(banco_parts)}
    <section id="gabarito-rapido">
      <h2 class="section-title">Gabarito rápido</h2>
      <ul>
{chr(10).join(quick_lines)}
      </ul>
    </section>
    <section id="conferir-professor">
      <h2 class="section-title">Onde conferir com o professor</h2>
      <ul>
{prof_lines}
      </ul>
    </section>
    <section id="fontes">
      <h2 class="section-title">Fontes e o que ficou de fora</h2>
      <ol>
{src_lines}
      </ol>
      <p>{_esc(doc.left_out_notes)}</p>
    </section>
  </main>
</body>
</html>
"""


def _launch_chromium(playwright_ctx) -> Browser:
    for channel in ("chrome", "msedge", None):
        try:
            return (
                playwright_ctx.chromium.launch(channel=channel, headless=True)
                if channel
                else playwright_ctx.chromium.launch(headless=True)
            )
        except Exception:
            continue
    raise RuntimeError("Nenhum navegador Chromium/Chrome/Edge compatível encontrado para gerar PDF.")


def _render_pdf_bytes_sync(html_content: str) -> bytes:
    with sync_playwright() as p:
        browser = _launch_chromium(p)
        try:
            page = browser.new_page()
            page.set_content(html_content, wait_until="load")
            page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
            return page.pdf(prefer_css_page_size=True, print_background=True)
        finally:
            browser.close()


def _extract_page_map(pdf_bytes: bytes, doc: StudySummaryDocument) -> dict[str, int]:
    """Scan Pass-1 PDF pages to locate actual 1-indexed page numbers for sections & questions."""
    targets: list[tuple[str, str]] = [
        (s.id, f"{s.number}. {s.title}") for s in doc.sections
    ]
    targets.extend([
        ("atencao", "Atenção: erros dos slides e gabaritos duvidosos"),
        ("prioridades", "Mapa de prioridades"),
        ("banco", "Banco de questões comentadas"),
        ("gabarito-rapido", "Gabarito rápido"),
        ("conferir-professor", "Onde conferir com o professor"),
        ("fontes", "Fontes e o que ficou de fora"),
    ])
    for q in doc.questions:
        targets.append((q.id, q.title))

    page_map: dict[str, int] = {}
    pdf = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        # Skip page 1 (cover) and start searching after TOC
        page_texts = [
            (idx + 1, " ".join((pdf[idx].get_text("text") or "").split()))
            for idx in range(len(pdf))
        ]
        # Find where main content starts (first section heading after TOC)
        main_start_page = 3 if len(page_texts) >= 3 else 2
        if doc.sections:
            first_heading = f"{doc.sections[0].number}. {doc.sections[0].title}"
            for pnum, text in page_texts[1:]:
                if pnum >= 3 and first_heading in text:
                    main_start_page = pnum
                    break

        for target_id, needle in targets:
            norm_needle = " ".join(needle.split())
            for pnum, text in page_texts:
                if pnum < main_start_page:
                    continue
                if norm_needle and norm_needle in text:
                    page_map[target_id] = pnum
                    break
    finally:
        pdf.close()

    return page_map


async def render_summary_pdf_two_pass(
    doc: StudySummaryDocument,
) -> tuple[str, bytes]:
    """Render HTML and perform 2-pass Playwright PDF generation with exact page numbers."""
    pass1_html = render_summary_html(doc, page_map=None)
    pass1_pdf = await asyncio.to_thread(_render_pdf_bytes_sync, pass1_html)
    page_map = await asyncio.to_thread(_extract_page_map, pass1_pdf, doc)
    final_html = render_summary_html(doc, page_map=page_map)
    final_pdf = await asyncio.to_thread(_render_pdf_bytes_sync, final_html)
    return final_html, final_pdf
