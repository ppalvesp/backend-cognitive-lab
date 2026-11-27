"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CloudOff,
  Eye,
  Layers,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { AuthPromptBanner } from "@/components/auth/AuthPromptBanner";
import { usePwaStatus } from "@/components/pwa/PwaProvider";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  detectDeviceType,
  fetchReviewQueue,
  submitReviewGrade,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  enqueueOfflineReviewGrade,
  loadCachedReviewQueue,
  saveCachedReviewQueue,
} from "@/lib/offline-store";
import type {
  ConfidenceLevel,
  FSRSRating,
  PretestQuestion,
  ReviewGradeResponse,
  ReviewQueueItem,
  ReviewQueueResponse,
} from "@/lib/types";

const FSRS_BUTTONS: {
  rating: FSRSRating;
  label: string;
  sub: string;
  style: string;
}[] = [
  {
    rating: 1,
    label: "Errei",
    sub: "Reaprender",
    style:
      "border-rose-500/60 bg-rose-950/50 text-rose-200 hover:bg-rose-900/60",
  },
  {
    rating: 2,
    label: "Difícil",
    sub: "Curto prazo",
    style:
      "border-amber-500/60 bg-amber-950/50 text-amber-200 hover:bg-amber-900/60",
  },
  {
    rating: 3,
    label: "Bom",
    sub: "Ideal (90%)",
    style:
      "border-emerald-500/60 bg-emerald-950/50 text-emerald-200 hover:bg-emerald-900/60",
  },
  {
    rating: 4,
    label: "Fácil",
    sub: "Salto longo",
    style:
      "border-cyan-500/60 bg-cyan-950/50 text-cyan-200 hover:bg-cyan-900/60",
  },
];

function extractCardPromptAndAnswer(item: ReviewQueueItem): {
  prompt: string;
  codeSnippet: string | null;
  answer: string;
} {
  const c = item.content_json;
  if (item.unit_type === "pretest") {
    const q = ((c.questions as PretestQuestion[]) ?? [])[0];
    if (q) {
      const correctOpt = q.options.find((o) => o.id === q.correct_option_id);
      return {
        prompt: q.prompt,
        codeSnippet: null,
        answer: `${correctOpt ? `${correctOpt.text} — ` : ""}${q.explanation}`,
      };
    }
  }
  if (item.unit_type === "debug_challenge") {
    return {
      prompt: `${String(c.incident_context ?? "")}\nSintoma: ${String(c.symptom_logs ?? "")}`,
      codeSnippet: String(c.buggy_code ?? ""),
      answer: `${String(c.fix_explanation ?? "")}\n\nCorreção:\n${String(c.fixed_code ?? "")}`,
    };
  }
  if (item.unit_type === "faded_example") {
    return {
      prompt: String(
        c.instructions ?? "Complete mentalmente as lacunas do código:"
      ),
      codeSnippet: String(c.starter_code ?? ""),
      answer: String(c.solution_code ?? ""),
    };
  }
  return {
    prompt: String(c.elaborative_prompt ?? c.title ?? "Explique o conceito:"),
    codeSnippet: null,
    answer: String(c.reference_summary ?? ""),
  };
}

