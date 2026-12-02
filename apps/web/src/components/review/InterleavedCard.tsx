"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  BookOpenCheck,
  Bug,
  Check,
  CheckCircle2,
  CloudOff,
  Code2,
  ExternalLink,
  HelpCircle,
  Layers,
  Lightbulb,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Terminal,
  Wrench,
  XCircle,
} from "lucide-react";
import { AuthPromptBanner } from "@/components/auth/AuthPromptBanner";
import { usePwaStatus } from "@/components/pwa/PwaProvider";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  evaluateDiscursiveReviewAnswer,
  evaluateObjectiveReviewCard,
  fetchReviewQueue,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { openExternalUrl } from "@/lib/desktop-bridge";
import {
  formatArtifactMeta,
  renderInlineMarkdown,
} from "@/lib/inline-markdown";
import { shouldIgnoreKeyboardShortcut } from "@/lib/keyboard-utils";
import {
  loadCachedReviewQueue,
  saveCachedReviewQueue,
} from "@/lib/offline-store";
import type {
  ConfidenceLevel,
  DebugOption,
  FadedBlank,
  FSRSRating,
  PretestOption,
  PretestQuestion,
  ReviewEvaluateAnswerResponse,
  ReviewEvaluateObjectiveResponse,
  ReviewGradeResponse,
  ReviewQueueItem,
  ReviewQueueResponse,
} from "@/lib/types";

const DISPLAY_LETTERS = ["A", "B", "C", "D"];

const UNIT_TYPE_BADGE: Record<string, string> = {
  pretest: "Quiz de Recuperação",
  faded_example: "Lacunas de Código",
  debug_challenge: "Diagnóstico de Bug",
  blind_summary: "Autoexplicação Aberta",
};

const FSRS_RATING_LABELS: Record<
  FSRSRating,
  { label: string; style: string }
> = {
  1: {
    label: "FSRS: Reaprender (Errei)",
    style: "border-rose-400/35 bg-rose-400/12 text-rose-200",
  },
  2: {
    label: "FSRS: Difícil (Curto prazo)",
    style: "border-amber-400/35 bg-amber-400/12 text-amber-200",
  },
  3: {
    label: "FSRS: Bom (Retenção 90%)",
    style: "border-emerald-400/35 bg-emerald-400/12 text-emerald-200",
  },
  4: {
    label: "FSRS: Fácil (Salto longo)",
    style: "border-indigo-400/35 bg-indigo-400/12 text-indigo-200",
  },
};

interface FadedSegment {
  type: "text" | "blank";
  value: string;
  blank?: FadedBlank;
  blankIndex?: number;
}

function tokenizeLineWithBlanks(
  line: string,
  blanks: FadedBlank[]
): FadedSegment[] {
  if (!line || blanks.length === 0) {
    return [{ type: "text", value: line || " " }];
  }
  let segments: FadedSegment[] = [{ type: "text", value: line }];
  blanks.forEach((blank, bIdx) => {
    if (!blank.placeholder) return;
    const next: FadedSegment[] = [];
    for (const seg of segments) {
      if (seg.type !== "text" || !seg.value.includes(blank.placeholder)) {
        next.push(seg);
        continue;
      }
      const parts = seg.value.split(blank.placeholder);
      parts.forEach((part, pIdx) => {
        if (part) next.push({ type: "text", value: part });
        if (pIdx < parts.length - 1) {
          next.push({
            type: "blank",
            value: blank.placeholder,
            blank,
            blankIndex: bIdx,
          });
        }
      });
    }
    segments = next;
  });
  return segments.length > 0 ? segments : [{ type: "text", value: " " }];
}

