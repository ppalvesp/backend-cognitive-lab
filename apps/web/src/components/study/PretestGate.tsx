"use client";

import { useEffect, useState } from "react";
import {
  Anchor,
  ArrowRight,
  CheckCircle2,
  LockOpen,
  RefreshCw,
  Sparkles,
  XCircle,
} from "lucide-react";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  generatePretestVariant,
  requestPretestAnchor,
  submitStudyAttempt,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  AttemptSubmissionResponse,
  ConfidenceLevel,
  LearningUnitRead,
  PretestAnchorResponse,
  PretestGenerateResponse,
  PretestQuestion,
} from "@/lib/types";

const DISPLAY_LETTERS = ["A", "B", "C", "D"];

function shuffleOptionsOrder(questions: PretestQuestion[]): PretestQuestion[] {
  return questions.map((q) => {
    const opts = [...q.options];
    for (let i = opts.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [opts[i], opts[j]] = [opts[j], opts[i]];
    }
    return { ...q, options: opts };
  });
}

export function PretestGate({
  unit,
  alreadyUnlocked,
  onUnlocked,
  onAdvance,
}: {
  unit: LearningUnitRead;
  alreadyUnlocked: boolean;
  onUnlocked: () => void;
  onAdvance: () => void;
}) {
  const { token, quickStartSession } = useAuth();
  const seedQuestions =
    (unit.content_json.questions as PretestQuestion[]) ?? [];
  const title = String(unit.content_json.title ?? "Pré-teste Diagnóstico");
  const instructions = String(unit.content_json.instructions ?? "");

  const [questions, setQuestions] = useState<PretestQuestion[]>(seedQuestions);
  const [variantToken, setVariantToken] = useState<string | null>(null);
  const [variantMeta, setVariantMeta] = useState<{
    provider: PretestGenerateResponse["provider"];
    modelUsed: string;
  } | null>(null);
  const [generating, setGenerating] = useState(false);

  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [anchors, setAnchors] = useState<Record<string, PretestAnchorResponse>>(
    {}
  );
  const [loadingAnchorId, setLoadingAnchorId] = useState<string | null>(null);
  const [confidence, setConfidence] = useState<ConfidenceLevel>("medium");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<AttemptSubmissionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Shuffle option order on client mount so correct answers are never stuck on letter B
  useEffect(() => {
    const raw = (unit.content_json.questions as PretestQuestion[]) ?? [];
    setQuestions(shuffleOptionsOrder(raw));
    setVariantToken(null);
    setVariantMeta(null);
    setAnswers({});
    setAnchors({});
    setResult(null);
  }, [unit.id, unit.content_json.questions]);

  const allAnswered =
    questions.length > 0 && questions.every((q) => Boolean(answers[q.id]));

  const handleGenerateFreshQuestions = async () => {
    setGenerating(true);
    setError(null);
    try {
      const res = await generatePretestVariant({
        unitId: unit.id,
        token,
        avoidPrompts: questions.map((q) => q.prompt),
      });
      setQuestions(res.questions);
      setVariantToken(res.variant_token);
      setVariantMeta({ provider: res.provider, modelUsed: res.model_used });
      setAnswers({});
      setAnchors({});
      setResult(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível gerar novas perguntas agora"
      );
    } finally {
      setGenerating(false);
    }
  };

  const handleRequestAnchor = async (
    questionId: string,
    questionPrompt: string
  ) => {
    if (anchors[questionId] || loadingAnchorId === questionId) return;
    setLoadingAnchorId(questionId);
    try {
      const anchor = await requestPretestAnchor({
        unitId: unit.id,
        questionId,
        questionPrompt,
      });
      setAnchors((prev) => ({ ...prev, [questionId]: anchor }));
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível gerar a analogia agora"
      );
    } finally {
      setLoadingAnchorId(null);
    }
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const res = await submitStudyAttempt({
        unitId: unit.id,
        token: activeToken,
        userAnswer: variantToken
          ? { answers, variant_token: variantToken }
          : { answers },
        confidenceLevel: confidence,
      });
      setResult(res);
      onUnlocked();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao enviar pré-teste");
    } finally {
      setSubmitting(false);
    }
  };

  const feedbackQuestions =
    (result?.feedback?.questions as
      | {
          question_id: string;
          selected_option_id: string;
          correct_option_id: string;
          is_correct: boolean;
          explanation: string;
        }[]
      | undefined) ?? [];

  return (
    <div className="space-y-5" data-testid="stage-pretest">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3 py-0.5 text-xs font-semibold text-cyan-300">
              Etapa 1 de 5 · Portão de Pré-teste
            </span>
            {variantMeta && (
              <span
                data-testid="pretest-variant-badge"
                className="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-200"
              >
                <Sparkles className="h-3 w-3 text-accent" />
                {variantMeta.provider === "ollama_local"
                  ? `Novas perguntas · Ollama (${variantMeta.modelUsed})`
                  : variantMeta.provider === "openrouter_rag"
                    ? `Novas perguntas · IA + RAG`
                    : "Alternativas embaralhadas"}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={generating}
              data-testid="generate-pretest-btn"
              onClick={() => void handleGenerateFreshQuestions()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-accent/35 bg-accent/10 px-3 text-xs font-medium text-indigo-200 transition-colors hover:border-accent hover:bg-accent/20 hover:text-white disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${generating ? "animate-spin" : ""}`}
              />
              {generating ? "Gerando perguntas..." : "Gerar novas perguntas com IA"}
            </button>

            {alreadyUnlocked && (
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-400">
                <LockOpen className="h-3.5 w-3.5" />
                Teoria Destravada
              </span>
            )}
          </div>
        </div>

        <div>
          <h2 className="text-lg font-bold text-white sm:text-xl">{title}</h2>
          <p className="mt-1 text-xs leading-relaxed text-slate-300 sm:text-sm">
            {instructions}
          </p>
        </div>

        <ScienceTipCard scienceRef={unit.science_ref} />

        <div className="space-y-4 pt-2">
          {questions.map((q, idx) => {
            const fb = feedbackQuestions.find((f) => f.question_id === q.id);
            const anchor = anchors[q.id];
            const isFetchingAnchor = loadingAnchorId === q.id;

            return (
              <div
                key={q.id}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3"
              >
                <div className="flex flex-col gap-2.5">
                  <p className="text-sm font-semibold text-slate-100">
                    {idx + 1}. {q.prompt}
                  </p>
                  {!result && !anchor && (
                    <button
                      type="button"
                      disabled={isFetchingAnchor}
                      data-testid={`request-anchor-btn-${q.id}`}
                      onClick={() => void handleRequestAnchor(q.id, q.prompt)}
                      className="inline-flex w-fit shrink-0 items-center gap-1.5 rounded-full border border-line px-3 py-1.5 text-xs font-medium text-slate-400 transition-colors hover:border-accent/40 hover:bg-accent/10 hover:text-indigo-200 disabled:opacity-60"
                    >
                      <Anchor className="h-3.5 w-3.5 text-accent" />
                      {isFetchingAnchor
                        ? "Criando analogia..."
                        : "Não tenho base nisso ainda — me dê uma analogia"}
                    </button>
                  )}
                </div>

                {anchor && (
                  <div
                    data-testid={`anchor-card-${q.id}`}
                    className="space-y-2 rounded-xl border border-accent/25 bg-accent/[0.07] p-4 text-sm"
                  >
                    <div className="flex items-center justify-between gap-2 text-xs font-semibold text-indigo-300">
                      <span className="inline-flex items-center gap-1.5">
                        <Anchor className="h-3.5 w-3.5" />
                        Âncora Conceitual (Sem Spoiler)
                      </span>
                      <span className="inline-flex items-center gap-1 font-mono text-[10px] text-slate-400">
                        <Sparkles className="h-3 w-3" />
                        {anchor.source_mode === "openrouter_llm"
                          ? "Tutor IA"
                          : "Analogia Guiada"}
                      </span>
                    </div>
                    <p className="leading-relaxed text-slate-300">
                      {anchor.analogy}
                    </p>
                    <p className="pt-0.5 font-medium text-indigo-200">
                      💡 {anchor.guiding_question}
                    </p>
                  </div>
                )}

                <div className="space-y-2">
                  {q.options.map((opt, optIdx) => {
                    const displayLetter = DISPLAY_LETTERS[optIdx] ?? opt.id.toUpperCase();
                    const chosen = answers[q.id] === opt.id;
                    const isCorrectOpt =
                      fb !== undefined && opt.id === fb.correct_option_id;
                    const isWrongChosen =
                      fb !== undefined && chosen && !fb.is_correct;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        disabled={Boolean(result)}
                        data-testid={`pretest-opt-${q.id}-${opt.id}`}
                        onClick={() =>
                          setAnswers((prev) => ({ ...prev, [q.id]: opt.id }))
                        }
                        className={`w-full text-left rounded-lg border px-3.5 py-2.5 text-xs sm:text-sm transition cursor-pointer ${
                          isCorrectOpt
                            ? "border-emerald-500/70 bg-emerald-950/40 text-emerald-100"
                            : isWrongChosen
                              ? "border-rose-500/70 bg-rose-950/40 text-rose-100"
                              : chosen
                                ? "border-indigo-500 bg-indigo-500/20 text-white"
                                : "border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-700"
                        }`}
                      >
                        <span className="font-mono font-bold uppercase mr-2 text-indigo-300">
                          {displayLetter})
                        </span>
                        {opt.text}
                      </button>
                    );
                  })}
                </div>

                {fb && (
                  <div
                    className={`rounded-lg p-3 text-xs leading-relaxed ${
                      fb.is_correct
                        ? "bg-emerald-950/40 text-emerald-200 border border-emerald-500/30"
                        : "bg-amber-950/30 text-amber-100 border border-amber-500/30"
                    }`}
                  >
                    <div className="flex items-center gap-1.5 font-semibold mb-1">
                      {fb.is_correct ? (
                        <>
                          <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                          Hipótese confirmada
                        </>
                      ) : (
                        <>
                          <XCircle className="h-4 w-4 text-amber-400" />
                          Lacuna produtiva identificada
                        </>
                      )}
                    </div>
                    {fb.explanation}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <ConfidenceMeter
          value={confidence}
          onChange={setConfidence}
          disabled={Boolean(result)}
        />

        {error && (
          <p className="rounded-lg bg-rose-950/40 p-3 text-xs text-rose-200">
            {error}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          {!result ? (
            <button
              type="button"
              disabled={!allAnswered || submitting}
              data-testid="submit-pretest-btn"
              onClick={handleSubmit}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-3 text-xs sm:text-sm font-bold text-white shadow hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
            >
              {submitting
                ? "Registrando diagnóstico..."
                : "Registrar Pré-teste e Destravar Teoria"}
              <ArrowRight className="h-4 w-4" />
            </button>
          ) : (
            <div className="flex flex-wrap items-center justify-between w-full gap-3">
              <div className="text-xs text-slate-300">
                Pontuação diagnóstica:{" "}
                <strong className="text-emerald-400">
                  {Math.round(result.score * 100)}%
                </strong>
                {result.calibration_alert === "illusion_of_competence" && (
                  <span className="ml-2 rounded bg-rose-500/20 px-2 py-0.5 text-rose-300">
                    Alerta: Ilusão de Competência
                  </span>
                )}
              </div>
              <button
                type="button"
                data-testid="advance-to-worked-btn"
                onClick={onAdvance}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-xs sm:text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
              >
                Avançar para Worked Example
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
