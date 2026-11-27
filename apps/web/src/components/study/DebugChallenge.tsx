"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  AlertOctagon,
  Bug,
  CheckCircle2,
  Repeat,
  Terminal,
  XCircle,
} from "lucide-react";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  computePrimaryTokenMatches,
  renderCodeLineWithGlossaryTokens,
} from "@/components/study/glossary-utils";
import { submitStudyAttempt } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  AttemptSubmissionResponse,
  ConceptGlossaryItem,
  ConfidenceLevel,
  DebugOption,
  LearningUnitRead,
} from "@/lib/types";

export function DebugChallenge({
  unit,
  glossaryItems = [],
  focusedTerm,
  onSelectTerm,
  onHoverTerm,
}: {
  unit: LearningUnitRead;
  glossaryItems?: ConceptGlossaryItem[];
  focusedTerm?: string | null;
  onSelectTerm?: (item: ConceptGlossaryItem) => void;
  onHoverTerm?: (term: string | null) => void;
}) {
  const { token, quickStartSession } = useAuth();
  const title = String(unit.content_json.title ?? "Debug Challenge");
  const incident = String(unit.content_json.incident_context ?? "");
  const logs = String(unit.content_json.symptom_logs ?? "");
  const buggyCode = String(unit.content_json.buggy_code ?? "");
  const buggyLines = useMemo(() => buggyCode.split("\n"), [buggyCode]);
  const tokenMatchesByLine = useMemo(
    () => computePrimaryTokenMatches(buggyLines, glossaryItems),
    [buggyLines, glossaryItems]
  );
  const fixedCode = String(unit.content_json.fixed_code ?? "");
  const fixedLines = useMemo(() => fixedCode.split("\n"), [fixedCode]);
  const fixedTokenMatchesByLine = useMemo(
    () => computePrimaryTokenMatches(fixedLines, glossaryItems),
    [fixedLines, glossaryItems]
  );
  const options = (unit.content_json.options as DebugOption[]) ?? [];

  const [selectedOption, setSelectedOption] = useState<string>("");
  const [confidence, setConfidence] = useState<ConfidenceLevel>("medium");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<AttemptSubmissionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const res = await submitStudyAttempt({
        unitId: unit.id,
        token: activeToken,
        userAnswer: { selected_option_id: selectedOption },
        confidenceLevel: confidence,
      });
      setResult(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao registrar diagnóstico"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const correctOptionId = String(
    result?.feedback?.correct_option_id ?? unit.content_json.correct_option_id ?? ""
  );
  const fixExplanation = String(
    result?.feedback?.fix_explanation ?? unit.content_json.fix_explanation ?? ""
  );

  return (
    <div className="space-y-5" data-testid="stage-debug-challenge">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6 space-y-5">
        <div className="flex items-center justify-between gap-2">
          <span className="rounded-full border border-rose-500/30 bg-rose-500/10 px-3 py-0.5 text-xs font-semibold text-rose-300">
            Etapa 5 de 5 · Debug Challenge (Incidente Real)
          </span>
        </div>

        <div>
          <h2 className="text-lg font-bold text-white sm:text-xl flex items-center gap-2">
            <Bug className="h-5 w-5 text-rose-400 shrink-0" />
            {title}
          </h2>
          <p className="mt-2 text-xs sm:text-sm leading-relaxed text-slate-300">
            {incident}
          </p>
        </div>

        <div className="rounded-xl border border-rose-500/30 bg-slate-950 p-3.5 font-mono text-xs text-rose-300 flex items-start gap-2">
          <Terminal className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span className="break-all">{logs}</span>
        </div>

        <div className="rounded-xl border border-line-strong bg-canvas p-4">
          <pre className="whitespace-pre-wrap break-words font-mono text-[13px] leading-8 text-slate-200">
            {buggyLines.map((line, i) => (
              <div key={i} className="flex items-start">
                <span className="w-6 shrink-0 select-none pr-2.5 text-right text-slate-600">
                  {i + 1}
                </span>
                <code className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                  {renderCodeLineWithGlossaryTokens({
                    line,
                    matches: tokenMatchesByLine.get(i) ?? [],
                    focusedTerm,
                    onSelectTerm,
                    onHoverTerm,
                  })}
                </code>
              </div>
            ))}
          </pre>
        </div>

        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Selecione o diagnóstico de causa-raiz:
          </p>
          {options.map((opt) => {
            const chosen = selectedOption === opt.id;
            const showCorrect = Boolean(result) && opt.id === correctOptionId;
            const showWrong = Boolean(result) && chosen && !result?.is_correct;
            return (
              <button
                key={opt.id}
                type="button"
                disabled={Boolean(result)}
                data-testid={`debug-opt-${opt.id}`}
                onClick={() => setSelectedOption(opt.id)}
                className={`w-full text-left rounded-xl border p-3.5 text-xs sm:text-sm transition cursor-pointer ${
                  showCorrect
                    ? "border-emerald-500/70 bg-emerald-950/40 text-emerald-100"
                    : showWrong
                      ? "border-rose-500/70 bg-rose-950/40 text-rose-100"
                      : chosen
                        ? "border-indigo-500 bg-indigo-500/20 text-white"
                        : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700"
                }`}
              >
                <span className="font-mono font-bold uppercase mr-2 text-indigo-300">
                  {opt.id})
                </span>
                {opt.diagnosis}
              </button>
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
          <div className="rounded-2xl border border-slate-700 bg-slate-950/90 p-4 sm:p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-bold">
              {result.is_correct ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-400">
                  <CheckCircle2 className="h-5 w-5" />
                  Incidente Diagnosticado Corretamente!
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-amber-300">
                  <XCircle className="h-5 w-5" />
                  Diagnóstico Incorreto — Revise a Correção
                </span>
              )}
            </div>

            {result.calibration_alert === "illusion_of_competence" && (
              <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-950/30 p-3 text-xs text-rose-200">
                <AlertOctagon className="h-4 w-4 shrink-0 text-rose-400" />
                Alerta de Ilusão de Competência registrado no agendador FSRS.
              </div>
            )}

            <p className="text-xs leading-relaxed text-slate-300">
              {fixExplanation
                .split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
                .map((segment, idx) => {
                  if (segment.startsWith("**") && segment.endsWith("**")) {
                    return (
                      <strong key={idx} className="font-semibold text-slate-50">
                        {segment.slice(2, -2)}
                      </strong>
                    );
                  }
                  if (segment.startsWith("`") && segment.endsWith("`")) {
                    return (
                      <code
                        key={idx}
                        className="rounded bg-white/[0.08] px-1 py-0.5 font-mono text-[0.9em] text-indigo-200"
                      >
                        {segment.slice(1, -1)}
                      </code>
                    );
                  }
                  return segment;
                })}
            </p>

            <div className="rounded-xl border border-emerald-500/30 bg-slate-900 p-3.5">
              <p className="mb-1.5 text-[11px] font-mono text-emerald-400">
                Correção recomendada em produção:
              </p>
              <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-7 text-slate-100">
                {fixedLines.map((line, i) => (
                  <div key={i} className="flex items-start">
                    <span className="w-5 shrink-0 select-none pr-2 text-right text-slate-600">
                      {i + 1}
                    </span>
                    <code className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                      {renderCodeLineWithGlossaryTokens({
                        line,
                        matches: fixedTokenMatchesByLine.get(i) ?? [],
                        focusedTerm,
                        onSelectTerm,
                        onHoverTerm,
                      })}
                    </code>
                  </div>
                ))}
              </pre>
            </div>

            <ScienceTipCard scienceRef={unit.science_ref} />

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-slate-800">
              <span className="text-xs text-slate-400">
                Próxima revisão FSRS:{" "}
                <strong className="text-slate-200">
                  {new Date(result.due_date).toLocaleString("pt-BR")}
                </strong>
              </span>
              <Link
                href="/review"
                data-testid="finish-cycle-go-review"
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 px-4 py-2.5 text-xs font-bold text-white shadow"
              >
                <Repeat className="h-4 w-4" />
                Ir para Fila Intercalada (/review)
              </Link>
            </div>
          </div>
        )}

        {!result && (
          <button
            type="button"
            disabled={!selectedOption || submitting}
            data-testid="submit-debug-btn"
            onClick={handleSubmit}
            className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-5 py-3 text-xs sm:text-sm font-bold text-white hover:bg-rose-500 disabled:opacity-50 cursor-pointer"
          >
            {submitting ? "Validando causa-raiz..." : "Confirmar Diagnóstico"}
          </button>
        )}
      </div>
    </div>
  );
}
