"use client";

import { useEffect, useState, type RefObject } from "react";
import { MessageSquarePlus, Sparkles } from "lucide-react";

interface SelectionPopupState {
  text: string;
  x: number;
  y: number;
  placeBelow: boolean;
}

interface SelectionTutorPopoverProps {
  /** Root container where text selection is monitored. */
  containerRef: RefObject<HTMLElement | null>;
  /** Optional CSS selector for descendants that should not trigger the popover. */
  excludeSelector?: string;
  /** Sends the selected snippet directly to the AI Tutor to explain. */
  onExplainDirectly: (selectedText: string) => void;
  /** Optional secondary action that places the snippet in the tutor input box. */
  onQuoteInInput?: (selectedText: string) => void;
  /** Disables direct-send while a tutor request is in flight. */
  disabled?: boolean;
  /** Optional test ID for the primary button. */
  testId?: string;
}

export function formatExplainSelectionPrompt(snippet: string): string {
  const normalized = snippet.trim();
  if (normalized.includes("\n")) {
    return `Pode me explicar de forma simples este trecho selecionado?\n\`\`\`\n${normalized}\n\`\`\``;
  }
  return `Pode me explicar de forma simples este trecho selecionado: "${normalized}"?`;
}

export function formatQuoteSelectionDraft(snippet: string): string {
  const normalized = snippet.trim();
  return `Sobre "${normalized}": `;
}

/**
 * Floating action bar shown when the user highlights text with the mouse,
 * letting them send the highlighted snippet directly to the AI Tutor.
 */
export function SelectionTutorPopover({
  containerRef,
  excludeSelector = "input, textarea, button",
  onExplainDirectly,
  onQuoteInInput,
  disabled = false,
  testId = "selection-ask-tutor-pill",
}: SelectionTutorPopoverProps) {
  const [popup, setPopup] = useState<SelectionPopupState | null>(null);

  useEffect(() => {
    const readSelection = () => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || sel.rangeCount === 0) {
        setPopup(null);
        return;
      }

      const rawText = sel.toString().trim();
      if (rawText.length < 2 || rawText.length > 600) {
        setPopup(null);
        return;
      }

      const rootEl = containerRef.current;
      const anchorNode = sel.anchorNode;
      if (!rootEl || !anchorNode || !rootEl.contains(anchorNode)) {
        setPopup(null);
        return;
      }

      const parentEl =
        anchorNode instanceof HTMLElement
          ? anchorNode
          : anchorNode.parentElement;
      if (excludeSelector && parentEl?.closest(excludeSelector)) {
        setPopup(null);
        return;
      }

      const rect = sel.getRangeAt(0).getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) {
        setPopup(null);
        return;
      }

      const placeBelow = rect.top < 72;
      const clampedX = Math.min(
        window.innerWidth - 150,
        Math.max(150, rect.left + rect.width / 2)
      );
      const y = placeBelow
        ? Math.min(window.innerHeight - 48, rect.bottom + 10)
        : Math.max(56, rect.top - 10);

      setPopup({ text: rawText, x: clampedX, y, placeBelow });
    };

    const handleSelectionChange = () => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed) {
        setPopup(null);
      }
    };

    const handleDismiss = () => {
      setPopup(null);
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setPopup(null);
      }
    };

    document.addEventListener("mouseup", readSelection);
    document.addEventListener("keyup", readSelection);
    document.addEventListener("selectionchange", handleSelectionChange);
    document.addEventListener("scroll", handleDismiss, {
      capture: true,
      passive: true,
    });
    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("mouseup", readSelection);
      document.removeEventListener("keyup", readSelection);
      document.removeEventListener("selectionchange", handleSelectionChange);
      document.removeEventListener("scroll", handleDismiss, true);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [containerRef, excludeSelector]);

  if (!popup) return null;

  const consumeSelection = (): string => {
    const snippet = popup.text;
    setPopup(null);
    window.getSelection()?.removeAllRanges();
    return snippet;
  };

  return (
    <div
      role="toolbar"
      aria-label="Ações para trecho selecionado"
      style={{
        left: `${popup.x}px`,
        top: `${popup.y}px`,
        transform: popup.placeBelow
          ? "translate(-50%, 0)"
          : "translate(-50%, -100%)",
      }}
      className="fixed z-[60] inline-flex items-center gap-1 rounded-full border border-accent/60 bg-overlay p-1 shadow-xl shadow-black/70 backdrop-blur-sm"
    >
      <button
        type="button"
        disabled={disabled}
        data-testid={testId}
        onMouseDown={(e) => {
          e.preventDefault();
          e.stopPropagation();
          if (disabled) return;
          const snippet = consumeSelection();
          onExplainDirectly(snippet);
        }}
        className="inline-flex items-center gap-1.5 rounded-full bg-accent-strong/90 px-3 py-1 text-xs font-semibold text-white transition-colors hover:bg-indigo-500 disabled:opacity-50"
      >
        <Sparkles className="h-3.5 w-3.5" />
        Explicar seleção
      </button>

      {onQuoteInInput && (
        <button
          type="button"
          data-testid={`${testId}-quote`}
          title="Citar trecho no campo de pergunta do Tutor"
          onMouseDown={(e) => {
            e.preventDefault();
            e.stopPropagation();
            const snippet = consumeSelection();
            onQuoteInInput(snippet);
          }}
          className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium text-indigo-100 transition-colors hover:bg-white/10 hover:text-white"
        >
          <MessageSquarePlus className="h-3.5 w-3.5 text-accent" />
          Perguntar
        </button>
      )}
    </div>
  );
}
