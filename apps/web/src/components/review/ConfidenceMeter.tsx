"use client";

import type { ConfidenceLevel } from "@/lib/types";

const OPTIONS: {
  value: ConfidenceLevel;
  label: string;
  hint: string;
  shortcut: string;
  active: string;
  dot: string;
}[] = [
  {
    value: "low",
    label: "Baixa",
    hint: "Estou chutando",
    shortcut: "1",
    active: "border-amber-400/50 bg-amber-400/10 text-amber-100",
    dot: "bg-amber-400",
  },
  {
    value: "medium",
    label: "Média",
    hint: "Acho que sei",
    shortcut: "2",
    active: "border-accent/60 bg-accent/10 text-indigo-100",
    dot: "bg-accent",
  },
  {
    value: "high",
    label: "Alta",
    hint: "Tenho certeza",
    shortcut: "3",
    active: "border-emerald-400/50 bg-emerald-400/10 text-emerald-100",
    dot: "bg-emerald-400",
  },
];

export function ConfidenceMeter({
  value,
  onChange,
  disabled = false,
  showShortcuts = false,
}: {
  value: ConfidenceLevel | null;
  onChange: (next: ConfidenceLevel) => void;
  disabled?: boolean;
  showShortcuts?: boolean;
}) {
  return (
    <div className="space-y-3 rounded-2xl border border-line bg-canvas/60 p-4">
      <div>
        <p className="text-sm font-medium text-slate-100">
          Quão confiante você está?
        </p>
        <p className="mt-0.5 text-xs text-slate-500">
          Responda antes de ver o gabarito — isso treina seu radar de
          aprendizagem.
        </p>
      </div>

      <div
        role="radiogroup"
        aria-label="Nível de confiança"
        className="grid grid-cols-3 gap-2"
      >
        {OPTIONS.map((opt) => {
          const selected = value === opt.value;
          return (
            <button
              key={opt.value}
              type="button"
              role="radio"
              aria-checked={selected}
              disabled={disabled}
              data-testid={`confidence-${opt.value}`}
              onClick={() => onChange(opt.value)}
              className={`relative flex min-h-[56px] flex-col items-center justify-center gap-0.5 rounded-xl border px-2 py-2 text-center transition-colors disabled:opacity-50 ${
                selected
                  ? opt.active
                  : "border-line bg-surface text-slate-300 hover:border-line-strong"
              }`}
            >
              {showShortcuts && !disabled && (
                <kbd className="absolute right-2 top-1.5 hidden rounded border border-line-strong bg-canvas px-1 py-0.5 font-mono text-[9px] text-slate-400 sm:inline-block">
                  {opt.shortcut}
                </kbd>
              )}
              <span className="flex items-center gap-1.5 text-sm font-semibold">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    selected ? opt.dot : "bg-slate-600"
                  }`}
                />
                {opt.label}
              </span>
              <span className="text-[11px] opacity-70">{opt.hint}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
