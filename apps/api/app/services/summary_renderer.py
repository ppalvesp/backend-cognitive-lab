import asyncio
from collections import defaultdict
import html
import re
import unicodedata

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


def _slug_id(prefix: str, text: str) -> str:
    norm = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    clean = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")
    return f"{prefix}-{clean or 'grupo'}"


def _load_base_css() -> str:
    css_path = TEMPLATE_DIR / "modelo-resumo.css"
    return css_path.read_text(encoding="utf-8") if css_path.exists() else ""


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
    if section.is_supplement and section.supplement_notice:
        parts.append(f'  <p class="warning"><strong>Escopo:</strong> {_esc(section.supplement_notice)}</p>')

    for p in section.paragraphs:
        parts.append(f"  <p>{_esc(p)}</p>")

    for sub in section.subsections:
        parts.append(f"  <h3>{_esc(sub.title)}</h3>")
        for sp in sub.paragraphs:
            parts.append(f"  <p>{_esc(sp)}</p>")
        if sub.bullets:
            parts.append("  <ul>")
            for sb in sub.bullets:
                parts.append(f"    <li>{_esc(sb)}</li>")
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

    if section.bullets:
        parts.append("  <ul>")
        for b in section.bullets:
            parts.append(f"    <li>{_esc(b)}</li>")
        parts.append("  </ul>")

    if section.figures:
        parts.append('  <div class="figs">')
        for fig in section.figures:
            parts.append("    <figure>")
            parts.append(f'      <img src="{_esc(fig.data_uri)}" alt="{_esc(fig.caption)}">')
            parts.append(f"      <figcaption>{_esc(fig.caption)}</figcaption>")
            parts.append("    </figure>")
        parts.append("  </div>")

    for w in section.warnings:
        parts.append(f'  <p class="warning"><strong>Atenção:</strong> {_esc(w)}</p>')
    if section.what_usually_falls:
        parts.append(
            f'  <p class="callout"><strong>O que costuma cair:</strong> {_esc(section.what_usually_falls)}</p>'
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
    review_links = [
        f'<a class="review-link" href="#{_esc(q.review_section_id)}">↩ Rever no resumo: {_esc(q.review_section_title)} · p. {sec_page_str}</a>'
    ]
    if q.secondary_review_section_id and q.secondary_review_section_title:
        sec2_page = page_map.get(q.secondary_review_section_id, 0)
        sec2_str = f"{sec2_page}" if sec2_page > 0 else "00"
        review_links.append(
            f'<a class="review-link" href="#{_esc(q.secondary_review_section_id)}">↩ Rever no resumo: {_esc(q.secondary_review_section_title)} · p. {sec2_str}</a>'
        )

    statements_stem_html = ""
    statements_just_html = ""
    if q.statements:
        st_items = "\n".join(f"      <li>{_esc(st.text)}</li>" for st in q.statements)
        statements_stem_html = f'\n    <ol type="I">\n{st_items}\n    </ol>'

        vf_items = []
        for st in q.statements:
            if not st.explanation:
                continue
            cls = "correct" if st.is_true else "incorrect"
            lbl = "Verdadeira." if st.is_true else "Falsa."
            clean_exp = re.sub(r"^(Verdadeira|Falsa)\.?\s*", "", st.explanation, flags=re.IGNORECASE)
            vf_items.append(f'      <li class="{cls}"><strong>{lbl}</strong> {_esc(clean_exp)}</li>')
        if vf_items:
            statements_just_html = f'\n    <ol type="I">\n{chr(10).join(vf_items)}\n    </ol>'

    fig_html = ""
    if q.figure_data_uri:
        cap = q.figure_caption or "Figura referente ao enunciado da questão."
        fig_html = (
            '\n    <figure class="q-fig">\n'
            f'      <img src="{_esc(q.figure_data_uri)}" alt="{_esc(cap)}">\n'
            f"      <figcaption>{_esc(cap)}</figcaption>\n"
            "    </figure>"
        )

    caveat_html = (
        f'\n    <p class="uncertain"><strong>⚠️ Atenção:</strong> {_esc(re.sub(r"^⚠️\\s*", "", q.caveat))}</p>'
        if q.caveat
        else ""
    )
    variations_html = (
        f'\n    <p class="source-note"><strong>Variações que já caíram:</strong> {_esc(q.variations)}</p>'
        if q.variations
        else ""
    )

    if q.is_discursive:
        disc_just = "\n".join(
            f'    <p class="correct"><strong>{_esc(di.label)}:</strong> {_esc(di.explanation)}</p>'
            for di in q.discursive_items
        )
        return f"""  <article class="question" id="{_esc(q.id)}">
    <div class="question-heading"><span class="question-number">{q.number}</span><h4>{_esc(q.title)}</h4></div>
    <p class="where"><strong>Onde caiu:</strong> {_esc(q.where_it_fell)}. <strong>Peso:</strong> {_stars_str(q.stars)}.{badge_html}</p>
    <p>{" &nbsp;|&nbsp; ".join(review_links)}</p>
    <p><strong>Enunciado:</strong> {_esc(q.statement)}</p>{statements_stem_html}{fig_html}
    <p class="gabarito">Gabarito comentado: {_esc(q.correct_letter or "Ver padrão de resposta estruturado abaixo")}</p>{caveat_html}{statements_just_html}
{disc_just}{variations_html}
  </article>"""

    alts_html = "\n".join(
        f"      <li>({_esc(a.letter)}) {_esc(a.text)}</li>" for a in q.alternatives
    )
    just_html = "\n".join(
        f'    <p class="{"correct" if a.is_correct else "incorrect"}">'
        f"<strong>({_esc(a.letter)}) {'Correta' if a.is_correct else 'Errada'}.</strong> "
        f"{_esc(re.sub(r'^(Correta|Errada)\.?\\s*', '', a.explanation, flags=re.IGNORECASE))}</p>"
        for a in q.alternatives
    )

    return f"""  <article class="question" id="{_esc(q.id)}">
    <div class="question-heading"><span class="question-number">{q.number}</span><h4>{_esc(q.title)}</h4></div>
    <p class="where"><strong>Onde caiu:</strong> {_esc(q.where_it_fell)}. <strong>Peso:</strong> {_stars_str(q.stars)}.{badge_html}</p>
    <p>{" &nbsp;|&nbsp; ".join(review_links)}</p>
    <p><strong>Enunciado:</strong> {_esc(q.statement)}</p>{statements_stem_html}{fig_html}
    <ul class="alternatives">
{alts_html}
    </ul>
    <p class="gabarito">Gabarito: {_esc(q.correct_letter)}</p>{caveat_html}{statements_just_html}
{just_html}{variations_html}
  </article>"""


def render_summary_html(
    doc: StudySummaryDocument,
    page_map: dict[str, int] | None = None,
) -> str:
    """Render a StudySummaryDocument into a self-contained UTF-8 HTML5 string."""
    pages = page_map or {}
    meta = doc.metadata
    css = _load_base_css()

    def _pnum(target_id: str) -> str:
        val = pages.get(target_id, 0)
        return str(val) if val > 0 else "00"

    toc_sections = [
        f'      <li><a href="#prioridades"><span class="toc-title">Mapa de prioridades</span><span class="toc-page">{_pnum("prioridades")}</span></a></li>'
    ]
    toc_sections.extend([
        f'      <li><a href="#{_esc(s.id)}"><span class="toc-title">{s.number}. {_esc(s.title)}</span><span class="toc-page">{_pnum(s.id)}</span></a></li>'
        for s in doc.sections
    ])
    toc_sections.extend([
        f'      <li><a href="#atencao"><span class="toc-title">Atenção: erros dos slides e gabaritos duvidosos</span><span class="toc-page">{_pnum("atencao")}</span></a></li>',
        f'      <li><a href="#banco"><span class="toc-title">Banco de questões comentadas</span><span class="toc-page">{_pnum("banco")}</span></a></li>',
        f'      <li><a href="#gabarito-rapido"><span class="toc-title">Gabarito rápido</span><span class="toc-page">{_pnum("gabarito-rapido")}</span></a></li>',
        f'      <li><a href="#conferir-professor"><span class="toc-title">Onde conferir com o professor</span><span class="toc-page">{_pnum("conferir-professor")}</span></a></li>',
        f'      <li><a href="#fontes"><span class="toc-title">Fontes e o que ficou de fora</span><span class="toc-page">{_pnum("fontes")}</span></a></li>',
    ])

    # Build question groups by priority then area, assigning deterministic area-group IDs
    compact_area_toc = len(doc.questions) > 20
    toc_questions_parts: list[str] = []
    if compact_area_toc:
        toc_questions_parts.append('    <ul class="toc-list">')

    banco_parts: list[str] = ['    <section id="banco">', "      <h2>Banco de questões comentadas</h2>"]
    quick_rows: list[str] = []
    used_area_ids: set[str] = set()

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
            base_aid = _slug_id(f"area-p{prio}", area)
            aid = base_aid
            suffix = 2
            while aid in used_area_ids:
                aid = f"{base_aid}-{suffix}"
                suffix += 1
            used_area_ids.add(aid)

            banco_parts.append(f'      <div class="area-group {color}" id="{_esc(aid)}">')
            banco_parts.append(f'        <p class="area-title">Área: {_esc(area)}</p>')
            for q in area_qs:
                banco_parts.append(_render_question_html(q, pages))
            banco_parts.append("      </div>")

            q_nums = [q.number for q in area_qs]
            range_lbl = f"Questão {q_nums[0]}" if len(q_nums) == 1 else f"Questões {min(q_nums)} a {max(q_nums)}"
            if compact_area_toc:
                toc_questions_parts.append(
                    f'      <li><a href="#{_esc(aid)}"><span class="toc-title">Área: {_esc(area)} ({range_lbl})</span><span class="toc-page">{_pnum(aid)}</span></a></li>'
                )
            else:
                toc_questions_parts.append(f'    <p class="toc-group">{_esc(area)}</p>')
                toc_questions_parts.append('    <ul class="toc-list">')
                for q in area_qs:
                    toc_questions_parts.append(
                        f'      <li><a href="#{_esc(q.id)}"><span class="toc-title">{q.number}. {_esc(q.title)}</span><span class="toc-page">{_pnum(q.id)}</span></a></li>'
                    )
                toc_questions_parts.append("    </ul>")

            q_key_cells = " · ".join(
                f"<strong>{q.number}:</strong> {'Discursiva' if q.is_discursive else _esc(q.correct_letter)}{'*' if q.caveat else ''}"
                for q in area_qs
            )
            quick_rows.append(
                f"          <tr><td><strong>{_esc(area)}</strong> (P{prio})</td><td>{q_key_cells}</td></tr>"
            )

    if compact_area_toc:
        toc_questions_parts.append("    </ul>")
    banco_parts.append("    </section>")

    sections_html = "\n".join(_render_section_html(s) for s in doc.sections)

    div_rows = "\n".join(
        f"        <tr><td>{_esc(d.source_ref)}</td><td>{_esc(d.caveat)}</td><td>{_esc(d.how_to_study)}</td></tr>"
        for d in doc.divergences
    ) or '        <tr><td colspan="3">Nenhuma divergência crítica registrada nos arquivos enviados.</td></tr>'

    prio_rows = "\n".join(
        f"        <tr><td><strong>Prioridade {p.priority}</strong></td><td><strong>{_esc(p.theme)}</strong></td><td>{_esc(p.presence)}</td><td>{_esc(p.justification)}</td></tr>"
        for p in sorted(doc.priorities, key=lambda x: x.priority)
    ) or '        <tr><td colspan="4">Prioridades organizadas conforme a sequência das aulas.</td></tr>'

    prof_lines = "\n".join(
        f"        <li>{_esc(item)}</li>" for item in doc.professor_checklist
    ) or "        <li>Confirmar eventuais atualizações de escopo ou escalas usadas em aula.</li>"

    src_rows = "\n".join(
        f"          <tr><td><code>{_esc(s.filename)}</code></td><td>{s.pages} p.</td><td>{_esc(s.notes)}</td></tr>"
        for s in doc.sources_report
    ) or '          <tr><td colspan="3">Fontes processadas na sessão.</td></tr>'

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
    <div class="cover-bottom"><span>{_esc(meta.date_str)}</span><span>Verde: correta · vermelho: errada · âmbar: atenção</span></div>
  </header>
  <nav aria-label="Índice" id="indice">
    <h2>Índice</h2>
    <p class="toc-group">Parte 1 — Resumo e Prioridades</p>
    <ul class="toc-list">
{chr(10).join(toc_sections)}
    </ul>
    <p class="toc-group">Parte 2 — Questões por Área</p>
{chr(10).join(toc_questions_parts)}
  </nav>
  <main>
    <section id="prioridades">
      <h2 class="section-title">Mapa de prioridades</h2>
      <table>
        <thead><tr><th>Prioridade</th><th>Tema</th><th>Presença nas fontes</th><th>Justificativa</th></tr></thead>
        <tbody>
{prio_rows}
        </tbody>
      </table>
    </section>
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
{chr(10).join(banco_parts)}
    <section id="gabarito-rapido">
      <h2 class="section-title">Gabarito rápido</h2>
      <table>
        <thead><tr><th>Área temática</th><th>Questões e Gabaritos (* = ver ressalva ⚠️)</th></tr></thead>
        <tbody>
{chr(10).join(quick_rows) or '          <tr><td colspan="2">Sem questões registradas.</td></tr>'}
        </tbody>
      </table>
    </section>
    <section id="conferir-professor">
      <h2 class="section-title">Onde conferir com o professor</h2>
      <ul>
{prof_lines}
      </ul>
    </section>
    <section id="fontes">
      <h2 class="section-title">Fontes e o que ficou de fora</h2>
      <table>
        <thead><tr><th>Arquivo</th><th>Páginas</th><th>Aproveitamento</th></tr></thead>
        <tbody>
{src_rows}
        </tbody>
      </table>
      <p class="source-note">{_esc(doc.left_out_notes)}</p>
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
            # Wait for any embedded data-URI JPEG figures to finish decoding
            page.evaluate("""() => Promise.all(
                Array.from(document.images).map(img => img.complete ? Promise.resolve() : new Promise(res => {
                    img.onload = res; img.onerror = res;
                }))
            )""")
            return page.pdf(prefer_css_page_size=True, print_background=True)
        finally:
            browser.close()


def _extract_page_map(pdf_bytes: bytes, html_content: str, doc: StudySummaryDocument) -> dict[str, int]:
    """
    Resolve exact 1-based physical PDF page numbers using Chromium's native named destinations
    (`pdf.resolve_names()`) with block-text fallback after the TOC.
    """
    target_ids = sorted(set(re.findall(r'href="#([^"]+)"', html_content)))
    page_map: dict[str, int] = {}

    pdf = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        # 1. Primary exact source: Chromium's native PDF named destinations!
        named_dests = pdf.resolve_names()
        for tid in target_ids:
            dest = named_dests.get(tid)
            if isinstance(dest, dict) and "page" in dest:
                page_map[tid] = int(dest["page"]) + 1

        # 2. Fallback for any target_id not in named_dests: search block text after TOC (page >= 3)
        missing = [tid for tid in target_ids if tid not in page_map]
        if missing:
            title_map: dict[str, str] = {
                s.id: f"{s.number}. {s.title}" for s in doc.sections
            }
            title_map.update({
                "prioridades": "Mapa de prioridades",
                "atencao": "Atenção: erros dos slides e gabaritos duvidosos",
                "banco": "Banco de questões comentadas",
                "gabarito-rapido": "Gabarito rápido",
                "conferir-professor": "Onde conferir com o professor",
                "fontes": "Fontes e o que ficou de fora",
            })
            for q in doc.questions:
                title_map[q.id] = q.title

            start_idx = 2 if len(pdf) >= 3 else 1
            for tid in missing:
                needle = " ".join((title_map.get(tid) or tid).split()).lower()
                for p_idx in range(start_idx, len(pdf)):
                    pg_txt = " ".join((pdf[p_idx].get_text("text") or "").split()).lower()
                    if needle in pg_txt:
                        page_map[tid] = p_idx + 1
                        break
    finally:
        pdf.close()

    return page_map


async def render_summary_pdf_two_pass(
    doc: StudySummaryDocument,
) -> tuple[str, bytes]:
    """Render HTML and perform stabilized 2-pass Playwright PDF generation with exact page numbers."""
    pass1_html = render_summary_html(doc, page_map=None)
    pass1_pdf = await asyncio.to_thread(_render_pdf_bytes_sync, pass1_html)
    map1 = await asyncio.to_thread(_extract_page_map, pass1_pdf, pass1_html, doc)

    pass2_html = render_summary_html(doc, page_map=map1)
    pass2_pdf = await asyncio.to_thread(_render_pdf_bytes_sync, pass2_html)
    map2 = await asyncio.to_thread(_extract_page_map, pass2_pdf, pass2_html, doc)

    if map2 != map1:
        # Stabilizing 3rd pass in case replacing '00' with 2-digit numbers nudged a line wrap
        final_html = render_summary_html(doc, page_map=map2)
        final_pdf = await asyncio.to_thread(_render_pdf_bytes_sync, final_html)
        return final_html, final_pdf

    return pass2_html, pass2_pdf
