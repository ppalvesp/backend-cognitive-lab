"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  Check,
  CloudOff,
  ExternalLink,
  HelpCircle,
  Layers,
  Lightbulb,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { AuthPromptBanner } from "@/components/auth/AuthPromptBanner";
import { usePwaStatus } from "@/components/pwa/PwaProvider";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  evaluateDiscursiveReviewAnswer,
  fetchReviewQueue,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { openExternalUrl } from "@/lib/desktop-bridge";
import { shouldIgnoreKeyboardShortcut } from "@/lib/keyboard-utils";
import {
  loadCachedReviewQueue,
  saveCachedReviewQueue,
} from "@/lib/offline-store";
import type {
  ConfidenceLevel,
  FSRSRating,
  PretestQuestion,
  ReviewEvaluateAnswerResponse,
  ReviewQueueItem,
  ReviewQueueResponse,
} from "@/lib/types";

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

function extractCardPrompt(item: ReviewQueueItem): {
  prompt: string;
  codeSnippet: string | null;
} {
  const c = item.content_json;
  if (item.unit_type === "pretest") {
    const q = ((c.questions as PretestQuestion[]) ?? [])[0];
    if (q) {
      return {
        prompt: q.prompt,
        codeSnippet: null,
      };
    }
  }
  if (item.unit_type === "debug_challenge") {
    return {
      prompt: `${String(c.incident_context ?? "")}\nSintoma: ${String(c.symptom_logs ?? "")}\n\nExplique com suas palavras qual é a causa raiz do problema e como corrigi-lo:`,
      codeSnippet: String(c.buggy_code ?? ""),
    };
  }
  if (item.unit_type === "faded_example") {
    return {
      prompt: `${String(c.instructions ?? "Analise o código abaixo e explique com suas palavras o que falta em cada lacuna e por quê:")}`,
      codeSnippet: String(c.starter_code ?? ""),
    };
  }
  return {
    prompt: String(c.elaborative_prompt ?? c.title ?? "Explique o conceito:"),
    codeSnippet: null,
  };
}

