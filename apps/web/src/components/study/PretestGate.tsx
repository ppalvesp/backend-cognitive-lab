"use client";

import { useEffect, useState } from "react";
import {
  Anchor,
  ArrowRight,
  CheckCircle2,
  GraduationCap,
  Lightbulb,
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
import { renderInlineMarkdown } from "@/lib/inline-markdown";
import { shouldIgnoreKeyboardShortcut } from "@/lib/keyboard-utils";
import type {
  AttemptSubmissionResponse,
  ConfidenceLevel,
  FoundationLesson,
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
  upcomingFoundations = [],
  onUnlocked,
  onAdvance,
}: {
  unit: LearningUnitRead;
  alreadyUnlocked: boolean;
  upcomingFoundations?: FoundationLesson[];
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
  const [activeQuestionIdx, setActiveQuestionIdx] = useState(0);

  // Shuffle option order on client mount so correct answers are never stuck on letter B
  useEffect(() => {
    const raw = (unit.content_json.questions as PretestQuestion[]) ?? [];
    setQuestions(shuffleOptionsOrder(raw));
    setVariantToken(null);
    setVariantMeta(null);
    setAnswers({});
    setAnchors({});
    setResult(null);
    setActiveQuestionIdx(0);
  }, [unit.id, unit.content_json.questions]);

  // Keyboard shortcuts: A/B/C/D selects option for active question
  useEffect(() => {
    if (result || questions.length === 0) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (shouldIgnoreKeyboardShortcut(e)) return;
      const upper = e.key.toUpperCase();
      const optIdx = DISPLAY_LETTERS.indexOf(upper);
      if (optIdx === -1) return;

      const safeIdx = Math.min(activeQuestionIdx, questions.length - 1);
      const q = questions[safeIdx];
      const chosenOpt = q?.options[optIdx];
      if (!q || !chosenOpt) return;

      e.preventDefault();
      setAnswers((prev) => {
        const next = { ...prev, [q.id]: chosenOpt.id };
        const nextUnanswered = questions.findIndex(
          (item, i) => i > safeIdx && !next[item.id]
        );
        if (nextUnanswered !== -1) {
          setActiveQuestionIdx(nextUnanswered);
        }
        return next;
      });
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [result, questions, activeQuestionIdx]);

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
        token,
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
      <div className="surface-elevated space-y-5 rounded-2xl border border-line bg-surface p-5 sm:p-7">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-accent">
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
                className="space-y-3 rounded-xl border border-line bg-canvas/70 p-4 sm:p-5"
              >
                <div className="flex flex-col gap-2.5">
                  <p className="text-sm font-semibold text-slate-100">
                    {idx + 1}. {renderInlineMarkdown(q.prompt)}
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
                        onClick={() => {
                          setActiveQuestionIdx(idx);
                          setAnswers((prev) => ({ ...prev, [q.id]: opt.id }));
                        }}
                        className={`w-full rounded-xl border px-3.5 py-2.5 text-left text-xs transition-colors sm:text-sm ${
                          isCorrectOpt
                            ? "border-emerald-400/60 bg-emerald-400/12 text-emerald-100"
                            : isWrongChosen
                              ? "border-rose-400/60 bg-rose-400/12 text-rose-100"
                              : chosen
                                ? "border-accent bg-accent/15 text-slate-50"
                                : "border-line bg-surface/80 text-slate-300 hover:border-line-strong hover:bg-surface"
                        }`}
                      >
                        <kbd className="mr-2 inline-flex h-5 w-5 items-center justify-center rounded border border-line-strong bg-canvas font-mono text-[11px] font-bold uppercase text-indigo-300">
                          {displayLetter}
                        </kbd>
                        {renderInlineMarkdown(opt.text)}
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
                    {renderInlineMarkdown(fb.explanation)}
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

        {result && (
          <section
            data-testid="pretest-intuition-synthesis"
            className="space-y-3.5 rounded-2xl border border-indigo-400/25 bg-indigo-500/[0.06] p-4 sm:p-5"
          >
            <div className="space-y-0.5">
              <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-200">
                <Lightbulb className="h-4 w-4 text-amber-300" />
                Síntese Diagnóstica · O que você já intuía vs. o que vai destravar agora
              </p>
              <p className="text-xs text-slate-400">
                O papel do pré-teste não é cobrar o que você ainda não viu, mas abrir os ganchos certos para os Fundamentos do Zero na próxima etapa.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <div className="space-y-2 rounded-xl border border-emerald-400/20 bg-emerald-950/25 p-3.5 text-xs">
                <p className="flex items-center gap-1.5 font-semibold text-emerald-300">
                  <CheckCircle2 className="h-4 w-4 shrink-0" />
                  O que você já intuía ({feedbackQuestions.filter((f) => f.is_correct).length}/{questions.length})
                </p>
                {feedbackQuestions.some((f) => f.is_correct) ? (
                  <ul className="space-y-1.5 text-slate-200">
                    {questions
                      .filter((q) =>
                        feedbackQuestions.some(
                          (f) => f.question_id === q.id && f.is_correct
                        )
                      )
                      .map((q) => (
                        <li key={q.id} className="leading-relaxed">
                          • {renderInlineMarkdown(q.prompt)}
                        </li>
                      ))}
                  </ul>
                ) : (
                  <p className="leading-relaxed text-slate-300">
                    Nenhuma hipótese prévia exigida! Errar antes da teoria é o cenário ideal do{" "}
                    <strong className="text-emerald-200">Productive Failure</strong>: sua atenção agora está calibrada para absorver cada fundamento.
                  </p>
                )}
              </div>

              <div className="space-y-2 rounded-xl border border-accent/25 bg-canvas/80 p-3.5 text-xs">
                <p className="flex items-center gap-1.5 font-semibold text-indigo-200">
                  <GraduationCap className="h-4 w-4 shrink-0 text-accent" />
                  O que vai destravar agora nos Fundamentos
                </p>
                {feedbackQuestions.some((f) => !f.is_correct) && (
                  <ul className="space-y-1 text-amber-100/90">
                    {questions
                      .filter((q) =>
                        feedbackQuestions.some(
                          (f) => f.question_id === q.id && !f.is_correct
                        )
                      )
                      .map((q) => (
                        <li key={q.id} className="leading-relaxed">
                          • Lacuna ativa: {renderInlineMarkdown(q.prompt)}
                        </li>
                      ))}
                  </ul>
                )}
                {upcomingFoundations.length > 0 && (
                  <div className="space-y-1 border-t border-line pt-2 text-slate-300">
                    <p className="text-[11px] font-medium text-emerald-300">
                      Próxima tela — {upcomingFoundations.length} blocos explicados do zero:
                    </p>
                    <ul className="space-y-0.5 text-[11px] text-slate-300">
                      {upcomingFoundations.slice(0, 4).map((f, fIdx) => (
                        <li key={fIdx}>
                          → {renderInlineMarkdown(f.concept)}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          </section>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
          {!result ? (
            <button
              type="button"
              disabled={!allAnswered || submitting}
              data-testid="submit-pretest-btn"
              onClick={handleSubmit}
              className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500 disabled:opacity-45"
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
                <strong className="num text-emerald-300">
                  {Math.round(result.score * 100)}%
                </strong>
                {result.calibration_alert === "illusion_of_competence" && (
                  <span className="ml-2 rounded-full border border-rose-400/30 bg-rose-400/10 px-2.5 py-0.5 text-rose-200">
                    Alerta: Ilusão de Competência
                  </span>
                )}
              </div>
              <button
                type="button"
                data-testid="advance-to-worked-btn"
                onClick={onAdvance}
                className="inline-flex h-11 items-center gap-2 rounded-xl border border-emerald-400/35 bg-emerald-400/15 px-5 text-sm font-semibold text-emerald-100 transition-colors hover:bg-emerald-400/25"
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
