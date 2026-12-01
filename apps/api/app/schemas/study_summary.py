from typing import Literal

from pydantic import BaseModel, Field

AreaColor = Literal[
    "area-blue",
    "area-teal",
    "area-orange",
    "area-purple",
    "area-red",
]
QuestionBadge = Literal["rebuilt", "solved"]
SummaryJobStatus = Literal["queued", "running", "completed", "failed"]


class SummaryMetadata(BaseModel):
    """Metadata for the cover page and document header."""

    institution: str = "Faculdade de Medicina"
    course_period: str = "Resumo para Prova"
    discipline: str
    exam_name: str
    title: str = "Resumo e banco de questões"
    description: str = ""
    author_name: str = "Pedro Paulo"
    author_group: str = "Turma 34"
    ordered_by: str | None = None
    date_str: str = ""


class SummaryTable(BaseModel):
    """Structured comparison table inside a summary section."""

    title: str = ""
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class SummarySection(BaseModel):
    """A single thematic section of Part 1 (Resumo)."""

    id: str
    number: int
    title: str
    source_note: str = ""
    paragraphs: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)
    tables: list[SummaryTable] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    what_usually_falls: str = ""


class SlideDivergence(BaseModel):
    """Row in 'Atenção: erros dos slides e gabaritos duvidosos'."""

    source_ref: str
    caveat: str
    how_to_study: str


class PriorityItem(BaseModel):
    """Row in 'Mapa de prioridades'."""

    priority: int = Field(ge=1, le=3)
    theme: str
    presence: str
    justification: str


class QuestionAlternative(BaseModel):
    """Single multiple-choice alternative with item-by-item justification."""

    letter: str
    text: str
    is_correct: bool = False
    explanation: str


class QuestionItem(BaseModel):
    """Annotated question card in Part 2 (Banco de questões comentadas)."""

    id: str
    number: int
    title: str
    priority: int = Field(ge=1, le=3)
    area: str
    area_color: AreaColor = "area-blue"
    where_it_fell: str
    stars: int = Field(default=4, ge=1, le=5)
    badge: QuestionBadge | None = None
    review_section_id: str
    review_section_title: str
    statement: str
    alternatives: list[QuestionAlternative] = Field(default_factory=list)
    correct_letter: str
    caveat: str | None = None
    variations: str | None = None


class SourceFileReport(BaseModel):
    """Summary of each processed input PDF."""

    filename: str
    pages: int
    extracted_chars: int
    low_text_pages: list[int] = Field(default_factory=list)
    notes: str = ""


class CoverageGapReport(BaseModel):
    """Result of comparing key terms from input PDFs against generated summary."""

    total_terms_checked: int = 0
    covered_terms: int = 0
    missing_terms: list[str] = Field(default_factory=list)
    coverage_ratio: float = 1.0


class StudySummaryDocument(BaseModel):
    """Complete structured representation rendered to HTML and 2-pass PDF."""

    metadata: SummaryMetadata
    sections: list[SummarySection] = Field(default_factory=list)
    divergences: list[SlideDivergence] = Field(default_factory=list)
    priorities: list[PriorityItem] = Field(default_factory=list)
    questions: list[QuestionItem] = Field(default_factory=list)
    professor_checklist: list[str] = Field(default_factory=list)
    sources_report: list[SourceFileReport] = Field(default_factory=list)
    coverage_report: CoverageGapReport = Field(default_factory=CoverageGapReport)
    left_out_notes: str = ""


class SummaryJobStatusResponse(BaseModel):
    """API response for summary generation job status."""

    job_id: str
    status: SummaryJobStatus
    step: str
    progress_pct: int = Field(ge=0, le=100)
    provider_used: str | None = None
    model_used: str | None = None
    error: str | None = None
    sections_count: int = 0
    questions_count: int = 0
    coverage_report: CoverageGapReport | None = None
    pdf_ready: bool = False
    html_ready: bool = False
