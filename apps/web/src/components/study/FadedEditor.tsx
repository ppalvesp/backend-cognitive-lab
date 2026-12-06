"use client";

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Code2,
  Eye,
  EyeOff,
  HelpCircle,
  Play,
  Sparkles,
  Terminal,
} from "lucide-react";
import { ConfidenceMeter } from "@/components/review/ConfidenceMeter";
import { ScienceTipCard } from "@/components/study/ScienceTipCard";
import { runPythonSandbox, submitStudyAttempt } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  formatArtifactMeta,
  renderInlineMarkdown,
} from "@/lib/inline-markdown";
import type {
  AttemptSubmissionResponse,
  ConfidenceLevel,
  FadedBlank,
  LearningUnitRead,
  PythonSandboxResponse,
} from "@/lib/types";

const MonacoEditor = dynamic(
  () => import("@/components/study/LocalMonacoEditor"),
  {
    ssr: false,
    loading: () => (
      <div className="h-[240px] animate-pulse rounded-xl border border-line bg-canvas p-4 font-mono text-xs text-slate-500">
        Inicializando Monaco Editor offline...
      </div>
    ),
  }
);

interface LineSegment {
  type: "text" | "blank";
  value: string;
  blank?: FadedBlank;
  blankIndex?: number;
}

function tokenizeLineWithBlanks(
  line: string,
  blanks: FadedBlank[]
): LineSegment[] {
  if (!line || blanks.length === 0) {
    return [{ type: "text", value: line || " " }];
  }

  let segments: LineSegment[] = [{ type: "text", value: line }];

  blanks.forEach((blank, bIdx) => {
    if (!blank.placeholder) return;
    const nextSegments: LineSegment[] = [];

    for (const seg of segments) {
      if (seg.type !== "text" || !seg.value.includes(blank.placeholder)) {
        nextSegments.push(seg);
        continue;
      }

      const parts = seg.value.split(blank.placeholder);
      parts.forEach((part, pIdx) => {
        if (part) {
          nextSegments.push({ type: "text", value: part });
        }
        if (pIdx < parts.length - 1) {
          nextSegments.push({
            type: "blank",
            value: blank.placeholder,
            blank,
            blankIndex: bIdx,
          });
        }
      });
    }

    segments = nextSegments;
  });

  return segments.length > 0 ? segments : [{ type: "text", value: " " }];
}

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
  const artifactMeta = formatArtifactMeta(
    unit.content_json,
    "faded_practice.py"
  );
  const blanks = useMemo(
    () => (unit.content_json.blanks as FadedBlank[]) ?? [],
    [unit.content_json.blanks]
  );

  const [blankValues, setBlankValues] = useState<Record<string, string>>({});
  const [showMonacoPreview, setShowMonacoPreview] = useState(false);
  const [confidence, setConfidence] = useState<ConfidenceLevel>("medium");
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<AttemptSubmissionResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [runningSandbox, setRunningSandbox] = useState(false);
  const [sandboxResult, setSandboxResult] =
    useState<PythonSandboxResponse | null>(null);
  const isPythonUnit = artifactMeta.monacoLang === "python";

  const codeLines = useMemo(() => starterCode.split("\n"), [starterCode]);

  const parsedLines = useMemo(
    () => codeLines.map((line) => tokenizeLineWithBlanks(line, blanks)),
    [codeLines, blanks]
  );

  const unmatchedBlanks = useMemo(() => {
    return blanks.filter(
      (b) => !b.placeholder || !starterCode.includes(b.placeholder)
    );
  }, [blanks, starterCode]);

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

  const filledCount = blanks.filter((b) =>
    Boolean(blankValues[b.id]?.trim())
  ).length;
  const allFilled = blanks.length > 0 && filledCount === blanks.length;

  const handleRunPython = async () => {
    setRunningSandbox(true);
    setError(null);
    try {
      const res = await runPythonSandbox(synthesizedCode);
      setSandboxResult(res);
    } catch (err) {
      setSandboxResult({
        ok: false,
        stdout: "",
        error:
          err instanceof Error
            ? err.message
            : "Não foi possível executar o sandbox Python agora.",
        state_preview: [],
        duration_ms: 0,
      });
    } finally {
      setRunningSandbox(false);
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
      <div className="surface-elevated space-y-5 rounded-2xl border border-line bg-surface p-5 sm:p-7">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-medium text-accent">
            Etapa 3 de 5 · Faded Example (Lacunas Direto no Código)
          </span>

          <div className="flex flex-wrap items-center gap-2">
            <span className="num rounded-full border border-line bg-canvas/70 px-2.5 py-0.5 text-[11px] text-slate-300">
              {filledCount}/{blanks.length} preenchidas
            </span>
            {isPythonUnit && (
              <button
                type="button"
                disabled={runningSandbox}
                data-testid="run-faded-python-btn"
                onClick={() => void handleRunPython()}
                className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-emerald-400/35 bg-emerald-400/10 px-2.5 text-[11px] font-semibold text-emerald-200 transition-colors hover:bg-emerald-400/20 disabled:opacity-50"
              >
                <Play className="h-3 w-3 fill-current" />
                {runningSandbox ? "Executando..." : "Executar Python"}
              </button>
            )}
            <button
              type="button"
              data-testid="toggle-faded-monaco-btn"
              onClick={() => setShowMonacoPreview((v) => !v)}
              className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-canvas/70 px-2.5 text-[11px] font-medium text-slate-300 transition-colors hover:border-line-strong hover:text-white"
            >
              {showMonacoPreview ? (
                <>
                  <EyeOff className="h-3 w-3 text-accent" />
                  Ocultar Monaco
                </>
              ) : (
                <>
                  <Eye className="h-3 w-3 text-accent" />
                  Ver no Monaco Editor
                </>
              )}
            </button>
          </div>
        </div>

        <div className="space-y-1">
          <h2 className="text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl">
            {title}
          </h2>
          <p className="text-xs leading-relaxed text-slate-300 sm:text-sm">
            {renderInlineMarkdown(instructions)}
          </p>
        </div>

        <ScienceTipCard scienceRef={unit.science_ref} />

        {/* ── Bloco de Código com Lacunas Editáveis Inline (Zero Split-Attention) ── */}
        <div
          data-testid="inline-faded-code-editor"
          className="rounded-xl border border-line-strong bg-canvas p-4 sm:p-5"
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5 text-xs font-mono text-slate-400">
            <span className="inline-flex items-center gap-2">
              <Code2 className="h-4 w-4 text-accent" />
              <span>{artifactMeta.filename}</span>
            </span>
            <span className="inline-flex items-center gap-1.5 font-sans text-[11px] text-slate-400">
              <Sparkles className="h-3 w-3 text-accent" />
              Digite direto nas lacunas · use{" "}
              <kbd className="rounded border border-line bg-surface px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                Tab
              </kbd>{" "}
              para avançar
            </span>
          </div>

          <div className="code-comfort space-y-0.5 font-mono leading-9 text-slate-100">
            {parsedLines.map((segments, lineIdx) => {
              const lineBlanks = segments
                .filter((s) => s.type === "blank" && s.blank)
                .map((s) => ({
                  blank: s.blank!,
                  idx: s.blankIndex ?? 0,
                  fb: blankFeedback.find((f) => f.blank_id === s.blank!.id),
                }));

              return (
                <div key={lineIdx} className="space-y-1">
                  <div className="flex items-baseline rounded px-1.5 hover:bg-white/[0.02]">
                    <span className="w-7 shrink-0 select-none pr-3 text-right text-xs text-slate-600">
                      {lineIdx + 1}
                    </span>
                    <div className="min-w-0 flex-1 whitespace-pre-wrap break-words">
                      {segments.map((seg, sIdx) => {
                        if (seg.type === "text") {
                          return <span key={sIdx}>{seg.value}</span>;
                        }
                        const blank = seg.blank!;
                        const bIdx = seg.blankIndex ?? 0;
                        const val = blankValues[blank.id] ?? "";
                        const fb = blankFeedback.find(
                          (b) => b.blank_id === blank.id
                        );
                        const charWidth = Math.max(
                          9,
                          Math.min(34, (val.length || 9) + 3)
                        );

                        return (
                          <span
                            key={`${blank.id}-${sIdx}`}
                            className="mx-0.5 inline-flex items-center align-baseline"
                          >
                            <input
                              type="text"
                              autoCapitalize="none"
                              autoCorrect="off"
                              spellCheck={false}
                              aria-label={`Lacuna ${bIdx + 1}`}
                              data-testid={`faded-input-${blank.id}`}
                              value={val}
                              onChange={(e) =>
                                setBlankValues((prev) => ({
                                  ...prev,
                                  [blank.id]: e.target.value,
                                }))
                              }
                              placeholder={`lacuna_${bIdx + 1}`}
                              style={{ width: `${charWidth}ch` }}
                              className={`inline-block rounded-md border px-2 py-0.5 font-mono text-[0.95em] leading-6 transition-all focus:outline-none focus:ring-2 ${
                                fb
                                  ? fb.is_correct
                                    ? "border-emerald-400/70 bg-emerald-400/15 text-emerald-100 focus:ring-emerald-400/30"
                                    : "border-amber-400/70 bg-amber-400/15 text-amber-100 focus:ring-amber-400/30"
                                  : val.trim()
                                    ? "border-accent bg-accent/20 text-white focus:ring-accent/35"
                                    : "border-accent/45 bg-accent/10 text-indigo-100 placeholder:text-indigo-300/50 focus:border-accent focus:bg-accent/20 focus:ring-accent/35"
                              }`}
                            />
                            {fb?.is_correct && (
                              <CheckCircle2
                                aria-label="Correto"
                                className="ml-1 inline h-3.5 w-3.5 shrink-0 text-emerald-400"
                              />
                            )}
                          </span>
                        );
                      })}
                    </div>
                  </div>

                  {/* Feedback / Dica contextual logo abaixo da própria linha */}
                  {lineBlanks.some((lb) => lb.fb && !lb.fb.is_correct) && (
                    <div className="ml-8 space-y-1 pb-1">
                      {lineBlanks
                        .filter((lb) => lb.fb && !lb.fb.is_correct)
                        .map((lb) => (
                          <div
                            key={lb.blank.id}
                            className="inline-flex items-start gap-1.5 rounded-lg border border-amber-400/25 bg-amber-400/10 px-3 py-1 font-sans text-xs text-amber-200"
                          >
                            <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-300" />
                            <span>
                              <strong>Lacuna {lb.idx + 1}:</strong>{" "}
                              {lb.fb?.hint ?? "Revise o exemplo anterior."}
                            </span>
                          </div>
                        ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Fallback caso algum seed tenha placeholder fora do starter_code */}
        {unmatchedBlanks.length > 0 && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {unmatchedBlanks.map((blank, idx) => (
              <div
                key={blank.id}
                className="space-y-1.5 rounded-xl border border-line bg-canvas/70 p-3.5"
              >
                <label className="text-xs font-medium text-slate-300">
                  Lacuna complementar {idx + 1} ({blank.placeholder})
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
                  className="w-full rounded-lg border border-line-strong bg-surface px-3 py-2 font-mono text-xs text-white focus:border-accent focus:outline-none"
                />
              </div>
            ))}
          </div>
        )}

        {/* Pré-visualização opcional completa no Monaco Editor */}
        {showMonacoPreview && (
          <div
            data-testid="monaco-editor-container"
            className="overflow-hidden rounded-xl border border-line-strong bg-canvas"
          >
            <MonacoEditor
              height="240px"
              language={artifactMeta.monacoLang}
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
        )}

        {/* Saída do Sandbox Educativo Python */}
        {isPythonUnit && sandboxResult && (
          <div
            data-testid="python-sandbox-output"
            className={`rounded-xl border p-4 font-mono text-xs space-y-2.5 ${
              sandboxResult.ok
                ? "border-emerald-400/35 bg-emerald-950/20 text-slate-200"
                : "border-amber-400/35 bg-amber-950/20 text-amber-100"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2">
              <span className="inline-flex items-center gap-1.5 font-sans text-xs font-semibold">
                <Terminal className="h-3.5 w-3.5 text-emerald-300" />
                {sandboxResult.ok
                  ? "Execução Real no Sandbox Python (Sucesso)"
                  : "Aviso ao Executar no Sandbox Python"}
              </span>
              {sandboxResult.duration_ms > 0 && (
                <span className="num text-[11px] text-slate-400">
                  {sandboxResult.duration_ms} ms
                </span>
              )}
            </div>

            {sandboxResult.error && (
              <p
                data-testid="python-sandbox-error"
                className="whitespace-pre-wrap leading-relaxed text-amber-200"
              >
                {sandboxResult.error}
              </p>
            )}

            {sandboxResult.stdout && (
              <div className="space-y-1">
                <p className="font-sans text-[11px] uppercase tracking-wider text-slate-400">
                  Saída impressa (stdout):
                </p>
                <pre className="overflow-x-auto rounded-lg bg-canvas p-2.5 text-emerald-200">
                  {sandboxResult.stdout}
                </pre>
              </div>
            )}

            {sandboxResult.state_preview.length > 0 && (
              <div className="space-y-1">
                <p className="font-sans text-[11px] uppercase tracking-wider text-slate-400">
                  Estado calculado pelo seu código:
                </p>
                <ul className="space-y-1 rounded-lg bg-canvas p-2.5 text-indigo-100">
                  {sandboxResult.state_preview.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        <ConfidenceMeter value={confidence} onChange={setConfidence} />

        {error && (
          <p className="rounded-xl border border-rose-400/25 bg-rose-400/10 p-3 text-xs text-rose-200">
            {error}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
          <button
            type="button"
            disabled={!allFilled || submitting}
            data-testid="submit-faded-btn"
            onClick={handleSubmit}
            className="inline-flex h-11 items-center gap-2 rounded-xl bg-accent-strong px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500 disabled:opacity-45"
          >
            {submitting ? "Verificando..." : "Validar Lacunas de Código"}
          </button>

          {result && (
            <button
              type="button"
              data-testid="advance-to-blind-summary-btn"
              onClick={onAdvance}
              className="inline-flex h-11 items-center gap-2 rounded-xl border border-emerald-400/35 bg-emerald-400/15 px-5 text-sm font-semibold text-emerald-100 transition-colors hover:bg-emerald-400/25"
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
