"use client";

import { CheckCircle2, Database, Terminal, XCircle } from "lucide-react";
import { renderInlineMarkdown } from "@/lib/inline-markdown";
import type { PythonSandboxResponse, SqlSandboxResponse } from "@/lib/types";

export function InteractiveSandboxOutput({
  pythonResult,
  sqlResult,
  testId,
}: {
  pythonResult?: PythonSandboxResponse | null;
  sqlResult?: SqlSandboxResponse | null;
  testId?: string;
}) {
  if (pythonResult) {
    const assertions = pythonResult.assertions ?? [];
    return (
      <div
        data-testid={testId ?? "python-sandbox-output"}
        className={`space-y-2.5 rounded-xl border p-4 font-mono text-xs ${
          pythonResult.ok
            ? "border-emerald-400/35 bg-emerald-950/20 text-slate-200"
            : "border-amber-400/35 bg-amber-950/20 text-amber-100"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2">
          <span className="inline-flex items-center gap-1.5 font-sans text-xs font-semibold">
            <Terminal className="h-3.5 w-3.5 text-emerald-300" />
            {pythonResult.ok
              ? "Execução Real no Sandbox Python (Sucesso)"
              : "Aviso ao Executar no Sandbox Python"}
          </span>
          <div className="flex items-center gap-2">
            {pythonResult.equivalence_passed && (
              <span
                data-testid="sandbox-equivalence-badge"
                className="rounded-full border border-emerald-400/40 bg-emerald-400/15 px-2 py-0.5 font-sans text-[10px] font-semibold text-emerald-200"
              >
                Equivalência funcional confirmada
              </span>
            )}
            {pythonResult.duration_ms > 0 && (
              <span className="num text-[11px] text-slate-400">
                {pythonResult.duration_ms} ms
              </span>
            )}
          </div>
        </div>

        {pythonResult.error && (
          <p
            data-testid="python-sandbox-error"
            className="whitespace-pre-wrap leading-relaxed text-amber-200"
          >
            {pythonResult.error}
          </p>
        )}

        {pythonResult.stdout && (
          <div className="space-y-1">
            <p className="font-sans text-[11px] uppercase tracking-wider text-slate-400">
              Saída impressa (stdout):
            </p>
            <pre className="overflow-x-auto rounded-lg bg-canvas p-2.5 text-emerald-200">
              {pythonResult.stdout}
            </pre>
          </div>
        )}

        {pythonResult.state_preview.length > 0 && (
          <div className="space-y-1">
            <p className="font-sans text-[11px] uppercase tracking-wider text-slate-400">
              Estado calculado pelo seu código:
            </p>
            <ul className="space-y-1 rounded-lg bg-canvas p-2.5 text-indigo-100">
              {pythonResult.state_preview.map((item, idx) => (
                <li key={idx}>{item}</li>
              ))}
            </ul>
          </div>
        )}

        {assertions.length > 0 && (
          <div className="space-y-1.5" data-testid="python-sandbox-assertions">
            <p className="font-sans text-[11px] uppercase tracking-wider text-slate-400">
              Asserções Automáticas do Exercício:
            </p>
            <ul className="space-y-1 rounded-lg bg-canvas p-2.5 font-sans text-xs">
              {assertions.map((item, idx) => (
                <li
                  key={idx}
                  className={`flex items-start gap-2 ${
                    item.passed ? "text-emerald-200" : "text-amber-200"
                  }`}
                >
                  {item.passed ? (
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  ) : (
                    <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                  )}
                  <span>{renderInlineMarkdown(item.label)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    );
  }

  if (sqlResult) {
    return (
      <div
        data-testid={testId ?? "sql-sandbox-output"}
        className={`space-y-2.5 rounded-xl border p-4 font-mono text-xs ${
          sqlResult.ok
            ? "border-emerald-400/35 bg-emerald-950/20 text-slate-200"
            : "border-amber-400/35 bg-amber-950/20 text-amber-100"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-2">
          <span className="inline-flex items-center gap-1.5 font-sans text-xs font-semibold">
            <Database className="h-3.5 w-3.5 text-emerald-300" />
            {sqlResult.ok
              ? "Sandbox SQL em Memória (Resultado Real)"
              : "Aviso ao Executar no Sandbox SQL"}
          </span>
          <div className="flex items-center gap-2 font-sans text-[11px] text-slate-300">
            {sqlResult.summary && (
              <span>{renderInlineMarkdown(sqlResult.summary)}</span>
            )}
            {sqlResult.duration_ms > 0 && (
              <span className="num text-slate-400">
                · {sqlResult.duration_ms} ms
              </span>
            )}
          </div>
        </div>

        {sqlResult.error && (
          <p
            data-testid="sql-sandbox-error"
            className="whitespace-pre-wrap font-sans text-xs leading-relaxed text-amber-200"
          >
            {renderInlineMarkdown(sqlResult.error)}
          </p>
        )}

        {sqlResult.ok && sqlResult.columns.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-line bg-canvas">
            <table className="min-w-full divide-y divide-line text-left text-xs">
              <thead className="bg-surface/80 text-[11px] uppercase tracking-wider text-indigo-200">
                <tr>
                  {sqlResult.columns.map((col, idx) => (
                    <th key={idx} className="px-3 py-2 font-semibold">
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60 text-slate-200">
                {sqlResult.rows.length === 0 ? (
                  <tr>
                    <td
                      colSpan={sqlResult.columns.length}
                      className="px-3 py-2.5 font-sans italic text-slate-400"
                    >
                      Consulta executada com sucesso (0 linhas retornadas).
                    </td>
                  </tr>
                ) : (
                  sqlResult.rows.map((row, rIdx) => (
                    <tr key={rIdx} className="hover:bg-white/[0.02]">
                      {row.map((cell, cIdx) => (
                        <td key={cIdx} className="whitespace-nowrap px-3 py-2">
                          {cell === null || cell === undefined ? (
                            <span className="text-slate-500">NULL</span>
                          ) : (
                            String(cell)
                          )}
                        </td>
                      ))}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  return null;
}
