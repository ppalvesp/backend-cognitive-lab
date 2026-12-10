"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpenCheck,
  Bot,
  Check,
  CheckCircle2,
  ClipboardCheck,
  ClipboardCopy,
  Download,
  ExternalLink,
  Filter,
  Flame,
  GraduationCap,
  HelpCircle,
  Layers,
  Lightbulb,
  NotebookPen,
  Plus,
  RotateCcw,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  ConceptTutorDrawer,
  type TutorExternalPrompt,
} from "@/components/study/ConceptTutorDrawer";
import {
  createManualDoubt,
  deleteLearnerDoubt,
  exportStudyNotebook,
  fetchLearnerDoubts,
  fetchRoadmapGraph,
  updateLearnerDoubt,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  ConceptGlossaryItem,
  DoubtListResponse,
  DoubtSource,
  DoubtStatus,
  LearnerDoubtRead,
  RoadmapNodeSummary,
} from "@/lib/types";

const SOURCE_META: Record<
  DoubtSource,
  { label: string; badgeClass: string }
> = {
  mistake: {
    label: "Erro no exercício",
    badgeClass: "border-rose-400/25 bg-rose-400/10 text-rose-200",
  },
  conceptual_gap: {
    label: "Lacuna conceitual",
    badgeClass: "border-amber-400/25 bg-amber-400/10 text-amber-200",
  },
  misconception: {
    label: "Imprecisão técnica",
    badgeClass: "border-rose-400/30 bg-rose-500/15 text-rose-100",
  },
  tutor_question: {
    label: "Dúvida ao Tutor IA",
    badgeClass: "border-indigo-400/25 bg-indigo-400/10 text-indigo-200",
  },
  anchor_request: {
    label: "Pediu analogia",
    badgeClass: "border-sky-400/25 bg-sky-400/10 text-sky-200",
  },
  manual: {
    label: "Anotada por você",
    badgeClass: "border-emerald-400/25 bg-emerald-400/10 text-emerald-200",
  },
};

const EXERCISE_OPTIONS: { value: string; label: string }[] = [
  { value: "pretest", label: "Etapa 1 · Pré-teste" },
  { value: "worked_example", label: "Etapa 2 · Exemplo Resolvido" },
  { value: "faded_example", label: "Etapa 3 · Completar o Código" },
  { value: "blind_summary", label: "Etapa 4 · Resumo Cego" },
  { value: "debug_challenge", label: "Etapa 5 · Desafio de Debug" },
];