export function InterleavedCard() {
  const { token, quickStartSession } = useAuth();
  const { refreshPendingCount, pendingSyncCount } = usePwaStatus();
  const [queueData, setQueueData] = useState<ReviewQueueResponse | null>(null);
  const [usingOfflineCache, setUsingOfflineCache] = useState(false);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [confidence, setConfidence] = useState<ConfidenceLevel | null>(null);
  const [revealed, setRevealed] = useState(false);
  const [scratchNote, setScratchNote] = useState("");
  const [lastGrade, setLastGrade] = useState<ReviewGradeResponse | null>(null);
  const [offlineFeedbackMsg, setOfflineFeedbackMsg] = useState<string | null>(
    null
  );
  const [includeNew, setIncludeNew] = useState(true);
  const [loading, setLoading] = useState(false);
  const [grading, setGrading] = useState(false);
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
        setRevealed(false);
        setScratchNote("");
      } catch (err) {
        const cached = await loadCachedReviewQueue();
        if (cached && cached.items.length > 0) {
          setQueueData(cached);
          setUsingOfflineCache(true);
          setCurrentIndex(0);
          setConfidence(null);
          setRevealed(false);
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

  const handleGrade = async (rating: FSRSRating) => {
    if (!currentItem || !confidence) return;
    setGrading(true);
    setError(null);
    setOfflineFeedbackMsg(null);

    const answerPayload = scratchNote ? { note: scratchNote } : {};
    try {
      const activeToken = token ?? (await quickStartSession());
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        throw new Error("offline");
      }
      const res = await submitReviewGrade({
        token: activeToken,
        unitId: currentItem.unit_id,
        rating,
        confidenceLevel: confidence,
        userAnswer: answerPayload,
      });
      setLastGrade(res);
    } catch {
      await enqueueOfflineReviewGrade({
        unitId: currentItem.unit_id,
        nodeSlug: currentItem.node_slug,
        rating,
        confidenceLevel: confidence,
        userAnswer: answerPayload,
        deviceType: detectDeviceType(),
      });
      await refreshPendingCount();
      setLastGrade(null);
      setOfflineFeedbackMsg(
        rating === 1 && confidence === "high"
          ? "Alerta de Ilusão de Competência salvo offline no IndexedDB (sincronizará ao reconectar)."
          : `Avaliação de '${currentItem.node_title}' salva no IndexedDB para sincronização automática.`
      );
    } finally {
      setCurrentIndex((prev) => prev + 1);
      setConfidence(null);
      setRevealed(false);
      setScratchNote("");
      setGrading(false);
    }
  };

  if (!token) {
    return <AuthPromptBanner contextLabel="sua fila diária de revisão FSRS" />;
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-800 bg-slate-900/70 p-3.5 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 font-semibold text-cyan-300">
            <Layers className="h-3.5 w-3.5" />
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
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-300 hover:border-indigo-500/50 cursor-pointer"
          >
            {includeNew ? "Modo: Vencidos + Novos" : "Modo: Só Vencidos"}
          </button>
          <button
            type="button"
            onClick={() => void loadQueue()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-300 cursor-pointer"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
          </button>
        </div>
      </div>

      {offlineFeedbackMsg && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-950/30 p-3.5 text-xs text-amber-100">
          {offlineFeedbackMsg}
        </div>
      )}

      {lastGrade && (
        <div
          data-testid="review-grade-feedback"
          className={`rounded-xl border p-3.5 text-xs space-y-1 ${
            lastGrade.calibration.illusion_of_competence
              ? "border-rose-500/50 bg-rose-950/35 text-rose-100"
              : "border-emerald-500/35 bg-emerald-950/25 text-emerald-100"
          }`}
        >
          <div className="flex items-center justify-between font-semibold">
            <span className="inline-flex items-center gap-1.5">
              {lastGrade.calibration.illusion_of_competence ? (
                <>
                  <AlertTriangle className="h-4 w-4 text-rose-400" />
                  Alerta de Ilusão de Competência!
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  Card agendado via FSRS v5 ({lastGrade.node_slug})
                </>
              )}
            </span>
            <span className="font-mono">
              S={lastGrade.stability.toFixed(1)}d · D=
              {lastGrade.difficulty.toFixed(1)}
            </span>
          </div>
          <p className="opacity-90">{lastGrade.calibration.message}</p>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 p-4 text-xs text-rose-200">
          {error}
        </div>
      )}

      {loading && (
        <div className="h-72 animate-pulse rounded-2xl border border-slate-800 bg-slate-900/60" />
      )}

      {!loading &&
        currentItem &&
        (() => {
          const qa = extractCardPromptAndAnswer(currentItem);
          return (
            <article
              data-testid="interleaved-review-card"
              className="rounded-2xl border border-slate-800 bg-slate-900/85 p-5 sm:p-6 shadow-xl space-y-5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3 text-xs">
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-indigo-500/20 px-2.5 py-0.5 font-semibold text-indigo-200">
                    Fase {currentItem.phase} · {currentItem.node_title}
                  </span>
                  {currentItem.priority_reason === "illusion_of_competence" && (
                    <span className="rounded-md bg-rose-500/20 px-2 py-0.5 font-semibold text-rose-300">
                      Prioridade Alta
                    </span>
                  )}
                </div>
                <span className="font-mono text-slate-400">
                  Card {currentIndex + 1} de {queueData?.items.length ?? 1}
                </span>
              </div>

              <div className="space-y-3">
                <p className="text-sm sm:text-base font-semibold leading-relaxed text-white whitespace-pre-line">
                  {qa.prompt}
                </p>

                {qa.codeSnippet && (
                  <pre className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950 p-3.5 font-mono text-xs text-slate-200">
                    <code>{qa.codeSnippet}</code>
                  </pre>
                )}
              </div>

              {!revealed && (
                <textarea
                  rows={2}
                  value={scratchNote}
                  onChange={(e) => setScratchNote(e.target.value)}
                  placeholder="Rascunho mental opcional antes de revelar..."
                  className="w-full rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
                />
              )}

              <ConfidenceMeter
                value={confidence}
                onChange={setConfidence}
                disabled={revealed}
              />

              {!revealed ? (
                <button
                  type="button"
                  disabled={!confidence}
                  data-testid="reveal-answer-btn"
                  onClick={() => setRevealed(true)}
                  className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-3.5 text-sm font-bold text-white shadow hover:bg-indigo-500 disabled:opacity-40 cursor-pointer"
                >
                  <Eye className="h-4 w-4" />
                  {confidence
                    ? "Revelar Gabarito"
                    : "Selecione sua Confiança acima para Revelar"}
                </button>
              ) : (
                <div className="space-y-4 pt-1">
                  <div
                    data-testid="revealed-answer-box"
                    className="rounded-xl border border-emerald-500/30 bg-slate-950 p-4 text-xs sm:text-sm leading-relaxed text-slate-200 whitespace-pre-line"
                  >
                    <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                      Gabarito & Modelo Mental
                    </p>
                    {qa.answer}
                  </div>

                  <div className="space-y-2">
                    <p className="text-center text-xs font-medium text-slate-400">
                      Avalie seu esforço de recuperação (FSRS):
                    </p>
                    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                      {FSRS_BUTTONS.map((btn) => (
                        <button
                          key={btn.rating}
                          type="button"
                          disabled={grading}
                          data-testid={`fsrs-rate-${btn.rating}`}
                          onClick={() => void handleGrade(btn.rating)}
                          className={`rounded-xl border py-3 px-2 text-center transition cursor-pointer disabled:opacity-50 ${btn.style}`}
                        >
                          <div className="text-sm font-bold">{btn.label}</div>
                          <div className="text-[10px] opacity-80">{btn.sub}</div>
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </article>
          );
        })()}

      {!loading && queueData && !currentItem && (
        <div className="rounded-2xl border border-emerald-500/30 bg-slate-900/80 p-8 text-center space-y-3">
          <Sparkles className="mx-auto h-8 w-8 text-emerald-400" />
          <h2 className="text-lg font-bold text-white">
            Sessão Intercalada Concluída!
          </h2>
          <p className="text-xs sm:text-sm text-slate-300">
            Todos os cards desta rodada foram agendados no motor FSRS v5.
          </p>
          <button
            type="button"
            onClick={() => void loadQueue(undefined, true)}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-bold text-white cursor-pointer"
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