export function InterleavedCard() {
  const { token, quickStartSession } = useAuth();
  const { pendingSyncCount } = usePwaStatus();
  const [queueData, setQueueData] = useState<ReviewQueueResponse | null>(null);
  const [usingOfflineCache, setUsingOfflineCache] = useState(false);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [confidence, setConfidence] = useState<ConfidenceLevel | null>(null);
  const [answerText, setAnswerText] = useState("");
  const [evaluation, setEvaluation] =
    useState<ReviewEvaluateAnswerResponse | null>(null);
  const [includeNew, setIncludeNew] = useState(true);
  const [loading, setLoading] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadQueue = useCallback(
    async (explicitToken?: string, useWarmup = includeNew) => {
      const activeToken = explicitToken ?? token;
      if (!activeToken) return;
      setLoading(true);
      setError(null);
      try {
        const res = await fetchReviewQueue({
          token: activeToken,
          includeNew: useWarmup,
          limit: 15,
        });
        setQueueData(res);
        setUsingOfflineCache(false);
        await saveCachedReviewQueue(res);
        setCurrentIndex(0);
        setConfidence(null);
        setAnswerText("");
        setEvaluation(null);
      } catch (err) {
        const cached = await loadCachedReviewQueue();
        if (cached && cached.items.length > 0) {
          setQueueData(cached);
          setUsingOfflineCache(true);
          setCurrentIndex(0);
          setConfidence(null);
          setAnswerText("");
          setEvaluation(null);
        } else {
          setError(
            err instanceof Error ? err.message : "Falha ao carregar fila FSRS"
          );
        }
      } finally {
        setLoading(false);
      }
    },
    [token, includeNew]
  );

  useEffect(() => {
    if (token) {
      void loadQueue(token, includeNew);
    }
  }, [token, includeNew, loadQueue]);

  const currentItem = queueData?.items[currentIndex] ?? null;
  const wordCount = answerText.trim().split(/\s+/).filter(Boolean).length;

  const handleEvaluateDiscursive = useCallback(async () => {
    if (!currentItem || !confidence || answerText.trim().length < 5) return;
    setEvaluating(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const res = await evaluateDiscursiveReviewAnswer({
        token: activeToken,
        unitId: currentItem.unit_id,
        userAnswerText: answerText.trim(),
        confidenceLevel: confidence,
      });
      setEvaluation(res);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Falha ao avaliar sua resposta com Ollama + RAG/MCP."
      );
    } finally {
      setEvaluating(false);
    }
  }, [currentItem, confidence, answerText, token, quickStartSession]);

  const handleNextCard = useCallback(() => {
    setCurrentIndex((prev) => prev + 1);
    setConfidence(null);
    setAnswerText("");
    setEvaluation(null);
    setError(null);
  }, []);

  // Keyboard shortcuts: 1/2/3 confidence before evaluation, Enter to go next after evaluation
  useEffect(() => {
    if (!currentItem || loading) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (shouldIgnoreKeyboardShortcut(e)) return;

      if (!evaluation) {
        if (e.key === "1") {
          e.preventDefault();
          setConfidence("low");
        } else if (e.key === "2") {
          e.preventDefault();
          setConfidence("medium");
        } else if (e.key === "3") {
          e.preventDefault();
          setConfidence("high");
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
  }, [currentItem, loading, evaluation, handleNextCard]);

  if (!token) {
    return <AuthPromptBanner contextLabel="sua fila diária de revisão FSRS" />;
  }

  const covered = evaluation?.concept_breakdown.filter((c) => c.covered) ?? [];
  const gaps = evaluation?.concept_breakdown.filter((c) => !c.covered) ?? [];

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-line bg-surface p-3.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-accent/25 bg-accent/10 px-2.5 py-1 font-medium text-indigo-200">
            <Layers className="h-3.5 w-3.5 text-accent" />
            {queueData
              ? `Interleaving: ${queueData.distinct_nodes_count} nós misturados`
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
            onClick={() => setIncludeNew((v) => !v)}
            className="rounded-lg border border-line-strong bg-canvas px-2.5 py-1 text-slate-300 hover:border-accent/50 cursor-pointer"
          >
            {includeNew ? "Modo: Vencidos + Novos" : "Modo: Só Vencidos"}
          </button>
          <button
            type="button"
            onClick={() => void loadQueue()}
            className="inline-flex items-center gap-1 rounded-lg border border-line-strong bg-canvas px-2.5 py-1 text-slate-300 cursor-pointer"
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

      {!loading &&
        currentItem &&
        (() => {
          const qa = extractCardPrompt(currentItem);
          const ratingMeta = evaluation
            ? FSRS_RATING_LABELS[evaluation.grade.rating]
            : null;
          return (
            <article
              data-testid="interleaved-review-card"
              className="surface-elevated space-y-5 rounded-2xl border border-line bg-surface p-5 sm:p-7"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3 text-xs">
                <div className="flex items-center gap-2">
                  <span className="rounded-md border border-accent/25 bg-accent/10 px-2.5 py-0.5 font-medium text-indigo-200">
                    Fase {currentItem.phase} · {currentItem.node_title}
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

              <div className="space-y-3">
                <p className="whitespace-pre-line text-sm font-semibold leading-relaxed text-slate-50 sm:text-base">
                  {qa.prompt}
                </p>

                {qa.codeSnippet && (
                  <pre className="code-comfort overflow-x-auto rounded-xl border border-line-strong bg-canvas p-4 font-mono leading-7 text-slate-200">
                    <code>{qa.codeSnippet}</code>
                  </pre>
                )}
              </div>

              <div className="flex items-start gap-2.5 rounded-xl border border-line bg-canvas/60 px-3.5 py-2.5 text-xs leading-relaxed text-slate-300">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
                <p>
                  <strong className="text-slate-100">
                    Correção ativa por IA (sem gabarito autoavaliado):
                  </strong>{" "}
                  sua explicação será corrigida pelo{" "}
                  <strong className="text-indigo-200">Ollama local</strong>{" "}
                  ancorado em <strong className="text-indigo-200">RAG</strong> e{" "}
                  <strong className="text-indigo-200">MCP</strong>, agendando o
                  FSRS v5 automaticamente conforme seu domínio real.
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
                  disabled={Boolean(evaluation) || evaluating}
                  value={answerText}
                  onChange={(e) => setAnswerText(e.target.value)}
                  placeholder="Explique com suas próprias palavras o conceito, mecanismo de causa e efeito ou solução..."
                  className="w-full rounded-xl border border-line-strong bg-canvas p-3.5 text-sm leading-relaxed text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none disabled:opacity-70"
                />
              </div>

              <ConfidenceMeter
                value={confidence}
                onChange={setConfidence}
                disabled={Boolean(evaluation) || evaluating}
                showShortcuts
              />

              {!evaluation ? (
                <button
                  type="button"
                  disabled={
                    !confidence || answerText.trim().length < 5 || evaluating
                  }
                  data-testid="evaluate-review-answer-btn"
                  onClick={() => void handleEvaluateDiscursive()}
                  className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500 disabled:opacity-40"
                >
                  <Sparkles
                    className={`h-4 w-4 ${evaluating ? "animate-spin" : ""}`}
                  />
                  <span>
                    {evaluating
                      ? "Avaliando com Ollama + RAG/MCP..."
                      : !confidence
                        ? "Selecione sua Confiança acima para Avaliar"
                        : "Avaliar resposta com Ollama + RAG/MCP"}
                  </span>
                </button>
              ) : (
                <div
                  data-testid="review-ai-evaluation-feedback"
                  className="space-y-4 rounded-2xl border border-line-strong bg-canvas/75 p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <p className="text-xs text-slate-500">
                        Avaliação objetiva (RAG + MCP)
                      </p>
                      <p className="num text-3xl font-semibold text-slate-50">
                        {Math.round(evaluation.score * 100)}%
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {ratingMeta && (
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-1 text-[11px] font-semibold ${ratingMeta.style}`}
                        >
                          {ratingMeta.label}
                        </span>
                      )}
                      <span className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-1 text-[11px] text-slate-300">
                        <Sparkles className="h-3 w-3 text-accent" />
                        {evaluation.grader_mode === "ollama_local_rag"
                          ? `Ollama Local · ${evaluation.model_used}`
                          : evaluation.grader_mode === "openrouter_llm"
                            ? `OpenRouter · ${evaluation.model_used}`
                            : "Guarda & Rubrica Local"}
                      </span>
                      {evaluation.mcp_tools_used.length > 0 && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-1 text-[11px] text-emerald-200">
                          <Wrench className="h-3 w-3" />
                          MCP: {evaluation.mcp_tools_used.length} tools
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface/60 px-3.5 py-2 text-xs text-slate-300">
                    <span>{evaluation.grade.calibration.message}</span>
                    <span className="num shrink-0 text-slate-400">
                      S={evaluation.grade.stability.toFixed(1)}d · D=
                      {evaluation.grade.difficulty.toFixed(1)}
                    </span>
                  </div>

                  {evaluation.grade.calibration.illusion_of_competence && (
                    <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/35 p-3.5 text-xs text-rose-100">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                      <p>
                        <strong>Ilusão de Competência detectada:</strong> você
                        marcou confiança alta, mas a resposta não atingiu o
                        domínio necessário. O card recebeu prioridade máxima na
                        próxima revisão.
                      </p>
                    </div>
                  )}

                  {evaluation.detected_misconceptions.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="flex items-center gap-1.5 text-xs font-semibold text-rose-300">
                        <AlertTriangle className="h-3.5 w-3.5" />
                        Problemas ou imprecisões detectadas
                      </p>
                      <ul className="space-y-1.5">
                        {evaluation.detected_misconceptions.map((m, idx) => (
                          <li
                            key={idx}
                            className="rounded-xl border border-rose-400/20 bg-rose-400/[0.06] p-3 text-xs leading-relaxed text-rose-100"
                          >
                            {m}
                          </li>
                        ))}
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

                  {(gaps.length > 0 ||
                    evaluation.conceptual_gaps.some(
                      (gap) =>
                        !gaps.some(
                          (g) => g.evidence_or_gap.trim() === gap.trim()
                        )
                    )) && (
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
                        {evaluation.conceptual_gaps
                          .filter(
                            (gap) =>
                              !gaps.some(
                                (g) => g.evidence_or_gap.trim() === gap.trim()
                              )
                          )
                          .map((gap, idx) => (
                            <li
                              key={`extra-gap-${idx}`}
                              className="rounded-xl border border-amber-400/15 bg-amber-400/[0.05] p-3 text-xs leading-relaxed text-amber-100"
                            >
                              {gap}
                            </li>
                          ))}
                      </ul>
                    </div>
                  )}

                  <div className="space-y-1.5">
                    <p className="flex items-center gap-1.5 text-xs font-semibold text-indigo-200">
                      <HelpCircle className="h-3.5 w-3.5" />
                      Pergunta de aprofundamento
                    </p>
                    <p className="rounded-xl border border-accent/20 bg-accent/[0.07] p-3 text-xs leading-relaxed text-indigo-100">
                      {evaluation.elaborative_follow_up}
                    </p>
                  </div>

                  {evaluation.rag_citations.length > 0 && (
                    <div className="space-y-1.5 border-t border-line pt-3">
                      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        <BookOpenCheck className="h-3.5 w-3.5 text-emerald-300" />
                        Documentação oficial usada na correção (RAG)
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {evaluation.rag_citations.map((cit) => (
                          <button
                            key={cit.slug}
                            type="button"
                            onClick={() => void openExternalUrl(cit.source_url)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-[11px] text-indigo-200 transition-colors hover:border-accent/50 hover:text-white"
                          >
                            <span>{cit.source_name}</span>
                            <ExternalLink className="h-3 w-3 shrink-0" />
                          </button>
                        ))}
                      </div>
                    </div>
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

      {!loading && queueData && !currentItem && (
        <div className="space-y-3 rounded-2xl border border-emerald-500/30 bg-surface p-8 text-center">
          <Sparkles className="mx-auto h-8 w-8 text-emerald-400" />
          <h2 className="text-lg font-bold text-white">
            Sessão Intercalada Concluída!
          </h2>
          <p className="text-xs text-slate-300 sm:text-sm">
            Todas as respostas foram corrigidas pela IA com RAG + MCP e
            agendadas automaticamente no motor FSRS v5.
          </p>
          <button
            type="button"
            onClick={() => void loadQueue(undefined, true)}
            className="inline-flex items-center gap-2 rounded-xl bg-accent-strong px-4 py-2.5 text-xs font-bold text-white cursor-pointer hover:bg-indigo-500"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Carregar Nova Rodada
          </button>
        </div>
      )}

      {queueData?.science_tip && (
        <ScienceTipCard scienceRef={queueData.science_tip} />
      )}
    </div>
  );
}
