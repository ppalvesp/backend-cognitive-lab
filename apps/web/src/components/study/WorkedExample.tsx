"use client";

import { useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  Code2,
  GraduationCap,
  Lightbulb,
} from "lucide-react";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  computePrimaryTokenMatches,
  renderCodeLineWithGlossaryTokens,
} from "@/components/study/glossary-utils";
import { submitStudyAttempt } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  formatArtifactMeta,
  renderInlineMarkdown,
} from "@/lib/inline-markdown";
import type {
  ConceptGlossaryItem,
  FoundationLesson,
  LearningUnitRead,
  LineAnnotation,
} from "@/lib/types";

const renderInlineFormatting = renderInlineMarkdown;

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
  const foundations =
    (unit.content_json.foundations as FoundationLesson[] | undefined) ?? [];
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
  const artifactMeta = formatArtifactMeta(
    unit.content_json,
    "worked_solution.py"
  );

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

        {foundations.length > 0 && (
          <section
            data-testid="worked-foundations-section"
            className="space-y-3 rounded-2xl border border-emerald-400/20 bg-emerald-400/[0.04] p-4 sm:p-5"
          >
            <div className="space-y-0.5">
              <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
                <GraduationCap className="h-4 w-4" />
                Fundamentos do Zero · O que você precisa entender primeiro
              </p>
              <p className="text-xs text-slate-400">
                Leia com calma antes de olhar o código abaixo — tudo que será
                praticado depois nasce destes conceitos.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {foundations.map((item, idx) => (
                <div
                  key={idx}
                  className="space-y-2 rounded-xl border border-line bg-canvas/75 p-4 text-sm"
                >
                  <h3 className="font-semibold text-slate-50">
                    {idx + 1}. {renderInlineFormatting(item.concept)}
                  </h3>
                  <p className="text-xs leading-relaxed text-slate-300 sm:text-[13px]">
                    {renderInlineFormatting(item.what_is_it)}
                  </p>
                  {item.everyday_analogy && (
                    <p className="flex items-start gap-1.5 rounded-lg border border-emerald-400/15 bg-emerald-400/[0.06] px-2.5 py-2 text-xs leading-relaxed text-emerald-200/95">
                      <Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-300" />
                      <span>{renderInlineFormatting(item.everyday_analogy)}</span>
                    </p>
                  )}
                  {item.why_it_matters && (
                    <p className="text-[11px] leading-relaxed text-indigo-200/90">
                      <strong className="font-semibold text-indigo-200">
                        No Backend:{" "}
                      </strong>
                      {renderInlineFormatting(item.why_it_matters)}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </section>
        )}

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
              <span>{artifactMeta.filename}</span>
            </span>
            <span className="text-[11px] text-slate-500">
              {artifactMeta.languageLabel}
            </span>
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
