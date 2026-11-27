"use client";

import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Bot,
  ChevronDown,
  GitBranch,
  Sparkles,
} from "lucide-react";
import {
  getGlossaryColor,
  type IndexedGlossaryItem,
} from "@/components/study/glossary-utils";
import type { ConceptGlossaryItem } from "@/lib/types";

function renderInlineCode(text: string): React.ReactNode[] {
  return text.split(/(`[^`]+`)/g).map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={idx}
          className="rounded bg-white/[0.08] px-1 py-0.5 font-mono text-[0.9em] text-indigo-200"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return part;
  });
}

export function ConceptGlossaryRail({
  items,
  indexedItems,
  side = "single",
  heading,
  activeTerm,
  focusedTerm,
  onSelectTerm,
  onHoverTerm,
  onDeepExplain,
  showConnectors,
  onToggleConnectors,
  onLayoutChange,
  defaultCollapsed = false,
  subtitle = "Cada termo novo usado nesta etapa, explicado sem pressa.",
  className = "",
}: {
  items?: ConceptGlossaryItem[];
  indexedItems?: IndexedGlossaryItem[];
  side?: "left" | "right" | "single";
  heading?: string;
  activeTerm?: string | null;
  focusedTerm?: string | null;
  onSelectTerm?: (item: ConceptGlossaryItem | null) => void;
  onHoverTerm?: (term: string | null) => void;
  onDeepExplain?: (item: ConceptGlossaryItem) => void;
  showConnectors?: boolean;
  onToggleConnectors?: () => void;
  onLayoutChange?: () => void;
  defaultCollapsed?: boolean;
  subtitle?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(!defaultCollapsed);
  const railRef = useRef<HTMLElement | null>(null);

  const entries: IndexedGlossaryItem[] =
    indexedItems ??
    (items ?? []).map((item, colorIndex) => ({ item, colorIndex }));

  // Auto-scroll matching card into view when user clicks a highlighted token in the code
  useEffect(() => {
    if (!activeTerm) return;
    const belongsHere = entries.some((e) => e.item.term === activeTerm);
    if (!belongsHere) return;

    const railEl = railRef.current;
    if (!railEl || railEl.getBoundingClientRect().width === 0) return;

    if (!open) {
      setOpen(true);
    }

    const timer = window.setTimeout(() => {
      const escaped = CSS.escape(activeTerm);
      const cardEl = railEl.querySelector<HTMLElement>(
        `[data-glossary-card="${escaped}"]`
      );
      const scrollArea = railEl.querySelector<HTMLElement>(
        "[data-glossary-scroll-area]"
      );
      if (cardEl && scrollArea) {
        const areaRect = scrollArea.getBoundingClientRect();
        const cardRect = cardEl.getBoundingClientRect();
        const outOfView =
          cardRect.top < areaRect.top + 8 ||
          cardRect.bottom > areaRect.bottom - 8;
        if (outOfView) {
          cardEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      }
      onLayoutChange?.();
      window.setTimeout(() => onLayoutChange?.(), 220);
      window.setTimeout(() => onLayoutChange?.(), 400);
    }, 30);

    return () => window.clearTimeout(timer);
  }, [activeTerm, entries, open, onLayoutChange]);

  if (entries.length === 0) return null;

  const railWidthClass =
    side === "single"
      ? "w-full xl:sticky xl:top-24 xl:w-[340px] xl:shrink-0"
      : "w-full xl:sticky xl:top-24 xl:w-[272px] 2xl:w-[300px] xl:shrink-0";

  const cards = (
    <div className="space-y-2.5">
      {entries.map(({ item, colorIndex }) => {
        const color = getGlossaryColor(colorIndex);
        const selected = activeTerm === item.term;
        const highlighted = (focusedTerm ?? activeTerm) === item.term;
        const clickable = Boolean(onSelectTerm);
        const content = (
          <>
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <span className="inline-flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: color.stroke }}
                />
                <code
                  style={{
                    backgroundColor: color.badgeBg,
                    borderColor: color.badgeBorder,
                    color: color.badgeText,
                  }}
                  className="rounded-md border px-2 py-0.5 font-mono text-xs font-semibold"
                >
                  {item.term}
                </code>
              </span>
              <span className="text-[11px] font-medium text-slate-400">
                {item.title}
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-slate-300">
              {renderInlineCode(item.explanation)}
            </p>
            {item.analogy && (
              <p className="mt-2 border-t border-line pt-2 text-[11px] leading-relaxed text-emerald-300/90">
                💡 {item.analogy}
              </p>
            )}
            {onDeepExplain && (
              <div className="mt-2.5 border-t border-line pt-2">
                <button
                  type="button"
                  data-testid={`ask-tutor-${item.term}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeepExplain(item);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-accent/30 bg-accent/10 px-2.5 py-1 text-[11px] font-medium text-indigo-200 transition-colors hover:border-accent hover:bg-accent/20 hover:text-white"
                >
                  <Bot className="h-3 w-3 text-accent" />
                  Ainda não entendi · Perguntar à IA
                </button>
              </div>
            )}
          </>
        );

        const cardStyle = highlighted
          ? {
              borderColor: color.stroke,
              boxShadow: `0 0 0 1px ${color.badgeBorder}`,
            }
          : undefined;

        if (clickable && onSelectTerm) {
          return (
            <div
              key={item.term}
              role="button"
              tabIndex={0}
              data-glossary-card={item.term}
              data-glossary-side={side}
              data-testid={`glossary-card-${item.term}`}
              onClick={() => onSelectTerm(selected ? null : item)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectTerm(selected ? null : item);
                }
              }}
              onMouseEnter={() => onHoverTerm?.(item.term)}
              onMouseLeave={() => onHoverTerm?.(null)}
              style={cardStyle}
              className={`w-full cursor-pointer rounded-xl border p-3 text-left transition-all ${
                highlighted
                  ? "bg-[#151e31]"
                  : "border-line bg-surface hover:border-line-strong hover:bg-[#141c2e]"
              }`}
            >
              {content}
            </div>
          );
        }

        return (
          <div
            key={item.term}
            data-glossary-card={item.term}
            data-glossary-side={side}
            data-testid={`glossary-card-${item.term}`}
            onMouseEnter={() => onHoverTerm?.(item.term)}
            onMouseLeave={() => onHoverTerm?.(null)}
            style={cardStyle}
            className="rounded-xl border border-line bg-surface p-3 transition-all"
          >
            {content}
          </div>
        );
      })}
    </div>
  );

  const label =
    heading ??
    (side === "left"
      ? `Termos · esquerda (${entries.length})`
      : side === "right"
        ? `Termos · direita (${entries.length})`
        : `Termos novos (${entries.length})`);

  const railTestId =
    side === "left"
      ? "concept-glossary-rail-left"
      : side === "right"
        ? "concept-glossary-rail-right"
        : "concept-glossary-rail";

  return (
    <aside
      ref={railRef}
      aria-label={label}
      data-testid={railTestId}
      className={`${railWidthClass} ${className}`.trim()}
    >
      <div className="rounded-2xl border border-line bg-canvas/70 p-3.5">
        <button
          type="button"
          onClick={() => {
            setOpen((v) => !v);
            requestAnimationFrame(() => onLayoutChange?.());
          }}
          aria-expanded={open}
          data-testid={
            side === "single"
              ? "glossary-rail-toggle"
              : `glossary-rail-toggle-${side}`
          }
          className="flex w-full items-start justify-between gap-2.5 text-left"
        >
          <div className="space-y-1">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-indigo-200">
              <BookOpen className="h-3.5 w-3.5 shrink-0 text-accent" />
              {label}
            </p>
            <p className="text-[11px] leading-relaxed text-slate-400">
              {subtitle}
            </p>
          </div>
          <ChevronDown
            className={`mt-0.5 h-4 w-4 shrink-0 text-slate-500 transition-transform ${
              open ? "rotate-180" : ""
            }`}
          />
        </button>

        {open && (
          <div className="mt-3 space-y-2.5">
            {(onSelectTerm || onToggleConnectors) && (
              <div className="flex items-center justify-between gap-2">
                {onSelectTerm && (
                  <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
                    <Sparkles className="h-3 w-3 shrink-0 text-accent" />
                    <span>Passe o mouse ou clique.</span>
                  </p>
                )}
                {onToggleConnectors && (
                  <button
                    type="button"
                    data-testid="toggle-glossary-connectors-btn"
                    onClick={onToggleConnectors}
                    className={`hidden shrink-0 items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-medium transition-colors xl:inline-flex ${
                      showConnectors
                        ? "border-accent/40 bg-accent/15 text-indigo-200"
                        : "border-line bg-surface text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <GitBranch className="h-3 w-3" />
                    {showConnectors ? "Linhas: ON" : "Linhas: OFF"}
                  </button>
                )}
              </div>
            )}
            <div
              data-glossary-scroll-area
              onScroll={() => onLayoutChange?.()}
              className="max-h-[70dvh] space-y-2.5 overflow-y-auto pr-1"
            >
              {cards}
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
