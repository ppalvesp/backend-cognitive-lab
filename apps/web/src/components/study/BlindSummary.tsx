"use client";

import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpenCheck,
  Bot,
  Check,
  ExternalLink,
  HelpCircle,
  Lightbulb,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import { evaluateBlindSummary } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  ConfidenceLevel,
  EvaluateSummaryResponse,
  LearningUnitRead,
} from "@/lib/types";

function renderInlineBold(text: string): React.ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*)/g).map((segment, idx) => {
    if (segment.startsWith("**") && segment.endsWith("**")) {
      return (
        <strong key={idx} className="font-semibold text-slate-50">
          {segment.slice(2, -2)}
        </strong>
      );
    }
    return segment;
  });
}

export function BlindSummary({
  unit,
  nodeSlug,
  onAdvance,
  onDiscussWithTutor,
}: {
  unit: LearningUnitRead;
  nodeSlug: string;
  onAdvance: () => void;
  onDiscussWithTutor?: (seedQuestion: string) => void;
}) {
  const { token, quickStartSession } = useAuth();
  const title = String(unit.content_json.title ?? "Resumo Cego");
  const prompt = String(unit.content_json.elaborative_prompt ?? "");
  const minWords = Number(unit.content_json.min_words ?? 20);

  const [summaryText, setSummaryText] = useState("");
  const [confidence, setConfidence] = useState<ConfidenceLevel>("medium");
  const [submitting, setSubmitting] = useState(false);
  const [evaluation, setEvaluation] = useState<EvaluateSummaryResponse | null>(
    null
  );
  const [error, setError] = useState<string | null>(null);

  const wordCount = summaryText.trim().split(/\s+/).filter(Boolean).length;

  const handleEvaluate = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const res = await evaluateBlindSummary({
        unitId: unit.id,
        nodeSlug,
        summaryText,
        confidenceLevel: confidence,
        token: activeToken,
      });
      setEvaluation(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao avaliar resumo cego"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const covered = evaluation?.concept_breakdown.filter((c) => c.covered) ?? [];
  const gaps = evaluation?.concept_breakdown.filter((c) => !c.covered) ?? [];
  const extraGaps =
    evaluation?.conceptual_gaps.filter(
      (gap) => !gaps.some((g) => g.evidence_or_gap.trim() === gap.trim())
    ) ?? [];

  return (
    <div className="space-y-5" data-testid="stage-blind-summary">
      <div className="space-y-6 rounded-2xl border border-line bg-surface p-5 sm:p-7">
        <div className="space-y-1">
          <span className="text-xs font-medium text-accent">
            Etapa 4 de 5 · Resumo cego
          </span>
          <h2 className="text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl">
            {title}
          </h2>
        </div>

        <p className="rounded-xl border border-accent/20 bg-accent/[0.07] p-4 text-sm leading-relaxed text-indigo-100">
          {renderInlineBold(prompt)}
        </p>

        <div
          data-testid="blind-summary-rag-notice"
          className="flex items-start gap-2.5 rounded-xl border border-line bg-canvas/60 px-4 py-3 text-xs leading-relaxed text-slate-300"
        >
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
          <p>
            <strong className="text-slate-100">
              Sem gabarito engessado:
            </strong>{" "}
            sua explicação será analisada pela nossa IA conectada ao{" "}
            <strong className="text-indigo-200">RAG (pgvector)</strong> e ao{" "}
            <strong className="text-indigo-200">MCP</strong>, validando o que
            você realmente entendeu com as suas próprias palavras.
          </p>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between text-xs">
            <label
              htmlFor="blind-summary-input"
              className="font-medium text-slate-200"
            >
              Explique com as suas palavras
            </label>
            <span
              className={`num ${
                wordCount >= minWords ? "text-emerald-300" : "text-slate-500"
              }`}
            >
              {wordCount}/{minWords}+ palavras
            </span>
          </div>
          <textarea
            id="blind-summary-input"
            data-testid="blind-summary-textarea"
            rows={5}
            value={summaryText}
            onChange={(e) => setSummaryText(e.target.value)}
            placeholder="Explique o mecanismo de causa e efeito, sem consultar anotações..."
            className="w-full rounded-xl border border-line-strong bg-canvas p-4 text-sm leading-relaxed text-slate-100 placeholder:text-slate-600 focus:border-accent focus:outline-none"
          />
        </div>

        <ConfidenceMeter value={confidence} onChange={setConfidence} />

        {error && (
          <p className="rounded-xl border border-rose-400/25 bg-rose-400/10 p-3 text-xs text-rose-200">
            {error}
          </p>
        )}

        {evaluation && (
          <div
            data-testid="blind-summary-feedback"
            className="space-y-5 rounded-2xl border border-line-strong bg-canvas/70 p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-xs text-slate-500">Cobertura da rubrica</p>
                <p className="num text-3xl font-semibold text-slate-50">
                  {Math.round(evaluation.score * 100)}%
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-1 text-[11px] text-slate-300">
                  <Sparkles className="h-3 w-3 text-accent" />
                  {evaluation.grader_mode === "ollama_local_rag"
                    ? `Ollama Local · ${evaluation.model_used} + RAG`
                    : evaluation.grader_mode === "openrouter_llm"
                      ? `IA + RAG pgvector · ${evaluation.model_used}`
                      : "Rubrica + RAG local"}
                </span>
                {evaluation.mcp_tools_used &&
                  evaluation.mcp_tools_used.length > 0 && (
                    <span
                      data-testid="summary-mcp-badge"
                      className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-1 text-[11px] text-emerald-200"
                    >
                      <Wrench className="h-3 w-3" />
                      MCP: {evaluation.mcp_tools_used.length} tools
                    </span>
                  )}
                {evaluation.tutor_tone === "patient_mentor" && (
                  <span
                    data-testid="patient-tutor-badge"
                    className="inline-flex items-center gap-1 rounded-full border border-emerald-400/25 bg-emerald-400/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300"
                  >
                    Modo Tutor Paciente
                  </span>
                )}
              </div>
            </div>

            {evaluation.illusion_of_competence && (
              <div className="flex items-start gap-3 rounded-xl border border-amber-400/25 bg-amber-400/10 p-3.5 text-sm text-amber-100">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
                <p className="leading-relaxed">
                  Você marcou confiança alta, mas ainda há lacunas. Tudo bem —
                  esse card voltará mais cedo na sua fila de revisão.
                </p>
              </div>
            )}

            {covered.length > 0 && (
              <section className="space-y-2.5">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
                  <Check className="h-4 w-4" />
                  O que você já dominou
                </h3>
                <ul className="space-y-2">
                  {covered.map((item) => (
                    <li
                      key={item.concept_id}
                      className="rounded-xl border border-emerald-400/15 bg-emerald-400/[0.05] p-3.5"
                    >
                      <p className="text-sm font-medium text-slate-100">
                        {item.label}
                      </p>
                      <p className="mt-1 text-[13px] leading-relaxed text-slate-400">
                        {item.evidence_or_gap}
                      </p>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {(gaps.length > 0 || extraGaps.length > 0) && (
              <section className="space-y-2.5">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-amber-300">
                  <Lightbulb className="h-4 w-4" />
                  Para aprofundar
                </h3>
                <ul className="space-y-2">
                  {gaps.map((item) => (
                    <li
                      key={item.concept_id}
                      className="rounded-xl border border-amber-400/15 bg-amber-400/[0.05] p-3.5"
                    >
                      <p className="text-sm font-medium text-slate-100">
                        {item.label}
                      </p>
                      <p className="mt-1 text-[13px] leading-relaxed text-slate-400">
                        {item.evidence_or_gap}
                      </p>
                    </li>
                  ))}
                  {extraGaps.map((gap, idx) => (
                    <li
                      key={`extra-gap-${idx}`}
                      className="rounded-xl border border-amber-400/15 bg-amber-400/[0.05] p-3.5 text-[13px] leading-relaxed text-amber-100"
                    >
                      {gap}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {evaluation.detected_misconceptions.length > 0 && (
              <section className="space-y-2">
                <h3 className="flex items-center gap-2 text-sm font-semibold text-rose-300">
                  <AlertTriangle className="h-4 w-4" />
                  Imprecisões técnicas detectadas
                </h3>
                <ul className="space-y-1.5">
                  {evaluation.detected_misconceptions.map((misc, idx) => (
                    <li
                      key={idx}
                      className="rounded-xl border border-rose-400/20 bg-rose-400/[0.06] p-3 text-[13px] leading-relaxed text-rose-100"
                    >
                      {misc}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section className="space-y-2">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-indigo-200">
                <HelpCircle className="h-4 w-4" />
                Pergunta para pensar
              </h3>
              <p className="rounded-xl border border-accent/20 bg-accent/[0.07] p-4 text-sm leading-relaxed text-indigo-100">
                {evaluation.elaborative_follow_up}
              </p>
            </section>

            {evaluation.rag_citations && evaluation.rag_citations.length > 0 && (
              <section className="space-y-2 border-t border-line pt-4">
                <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <BookOpenCheck className="h-3.5 w-3.5 text-emerald-300" />
                  Documentação oficial usada na correção (RAG pgvector)
                </p>
                <div className="flex flex-wrap gap-2">
                  {evaluation.rag_citations.map((cit) => (
                    <a
                      key={cit.slug}
                      href={cit.source_url}
                      target="_blank"
                      rel="noreferrer"
                      data-testid={`summary-rag-citation-${cit.slug}`}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1 text-[11px] text-indigo-200 transition-colors hover:border-accent/50 hover:text-white"
                    >
                      <span>{cit.source_name}</span>
                      <ExternalLink className="h-3 w-3 shrink-0" />
                    </a>
                  ))}
                </div>
              </section>
            )}

            {onDiscussWithTutor && (
              <div className="flex justify-start">
                <button
                  type="button"
                  data-testid="discuss-summary-with-tutor-btn"
                  onClick={() =>
                    onDiscussWithTutor(
                      `Escrevi o seguinte resumo sobre "${title}": "${summaryText.trim().slice(0, 2400)}". Pode me ajudar a entender melhor os pontos que faltaram na minha explicação?`
                    )
                  }
                  className="inline-flex h-10 items-center gap-2 rounded-xl border border-accent/35 bg-accent/10 px-4 text-xs font-semibold text-indigo-200 transition-colors hover:border-accent hover:bg-accent/20 hover:text-white"
                >
                  <Bot className="h-4 w-4 text-accent" />
                  Tirar dúvida sobre minha correção com o Tutor IA
                </button>
              </div>
            )}

            <ScienceTipCard
              scienceRef={evaluation.science_ref ?? unit.science_ref}
            />
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
          <button
            type="button"
            disabled={summaryText.trim().length < 10 || submitting}
            data-testid="submit-blind-summary-btn"
            onClick={handleEvaluate}
            className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-40"
          >
            {submitting ? "Avaliando..." : "Avaliar meu resumo"}
          </button>

          {evaluation && (
            <button
              type="button"
              data-testid="advance-to-debug-btn"
              onClick={onAdvance}
              className="inline-flex h-11 items-center gap-2 rounded-xl border border-emerald-400/30 bg-emerald-400/10 px-5 text-sm font-semibold text-emerald-200 transition-colors hover:bg-emerald-400/20"
            >
              Ir para o Debug Challenge
              <ArrowRight className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
