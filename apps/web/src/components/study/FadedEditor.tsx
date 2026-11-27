"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  HelpCircle,
  Laptop,
  Smartphone,
} from "lucide-react";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import { submitStudyAttempt } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  AttemptSubmissionResponse,
  ConfidenceLevel,
  FadedBlank,
  LearningUnitRead,
} from "@/lib/types";

const MonacoEditor = dynamic(() => import("@monaco-editor/react"), {
  ssr: false,
  loading: () => (
    <div className="h-[260px] animate-pulse rounded-xl border border-slate-800 bg-slate-950 p-4 text-xs font-mono text-slate-500">
      Inicializando Monaco Editor...
    </div>
  ),
});

export function FadedEditor({
  unit,
  onAdvance,
}: {
  unit: LearningUnitRead;
  onAdvance: () => void;
}) {
  const { token, quickStartSession } = useAuth();
  const title = String(unit.content_json.title ?? "Faded Example");
  const instructions = String(unit.content_json.instructions ?? "");
  const starterCode = String(unit.content_json.starter_code ?? "");
  const blanks = useMemo(
    () => (unit.content_json.blanks as FadedBlank[]) ?? [],
    [unit.content_json.blanks]
  );

  const [blankValues, setBlankValues] = useState<Record<string, string>>({});
  const [confidence, setConfidence] = useState<ConfidenceLevel>("medium");
  const [isDesktop, setIsDesktop] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<AttemptSubmissionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const checkViewport = () => setIsDesktop(window.innerWidth >= 1024);
    checkViewport();
    window.addEventListener("resize", checkViewport);
    return () => window.removeEventListener("resize", checkViewport);
  }, []);

  const synthesizedCode = useMemo(() => {
    let output = starterCode;
    for (const blank of blanks) {
      const val = blankValues[blank.id]?.trim();
      if (val) {
        output = output.replace(blank.placeholder, val);
      }
    }
    return output;
  }, [starterCode, blanks, blankValues]);

  const allFilled =
    blanks.length > 0 &&
    blanks.every((b) => Boolean(blankValues[b.id]?.trim()));

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const activeToken = token ?? (await quickStartSession());
      const res = await submitStudyAttempt({
        unitId: unit.id,
        token: activeToken,
        userAnswer: { blanks: blankValues },
        confidenceLevel: confidence,
      });
      setResult(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao avaliar lacunas de código"
      );
    } finally {
      setSubmitting(false);
    }
  };

  const blankFeedback =
    (result?.feedback?.blanks as
      | {
          blank_id: string;
          submitted: string;
          is_correct: boolean;
          hint: string | null;
        }[]
      | undefined) ?? [];

  return (
    <div className="space-y-5" data-testid="stage-faded-example">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 sm:p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-0.5 text-xs font-semibold text-amber-300">
            Etapa 3 de 5 · Faded Example (Completar Lacunas)
          </span>
          <span className="inline-flex items-center gap-1.5 text-xs font-mono text-slate-400">
            {isDesktop ? (
              <>
                <Laptop className="h-3.5 w-3.5 text-indigo-400" />
                Monaco Editor (Desktop)
              </>
            ) : (
              <>
                <Smartphone className="h-3.5 w-3.5 text-cyan-400" />
                Editor Otimizado (Mobile)
              </>
            )}
          </span>
        </div>

        <div>
          <h2 className="text-lg font-bold text-white sm:text-xl">{title}</h2>
          <p className="mt-1 text-xs sm:text-sm leading-relaxed text-slate-300">
            {instructions}
          </p>
        </div>

        <ScienceTipCard scienceRef={unit.science_ref} />

        {isDesktop ? (
          <div
            data-testid="monaco-editor-container"
            className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950"
          >
            <MonacoEditor
              height="270px"
              language="python"
              theme="vs-dark"
              value={synthesizedCode}
              options={{
                readOnly: true,
                minimap: { enabled: false },
                fontSize: 13,
                lineNumbers: "on",
                scrollBeyondLastLine: false,
                padding: { top: 12, bottom: 12 },
              }}
            />
          </div>
        ) : (
          <div
            data-testid="mobile-code-textarea-container"
            className="space-y-2"
          >
            <label className="block text-xs font-mono text-slate-400">
              Pré-visualização do Código Python (Mobile):
            </label>
            <textarea
              readOnly
              value={synthesizedCode}
              rows={10}
              aria-label="Código Python com lacunas"
              className="w-full rounded-xl border border-slate-800 bg-slate-950 p-3.5 font-mono text-xs leading-relaxed text-slate-200 focus:outline-none"
            />
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {blanks.map((blank, idx) => {
            const fb = blankFeedback.find((b) => b.blank_id === blank.id);
            return (
              <div
                key={blank.id}
                className="rounded-xl border border-slate-800 bg-slate-950/80 p-3.5 space-y-2"
              >
                <label className="flex items-center justify-between text-xs font-semibold text-slate-200">
                  <span>Lacuna {idx + 1}</span>
                  <code className="text-[11px] text-indigo-300">
                    {blank.placeholder}
                  </code>
                </label>
                <input
                  type="text"
                  autoCapitalize="none"
                  autoCorrect="off"
                  spellCheck={false}
                  data-testid={`faded-input-${blank.id}`}
                  value={blankValues[blank.id] ?? ""}
                  onChange={(e) =>
                    setBlankValues((prev) => ({
                      ...prev,
                      [blank.id]: e.target.value,
                    }))
                  }
                  placeholder="Digite o trecho exato..."
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                />
                {fb && (
                  <div
                    className={`text-[11px] leading-relaxed ${
                      fb.is_correct ? "text-emerald-400" : "text-amber-300"
                    }`}
                  >
                    {fb.is_correct ? (
                      <span className="inline-flex items-center gap-1 font-semibold">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Correto!
                      </span>
                    ) : (
                      <span className="inline-flex items-start gap-1">
                        <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <span>Dica: {fb.hint}</span>
                      </span>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <ConfidenceMeter value={confidence} onChange={setConfidence} />

        {error && (
          <p className="rounded-lg bg-rose-950/40 p-3 text-xs text-rose-200">
            {error}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <button
            type="button"
            disabled={!allFilled || submitting}
            data-testid="submit-faded-btn"
            onClick={handleSubmit}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-xs sm:text-sm font-bold text-white hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
          >
            {submitting ? "Verificando..." : "Validar Lacunas de Código"}
          </button>

          {result && (
            <button
              type="button"
              data-testid="advance-to-blind-summary-btn"
              onClick={onAdvance}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-xs sm:text-sm font-bold text-white hover:bg-emerald-500 cursor-pointer"
            >
              Avançar para Resumo Cego ({Math.round(result.score * 100)}%)
              <ArrowRight className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