function formatShortDate(iso: string): string {
  try {
    return new Intl.DateTimeFormat("pt-BR", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

function buildTeacherBriefForItem(item: LearnerDoubtRead): string {
  const lines = [
    `📌 Dúvida / Ponto de Revisão`,
    `• Fase: ${item.phase_title}`,
    `• Subfase: ${item.node_title}`,
    `• Exercício: ${item.exercise_label}`,
    `• Conceito: ${item.concept_label} (${item.occurrences}x registrado)`,
    `• O que aconteceu: ${item.detail}`,
  ];
  if (item.user_excerpt) {
    lines.push(`• Minha resposta / pergunta na hora: "${item.user_excerpt}"`);
  }
  if (item.personal_note) {
    lines.push(`• Minha anotação / pergunta para o professor: ${item.personal_note}`);
  }
  return lines.join("\n");
}

function buildFullTeacherGuide(items: LearnerDoubtRead[]): string {
  const header = [
    "# Roteiro de Dúvidas e Principais Fraquezas",
    `Gerado em ${new Date().toLocaleDateString("pt-BR")} no Backend Cognitive Lab`,
    "",
  ];

  if (items.length === 0) {
    return [...header, "Nenhuma dúvida em aberto no momento."].join("\n");
  }

  const byPhase = new Map<string, LearnerDoubtRead[]>();
  for (const it of items) {
    const list = byPhase.get(it.phase_title) ?? [];
    list.push(it);
    byPhase.set(it.phase_title, list);
  }

  const sections: string[] = [...header];
  for (const [phaseTitle, phaseItems] of byPhase.entries()) {
    sections.push(`## ${phaseTitle}`);
    for (const it of phaseItems) {
      sections.push(`### ${it.node_title} — ${it.concept_label}`);
      sections.push(`- **Exercício da subfase:** ${it.exercise_label}`);
      sections.push(`- **Recorrência:** ${it.occurrences}x`);
      sections.push(`- **Detalhe / Onde errei:** ${it.detail}`);
      if (it.user_excerpt) {
        sections.push(`- **Minha resposta / dúvida na hora:** ${it.user_excerpt}`);
      }
      if (it.personal_note) {
        sections.push(`- **Pergunta para explorar em aula:** ${it.personal_note}`);
      }
      sections.push("");
    }
  }
  return sections.join("\n");
}

function buildSearchUrl(item: LearnerDoubtRead): string {
  const cleanConcept = item.concept_label.replace(/`/g, "");
  const q = `${cleanConcept} ${item.node_title} programação backend explicação exemplo`;
  return `https://www.google.com/search?q=${encodeURIComponent(q)}`;
}

export function DoubtsView() {
  const { token, quickStartSession } = useAuth();
  const [data, setData] = useState<DoubtListResponse | null>(null);
  const [nodes, setNodes] = useState<RoadmapNodeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [statusFilter, setStatusFilter] = useState<"open" | "resolved" | "all">(
    "open"
  );
  const [phaseFilter, setPhaseFilter] = useState<string>("all");
  const [subphaseFilter, setSubphaseFilter] = useState<string>("all");
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");

  // Manual doubt form
  const [showManualForm, setShowManualForm] = useState(false);
  const [manualNodeSlug, setManualNodeSlug] = useState("web-real-life");
  const [manualUnitType, setManualUnitType] = useState("worked_example");
  const [manualConcept, setManualConcept] = useState("");
  const [manualDetail, setManualDetail] = useState("");
  const [manualNote, setManualNote] = useState("");
  const [savingManual, setSavingManual] = useState(false);

  // Per-card note editing & copy feedback
  const [editingNoteId, setEditingNoteId] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [savingNoteId, setSavingNoteId] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [copiedGuide, setCopiedGuide] = useState(false);

  // Embedded Tutor Drawer state
  const [tutorOpen, setTutorOpen] = useState(false);
  const [tutorNodeSlug, setTutorNodeSlug] = useState("web-real-life");
  const [tutorNodeTitle, setTutorNodeTitle] = useState<string | undefined>(
    undefined
  );
  const [tutorFocusItem, setTutorFocusItem] =
    useState<ConceptGlossaryItem | null>(null);
  const [tutorExternalPrompt, setTutorExternalPrompt] =
    useState<TutorExternalPrompt | null>(null);
  const nextPromptIdRef = useRef(1);

  const loadDoubts = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const activeToken = token ?? (await quickStartSession());
        const [doubtsRes, roadmapRes] = await Promise.all([
          fetchLearnerDoubts(activeToken, signal),
          fetchRoadmapGraph(activeToken, signal).catch(() => null),
        ]);
        setData(doubtsRes);
        if (roadmapRes?.nodes?.length) {
          setNodes(roadmapRes.nodes);
          setManualNodeSlug((prev) =>
            roadmapRes.nodes.some((n) => n.slug === prev)
              ? prev
              : roadmapRes.nodes[0].slug
          );
        }
      } catch (err: unknown) {
        if (signal?.aborted) return;
        setError(
          err instanceof Error
            ? err.message
            : "Não foi possível carregar suas dúvidas."
        );
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [token, quickStartSession]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadDoubts(controller.signal);
    return () => controller.abort();
  }, [loadDoubts]);

  const availablePhases = useMemo(() => {
    if (!data) return [];
    const map = new Map<number, string>();
    for (const it of data.items) {
      map.set(it.phase, it.phase_title);
    }
    return Array.from(map.entries()).sort((a, b) => a[0] - b[0]);
  }, [data]);

  const availableSubphases = useMemo(() => {
    if (!data) return [];
    const map = new Map<string, { title: string; phase: number }>();
    for (const it of data.items) {
      if (phaseFilter !== "all" && String(it.phase) !== phaseFilter) continue;
      map.set(it.node_slug, { title: it.node_title, phase: it.phase });
    }
    return Array.from(map.entries());
  }, [data, phaseFilter]);

  const filteredItems = useMemo(() => {
    if (!data) return [];
    const q = searchQuery.trim().toLowerCase();
    return data.items.filter((it) => {
      if (statusFilter !== "all" && it.status !== statusFilter) return false;
      if (phaseFilter !== "all" && String(it.phase) !== phaseFilter)
        return false;
      if (subphaseFilter !== "all" && it.node_slug !== subphaseFilter)
        return false;
      if (sourceFilter === "errors") {
        if (
          !["mistake", "conceptual_gap", "misconception"].includes(it.source)
        ) {
          return false;
        }
      } else if (sourceFilter === "questions") {
        if (
          !["tutor_question", "anchor_request", "manual"].includes(it.source)
        ) {
          return false;
        }
      }
      if (q) {
        const haystack = [
          it.phase_title,
          it.node_title,
          it.exercise_label,
          it.concept_label,
          it.detail,
          it.user_excerpt ?? "",
          it.personal_note ?? "",
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
  }, [
    data,
    statusFilter,
    phaseFilter,
    subphaseFilter,
    sourceFilter,
    searchQuery,
  ]);

  const openAskTutorForDoubt = (item: LearnerDoubtRead) => {
    setTutorNodeSlug(item.node_slug);
    setTutorNodeTitle(item.node_title);
    setTutorFocusItem({
      term: item.concept_label.slice(0, 60),
      title: item.exercise_label,
      match: item.concept_label,
      explanation: item.detail,
    });
    const promptParts = [
      `Na subfase **${item.node_title}** (${item.exercise_label}), tive dificuldade/dúvida no conceito **${item.concept_label}**.`,
      `O que foi apontado: "${item.detail}".`,
    ];
    if (item.user_excerpt) {
      promptParts.push(`O que eu respondi/perguntei na hora: "${item.user_excerpt}".`);
    }
    promptParts.push(
      "Pode me explicar esse conceito passo a passo com um exemplo prático e verificar se entendi?"
    );
    setTutorExternalPrompt({
      id: nextPromptIdRef.current++,
      text: promptParts.join("\n\n"),
      autoSend: true,
    });
    setTutorOpen(true);
  };

  const handleToggleStatus = async (item: LearnerDoubtRead) => {
    try {
      const activeToken = token ?? (await quickStartSession());
      const nextStatus: DoubtStatus =
        item.status === "open" ? "resolved" : "open";
      await updateLearnerDoubt({
        token: activeToken,
        doubtId: item.id,
        status: nextStatus,
      });
      await loadDoubts();
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Erro ao atualizar status da dúvida"
      );
    }
  };

  const handleSaveNote = async (item: LearnerDoubtRead) => {
    setSavingNoteId(item.id);
    try {
      const activeToken = token ?? (await quickStartSession());
      await updateLearnerDoubt({
        token: activeToken,
        doubtId: item.id,
        personalNote: noteDraft,
      });
      setEditingNoteId(null);
      await loadDoubts();
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Erro ao salvar anotação pessoal"
      );
    } finally {
      setSavingNoteId(null);
    }
  };

  const handleDelete = async (item: LearnerDoubtRead) => {
    try {
      const activeToken = token ?? (await quickStartSession());
      await deleteLearnerDoubt({
        token: activeToken,
        doubtId: item.id,
      });
      await loadDoubts();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Erro ao remover dúvida");
    }
  };

  const handleCreateManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualConcept.trim() || !manualDetail.trim()) return;
    setSavingManual(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      await createManualDoubt({
        token: activeToken,
        nodeSlug: manualNodeSlug,
        unitType: manualUnitType,
        conceptLabel: manualConcept.trim(),
        detail: manualDetail.trim(),
        personalNote: manualNote.trim() || null,
      });
      setManualConcept("");
      setManualDetail("");
      setManualNote("");
      setShowManualForm(false);
      setStatusFilter("open");
      await loadDoubts();
    } catch (err: unknown) {
      setError(
        err instanceof Error ? err.message : "Erro ao registrar dúvida manual"
      );
    } finally {
      setSavingManual(false);
    }
  };

  const handleCopyItemForTeacher = async (item: LearnerDoubtRead) => {
    try {
      await navigator.clipboard.writeText(buildTeacherBriefForItem(item));
      setCopiedId(item.id);
      window.setTimeout(() => {
        setCopiedId((prev) => (prev === item.id ? null : prev));
      }, 2200);
    } catch {
      // clipboard unavailable
    }
  };

  const handleCopyAllForTeacher = async () => {
    if (!data) return;
    const openItems = data.items.filter((i) => i.status === "open");
    try {
      await navigator.clipboard.writeText(buildFullTeacherGuide(openItems));
      setCopiedGuide(true);
      window.setTimeout(() => setCopiedGuide(false), 2400);
    } catch {
      // clipboard unavailable
    }
  };

  const handleDownloadTeacherMarkdown = () => {
    if (!data) return;
    const openItems = data.items.filter((i) => i.status === "open");
    const content = buildFullTeacherGuide(openItems);
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `roteiro-duvidas-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const [exportingNotebookFormat, setExportingNotebookFormat] = useState<
    "markdown" | "pdf" | null
  >(null);

  const handleExportStudyNotebook = async (format: "markdown" | "pdf") => {
    setExportingNotebookFormat(format);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const { blob, filename } = await exportStudyNotebook(format, activeToken);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível exportar o Caderno de Estudos agora."
      );
    } finally {
      setExportingNotebookFormat(null);
    }
  };

  return (
    <div className="space-y-7" data-testid="doubts-view">
      {/* ── Top Action Toolbar ────────────────────────────────────────── */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="open-manual-doubt-btn"
            onClick={() => setShowManualForm((v) => !v)}
            className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500"
          >
            <Plus className="h-4 w-4" />
            {showManualForm ? "Fechar formulário" : "Anotar dúvida manual"}
          </button>

          <button
            type="button"
            data-testid="copy-teacher-guide-btn"
            disabled={!data || data.total_open === 0}
            onClick={() => void handleCopyAllForTeacher()}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-surface px-4 text-xs font-semibold text-slate-200 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
          >
            {copiedGuide ? (
              <>
                <ClipboardCheck className="h-4 w-4 text-emerald-300" />
                Roteiro copiado!
              </>
            ) : (
              <>
                <GraduationCap className="h-4 w-4 text-accent" />
                Copiar pauta p/ professor
              </>
            )}
          </button>

          <button
            type="button"
            data-testid="download-teacher-guide-btn"
            disabled={!data || data.total_open === 0}
            onClick={handleDownloadTeacherMarkdown}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-surface px-3.5 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
            title="Baixar arquivo .md organizado por Fase, Subfase, Exercício e Conceito"
          >
            <Download className="h-4 w-4 text-slate-400" />
            <span className="hidden sm:inline">Baixar .md</span>
          </button>

          <button
            type="button"
            data-testid="export-notebook-pdf-btn"
            disabled={exportingNotebookFormat !== null}
            onClick={() => void handleExportStudyNotebook("pdf")}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-emerald-400/35 bg-emerald-400/10 px-3.5 text-xs font-semibold text-emerald-200 transition-colors hover:bg-emerald-400/20 disabled:opacity-50"
            title="Exportar Caderno de Estudos completo (Fundamentos + Resumos Cegos + Dúvidas) em PDF"
          >
            <BookOpenCheck className="h-4 w-4 text-emerald-300" />
            <span>
              {exportingNotebookFormat === "pdf"
                ? "Gerando PDF..."
                : "Exportar Caderno (PDF)"}
            </span>
          </button>

          <button
            type="button"
            data-testid="export-notebook-md-btn"
            disabled={exportingNotebookFormat !== null}
            onClick={() => void handleExportStudyNotebook("markdown")}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-line bg-surface px-3.5 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white disabled:opacity-50"
            title="Exportar Caderno de Estudos completo em Markdown (.md)"
          >
            <Download className="h-4 w-4 text-accent" />
            <span>
              {exportingNotebookFormat === "markdown"
                ? "Exportando..."
                : "Caderno (.md)"}
            </span>
          </button>
        </div>

        <p className="text-xs text-slate-500">
          Captura automática ativa em Pré-teste, Código, Resumo Cego, Debug,
          Revisão e Tutor IA
        </p>
      </div>

      {/* ── Manual Doubt Form ─────────────────────────────────────────── */}
      {showManualForm && (
        <form
          onSubmit={(e) => void handleCreateManual(e)}
          data-testid="manual-doubt-form"
          className="space-y-4 rounded-2xl border border-accent/30 bg-surface p-5"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-indigo-200">
            <NotebookPen className="h-4 w-4 text-accent" />
            Registrar dúvida ou ponto para pesquisar depois
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-300">
                Fase &amp; Subfase
              </label>
              <select
                value={manualNodeSlug}
                onChange={(e) => setManualNodeSlug(e.target.value)}
                className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 text-xs text-slate-100 focus:border-accent focus:outline-none"
              >
                {nodes.length > 0 ? (
                  nodes.map((n) => (
                    <option key={n.slug} value={n.slug}>
                      Fase {n.phase} · {n.title}
                    </option>
                  ))
                ) : (
                  <option value="web-real-life">
                    Fase 0 · 0.1 Como a Web Funciona na Vida Real
                  </option>
                )}
              </select>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-300">
                Exercício da subfase
              </label>
              <select
                value={manualUnitType}
                onChange={(e) => setManualUnitType(e.target.value)}
                className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3 text-xs text-slate-100 focus:border-accent focus:outline-none"
              >
                {EXERCISE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-xs font-medium text-slate-300">
              Conceito em que teve dúvida
            </label>
            <input
              type="text"
              required
              value={manualConcept}
              onChange={(e) => setManualConcept(e.target.value)}
              placeholder="Ex.: Diferença prática entre >= e > em condições limite"
              className="h-10 w-full rounded-xl border border-line-strong bg-canvas px-3.5 text-sm text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
            />
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-300">
                O que gerou dúvida ou erro?
              </label>
              <textarea
                rows={3}
                required
                value={manualDetail}
                onChange={(e) => setManualDetail(e.target.value)}
                placeholder="Descreva o que ficou confuso para revisar depois..."
                className="w-full rounded-xl border border-line-strong bg-canvas p-3 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-medium text-slate-300">
                Pergunta para levar ao professor / pesquisa (opcional)
              </label>
              <textarea
                rows={3}
                value={manualNote}
                onChange={(e) => setManualNote(e.target.value)}
                placeholder="Ex.: Perguntar em aula quando usar validação no cliente vs. no servidor."
                className="w-full rounded-xl border border-line-strong bg-canvas p-3 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
              />
            </div>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowManualForm(false)}
              className="h-9 rounded-xl border border-line px-4 text-xs font-medium text-slate-300 hover:border-line-strong"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={savingManual}
              className="h-9 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {savingManual ? "Salvando..." : "Salvar na aba Dúvidas"}
            </button>
          </div>
        </form>
      )}

      {error && (
        <div className="rounded-xl border border-rose-400/30 bg-rose-400/10 p-4 text-xs text-rose-200">
          {error}
        </div>
      )}

      {/* ── Summary Metrics ───────────────────────────────────────────── */}
      <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-line bg-surface p-4">
          <p className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
            <HelpCircle className="h-3.5 w-3.5 text-amber-300" />
            Dúvidas em aberto
          </p>
          <p
            data-testid="doubts-open-count"
            className="num mt-2 text-2xl font-semibold text-slate-50"
          >
            {loading ? "—" : (data?.total_open ?? 0)}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            Conceitos aguardando reforço ou consulta
          </p>
        </div>

        <div className="rounded-2xl border border-line bg-surface p-4">
          <p className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
            <Flame className="h-3.5 w-3.5 text-rose-400" />
            Fraquezas recorrentes (2x+)
          </p>
          <p
            data-testid="doubts-recurrent-count"
            className="num mt-2 text-2xl font-semibold text-rose-200"
          >
            {loading ? "—" : (data?.recurrent_count ?? 0)}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            Pontos em que você tropeçou mais de uma vez
          </p>
        </div>

        <div className="rounded-2xl border border-line bg-surface p-4">
          <p className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
            <Layers className="h-3.5 w-3.5 text-indigo-300" />
            Subfase prioritária
          </p>
          {data?.weakest_subphase ? (
            <>
              <p className="mt-2 truncate text-sm font-semibold text-slate-100">
                {data.weakest_subphase.node_title}
              </p>
              <p className="mt-1 text-[11px] text-slate-400">
                Fase {data.weakest_subphase.phase} ·{" "}
                {data.weakest_subphase.open_count} ponto(s) em aberto
              </p>
            </>
          ) : (
            <>
              <p className="mt-2 text-sm font-semibold text-slate-300">
                Nenhuma pendência crítica
              </p>
              <p className="mt-1 text-[11px] text-slate-500">
                Continue praticando nos módulos ativos
              </p>
            </>
          )}
        </div>

        <div className="rounded-2xl border border-line bg-surface p-4">
          <p className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" />
            Dúvidas superadas
          </p>
          <p className="num mt-2 text-2xl font-semibold text-emerald-200">
            {loading ? "—" : (data?.total_resolved ?? 0)}
          </p>
          <p className="mt-1 text-[11px] text-slate-500">
            Se errar de novo no futuro, ela reabre sozinha
          </p>
        </div>
      </div>

      {/* ── Top Priority Weaknesses Banner ────────────────────────────── */}
      {data && data.top_weaknesses.length > 0 && statusFilter !== "resolved" && (
        <section
          data-testid="top-weaknesses-panel"
          className="space-y-3 rounded-2xl border border-amber-400/20 bg-amber-400/[0.04] p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-amber-200">
              <Sparkles className="h-4 w-4 text-amber-300" />
              Suas principais fraquezas no momento
            </h2>
            <span className="text-[11px] text-slate-400">
              Ordenadas por recorrência e atividade recente
            </span>
          </div>

          <div className="grid gap-2.5 md:grid-cols-2 lg:grid-cols-3">
            {data.top_weaknesses.slice(0, 3).map((w) => (
              <div
                key={`top-${w.id}`}
                className="flex flex-col justify-between gap-3 rounded-xl border border-line bg-canvas/80 p-3.5"
              >
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
                    <span className="truncate">
                      Fase {w.phase} · {w.node_title}
                    </span>
                    <span className="num shrink-0 rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                      {w.occurrences}x
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-slate-100">
                    {w.concept_label}
                  </p>
                  <p className="line-clamp-2 text-[11px] text-slate-400">
                    {w.exercise_label}
                  </p>
                </div>

                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => openAskTutorForDoubt(w)}
                    className="inline-flex items-center gap-1 rounded-lg bg-accent/15 px-2.5 py-1 text-[11px] font-semibold text-indigo-200 transition-colors hover:bg-accent/25 hover:text-white"
                  >
                    <Bot className="h-3 w-3" />
                    Destravar com Tutor
                  </button>
                  <a
                    href={buildSearchUrl(w)}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 rounded-lg border border-line px-2.5 py-1 text-[11px] text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                  >
                    Pesquisar
                    <ExternalLink className="h-2.5 w-2.5" />
                  </a>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* ── Filters ───────────────────────────────────────────────────── */}
      <div className="space-y-3 rounded-2xl border border-line bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-xl border border-line bg-canvas p-1">
            {(
              [
                { key: "open", label: `Em aberto (${data?.total_open ?? 0})` },
                {
                  key: "resolved",
                  label: `Resolvidas (${data?.total_resolved ?? 0})`,
                },
                {
                  key: "all",
                  label: `Todas (${data?.items.length ?? 0})`,
                },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                type="button"
                data-testid={`doubts-filter-${tab.key}`}
                onClick={() => setStatusFilter(tab.key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  statusFilter === tab.key
                    ? "bg-accent/20 text-indigo-100"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Buscar conceito, subfase ou exercício..."
              className="h-9 w-full rounded-xl border border-line bg-canvas pl-9 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 pt-1 text-xs">
          <span className="inline-flex items-center gap-1 text-slate-400">
            <Filter className="h-3.5 w-3.5" />
            Filtrar:
          </span>

          <select
            value={phaseFilter}
            onChange={(e) => {
              setPhaseFilter(e.target.value);
              setSubphaseFilter("all");
            }}
            aria-label="Filtrar por fase"
            className="h-8 rounded-lg border border-line bg-canvas px-2.5 text-xs text-slate-200 focus:border-accent focus:outline-none"
          >
            <option value="all">Todas as fases</option>
            {availablePhases.map(([p, title]) => (
              <option key={p} value={String(p)}>
                {title}
              </option>
            ))}
          </select>

          <select
            value={subphaseFilter}
            onChange={(e) => setSubphaseFilter(e.target.value)}
            aria-label="Filtrar por subfase"
            className="h-8 rounded-lg border border-line bg-canvas px-2.5 text-xs text-slate-200 focus:border-accent focus:outline-none"
          >
            <option value="all">Todas as subfases</option>
            {availableSubphases.map(([slug, info]) => (
              <option key={slug} value={slug}>
                Fase {info.phase} · {info.title}
              </option>
            ))}
          </select>

          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            aria-label="Filtrar por tipo de registro"
            className="h-8 rounded-lg border border-line bg-canvas px-2.5 text-xs text-slate-200 focus:border-accent focus:outline-none"
          >
            <option value="all">Erros + Dúvidas</option>
            <option value="errors">Somente erros e lacunas</option>
            <option value="questions">Somente dúvidas ao Tutor / manuais</option>
          </select>
        </div>
      </div>

      {/* ── Doubt Cards List ──────────────────────────────────────────── */}
      {loading ? (
        <div className="rounded-2xl border border-line bg-surface p-10 text-center text-sm text-slate-400">
          Carregando histórico de dúvidas e fraquezas...
        </div>
      ) : filteredItems.length === 0 ? (
        <div
          data-testid="doubts-empty-state"
          className="space-y-3 rounded-2xl border border-dashed border-line-strong bg-surface/60 p-10 text-center"
        >
          <Lightbulb className="mx-auto h-7 w-7 text-emerald-300" />
          <h3 className="text-base font-semibold text-slate-100">
            {data && data.items.length > 0
              ? "Nenhum item corresponde aos filtros selecionados"
              : "Nenhuma dúvida ou erro pendente ainda"}
          </h3>
          <p className="mx-auto max-w-lg text-xs leading-relaxed text-slate-400">
            Conforme você realiza os pré-testes, completa lacunas de código,
            escreve resumos cegos, resolve desafios de debug ou conversa com o
            Tutor IA, qualquer conceito em que você errar ou tiver dúvida
            aparecerá organizado aqui automaticamente.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredItems.map((item) => {
            const sourceInfo = SOURCE_META[item.source] ?? SOURCE_META.mistake;
            const isEditing = editingNoteId === item.id;
            const isResolved = item.status === "resolved";

            return (
              <article
                key={item.id}
                data-testid={`doubt-card-${item.id}`}
                className={`space-y-4 rounded-2xl border p-5 transition-colors ${
                  isResolved
                    ? "border-line bg-surface/50 opacity-80"
                    : "border-line-strong bg-surface"
                }`}
              >
                {/* 1. Hierarchy Breadcrumb: Fase -> Subfase -> Exercício */}
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5 text-slate-300">
                    <span className="rounded-md border border-line bg-canvas px-2 py-0.5 font-medium text-indigo-200">
                      {item.phase_title}
                    </span>
                    <span className="text-slate-600">›</span>
                    <span className="rounded-md border border-line bg-canvas px-2 py-0.5 font-medium text-slate-100">
                      Subfase: {item.node_title}
                    </span>
                    <span className="text-slate-600">›</span>
                    <span className="rounded-md border border-line bg-canvas px-2 py-0.5 text-slate-300">
                      {item.exercise_label}
                    </span>
                  </div>

                  <span className="text-[11px] text-slate-500">
                    {formatShortDate(item.last_seen_at)}
                  </span>
                </div>

                {/* 2. Concept Title + Source & Recurrence Badges */}
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Conceito em que errou / teve dúvida
                    </p>
                    <h3 className="text-base font-semibold text-slate-50 sm:text-lg">
                      {item.concept_label}
                    </h3>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${sourceInfo.badgeClass}`}
                    >
                      {item.source === "mistake" ||
                      item.source === "misconception" ? (
                        <AlertTriangle className="h-3 w-3" />
                      ) : (
                        <HelpCircle className="h-3 w-3" />
                      )}
                      {sourceInfo.label}
                    </span>

                    {item.occurrences >= 2 && (
                      <span className="num inline-flex items-center gap-1 rounded-full border border-amber-400/35 bg-amber-400/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-200">
                        <Flame className="h-3 w-3" />
                        {item.occurrences}x recorrente
                      </span>
                    )}

                    {isResolved && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-200">
                        <Check className="h-3 w-3" />
                        Dominada
                      </span>
                    )}
                  </div>
                </div>

                {/* 3. Detailed Explanation & Learner Excerpt */}
                <div className="space-y-2.5 rounded-xl border border-line bg-canvas/70 p-4 text-xs sm:text-[13px]">
                  <p className="leading-relaxed text-slate-200">
                    {item.detail}
                  </p>
                  {item.user_excerpt && (
                    <div className="border-t border-line pt-2.5 text-xs text-slate-400">
                      <span className="font-medium text-slate-300">
                        O que você escreveu / perguntou:{" "}
                      </span>
                      <span className="italic">&ldquo;{item.user_excerpt}&rdquo;</span>
                    </div>
                  )}
                </div>

                {/* 4. Personal Note for Teacher / Research */}
                {isEditing ? (
                  <div className="space-y-2 rounded-xl border border-accent/30 bg-canvas p-3.5">
                    <label className="block text-xs font-medium text-indigo-200">
                      Anotação pessoal (o que pesquisar ou perguntar ao
                      professor na vida real)
                    </label>
                    <textarea
                      rows={2}
                      value={noteDraft}
                      onChange={(e) => setNoteDraft(e.target.value)}
                      placeholder="Ex.: Pedir para o professor mostrar um caso real em produção..."
                      className="w-full rounded-lg border border-line-strong bg-surface p-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-accent focus:outline-none"
                    />
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setEditingNoteId(null)}
                        className="rounded-lg border border-line px-3 py-1 text-xs text-slate-300 hover:border-line-strong"
                      >
                        Cancelar
                      </button>
                      <button
                        type="button"
                        disabled={savingNoteId === item.id}
                        onClick={() => void handleSaveNote(item)}
                        className="rounded-lg bg-accent-strong px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
                      >
                        {savingNoteId === item.id ? "Salvando..." : "Salvar nota"}
                      </button>
                    </div>
                  </div>
                ) : item.personal_note ? (
                  <div className="flex items-start justify-between gap-3 rounded-xl border border-indigo-400/20 bg-indigo-400/[0.06] p-3.5 text-xs">
                    <div className="space-y-1">
                      <p className="font-semibold text-indigo-200">
                        Sua anotação / pergunta para o professor:
                      </p>
                      <p className="leading-relaxed text-slate-200">
                        {item.personal_note}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingNoteId(item.id);
                        setNoteDraft(item.personal_note ?? "");
                      }}
                      className="shrink-0 text-[11px] font-medium text-indigo-300 hover:text-white"
                    >
                      Editar
                    </button>
                  </div>
                ) : null}

                {/* 5. Action Bar: Tutor IA | Pesquisar | Professor | Refazer | Resolver */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      data-testid={`ask-tutor-doubt-${item.id}`}
                      onClick={() => openAskTutorForDoubt(item)}
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-accent-strong px-3.5 text-xs font-semibold text-white transition-colors hover:bg-indigo-500"
                    >
                      <Bot className="h-3.5 w-3.5" />
                      Perguntar ao Tutor
                    </button>

                    <a
                      href={buildSearchUrl(item)}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3 text-xs font-medium text-slate-200 transition-colors hover:border-line-strong hover:text-white"
                    >
                      <Search className="h-3.5 w-3.5 text-accent" />
                      Pesquisar melhor
                      <ArrowUpRight className="h-3 w-3 text-slate-400" />
                    </a>

                    <button
                      type="button"
                      onClick={() => void handleCopyItemForTeacher(item)}
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3 text-xs font-medium text-slate-200 transition-colors hover:border-line-strong hover:text-white"
                      title="Copia Fase, Subfase, Exercício, Conceito e Detalhe para levar a um professor"
                    >
                      {copiedId === item.id ? (
                        <>
                          <ClipboardCheck className="h-3.5 w-3.5 text-emerald-300" />
                          Copiado p/ professor!
                        </>
                      ) : (
                        <>
                          <ClipboardCopy className="h-3.5 w-3.5 text-amber-300" />
                          Levar p/ professor
                        </>
                      )}
                    </button>

                    {!item.personal_note && !isEditing && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingNoteId(item.id);
                          setNoteDraft("");
                        }}
                        className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                      >
                        <NotebookPen className="h-3.5 w-3.5 text-slate-400" />
                        Adicionar nota
                      </button>
                    )}

                    <Link
                      href={`/study/${item.node_slug}?stage=${encodeURIComponent(item.unit_type)}`}
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-line bg-canvas px-3 text-xs font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                    >
                      <BookOpenCheck className="h-3.5 w-3.5 text-emerald-300" />
                      Ir ao exercício
                    </Link>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      data-testid={`toggle-doubt-status-${item.id}`}
                      onClick={() => void handleToggleStatus(item)}
                      className={`inline-flex h-9 items-center gap-1.5 rounded-xl border px-3 text-xs font-semibold transition-colors ${
                        isResolved
                          ? "border-line text-slate-300 hover:border-line-strong hover:text-white"
                          : "border-emerald-400/30 bg-emerald-400/10 text-emerald-200 hover:bg-emerald-400/20"
                      }`}
                    >
                      {isResolved ? (
                        <>
                          <RotateCcw className="h-3.5 w-3.5" />
                          Reabrir
                        </>
                      ) : (
                        <>
                          <Check className="h-3.5 w-3.5" />
                          Marcar dominada
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      aria-label="Remover dúvida"
                      title="Remover registro"
                      onClick={() => void handleDelete(item)}
                      className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-line text-slate-500 transition-colors hover:border-rose-400/35 hover:text-rose-300"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* ── Contextual AI Tutor Drawer right inside the Dúvidas tab ──── */}
      <ConceptTutorDrawer
        open={tutorOpen}
        onOpen={() => setTutorOpen(true)}
        onClose={() => setTutorOpen(false)}
        nodeSlug={tutorNodeSlug}
        nodeTitle={tutorNodeTitle}
        unitType="doubts_review"
        focusItem={tutorFocusItem}
        externalPrompt={tutorExternalPrompt}
        onExternalPromptConsumed={() => setTutorExternalPrompt(null)}
      />
    </div>
  );
}
