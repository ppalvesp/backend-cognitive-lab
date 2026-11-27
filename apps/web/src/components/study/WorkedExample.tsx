"use client";

import { useMemo, useState } from "react";
import { ArrowRight, BookOpenCheck, CheckCircle2, Code2 } from "lucide-react";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  computePrimaryTokenMatches,
  renderCodeLineWithGlossaryTokens,
} from "@/components/study/glossary-utils";
import { submitStudyAttempt } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  ConceptGlossaryItem,
  LearningUnitRead,
  LineAnnotation,
} from "@/lib/types";

function renderInlineFormatting(text: string): React.ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((segment, idx) => {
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
          className="rounded bg-white/[0.07] px-1.5 py-0.5 font-mono text-[0.9em] text-indigo-200"
        >
          {segment.slice(1, -1)}
        </code>
      );
    }
    return segment;
  });
}

export function WorkedExample({
  unit,
  glossaryItems = [],
  focusedTerm,
  highlightMatch,
  onSelectTerm,
  onHoverTerm,
  onAdvance,
}: {
  unit: LearningUnitRead;
  glossaryItems?: ConceptGlossaryItem[];
  focusedTerm?: string | null;
  highlightMatch?: string | null;
  onSelectTerm?: (item: ConceptGlossaryItem) => void;
  onHoverTerm?: (term: string | null) => void;
  onAdvance: () => void;
}) {
  const { token, quickStartSession } = useAuth();
  const [busy, setBusy] = useState(false);

  const title = String(unit.content_json.title ?? "Worked Example");
  const theory = String(unit.content_json.concise_theory ?? "");
  const problem = String(unit.content_json.problem_statement ?? "");
  const code = String(unit.content_json.code ?? "");
  const codeLines = useMemo(() => code.split("\n"), [code]);
  const tokenMatchesByLine = useMemo(
    () => computePrimaryTokenMatches(codeLines, glossaryItems),
    [codeLines, glossaryItems]
  );
  const annotations =
    (unit.content_json.line_annotations as LineAnnotation[]) ?? [];
  const invariants = (unit.content_json.key_invariants as string[]) ?? [];

  const handleComplete = async () => {
    setBusy(true);
    try {
      const activeToken = token ?? (await quickStartSession());
      await submitStudyAttempt({
        unitId: unit.id,
        token: activeToken,
        userAnswer: { studied: true },
        confidenceLevel: "medium",
      });
    } catch {
      // Non-blocking transition if network hiccups
    } finally {
      setBusy(false);
      onAdvance();
    }
  };

  return (
    <div className="space-y-5" data-testid="stage-worked-example">
      <div className="space-y-6 rounded-2xl border border-line bg-surface p-5 sm:p-7">
        <div className="space-y-1.5">
          <span className="text-xs font-medium text-accent">
            Etapa 2 de 5 · Worked Example (Teoria + Código Anotado)
          </span>
          <h2 className="text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl">
            {title}
          </h2>
          <p className="max-w-4xl whitespace-pre-line pt-1 text-sm leading-relaxed text-slate-300">
            {renderInlineFormatting(theory)}
          </p>
        </div>

        <ScienceTipCard scienceRef={unit.science_ref} />

        <div className="rounded-xl border border-accent/25 bg-accent/[0.07] p-4 text-sm leading-relaxed text-indigo-100">
          <span className="font-semibold text-indigo-200">
            Cenário Prático:{" "}
          </span>
          {renderInlineFormatting(problem)}
        </div>

        {/* Full-width code block: no horizontal clipping on desktop */}
        <div className="rounded-xl border border-line-strong bg-canvas p-5">
          <div className="mb-3 flex items-center justify-between border-b border-line pb-2.5 text-xs font-mono text-slate-400">
            <span className="inline-flex items-center gap-2">
              <Code2 className="h-4 w-4 text-accent" />
              <span>worked_solution.py</span>
            </span>
            <span className="text-[11px] text-slate-500">Python</span>
          </div>
          <pre
            data-testid="worked-code-block"
            className="code-comfort font-mono leading-8 text-slate-100"
          >
            {codeLines.map((line, i) => {
              const lineMatches = tokenMatchesByLine.get(i) ?? [];
              const isHighlighted = Boolean(
                (focusedTerm &&
                  lineMatches.some((m) => m.item.term === focusedTerm)) ||
                  (highlightMatch &&
                    line.toLowerCase().includes(highlightMatch.toLowerCase()))
              );
              return (
                <div
                  key={i}
                  className={`flex items-start rounded px-1.5 transition-colors ${
                    isHighlighted
                      ? "border-l-2 border-accent bg-accent/15 text-white"
                      : "border-l-2 border-transparent"
                  }`}
                >
                  <span className="w-7 shrink-0 select-none pr-3 text-right text-slate-600">
                    {i + 1}
                  </span>
                  <code className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                    {renderCodeLineWithGlossaryTokens({
                      line,
                      matches: lineMatches,
                      focusedTerm,
                      onSelectTerm,
                      onHoverTerm,
                    })}
                  </code>
                </div>
              );
            })}
          </pre>
        </div>

        {/* Line-by-line annotations in a spacious 2-column grid underneath */}
        <div className="space-y-3">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Anotações Linha a Linha
          </p>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {annotations.map((ann, idx) => (
              <div
                key={idx}
                className="space-y-2 rounded-xl border border-line bg-canvas/60 p-4 text-sm"
              >
                <span className="num inline-block rounded-md border border-accent/25 bg-accent/10 px-2.5 py-0.5 text-xs font-medium text-indigo-200">
                  Linhas {ann.lines}
                </span>
                <p className="leading-relaxed text-slate-300">
                  {renderInlineFormatting(ann.note)}
                </p>
              </div>
            ))}
          </div>
        </div>

        {invariants.length > 0 && (
          <div className="space-y-2.5 rounded-xl border border-line bg-canvas/60 p-4">
            <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              <BookOpenCheck className="h-4 w-4" />
              Invariantes de Engenharia
            </p>
            <ul className="space-y-2 text-sm text-slate-300">
              {invariants.map((inv, idx) => (
                <li key={idx} className="flex items-start gap-2.5">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-300" />
                  <span>{renderInlineFormatting(inv)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="flex justify-end border-t border-line pt-5">
          <button
            type="button"
            disabled={busy}
            data-testid="advance-to-faded-btn"
            onClick={handleComplete}
            className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500 disabled:opacity-60"
          >
            {busy ? "Salvando..." : "Compreendi a Estrutura → Faded Example"}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