function shuffleOptions<T extends { id: string }>(opts: T[]): T[] {
  const copy = [...opts];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

export function InterleavedCard() {
  const { token, quickStartSession } = useAuth();
  const { pendingSyncCount } = usePwaStatus();
  const [queueData, setQueueData] = useState<ReviewQueueResponse | null>(null);
  const [usingOfflineCache, setUsingOfflineCache] = useState(false);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [confidence, setConfidence] = useState<ConfidenceLevel | null>(null);

  // Polymorphic input states
  const [selectedOptionId, setSelectedOptionId] = useState<string>("");
  const [blankValues, setBlankValues] = useState<Record<string, string>>({});
  const [answerText, setAnswerText] = useState("");
  const [shuffledMcqOptions, setShuffledMcqOptions] = useState<
    (PretestOption | DebugOption)[]
  >([]);

  // Evaluation result states
  const [objectiveEval, setObjectiveEval] =
    useState<ReviewEvaluateObjectiveResponse | null>(null);
  const [discursiveEval, setDiscursiveEval] =
    useState<ReviewEvaluateAnswerResponse | null>(null);

  // Default strictly to due reviews only (never pull unstudied future topics!)
  const [includeAhead, setIncludeAhead] = useState(false);
  const [loading, setLoading] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const resetCardState = useCallback(() => {
    setConfidence(null);
    setSelectedOptionId("");
    setBlankValues({});
    setAnswerText("");
    setObjectiveEval(null);
    setDiscursiveEval(null);
    setError(null);
  }, []);

  const loadQueue = useCallback(
    async (explicitToken?: string, aheadMode = includeAhead) => {
      const activeToken = explicitToken ?? token;
      if (!activeToken) return;
      setLoading(true);
      setError(null);
      try {
        const res = await fetchReviewQueue({
          token: activeToken,
          includeNew: aheadMode,
          limit: 15,
        });
        setQueueData(res);
        setUsingOfflineCache(false);
        await saveCachedReviewQueue(res);
        setCurrentIndex(0);
        resetCardState();
      } catch (err) {
        const cached = await loadCachedReviewQueue();
        if (cached && cached.items.length > 0) {
          setQueueData(cached);
          setUsingOfflineCache(true);
          setCurrentIndex(0);
          resetCardState();
        } else {
          setError(
            err instanceof Error ? err.message : "Falha ao carregar fila FSRS"
          );
        }
      } finally {
        setLoading(false);
      }
    },
    [token, includeAhead, resetCardState]
  );

  useEffect(() => {
    if (token) {
      void loadQueue(token, includeAhead);
    }
  }, [token, includeAhead, loadQueue]);

  const currentItem: ReviewQueueItem | null =
    queueData?.items[currentIndex] ?? null;

  // Resolve active question for pretest or options for debug_challenge and shuffle once per card
  const activePretestQuestion: PretestQuestion | null = useMemo(() => {
    if (!currentItem || currentItem.unit_type !== "pretest") return null;
    const questions =
      (currentItem.content_json.questions as PretestQuestion[] | undefined) ??
      [];
    if (questions.length === 0) return null;
    if (currentItem.active_question_id) {
      const found = questions.find(
        (q) => q.id === currentItem.active_question_id
      );
      if (found) return found;
    }
    return questions[0];
  }, [currentItem]);

  useEffect(() => {
    if (!currentItem) {
      setShuffledMcqOptions([]);
      return;
    }
    if (currentItem.unit_type === "pretest" && activePretestQuestion) {
      setShuffledMcqOptions(shuffleOptions(activePretestQuestion.options));
    } else if (currentItem.unit_type === "debug_challenge") {
      const rawOpts =
        (currentItem.content_json.options as DebugOption[] | undefined) ?? [];
      setShuffledMcqOptions(shuffleOptions(rawOpts));
    } else {
      setShuffledMcqOptions([]);
    }
  }, [currentItem, activePretestQuestion]);

  const fadedBlanks: FadedBlank[] = useMemo(() => {
    if (!currentItem || currentItem.unit_type !== "faded_example") return [];
    return (
      (currentItem.content_json.blanks as FadedBlank[] | undefined) ?? []
    );
  }, [currentItem]);

  const parsedFadedLines = useMemo(() => {
    if (!currentItem || currentItem.unit_type !== "faded_example") return [];
    const starterCode = String(currentItem.content_json.starter_code ?? "");
    return starterCode
      .split("\n")
      .map((line) => tokenizeLineWithBlanks(line, fadedBlanks));
  }, [currentItem, fadedBlanks]);

  const anyEvaluated = Boolean(objectiveEval || discursiveEval);
  const activeGrade: ReviewGradeResponse | null =
    objectiveEval?.grade ?? discursiveEval?.grade ?? null;

  const isAnswerReady = useMemo(() => {
    if (!currentItem) return false;
    if (
      currentItem.unit_type === "pretest" ||
      currentItem.unit_type === "debug_challenge"
    ) {
      return Boolean(selectedOptionId);
    }
    if (currentItem.unit_type === "faded_example") {
      return (
        fadedBlanks.length > 0 &&
        fadedBlanks.every((b) => Boolean(blankValues[b.id]?.trim()))
      );
    }
    return answerText.trim().length >= 5;
  }, [
    currentItem,
    selectedOptionId,
    fadedBlanks,
    blankValues,
    answerText,
  ]);

  const handleSubmitCard = useCallback(async () => {
    if (!currentItem || !confidence || !isAnswerReady) return;
    setEvaluating(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      if (currentItem.unit_type === "blind_summary") {
        const res = await evaluateDiscursiveReviewAnswer({
          token: activeToken,
          unitId: currentItem.unit_id,
          userAnswerText: answerText.trim(),
          confidenceLevel: confidence,
        });
        setDiscursiveEval(res);
      } else {
        const res = await evaluateObjectiveReviewCard({
          token: activeToken,
          unitId: currentItem.unit_id,
          confidenceLevel: confidence,
          questionId: activePretestQuestion?.id ?? null,
          selectedOptionId: selectedOptionId || null,
          blanks: blankValues,
        });
        setObjectiveEval(res);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Falha ao avaliar sua resposta de revisão."
      );
    } finally {
      setEvaluating(false);
    }
  }, [
    currentItem,
    confidence,
    isAnswerReady,
    token,
    quickStartSession,
    answerText,
    activePretestQuestion,
    selectedOptionId,
    blankValues,
  ]);

  const handleNextCard = useCallback(() => {
    setCurrentIndex((prev) => prev + 1);
    resetCardState();
  }, [resetCardState]);

  // Keyboard shortcuts: A/B/C/D for MCQ options, 1/2/3 for confidence, Enter to advance
  useEffect(() => {
    if (!currentItem || loading) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (shouldIgnoreKeyboardShortcut(e)) return;

      if (!anyEvaluated) {
        if (e.key === "1") {
          e.preventDefault();
          setConfidence("low");
          return;
        }
        if (e.key === "2") {
          e.preventDefault();
          setConfidence("medium");
          return;
        }
        if (e.key === "3") {
          e.preventDefault();
          setConfidence("high");
          return;
        }

        if (
          currentItem.unit_type === "pretest" ||
          currentItem.unit_type === "debug_challenge"
        ) {
          const upper = e.key.toUpperCase();
          const idx = DISPLAY_LETTERS.indexOf(upper);
          if (idx !== -1 && shuffledMcqOptions[idx]) {
            e.preventDefault();
            setSelectedOptionId(shuffledMcqOptions[idx].id);
          }
        }
        return;
      }

      if (e.key === "Enter") {
        e.preventDefault();
        handleNextCard();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    currentItem,
    loading,
    anyEvaluated,
    shuffledMcqOptions,
    handleNextCard,
  ]);

  if (!token) {
    return <AuthPromptBanner contextLabel="sua fila diária de revisão FSRS" />;
  }

  const wordCount = answerText.trim().split(/\s+/).filter(Boolean).length;
  const covered =
    discursiveEval?.concept_breakdown.filter((c) => c.covered) ?? [];
  const gaps =
    discursiveEval?.concept_breakdown.filter((c) => !c.covered) ?? [];
  const totalStudied = queueData?.total_studied_cards ?? 0;

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-line bg-surface p-3.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-accent/25 bg-accent/10 px-2.5 py-1 font-medium text-indigo-200">
            <Layers className="h-3.5 w-3.5 text-accent" />
            {queueData
              ? `Interleaving: ${queueData.distinct_nodes_count} ${
                  queueData.distinct_nodes_count === 1
                    ? "tópico"
                    : "nós misturados"
                }`
              : "Carregando fila..."}
          </span>
          {usingOfflineCache && (
            <span className="inline-flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-2 py-1 font-medium text-amber-200">
              <CloudOff className="h-3 w-3" />
              Cache IndexedDB
            </span>
          )}
          {pendingSyncCount > 0 && (
            <span className="font-mono text-amber-300">
              Outbox: {pendingSyncCount}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            data-testid="toggle-review-ahead-btn"
            onClick={() => setIncludeAhead((v) => !v)}
            className="cursor-pointer rounded-lg border border-line-strong bg-canvas px-2.5 py-1 text-slate-300 transition-colors hover:border-accent/50 hover:text-white"
          >
            {includeAhead
              ? "Modo: Adiantar Já Estudados"
              : "Modo: Só Vencidos"}
          </button>
          <button
            type="button"
            onClick={() => void loadQueue()}
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-line-strong bg-canvas px-2.5 py-1 text-slate-300 hover:border-accent/50"
            aria-label="Atualizar fila"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-4 text-xs text-rose-200">
          {error}
        </div>
      )}

      {loading && (
        <div className="h-72 animate-pulse rounded-2xl border border-line bg-surface" />
      )}

      {/* ── Card Ativo Polimórfico ───────────────────────────────────── */}
      {!loading &&
        currentItem &&
        (() => {
          const ratingMeta = activeGrade
            ? FSRS_RATING_LABELS[activeGrade.rating]
            : null;
          const artifactMeta = formatArtifactMeta(
            currentItem.content_json,
            "revisao_codigo.py"
          );

          const blankFeedback =
            (objectiveEval?.feedback?.blanks as
              | {
                  blank_id: string;
                  submitted: string;
                  is_correct: boolean;
                  expected_sample?: string;
                  hint: string | null;
                }[]
              | undefined) ?? [];

          const correctOptionId = String(
            objectiveEval?.feedback?.correct_option_id ?? ""
          );

          return (
            <article
              data-testid="interleaved-review-card"
              className="surface-elevated space-y-5 rounded-2xl border border-line bg-surface p-5 sm:p-7"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-md border border-accent/25 bg-accent/10 px-2.5 py-0.5 font-medium text-indigo-200">
                    Fase {currentItem.phase} · {currentItem.node_title}
                  </span>
                  <span className="rounded-md border border-line bg-canvas/80 px-2 py-0.5 text-[11px] text-slate-300">
                    {UNIT_TYPE_BADGE[currentItem.unit_type] ??
                      currentItem.unit_type}
                  </span>
                  {currentItem.priority_reason === "illusion_of_competence" && (
                    <span className="rounded-md border border-rose-400/30 bg-rose-400/10 px-2 py-0.5 font-medium text-rose-200">
                      Prioridade Alta
                    </span>
                  )}
                </div>
                <span className="num text-slate-400">
                  Card {currentIndex + 1} de {queueData?.items.length ?? 1}
                </span>
              </div>

              {/* ── FORMATO 1: QUIZ DE MÚLTIPLA ESCOLHA (`pretest`) ───── */}
              {currentItem.unit_type === "pretest" && activePretestQuestion && (
                <div className="space-y-4">
                  <p className="whitespace-pre-line text-sm font-semibold leading-relaxed text-slate-50 sm:text-base">
                    {renderInlineMarkdown(activePretestQuestion.prompt)}
                  </p>

                  <div className="space-y-2">
                    {shuffledMcqOptions.map((rawOpt, optIdx) => {
                      const opt = rawOpt as PretestOption;
                      const displayLetter =
                        DISPLAY_LETTERS[optIdx] ?? opt.id.toUpperCase();
                      const chosen = selectedOptionId === opt.id;
                      const showCorrect =
                        Boolean(objectiveEval) && opt.id === correctOptionId;
                      const showWrong =
                        Boolean(objectiveEval) &&
                        chosen &&
                        !objectiveEval?.is_correct;

                      return (
                        <button
                          key={opt.id}
                          type="button"
                          disabled={anyEvaluated || evaluating}
                          data-testid={`review-mcq-opt-${opt.id}`}
                          onClick={() => setSelectedOptionId(opt.id)}
                          className={`w-full rounded-xl border px-3.5 py-3 text-left text-xs transition-colors sm:text-sm ${
                            showCorrect
                              ? "border-emerald-400/60 bg-emerald-400/12 text-emerald-100"
                              : showWrong
                                ? "border-rose-400/60 bg-rose-400/12 text-rose-100"
                                : chosen
                                  ? "border-accent bg-accent/15 text-slate-50"
                                  : "border-line bg-canvas/70 text-slate-300 hover:border-line-strong hover:bg-canvas"
                          }`}
                        >
                          <kbd className="mr-2.5 inline-flex h-5 w-5 items-center justify-center rounded border border-line-strong bg-surface font-mono text-[11px] font-bold uppercase text-indigo-300">
                            {displayLetter}
                          </kbd>
                          {renderInlineMarkdown(opt.text)}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* ── FORMATO 2: DIAGNÓSTICO DE INCIDENTE (`debug_challenge`) ── */}
              {currentItem.unit_type === "debug_challenge" && (
                <div className="space-y-4">
                  <div className="space-y-1.5">
                    <p className="flex items-center gap-2 text-sm font-semibold text-white sm:text-base">
                      <Bug className="h-4 w-4 shrink-0 text-rose-400" />
                      {String(
                        currentItem.content_json.title ?? "Diagnóstico de Bug"
                      )}
                    </p>
                    <p className="text-xs leading-relaxed text-slate-300 sm:text-sm">
                      {renderInlineMarkdown(
                        String(currentItem.content_json.incident_context ?? "")
                      )}
                    </p>
                  </div>

                  {Boolean(currentItem.content_json.symptom_logs) && (
                    <div className="flex items-start gap-2 rounded-xl border border-rose-500/30 bg-slate-950 p-3 font-mono text-xs text-rose-300">
                      <Terminal className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                      <span className="break-all">
                        {String(currentItem.content_json.symptom_logs)}
                      </span>
                    </div>
                  )}

                  {Boolean(currentItem.content_json.buggy_code) && (
                    <pre className="code-comfort overflow-x-auto whitespace-pre-wrap break-words rounded-xl border border-line-strong bg-canvas p-4 font-mono text-xs leading-7 text-slate-200">
                      <code>
                        {String(currentItem.content_json.buggy_code)}
                      </code>
                    </pre>
                  )}

                  <div className="space-y-2">
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Marque a causa-raiz do problema:
                    </p>
                    {shuffledMcqOptions.map((rawOpt, optIdx) => {
                      const opt = rawOpt as DebugOption;
                      const displayLetter =
                        DISPLAY_LETTERS[optIdx] ?? opt.id.toUpperCase();
                      const chosen = selectedOptionId === opt.id;
                      const showCorrect =
                        Boolean(objectiveEval) && opt.id === correctOptionId;
                      const showWrong =
                        Boolean(objectiveEval) &&
                        chosen &&
                        !objectiveEval?.is_correct;

                      return (
                        <button
                          key={opt.id}
                          type="button"
                          disabled={anyEvaluated || evaluating}
                          data-testid={`review-debug-opt-${opt.id}`}
                          onClick={() => setSelectedOptionId(opt.id)}
                          className={`w-full rounded-xl border px-3.5 py-3 text-left text-xs transition-colors sm:text-sm ${
                            showCorrect
                              ? "border-emerald-400/60 bg-emerald-400/12 text-emerald-100"
                              : showWrong
                                ? "border-rose-400/60 bg-rose-400/12 text-rose-100"
                                : chosen
                                  ? "border-accent bg-accent/15 text-slate-50"
                                  : "border-line bg-canvas/70 text-slate-300 hover:border-line-strong hover:bg-canvas"
                          }`}
                        >
                          <kbd className="mr-2.5 inline-flex h-5 w-5 items-center justify-center rounded border border-line-strong bg-surface font-mono text-[11px] font-bold uppercase text-indigo-300">
                            {displayLetter}
                          </kbd>
                          {renderInlineMarkdown(opt.diagnosis)}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* ── FORMATO 3: LACUNAS DIRETO NO CÓDIGO (`faded_example`) ── */}
              {currentItem.unit_type === "faded_example" && (
                <div className="space-y-4">
                  <p className="text-xs leading-relaxed text-slate-200 sm:text-sm">
                    {renderInlineMarkdown(
                      String(
                        currentItem.content_json.instructions ??
                          "Preencha as lacunas abaixo para reconstruir a lógica do módulo:"
                      )
                    )}
                  </p>

                  <div className="rounded-xl border border-line-strong bg-canvas p-4">
                    <div className="mb-2.5 flex items-center justify-between border-b border-line pb-2 text-xs font-mono text-slate-400">
                      <span className="inline-flex items-center gap-2">
                        <Code2 className="h-4 w-4 text-accent" />
                        <span>{artifactMeta.filename}</span>
                      </span>
                      <span className="text-[11px] text-slate-500">
                        {artifactMeta.languageLabel}
                      </span>
                    </div>

                    <div className="code-comfort space-y-0.5 font-mono text-xs leading-8 text-slate-100 sm:text-sm">
                      {parsedFadedLines.map((segments, lineIdx) => {
                        const lineBlanks = segments
                          .filter((s) => s.type === "blank" && s.blank)
                          .map((s) => ({
                            blank: s.blank!,
                            idx: s.blankIndex ?? 0,
                            fb: blankFeedback.find(
                              (f) => f.blank_id === s.blank!.id
                            ),
                          }));

                        return (
                          <div key={lineIdx} className="space-y-1">
                            <div className="flex items-baseline rounded px-1">
                              <span className="w-6 shrink-0 select-none pr-2.5 text-right text-[11px] text-slate-600">
                                {lineIdx + 1}
                              </span>
                              <div className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                                {segments.map((seg, sIdx) => {
                                  if (seg.type === "text") {
                                    return <span key={sIdx}>{seg.value}</span>;
                                  }
                                  const blank = seg.blank!;
                                  const bIdx = seg.blankIndex ?? 0;
                                  const val = blankValues[blank.id] ?? "";
                                  const fb = blankFeedback.find(
                                    (b) => b.blank_id === blank.id
                                  );
                                  const charWidth = Math.max(
                                    9,
                                    Math.min(30, (val.length || 9) + 3)
                                  );

                                  return (
                                    <span
                                      key={`${blank.id}-${sIdx}`}
                                      className="mx-0.5 inline-flex items-center align-baseline"
                                    >
                                      <input
                                        type="text"
                                        autoCapitalize="none"
                                        autoCorrect="off"
                                        spellCheck={false}
                                        disabled={anyEvaluated || evaluating}
                                        aria-label={`Lacuna ${bIdx + 1}`}
                                        data-testid={`review-faded-input-${blank.id}`}
                                        value={val}
                                        onChange={(e) =>
                                          setBlankValues((prev) => ({
                                            ...prev,
                                            [blank.id]: e.target.value,
                                          }))
                                        }
                                        placeholder={`lacuna_${bIdx + 1}`}
                                        style={{ width: `${charWidth}ch` }}
                                        className={`inline-block rounded-md border px-2 py-0.5 font-mono text-[0.95em] leading-6 transition-all focus:outline-none focus:ring-2 ${
                                          fb
                                            ? fb.is_correct
                                              ? "border-emerald-400/70 bg-emerald-400/15 text-emerald-100"
                                              : "border-amber-400/70 bg-amber-400/15 text-amber-100"
                                            : val.trim()
                                              ? "border-accent bg-accent/20 text-white focus:ring-accent/35"
                                              : "border-accent/45 bg-accent/10 text-indigo-100 placeholder:text-indigo-300/50 focus:border-accent"
                                        }`}
                                      />
                                      {fb?.is_correct && (
                                        <CheckCircle2 className="ml-1 inline h-3.5 w-3.5 shrink-0 text-emerald-400" />
                                      )}
                                    </span>
                                  );
                                })}
                              </div>
                            </div>

                            {lineBlanks.some(
                              (lb) => lb.fb && !lb.fb.is_correct
                            ) && (
                              <div className="ml-6 space-y-1 pb-1">
                                {lineBlanks
                                  .filter((lb) => lb.fb && !lb.fb.is_correct)
                                  .map((lb) => (
                                    <div
                                      key={lb.blank.id}
                                      className="rounded-lg border border-amber-400/25 bg-amber-400/10 px-3 py-1 font-sans text-xs text-amber-200"
                                    >
                                      <strong>Lacuna {lb.idx + 1}:</strong>{" "}
                                      esperado{" "}
                                      <code className="rounded bg-black/30 px-1 py-0.5 font-mono text-emerald-200">
                                        {lb.fb?.expected_sample}
                                      </code>
                                      {lb.fb?.hint
                                        ? ` — ${lb.fb.hint}`
                                        : ""}
                                    </div>
                                  ))}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}

              {/* ── FORMATO 4: AUTOEXPLICAÇÃO DISCURSIVA (`blind_summary`) ── */}
              {currentItem.unit_type === "blind_summary" && (
                <div className="space-y-4">
                  <p className="whitespace-pre-line text-sm font-semibold leading-relaxed text-slate-50 sm:text-base">
                    {renderInlineMarkdown(
                      String(
                        currentItem.content_json.elaborative_prompt ??
                          currentItem.content_json.title ??
                          "Explique o conceito com suas próprias palavras:"
                      )
                    )}
                  </p>

                  <div className="flex items-start gap-2.5 rounded-xl border border-line bg-canvas/60 px-3.5 py-2.5 text-xs leading-relaxed text-slate-300">
                    <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
                    <p>
                      <strong className="text-slate-100">
                        Autoexplicação corrigida por IA:
                      </strong>{" "}
                      sua resposta será avaliada respeitando apenas o
                      vocabulário ensinado até esta subfase.
                    </p>
                  </div>

                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <label
                        htmlFor="review-discursive-input"
                        className="font-medium text-slate-200"
                      >
                        Sua resposta discursiva
                      </label>
                      <span className="num text-slate-500">
                        {wordCount} {wordCount === 1 ? "palavra" : "palavras"}
                      </span>
                    </div>
                    <textarea
                      id="review-discursive-input"
                      data-testid="review-discursive-textarea"
                      rows={4}
                      disabled={anyEvaluated || evaluating}
                      value={answerText}
                      onChange={(e) => setAnswerText(e.target.value)}
                      placeholder="Explique com suas próprias palavras de forma simples e direta..."
                      className="w-full rounded-xl border border-line-strong bg-canvas p-3.5 text-sm leading-relaxed text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none disabled:opacity-70"
                    />
                  </div>
                </div>
              )}

              <ConfidenceMeter
                value={confidence}
                onChange={setConfidence}
                disabled={anyEvaluated || evaluating}
                showShortcuts
              />

              {!anyEvaluated ? (
                <button
                  type="button"
                  disabled={!confidence || !isAnswerReady || evaluating}
                  data-testid="evaluate-review-answer-btn"
                  onClick={() => void handleSubmitCard()}
                  className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500 disabled:opacity-40"
                >
                  <Sparkles
                    className={`h-4 w-4 ${evaluating ? "animate-spin" : ""}`}
                  />
                  <span>
                    {evaluating
                      ? "Verificando resposta..."
                      : !isAnswerReady
                        ? currentItem.unit_type === "blind_summary"
                          ? "Escreva sua explicação acima"
                          : currentItem.unit_type === "faded_example"
                            ? "Preencha todas as lacunas acima"
                            : "Escolha uma alternativa acima"
                        : !confidence
                          ? "Selecione sua Confiança acima para Confirmar"
                          : "Confirmar Resposta e Agendar Revisão"}
                  </span>
                </button>
              ) : (
                /* ── Painel Unificado de Feedback Pós-Resposta ─────────── */
                <div
                  data-testid="review-ai-evaluation-feedback"
                  className="space-y-4 rounded-2xl border border-line-strong bg-canvas/75 p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      {(objectiveEval?.is_correct ?? discursiveEval?.passed) ? (
                        <CheckCircle2 className="h-6 w-6 text-emerald-400" />
                      ) : (
                        <XCircle className="h-6 w-6 text-amber-400" />
                      )}
                      <div>
                        <p className="text-xs text-slate-400">
                          {(objectiveEval?.is_correct ?? discursiveEval?.passed)
                            ? "Conceito recuperado com sucesso!"
                            : "Revisão produtiva — veja o ajuste abaixo"}
                        </p>
                        <p className="num text-2xl font-semibold text-slate-50">
                          {Math.round(
                            ((objectiveEval?.score ?? discursiveEval?.score) ??
                              0) * 100
                          )}
                          %
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {ratingMeta && (
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-1 text-[11px] font-semibold ${ratingMeta.style}`}
                        >
                          {ratingMeta.label}
                        </span>
                      )}
                      {discursiveEval && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-1 text-[11px] text-slate-300">
                          <Sparkles className="h-3 w-3 text-accent" />
                          {discursiveEval.grader_mode === "ollama_local_rag"
                            ? `Ollama · ${discursiveEval.model_used}`
                            : discursiveEval.grader_mode === "openrouter_llm"
                              ? `OpenRouter · ${discursiveEval.model_used}`
                              : "Rubrica Local"}
                        </span>
                      )}
                      {discursiveEval &&
                        discursiveEval.mcp_tools_used.length > 0 && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-1 text-[11px] text-emerald-200">
                            <Wrench className="h-3 w-3" />
                            MCP: {discursiveEval.mcp_tools_used.length} tools
                          </span>
                        )}
                    </div>
                  </div>

                  {activeGrade && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface/60 px-3.5 py-2 text-xs text-slate-300">
                      <span>{activeGrade.calibration.message}</span>
                      <span className="num shrink-0 text-slate-400">
                        Próxima:{" "}
                        {new Date(activeGrade.due_date).toLocaleDateString(
                          "pt-BR"
                        )}
                      </span>
                    </div>
                  )}

                  {activeGrade?.calibration.illusion_of_competence && (
                    <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/35 p-3.5 text-xs text-rose-100">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                      <p>
                        <strong>Ilusão de Competência detectada:</strong> você
                        marcou confiança alta, mas houve erro. Este card foi
                        priorizado para consolidar a base.
                      </p>
                    </div>
                  )}

                  {/* Explicação de Quiz / Debug */}
                  {objectiveEval &&
                    Boolean(objectiveEval.feedback.explanation) && (
                      <div className="rounded-xl border border-line bg-surface/70 p-3.5 text-xs leading-relaxed text-slate-200">
                        {renderInlineMarkdown(
                          String(objectiveEval.feedback.explanation)
                        )}
                      </div>
                    )}

                  {objectiveEval &&
                    Boolean(objectiveEval.feedback.fix_explanation) && (
                      <div className="space-y-3">
                        <p className="text-xs leading-relaxed text-slate-200">
                          {renderInlineMarkdown(
                            String(objectiveEval.feedback.fix_explanation)
                          )}
                        </p>
                        {Boolean(objectiveEval.feedback.fixed_code) && (
                          <pre className="overflow-x-auto whitespace-pre-wrap break-words rounded-xl border border-emerald-500/30 bg-slate-900 p-3.5 font-mono text-xs leading-6 text-emerald-100">
                            <code>
                              {String(objectiveEval.feedback.fixed_code)}
                            </code>
                          </pre>
                        )}
                      </div>
                    )}

                  {/* Feedback Discursivo (`blind_summary`) */}
                  {discursiveEval && (
                    <>
                      {discursiveEval.detected_misconceptions.length > 0 && (
                        <div className="space-y-1.5">
                          <p className="flex items-center gap-1.5 text-xs font-semibold text-rose-300">
                            <AlertTriangle className="h-3.5 w-3.5" />
                            Pontos para corrigir
                          </p>
                          <ul className="space-y-1.5">
                            {discursiveEval.detected_misconceptions.map(
                              (m, idx) => (
                                <li
                                  key={idx}
                                  className="rounded-xl border border-rose-400/20 bg-rose-400/[0.06] p-3 text-xs leading-relaxed text-rose-100"
                                >
                                  {renderInlineMarkdown(m)}
                                </li>
                              )
                            )}
                          </ul>
                        </div>
                      )}

                      {covered.length > 0 && (
                        <div className="space-y-1.5">
                          <p className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
                            <Check className="h-3.5 w-3.5" />O que você acertou
                          </p>
                          <ul className="space-y-1.5">
                            {covered.map((item) => (
                              <li
                                key={item.concept_id}
                                className="rounded-xl border border-emerald-400/15 bg-emerald-400/[0.05] p-3 text-xs"
                              >
                                <p className="font-medium text-slate-100">
                                  {item.label}
                                </p>
                                <p className="mt-0.5 text-slate-400">
                                  {item.evidence_or_gap}
                                </p>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {gaps.length > 0 && (
                        <div className="space-y-1.5">
                          <p className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                            <Lightbulb className="h-3.5 w-3.5" />
                            Lacunas para reforçar
                          </p>
                          <ul className="space-y-1.5">
                            {gaps.map((item) => (
                              <li
                                key={item.concept_id}
                                className="rounded-xl border border-amber-400/15 bg-amber-400/[0.05] p-3 text-xs"
                              >
                                <p className="font-medium text-slate-100">
                                  {item.label}
                                </p>
                                <p className="mt-0.5 text-slate-400">
                                  {item.evidence_or_gap}
                                </p>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {discursiveEval.elaborative_follow_up && (
                        <div className="space-y-1.5">
                          <p className="flex items-center gap-1.5 text-xs font-semibold text-indigo-200">
                            <HelpCircle className="h-3.5 w-3.5" />
                            Reflexão rápida
                          </p>
                          <p className="rounded-xl border border-accent/20 bg-accent/[0.07] p-3 text-xs leading-relaxed text-indigo-100">
                            {renderInlineMarkdown(
                              discursiveEval.elaborative_follow_up
                            )}
                          </p>
                        </div>
                      )}

                      {discursiveEval.rag_citations.length > 0 && (
                        <div className="space-y-1.5 border-t border-line pt-3">
                          <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                            <BookOpenCheck className="h-3.5 w-3.5 text-emerald-300" />
                            Fontes oficiais consultadas
                          </p>
                          <div className="flex flex-wrap gap-2">
                            {discursiveEval.rag_citations.map((cit) => (
                              <button
                                key={cit.slug}
                                type="button"
                                onClick={() =>
                                  void openExternalUrl(cit.source_url)
                                }
                                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-[11px] text-indigo-200 transition-colors hover:border-accent/50 hover:text-white"
                              >
                                <span>{cit.source_name}</span>
                                <ExternalLink className="h-3 w-3 shrink-0" />
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </>
                  )}

                  <button
                    type="button"
                    data-testid="next-review-card-btn"
                    onClick={handleNextCard}
                    className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white transition-colors hover:bg-indigo-500"
                  >
                    <span>Próximo Card Intercalado</span>
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              )}
            </article>
          );
        })()}

      {/* ── Estado Vazio Inteligente (Zero "Revisão do Futuro") ──────── */}
      {!loading && queueData && !currentItem && (
        <div
          data-testid="review-empty-state"
          className="space-y-4 rounded-2xl border border-emerald-500/30 bg-surface p-8 text-center"
        >
          <Sparkles className="mx-auto h-8 w-8 text-emerald-400" />
          {totalStudied === 0 ? (
            <>
              <h2 className="text-lg font-bold text-white">
                Sua fila nasce conforme você estuda
              </h2>
              <p className="mx-auto max-w-md text-xs leading-relaxed text-slate-300 sm:text-sm">
                Nunca cobramos conteúdos que você ainda não viu! Conclua as
                primeiras etapas de um módulo no Roadmap para agendar suas
                revisões espaçadas no seu ritmo.
              </p>
              <div className="flex justify-center pt-1">
                <Link
                  href="/roadmap"
                  className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-5 text-xs font-semibold text-white transition-colors hover:bg-indigo-500"
                >
                  <BookOpen className="h-4 w-4" />
                  Ir para o Roadmap
                </Link>
              </div>
            </>
          ) : (
            <>
              <h2 className="text-lg font-bold text-white">
                Revisões de hoje em dia!
              </h2>
              <p className="mx-auto max-w-md text-xs leading-relaxed text-slate-300 sm:text-sm">
                Você não tem cards vencidos neste momento. Pode avançar para o
                próximo módulo do Roadmap ou praticar antecipadamente apenas o
                que já estudou ({totalStudied}{" "}
                {totalStudied === 1 ? "card estudado" : "cards estudados"}).
              </p>
              <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
                <Link
                  href="/roadmap"
                  className="inline-flex h-10 items-center gap-2 rounded-xl bg-accent-strong px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-500"
                >
                  <BookOpen className="h-4 w-4" />
                  Próximo módulo no Roadmap
                </Link>
                {!includeAhead && (
                  <button
                    type="button"
                    onClick={() => setIncludeAhead(true)}
                    className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl border border-line-strong bg-canvas px-4 text-xs font-semibold text-slate-200 transition-colors hover:border-accent/50 hover:text-white"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                    Adiantar já estudados
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {queueData?.science_tip && (
        <ScienceTipCard scienceRef={queueData.science_tip} />
      )}
    </div>
  );
}
