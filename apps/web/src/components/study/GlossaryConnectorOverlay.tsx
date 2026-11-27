"use client";

import { useCallback, useEffect, useState } from "react";
import { getGlossaryColor } from "@/components/study/glossary-utils";
import type { ConceptGlossaryItem } from "@/lib/types";

interface ConnectorLine {
  term: string;
  side: "left" | "right";
  exitDir: "up" | "down";
  stroke: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export function GlossaryConnectorOverlay({
  containerRef,
  items,
  focusedTerm,
  enabled,
  layoutVersion,
}: {
  containerRef: React.RefObject<HTMLDivElement | null>;
  items: ConceptGlossaryItem[];
  focusedTerm?: string | null;
  enabled: boolean;
  layoutVersion: number;
}) {
  const [lines, setLines] = useState<ConnectorLine[]>([]);

  const computeLines = useCallback(() => {
    const container = containerRef.current;
    if (!container || !enabled || items.length === 0) {
      setLines([]);
      return;
    }

    // Only show SVG callout connectors on xl desktop side-by-side layout
    if (window.innerWidth < 1280) {
      setLines([]);
      return;
    }

    const containerRect = container.getBoundingClientRect();
    const nextLines: ConnectorLine[] = [];

    items.forEach((item, idx) => {
      const escapedTerm = CSS.escape(item.term);
      const tokenEl = container.querySelector<HTMLElement>(
        `[data-glossary-token="${escapedTerm}"]`
      );
      // Prefer visible card on xl (ignore mobile-only hidden duplicate)
      const candidateCards = Array.from(
        container.querySelectorAll<HTMLElement>(
          `[data-glossary-card="${escapedTerm}"]`
        )
      );
      const cardEl = candidateCards.find(
        (el) => el.getBoundingClientRect().width > 0
      );

      if (!tokenEl || !cardEl) return;

      const tokenRect = tokenEl.getBoundingClientRect();
      const cardRect = cardEl.getBoundingClientRect();

      if (tokenRect.width === 0 || cardRect.width === 0) return;

      // Skip cards currently scrolled outside their own visible rail area
      const scrollArea = cardEl.closest<HTMLElement>(
        "[data-glossary-scroll-area]"
      );
      if (scrollArea) {
        const scrollRect = scrollArea.getBoundingClientRect();
        const cardMidY = cardRect.top + cardRect.height / 2;
        if (cardMidY < scrollRect.top + 8 || cardMidY > scrollRect.bottom - 8) {
          return;
        }
      }

      const isLeftCard = cardRect.right <= tokenRect.left;
      const tokenMidY = tokenRect.top + tokenRect.height / 2 - containerRect.top;
      const y2 =
        cardRect.top + Math.min(28, cardRect.height / 2) - containerRect.top;
      const exitDir: "up" | "down" = y2 > tokenMidY + 12 ? "down" : "up";
      // Anchor on the top/bottom border of the token pill so the dot and line
      // never cover adjacent syntax characters like ':' or '(' on the same line.
      const y1 =
        (exitDir === "down" ? tokenRect.bottom : tokenRect.top) -
        containerRect.top;

      if (isLeftCard) {
        const x1 =
          tokenRect.left +
          Math.max(6, Math.min(18, tokenRect.width * 0.3)) -
          containerRect.left;
        const x2 = cardRect.right - containerRect.left + 2;
        if (x1 <= x2 + 8) return;
        nextLines.push({
          term: item.term,
          side: "left",
          exitDir,
          stroke: getGlossaryColor(idx).stroke,
          x1,
          y1,
          x2,
          y2,
        });
      } else {
        const x1 =
          tokenRect.right -
          Math.max(6, Math.min(18, tokenRect.width * 0.3)) -
          containerRect.left;
        const x2 = cardRect.left - containerRect.left - 2;
        if (x2 <= x1 + 8) return;
        nextLines.push({
          term: item.term,
          side: "right",
          exitDir,
          stroke: getGlossaryColor(idx).stroke,
          x1,
          y1,
          x2,
          y2,
        });
      }
    });

    setLines(nextLines);
  }, [containerRef, enabled, items]);

  useEffect(() => {
    let rafId = 0;
    const schedule = () => {
      cancelAnimationFrame(rafId);
      rafId = requestAnimationFrame(computeLines);
    };

    schedule();

    const container = containerRef.current;
    const resizeObserver =
      container && typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(schedule)
        : null;
    if (container && resizeObserver) {
      resizeObserver.observe(container);
    }

    window.addEventListener("resize", schedule, { passive: true });
    window.addEventListener("scroll", schedule, { passive: true });

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule);
    };
  }, [computeLines, containerRef, layoutVersion]);

  if (!enabled || lines.length === 0) return null;

  return (
    <svg
      aria-hidden="true"
      data-testid="glossary-connector-overlay"
      className="pointer-events-none absolute inset-0 z-20 hidden h-full w-full overflow-visible xl:block"
    >
      {lines.map((line) => {
        const isFocused = focusedTerm === line.term;
        const hasOtherFocus = Boolean(focusedTerm) && !isFocused;
        const span = Math.abs(line.x2 - line.x1);
        const dx = Math.max(48, span * 0.48);
        const dy = line.exitDir === "down" ? 20 : -20;
        const c1x = line.side === "left" ? line.x1 - 14 : line.x1 + 14;
        const c2x = line.side === "left" ? line.x2 + dx : line.x2 - dx;
        const pathD = `M ${line.x1} ${line.y1} C ${c1x} ${line.y1 + dy}, ${c2x} ${line.y2}, ${line.x2} ${line.y2}`;

        return (
          <g
            key={line.term}
            data-connector-side={line.side}
            data-testid={`connector-line-${line.term}`}
            style={{
              opacity: isFocused ? 1 : hasOtherFocus ? 0.1 : 0.42,
              transition: "opacity 160ms ease",
              filter: isFocused
                ? `drop-shadow(0 0 6px ${line.stroke})`
                : undefined,
            }}
          >
            <path
              d={pathD}
              fill="none"
              stroke={line.stroke}
              strokeWidth={isFocused ? 2.4 : 1.4}
              strokeDasharray={isFocused ? undefined : "4 3"}
              strokeLinecap="round"
            />
            {/* Origin dot at exact code token */}
            <circle
              cx={line.x1}
              cy={line.y1}
              r={isFocused ? 4.5 : 3}
              fill="#0B0F17"
              stroke={line.stroke}
              strokeWidth={isFocused ? 2.2 : 1.5}
            />
            {/* Destination dot at card left border */}
            <circle
              cx={line.x2}
              cy={line.y2}
              r={isFocused ? 4 : 3}
              fill={line.stroke}
            />
          </g>
        );
      })}
    </svg>
  );
}
