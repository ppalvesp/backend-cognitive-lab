"use client";

import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpenCheck,
  Bot,
  CheckCircle2,
  Code2,
  GraduationCap,
  Lightbulb,
  PencilLine,
  Play,
  RotateCcw,
} from "lucide-react";
import { InteractiveSandboxOutput } from "@/components/study/InteractiveSandboxOutput";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import {
  computePrimaryTokenMatches,
  renderCodeLineWithGlossaryTokens,
} from "@/components/study/glossary-utils";
import {
  runPythonSandbox,
  runSqlSandbox,
  submitStudyAttempt,
} from "@/lib/api";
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
  PythonSandboxResponse,
  SqlSandboxResponse,
} from "@/lib/types";

const renderInlineFormatting = renderInlineMarkdown;

export function WorkedExample({
  unit,
  glossaryItems = [],
  focusedTerm,
  highlightMatch,
  onSelectTerm,
  onHoverTerm,
  onAskFoundation,
  onAdvance,
}: {
  unit: LearningUnitRead;
  glossaryItems?: ConceptGlossaryItem[];
  focusedTerm?: string | null;
  highlightMatch?: string | null;
  onSelectTerm?: (item: ConceptGlossaryItem) => void;
  onHoverTerm?: (term: string | null) => void;
  onAskFoundation?: (item: FoundationLesson) => void;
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
  const isPythonUnit = artifactMeta.monacoLang === "python";
  const isSqlUnit = artifactMeta.monacoLang === "sql";
  const canRunSandbox = isPythonUnit || isSqlUnit;

  const [experimentMode, setExperimentMode] = useState(false);
  const [experimentCode, setExperimentCode] = useState(code);
  const [runningSandbox, setRunningSandbox] = useState(false);
  const [pythonResult, setPythonResult] =
    useState<PythonSandboxResponse | null>(null);
  const [sqlResult, setSqlResult] = useState<SqlSandboxResponse | null>(null);

  useEffect(() => {
    setExperimentMode(false);
    setExperimentCode(code);
    setPythonResult(null);
    setSqlResult(null);
  }, [unit.id, code]);

  const handleRunWorkedSandbox = async () => {
    const activeCode = experimentMode ? experimentCode : code;
    setRunningSandbox(true);
    try {
      if (isPythonUnit) {
        const res = await runPythonSandbox(activeCode);
        setPythonResult(res);
        setSqlResult(null);
      } else if (isSqlUnit) {
        const res = await runSqlSandbox(activeCode);
        setSqlResult(res);
        setPythonResult(null);
      }
    } catch (err) {
      const msg =
        err instanceof Error
          ? err.message
          : "Não foi possível executar o exemplo no sandbox agora.";
      if (isPythonUnit) {
        setPythonResult({
          ok: false,
          stdout: "",
          error: msg,
          state_preview: [],
          duration_ms: 0,
        });
      } else {
        setSqlResult({
          ok: false,
          columns: [],
          rows: [],
          rows_affected: 0,
          statements_executed: 0,
          summary: "",
          error: msg,
          duration_ms: 0,
        });
      }
    } finally {
      setRunningSandbox(false);
    }
  };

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
                  {onAskFoundation && (
                    <div className="pt-1">
                      <button
                        type="button"
                        data-testid={`ask-foundation-tutor-${idx}`}
                        onClick={() => onAskFoundation(item)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-accent/30 bg-accent/10 px-2.5 py-1 text-[11px] font-medium text-indigo-200 transition-colors hover:border-accent/60 hover:bg-accent/20 hover:text-white"
                      >
                        <Bot className="h-3 w-3 text-accent" />
                        Perguntar ao Tutor sobre este fundamento
                      </button>
                    </div>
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
        <div className="space-y-3 rounded-xl border border-line-strong bg-canvas p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5 text-xs font-mono text-slate-400">
            <span className="inline-flex items-center gap-2">
              <Code2 className="h-4 w-4 text-accent" />
              <span>{artifactMeta.filename}</span>
              <span className="text-[11px] text-slate-500">
                · {artifactMeta.languageLabel}
              </span>
            </span>

            {canRunSandbox && (
              <div className="flex flex-wrap items-center gap-2 font-sans">
                {experimentMode && experimentCode !== code && (
                  <button
                    type="button"
                    data-testid="reset-worked-experiment-btn"
                    onClick={() => setExperimentCode(code)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Restaurar original
                  </button>
                )}
                <button
                  type="button"
                  data-testid="toggle-worked-experiment-btn"
                  onClick={() => setExperimentMode((v) => !v)}
                  className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-[11px] font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
                >
                  <PencilLine className="h-3 w-3 text-accent" />
                  {experimentMode ? "Ver Código Anotado" : "Experimentar"}
                </button>
                <button
                  type="button"
                  disabled={runningSandbox}
                  data-testid="run-worked-sandbox-btn"
                  onClick={() => void handleRunWorkedSandbox()}
                  className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-emerald-400/35 bg-emerald-400/10 px-2.5 text-[11px] font-semibold text-emerald-200 transition-colors hover:bg-emerald-400/20 disabled:opacity-50"
                >
                  <Play className="h-3 w-3 fill-current" />
                  {runningSandbox
                    ? "Executando..."
                    : isSqlUnit
                      ? "Executar SQL"
                      : "Executar Exemplo"}
                </button>
              </div>
            )}
          </div>

          {experimentMode ? (
            <div className="space-y-1.5">
              <p className="text-[11px] text-indigo-200/90">
                Modo rascunho livre: altere valores, condições ou cláusulas abaixo e clique em{" "}
                <strong>{isSqlUnit ? "Executar SQL" : "Executar Exemplo"}</strong> para observar o efeito real!
              </p>
              <textarea
                data-testid="worked-experiment-textarea"
                value={experimentCode}
                onChange={(e) => setExperimentCode(e.target.value)}
                spellCheck={false}
                rows={Math.max(5, Math.min(18, experimentCode.split("\n").length + 1))}
                className="w-full rounded-lg border border-accent/40 bg-surface/80 p-3 font-mono text-xs leading-6 text-slate-100 focus:border-accent focus:outline-none"
              />
            </div>
          ) : (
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
          )}
        </div>

        <InteractiveSandboxOutput
          pythonResult={pythonResult}
          sqlResult={sqlResult}
          testId="worked-sandbox-output"
        />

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
